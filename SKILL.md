---
name: kicad-pcb
description: Design and iterate on KiCad 10 boards and schematics by script on this machine (native KiCad in WSL, Windows install as fallback). Use for creating or editing .kicad_pcb / .kicad_sch files, importing LCSC/JLCPCB parts into a project library and verifying symbol↔footprint, generating a readable schematic by script, running ERC and DRC, adding ground planes and board outlines, inspecting board state, rendering board images, and exporting Gerbers, drill, position (CPL), STEP, or BOM.
---

# KiCad PCB workflow (KiCad 10, WSL)

KiCad **10.0.5 is installed natively in WSL** (Ubuntu packages). `pcbnew` imports under
the system `python3`, and the GUI runs through WSLg. A Windows KiCad 10 install also
exists at `/mnt/c/Program Files/KiCad/10.0/`. It is a fallback only, used when the
native one is missing. Both are the same version, so files move between them freely.

Every path and command below was executed and verified on this machine.
See `references/environment.md` for the raw probe results.

## Setup

```bash
source ~/.claude/skills/kicad-pcb/scripts/env.sh   # sets KICAD_CLI, KICAD_PY, KICAD_SYMBOL_DIR, KICAD_FOOTPRINT_DIR, kcpy()
```

| Variable | Native (default) | Windows fallback |
|---|---|---|
| `KICAD_CLI` | `/usr/bin/kicad-cli` | `/mnt/c/.../10.0/bin/kicad-cli.exe` |
| `KICAD_PY` | `python3` (3.10, `pcbnew` 10.0.5) | `/mnt/c/.../10.0/bin/python.exe` (3.11) |
| `KICAD_SYMBOL_DIR` | `/usr/share/kicad/symbols` | `.../share/kicad/symbols` |
| `KICAD_FOOTPRINT_DIR` | `/usr/share/kicad/footprints` | `.../share/kicad/footprints` |

Stock 3D models are at `/usr/share/kicad/3dmodels`. ngspice is available to KiCad as
`libngspice-kicad`. There is no standalone `ngspice` CLI.

## Core loop

Design work is **script-first and file-based**. Write a Python script, run it with `kcpy`,
check the result mechanically, and iterate. Do not try to click the GUI.

1. **Generate or edit** the board with a `pcbnew` script.
2. **Inspect** it: `kcpy scripts/board_info.py board.kicad_pcb`
3. **Check** it: `kcpy scripts/drc_summary.py board.kicad_pcb`
4. **Look** at it: `kicad-cli pcb render` / `export svg` → read the PNG (see below).
5. **Read the violations, fix the script, re-run.** Never hand-patch the
   `.kicad_pcb` output. Change the generator so the board stays reproducible.
6. **Export** only once DRC is clean.

For a **schematic** the loop is the same, but the gate is different. Generate it,
export the netlist and diff it against your source table, run the project's
`check_sch.py` layout-rule checker (see `references/schematic-layout.md`), run ERC,
then **look at the exported PDF**. See `## Schematics` below.

`.kicad_pcb` and `.kicad_sch` are S-expression text. Read and diff them directly;
that is often faster than scripting an inspection.

## The deliverable is a KiCad project a human opens

Internal methods are free: generators, netlist tables, scripts. **What gets handed
over is a normal KiCad project** that the engineer opens and reviews in the KiCad GUI.
A project is not ready for review until all of the following hold:

- It has a `.kicad_pro`, `.kicad_sch` and `.kicad_pcb` with the same basename,
  plus `sym-lib-table` / `fp-lib-table` entries for every project library, using
  `${KIPRJMOD}` paths. There are no absolute paths anywhere, including 3D models.
- Every symbol and footprint it uses lives in the project's `lib/` or in the stock
  KiCad libraries. Nothing depends on a scratch directory.
- The schematic declares `(version 20260101)`. Older versions open in `kicad-cli` but
  are **refused by the GUI**.
- ERC and DRC were run and their reports are next to the project. Every remaining
  violation is either fixed or listed with a reason.
- A schematic PDF and board renders are exported, so the engineer can review without
  opening KiCad.

How the engineer opens it: `kicad project.kicad_pro &` (native, WSLg), or Windows KiCad
at `\\wsl.localhost\Ubuntu-22.04\home\...`. **Close the project in the GUI before any
scripted write.** KiCad does not reload changed files and will overwrite them when it
saves. If the engineer edits in the GUI, read the changes back into the generator's
sources (or freeze the generator) before scripting further.

## Part libraries (LCSC / JLCPCB)

Use the stock KiCad libraries for generic passives and standard packages. For
LCSC-specific parts, import from EasyEDA and **always run the checker**:

```bash
python3 ~/.claude/skills/kicad-pcb/scripts/lcsc_import.py --project <proj_dir> C8734 C2040
```

This runs `easyeda2kicad --full --project-relative` into `<proj>/lib/lcsc.*`, upgrades
the files to KiCad 10 format (`kicad-cli sym|fp upgrade`), registers the library in both
lib-tables, and then runs `check_part.py`, which exits non-zero on mismatch.

`check_part.py` catches the library errors ERC and DRC never see:

- a symbol pin with no pad, or a pad with no pin
- a Footprint property that points nowhere
- a missing courtyard
- a missing or absolute 3D model path
- a missing `LCSC Part` property

With `--pinout pinout.json`, it also compares pin names against an independent source.
Get that pinout from the pcbparts MCP `jlc_get_pinout` (the result can be saved as-is)
or transcribe it from the datasheet.

The checker proves the symbol and footprint **agree with each other**. It cannot
prove the land pattern matches the datasheet. Pad size, pitch and EP size still need a
datasheet comparison. See `references/gotchas.md`.

## Schematics

There is no Python API for schematics (`pcbnew` covers boards only), so generating one
means emitting S-expressions yourself. **Read `references/schematic-layout.md` before
writing a generator.** The load-bearing points:

- **Do not connect every pin with a stub and a net label.** It is the easy path: it
  passes ERC, produces a perfect netlist, and is unreadable. A sheet where nothing is
  joined to anything shows the reader no circuit. Lay parts out in functional groups,
  wire them inside each group, and label only what leaves the group.
- **A wire that misses a pin by one grid step forms no net, silently.** ERC will not
  catch it. Always round-trip: `sch export netlist`, then diff against your source
  table. That check comes before ERC, not after.
- **Grid is 1.27 mm.** Snap every symbol origin. Library pins sit on 1.27 mm multiples,
  so on-grid origins keep every wire endpoint on-grid too.
- **A pin touching the middle of a wire needs a junction** to connect. That includes
  the pin of a power symbol or `PWR_FLAG`. A pin at a wire's *end* connects on its own.
- **Schematic version must be `20260101` for KiCad 10.**

`scripts/geom.py` (with `symlib.py` and `sexpr.py`) is a reusable core: the
rotation/mirror placement transform, symbol bounding boxes, orthogonal routing and
the junction rules. Copy it into the project's generator.

## Included scripts

| Script | Purpose |
|---|---|
| `scripts/env.sh` | Sets `KICAD_CLI` / `KICAD_PY` / lib dirs, defines `kcpy`; native first |
| `scripts/board_info.py` | Compact board summary: outline, layers, nets, footprints, zones, tracks |
| `scripts/drc_summary.py` | Runs DRC, collapses the JSON into a short grouped report, exits 1 on errors |
| `scripts/add_ground_planes.py` | Adds filled F.Cu/B.Cu zones on a named net |
| `scripts/new_board.py` | Creates a blank board with a rectangular Edge.Cuts outline |
| `scripts/lcsc_import.py` | LCSC → project library, format upgrade, lib-table registration, check |
| `scripts/check_part.py` | Symbol ↔ footprint ↔ reference-pinout consistency for a `.kicad_sym` |
| `scripts/geom.py` | Schematic geometry: placement transform, routing, junctions, body boxes |
| `scripts/symlib.py` | Reads `.kicad_sym` libraries: locate symbols, extract pin geometry |
| `scripts/sexpr.py` | S-expression reader/writer for KiCad files |

The command-line scripts take `--help`. `symlib.py <Lib:Name>` prints a symbol's pins.
`geom.py` and `sexpr.py` are libraries. The board scripts are plain `pcbnew` scripts;
read them as templates for new ones.

## Common commands

```bash
# checks
kicad-cli pcb drc  --format json -o drc.json board.kicad_pcb
kicad-cli sch erc  --format json -o erc.json board.kicad_sch
kicad-cli sch export netlist -o net.xml board.kicad_sch        # for the round-trip diff

# review material: look at these images, don't just trust the reports
kicad-cli sch export pdf -o sch.pdf board.kicad_sch
kicad-cli pcb render --side top    --width 1600 --height 1200 -o top.png    board.kicad_pcb
kicad-cli pcb render --side bottom --width 1600 --height 1200 -o bottom.png board.kicad_pcb
kicad-cli pcb export svg --layers F.Cu,Edge.Cuts --mode-single --fit-page-to-board -o top.svg board.kicad_pcb  # single: -o is a FILE
kicad-cli pcb export svg --layers F.Cu,B.Cu,Edge.Cuts --mode-multi -o svg/ board.kicad_pcb                      # multi: -o is a DIR, one SVG per layer

# production
kicad-cli pcb export gerbers -o gerbers/ board.kicad_pcb
kicad-cli pcb export drill   -o gerbers/ board.kicad_pcb
kicad-cli pcb export pos --format csv --units mm -o pos.csv board.kicad_pcb   # CPL source
kicad-cli pcb export step --force --subst-models -o board.step board.kicad_pcb
kicad-cli pcb export pdf  -o board.pdf board.kicad_pcb
kicad-cli sch export bom  -o bom.csv board.kicad_sch
```

The `pos` output is **not** a JLCPCB CPL as-is. JLC expects different column names,
and many parts need rotation offsets between the KiCad and JLC conventions. Convert it
and check the rotations before ordering.

The `kicad-cli` exit code is **not** a reliable pass/fail signal for DRC: it returns 0
with violations present. Parse the JSON, or use `drc_summary.py`. The stderr lines
`assert "m_choices.GetCount() > 0" failed` and `duplicate image handler` from the
native build are harmless noise.

## Rules

- **Guard every `FindNet`.** `board.FindNet("GND")` returns `None` for an unknown net,
  and `zone.SetNet(None)` silently produces a large *unnetted* copper pour that looks
  correct in exports. Always check for `None` and fail loudly.
- **Never infer pin numbers** from a package drawing or from intuition. Read them off
  the actual symbol or footprint via `pcbnew` or `symlib.py` first.
- **Never trust an imported part until `check_part.py` passes**, and never trust a
  generated schematic until the netlist round-trips.
- **Re-run DRC after every bulk change**, not just at the end.
- **Prefer regenerating over patching.** The generator script is the source of truth.
- **Keep projects in WSL** (under `~/`, not `/mnt/c`). Native tools are fast there, and
  Windows KiCad can still reach them via `\\wsl.localhost\`.
- **Close the project in the KiCad GUI before scripted writes.**

## Live GUI control

This is not needed for the file-based workflow. KiCad's IPC API (`kipy`) talks to a
running GUI over a local socket. With native KiCad in WSL, that socket is local too, so
the old WSL↔Windows named-pipe barrier no longer applies. It is **not yet verified**
here: it needs Preferences → Plugins → Enable KiCad API and `pip install kicad-python`.
See `references/environment.md`.
