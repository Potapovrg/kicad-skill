---
name: kicad-pcb
description: Design and iterate on KiCad boards and schematics from WSL by driving the Windows KiCad 10 install. Use for creating or editing .kicad_pcb / .kicad_sch files, generating a readable schematic by script, running ERC and DRC, adding ground planes and board outlines, inspecting board state, and exporting Gerbers, drill files, STEP, or BOM on this machine.
---

# KiCad PCB workflow (WSL → Windows KiCad 10)

KiCad is **not installed in WSL**. It runs on the Windows host and is driven from here
over WSL interop. This works today with no bridge, daemon, or MCP server.

Every path, version, and command below was executed and verified on this machine.
See `references/environment.md` for the raw probe results.

## The two binaries

```bash
KICAD_CLI="/mnt/c/Program Files/KiCad/10.0/bin/kicad-cli.exe"   # exports, DRC, ERC
KICAD_PY="/mnt/c/Program Files/KiCad/10.0/bin/python.exe"        # pcbnew board scripting
```

Both are callable directly from Bash. `$KICAD_PY` is Python 3.11 with the `pcbnew`
SWIG module (10.0.5) and a working `pip`. KiCad 9.0 is also installed at
`/mnt/c/Program Files/KiCad/9.0/bin/` — use 10.0 unless a task needs 9.

Source `scripts/env.sh` to get both variables plus a `kcpy` helper.

## Core loop

Design work is **script-first and file-based**. Write a Python script, run it under
`$KICAD_PY`, check the result with DRC, iterate. Do not try to click the GUI.

1. **Generate or edit** the board with a `pcbnew` script.
2. **Inspect** it: `$KICAD_PY scripts/board_info.py board.kicad_pcb`
3. **Check** it: `$KICAD_PY scripts/drc_summary.py board.kicad_pcb`
4. **Read the violations, fix the script, re-run.** Never hand-patch the
   `.kicad_pcb` output — change the generator so the board is reproducible.
5. **Export** only once DRC is clean.

For a **schematic** the same loop applies, but the gate is different: generate,
export the netlist and diff it against your source table, run `check_sch.py`, run
ERC, then **look at the exported PDF**. See `## Schematics` below.

`.kicad_pcb` and `.kicad_sch` are S-expression text. Read them directly and diff them —
that is often faster than scripting an inspection.

## Schematics

There is no Python API for schematics — `pcbnew` is boards only — so generating one
means emitting S-expressions yourself. **Read `references/schematic-layout.md` before
writing a generator.** The load-bearing points:

- **Do not connect every pin with a stub and a net label.** It is the easy path, it
  passes ERC, it produces a perfect netlist, and it is unreadable — a sheet where
  nothing is joined to anything shows the reader no circuit. Lay parts out in
  functional groups, wire them inside the group, and label only what leaves it.
- **A wire that misses a pin by one grid step forms no net, silently.** ERC will not
  catch it. Always round-trip: `sch export netlist`, then diff against your source
  table. That check comes before ERC, not after.
- **Grid is 1.27 mm.** Snap every symbol origin; library pins sit on 1.27 multiples,
  so on-grid origins keep every wire endpoint on-grid too.
- **A pin touching the middle of a wire needs a junction** to connect — including the
  pin of a power symbol or `PWR_FLAG`. A pin at a wire's *end* connects on its own.
- **Schematic version must be `20260101` for KiCad 10.** Declare an older one and
  `kicad-cli` still works while the GUI refuses to open the file.

`scripts/geom.py` (with `symlib.py` and `sexpr.py`) is a reusable core: the
rotation/mirror placement transform, symbol bounding boxes, orthogonal routing and
the junction rules. Copy it into the project's generator.

## Included scripts

| Script | Purpose |
|---|---|
| `scripts/env.sh` | Sets `KICAD_CLI` / `KICAD_PY`, defines `kcpy` |
| `scripts/board_info.py` | Compact board summary: outline, layers, nets, footprints, zones, tracks |
| `scripts/drc_summary.py` | Runs DRC, collapses the JSON into a short grouped report |
| `scripts/add_ground_planes.py` | Adds filled F.Cu/B.Cu zones on a named net |
| `scripts/new_board.py` | Creates a blank board with a rectangular Edge.Cuts outline |
| `scripts/geom.py` | Schematic geometry: placement transform, routing, junctions, body boxes |
| `scripts/symlib.py` | Reads `.kicad_sym` libraries: locate symbols, extract pin geometry |
| `scripts/sexpr.py` | S-expression reader/writer for KiCad files |

All take `--help`. They are plain `pcbnew` scripts — read them as templates for new ones.

## Common commands

```bash
source .claude/skills/kicad-pcb/scripts/env.sh

# checks
"$KICAD_CLI" pcb drc  --format json -o drc.json board.kicad_pcb
"$KICAD_CLI" sch erc  --format json -o erc.json board.kicad_sch

# exports
"$KICAD_CLI" pcb export gerbers -o gerbers/ board.kicad_pcb
"$KICAD_CLI" pcb export drill   -o gerbers/ board.kicad_pcb
"$KICAD_CLI" pcb export step --force --subst-models -o board.step board.kicad_pcb
"$KICAD_CLI" pcb export pdf  -o board.pdf board.kicad_pcb
"$KICAD_CLI" sch export bom  -o bom.csv board.kicad_sch
```

`kicad-cli` exit code is **not** a reliable pass/fail signal for DRC — it returns 0 with
violations present. Parse the JSON (or use `drc_summary.py`).

## Rules

- **Guard every `FindNet`.** `board.FindNet("GND")` returns `None` for an unknown net,
  and `zone.SetNet(None)` silently produces a large *unnetted* copper pour that looks
  correct in exports. Always check for `None` and fail loudly.
- **Never infer pin numbers** from a package drawing or from intuition. Read them off
  the actual symbol or footprint via `pcbnew` or `symlib.py` first.
- **Never trust a generated schematic until the netlist round-trips.** Export it and
  diff against the source table; a mis-placed wire fails silently.
- **Re-run DRC after every bulk change**, not just at the end.
- **Prefer regenerating over patching.** The generator script is the source of truth.
- **Keep the project in WSL** (under `~/`, not `/mnt/c`). Windows binaries reach it via
  `\\wsl.localhost\` automatically — verified working, including writes.
- **Close the board in the KiCad GUI before scripted writes.** The GUI does not reload
  changed files and will overwrite your script's output when it saves.

## What does not work

The **IPC API** (`kipy` / `kicad-python`) cannot reach a running KiCad GUI from WSL: its
socket is a Windows named pipe in the Windows temp directory, and WSL2 is a separate VM.
Scripted, file-based work — everything above — is unaffected.

If live GUI control is ever needed, see `references/environment.md` for the workaround.
