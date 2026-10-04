"""Check symbol <-> footprint consistency for every symbol in a .kicad_sym library.

Catches the silent library errors that ERC and DRC never see: a symbol pin with no
matching pad, a Footprint property that points nowhere, a missing courtyard, a 3D
model path that will not resolve. Optionally compares pin names against an
independent pinout (pcbparts `jlc_get_pinout` JSON, or {"1": "VBAT", ...}).

    python3 check_part.py lib/lcsc.kicad_sym --pretty lib/lcsc.pretty
    python3 check_part.py lib/lcsc.kicad_sym --symbol STM32F103C8T6 --pinout C8734.json

Exits 1 when any ERROR is found.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import symlib  # noqa: E402
from sexpr import Sym, find_all, parse_all, val  # noqa: E402

FP_DIR = os.environ.get("KICAD_FOOTPRINT_DIR") or "/usr/share/kicad/footprints"
MODEL_DIR = os.environ.get("KICAD_3DMODEL_DIR") or "/usr/share/kicad/3dmodels"


def norm(name: str) -> str:
    """Pin names differ in punctuation between sources; compare loosely."""
    return re.sub(r"[^A-Z0-9]", "", name.upper())


def resolve_footprint(ref: str, pretty_dirs: list[Path]) -> Path | None:
    if ":" not in ref:
        return None
    nick, name = ref.split(":", 1)
    candidates = [d / f"{name}.kicad_mod" for d in pretty_dirs if d.stem == nick]
    candidates += [d / f"{name}.kicad_mod" for d in pretty_dirs]
    candidates.append(Path(FP_DIR) / f"{nick}.pretty" / f"{name}.kicad_mod")
    return next((c for c in candidates if c.exists()), None)


def resolve_model(path: str, project: Path) -> Path:
    path = path.replace("${KIPRJMOD}", str(project))
    path = re.sub(r"\$\{KICAD\d*_3DMODEL_DIR\}", MODEL_DIR, path)
    return Path(path)


def check_footprint(fp_path: Path, project: Path, report):
    fp = parse_all(fp_path.read_text(encoding="utf-8"))
    pads = {}
    for pad in find_all(fp, Sym("pad")):
        num = str(pad[1])
        pads.setdefault(num, []).append(str(pad[2]))  # smd / thru_hole / np_thru_hole ...

    layers = set()

    def walk(node):
        for x in node:
            if isinstance(x, list):
                if x and x[0] == Sym("layer") and len(x) > 1:
                    layers.add(str(x[1]))
                walk(x)

    walk(fp)
    if "F.CrtYd" not in layers and "B.CrtYd" not in layers:
        report("ERROR", f"{fp_path.name}: no courtyard (F.CrtYd) — overlap DRC cannot work")
    if "F.Fab" not in layers and "B.Fab" not in layers:
        report("WARN", f"{fp_path.name}: no fabrication layer outline")

    models = find_all(fp, Sym("model"))
    if not models:
        report("WARN", f"{fp_path.name}: no 3D model")
    for m in models:
        raw = str(m[1])
        if raw.startswith("/") and "${" not in raw:
            report("WARN", f"{fp_path.name}: absolute 3D model path {raw} — breaks on other machines")
        resolved = resolve_model(raw, project)
        if not resolved.exists() and not resolved.with_suffix(".step").exists():
            report("WARN", f"{fp_path.name}: 3D model not found: {raw}")

    if str(val(fp, Sym("version"), "")) < "20260101" and fp[0] == Sym("footprint"):
        report("INFO", f"{fp_path.name}: older file format; run `kicad-cli fp upgrade`")
    if fp[0] == Sym("module"):
        report("INFO", f"{fp_path.name}: legacy (module ...) format; run `kicad-cli fp upgrade`")
    return pads


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("library", type=Path, help=".kicad_sym file")
    ap.add_argument("--pretty", type=Path, action="append", default=[], help=".pretty dir (repeatable); default: <library stem>.pretty next to the library")
    ap.add_argument("--symbol", action="append", help="check only these symbols (repeatable)")
    ap.add_argument("--pinout", type=Path, help="independent pinout JSON to compare pin names against")
    ap.add_argument("--project", type=Path, help="project dir for ${KIPRJMOD} (default: parent of library dir)")
    args = ap.parse_args()

    lib = args.library.resolve()
    pretty = [p.resolve() for p in args.pretty] or [lib.with_suffix(".pretty")]
    project = (args.project or lib.parent.parent).resolve()
    nick = lib.stem
    symlib.register_local(nick, str(lib))

    names = args.symbol or [str(s[1]) for s in find_all(parse_all(lib.read_text(encoding="utf-8")), Sym("symbol"))]
    ref_pinout = None
    if args.pinout:
        data = json.loads(args.pinout.read_text(encoding="utf-8"))
        ref_pinout = {str(p["number"]): p["name"] for p in data["pins"]} if "pins" in data else {str(k): v for k, v in data.items()}

    errors = 0
    for name in names:
        findings = []

        def report(level, msg):
            findings.append((level, msg))

        sym = symlib.get(f"{nick}:{name}")
        pins = {}
        for p in sym.pins:
            pins.setdefault(p.number, []).append(p.name)

        fp_ref = sym.prop("Footprint", "")
        fp_path = resolve_footprint(fp_ref, pretty) if fp_ref else None
        if not fp_ref:
            report("ERROR", "empty Footprint property")
        elif fp_path is None:
            report("ERROR", f"footprint {fp_ref!r} not found in {[str(p) for p in pretty]} or {FP_DIR}")

        if not (sym.prop("LCSC Part") or sym.prop("LCSC")):
            report("WARN", "no LCSC part property — JLC BOM will not match it")

        for num, pin_names in pins.items():
            if len(set(pin_names)) > 1:
                report("WARN", f"pin number {num} used by different names {pin_names}")

        if fp_path is not None:
            pads = check_footprint(fp_path, project, report)
            numbered = {n for n, kinds in pads.items() if n and kinds != ["np_thru_hole"]}
            for num in sorted(set(pins) - numbered, key=lambda x: (len(x), x)):
                report("ERROR", f"symbol pin {num} ({pins[num][0]}) has no pad in {fp_path.name}")
            for num in sorted(numbered - set(pins), key=lambda x: (len(x), x)):
                report("WARN", f"pad {num} in {fp_path.name} has no symbol pin (unconnected copper)")

        if ref_pinout is not None:
            for num, ref_name in sorted(ref_pinout.items(), key=lambda kv: (len(kv[0]), kv[0])):
                if num not in pins:
                    report("ERROR", f"pinout pin {num} ({ref_name}) missing from symbol")
                elif not any(norm(ref_name) == norm(n) or norm(ref_name).startswith(norm(n)) or norm(n).startswith(norm(ref_name)) for n in pins[num]):
                    report("WARN", f"pin {num}: symbol {pins[num]} vs pinout {ref_name!r}")
            extra = sorted(set(pins) - set(ref_pinout), key=lambda x: (len(x), x))
            if extra:
                report("WARN", f"{len(extra)} symbol pin(s) not in reference pinout: {', '.join(extra[:12])}{' ...' if len(extra) > 12 else ''}")

        n_err = sum(1 for lvl, _ in findings if lvl == "ERROR")
        errors += n_err
        status = "FAIL" if n_err else "ok"
        print(f"{status:4}  {nick}:{name}  pins={len(pins)}  footprint={fp_ref or '-'}")
        for lvl, msg in findings:
            print(f"      {lvl:5} {msg}")

    print(f"\n{len(names)} symbol(s), {errors} error(s)")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
