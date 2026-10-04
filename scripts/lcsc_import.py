"""Import LCSC parts into a project library, upgrade to KiCad 10 format, register, check.

Wraps easyeda2kicad (pip install --user easyeda2kicad) so every import ends the same
way: project-relative 3D paths, current file format, entries in the project's
sym-lib-table / fp-lib-table, and a check_part.py report.

    python3 lcsc_import.py --project ~/projects/foo C8734 C2040
    python3 lcsc_import.py --project . --nick lcsc --overwrite C25804

The library lands at <project>/lib/<nick>.kicad_sym, <nick>.pretty, <nick>.3dshapes.
Exit status is check_part.py's: non-zero when a symbol/footprint mismatch is found.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
KICAD_CLI = os.environ.get("KICAD_CLI") or shutil.which("kicad-cli") or "kicad-cli"


def run(cmd: list[str]) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    noise = ("m_choices.GetCount", "duplicate image handler")
    out = "\n".join(
        line for line in (proc.stdout + proc.stderr).splitlines() if not any(n in line for n in noise)
    )
    return subprocess.CompletedProcess(cmd, proc.returncode, out, "")


def ensure_table(path: Path, kind: str, nick: str, uri: str) -> None:
    """Add (lib ...) to a sym-lib-table / fp-lib-table, creating the table if needed."""
    head = "sym_lib_table" if kind == "sym" else "fp_lib_table"
    entry = f'  (lib (name "{nick}")(type "KiCad")(uri "{uri}")(options "")(descr "LCSC parts via easyeda2kicad"))'
    if path.exists():
        text = path.read_text(encoding="utf-8")
        if f'(name "{nick}")' in text:
            return
        text = text.rstrip().rstrip(")").rstrip() + "\n" + entry + "\n)\n"
    else:
        text = f"({head}\n  (version 7)\n{entry}\n)\n"
    path.write_text(text, encoding="utf-8")
    print(f"registered {nick} in {path.name}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lcsc", nargs="+", help="LCSC ids, e.g. C8734")
    ap.add_argument("--project", type=Path, required=True, help="KiCad project directory")
    ap.add_argument("--nick", default="lcsc", help="library nickname (default: lcsc)")
    ap.add_argument("--overwrite", action="store_true", help="replace parts already in the library")
    args = ap.parse_args()

    exe = shutil.which("easyeda2kicad")
    if exe is None:
        sys.exit("easyeda2kicad not found: pip install --user easyeda2kicad")

    project = args.project.resolve()
    libdir = project / "lib"
    libdir.mkdir(parents=True, exist_ok=True)
    base = libdir / args.nick

    failed = []
    for part in args.lcsc:
        cmd = [exe, "--full", f"--lcsc_id={part}", "--output", str(base), "--project-relative"]
        if args.overwrite:
            cmd.append("--overwrite")
        res = run(cmd)
        if res.returncode != 0 or "[ERROR]" in res.stdout:
            failed.append(part)
            print(f"{part}: import failed\n{res.stdout}")
        else:
            already = "already in" in res.stdout
            print(f"{part}: {'already present' if already else 'imported'}")

    sym, pretty = base.with_suffix(".kicad_sym"), base.with_suffix(".pretty")
    if not sym.exists():
        sys.exit("nothing imported")

    # easyeda2kicad writes KiCad 6 symbols and legacy (module ...) footprints.
    # KiCad 10 reads them, but upgrading keeps diffs clean once the GUI re-saves.
    for kind, target in (("sym", sym), ("fp", pretty)):
        res = run([KICAD_CLI, kind, "upgrade", "--force", str(target)])
        if res.returncode != 0:
            print(f"warning: {kind} upgrade failed:\n{res.stdout}")

    ensure_table(project / "sym-lib-table", "sym", args.nick, f"${{KIPRJMOD}}/lib/{args.nick}.kicad_sym")
    ensure_table(project / "fp-lib-table", "fp", args.nick, f"${{KIPRJMOD}}/lib/{args.nick}.pretty")

    print(flush=True)
    check = subprocess.run([sys.executable, str(HERE / "check_part.py"), str(sym), "--project", str(project)])
    if failed:
        print(f"\nfailed imports: {' '.join(failed)}")
    sys.exit(check.returncode or (1 if failed else 0))


if __name__ == "__main__":
    main()
