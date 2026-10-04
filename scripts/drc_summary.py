"""Run DRC via kicad-cli and print a short grouped report.

kicad-cli exits 0 even when violations exist, so this parses the JSON and exits
non-zero when there are errors — usable as a gate in an iterate loop.

    kcpy drc_summary.py board.kicad_pcb
    kcpy drc_summary.py board.kicad_pcb --strict   # warnings also fail
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

WINDOWS_CLI = "/mnt/c/Program Files/KiCad/10.0/bin/kicad-cli.exe"

# $KICAD_CLI (set by env.sh) wins, then a native kicad-cli on PATH, then the Windows install.
DEFAULT_CLI = os.environ.get("KICAD_CLI") or shutil.which("kicad-cli") or WINDOWS_CLI


def run_drc(board: Path, cli: str) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "drc.json"
        proc = subprocess.run(
            [cli, "pcb", "drc", "--format", "json", "--output", str(report), str(board)],
            capture_output=True,
            text=True,
        )
        if not report.exists():
            sys.exit(f"DRC produced no report.\n{proc.stdout}\n{proc.stderr}")
        return json.loads(report.read_text(encoding="utf-8"))


def collect(data: dict) -> tuple[dict, dict]:
    """Group violations by (severity, type) and keep one example location each."""
    counts: dict[tuple[str, str], int] = defaultdict(int)
    examples: dict[tuple[str, str], str] = {}

    buckets = ["violations", "unconnected_items", "schematic_parity"]
    for bucket in buckets:
        for item in data.get(bucket) or []:
            key = (item.get("severity", "unknown"), item.get("type", bucket))
            counts[key] += 1
            if key not in examples:
                pos = (item.get("items") or [{}])[0].get("pos") or {}
                where = (
                    f"({pos['x']:.2f}, {pos['y']:.2f}) mm"
                    if "x" in pos and "y" in pos
                    else ""
                )
                examples[key] = f"{item.get('description', '').strip()} {where}".strip()
    return counts, examples


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    parser.add_argument("--cli", default=DEFAULT_CLI, help=f"path to kicad-cli (default: {DEFAULT_CLI})")
    parser.add_argument("--strict", action="store_true", help="treat warnings as failures")
    args = parser.parse_args()

    data = run_drc(args.board, args.cli)
    counts, examples = collect(data)

    if not counts:
        print(f"DRC clean: {args.board}")
        return

    errors = 0
    warnings = 0
    for (severity, kind), n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
        print(f"{severity:<9} {kind:<32} x{n}")
        if examples[(severity, kind)]:
            print(f"          -> {examples[(severity, kind)]}")
        if severity == "error":
            errors += n
        elif severity == "warning":
            warnings += n

    print(f"\n{errors} error(s), {warnings} warning(s)")
    if errors or (args.strict and warnings):
        sys.exit(1)


if __name__ == "__main__":
    main()
