# pcbnew / kicad-cli gotchas

Failure modes hit or confirmed on this setup. Most are silent — they produce a
plausible-looking board rather than an error.

## `FindNet` returns None silently

```python
zone.SetNet(board.FindNet("GND"))   # WRONG
```

If the net does not exist, `FindNet` returns `None`, `SetNet(None)` succeeds, and you
get a large filled copper pour belonging to **no net**. It renders normally, exports to
Gerber normally, and DRC will not necessarily flag it. A typo in a net name is enough.

```python
net = board.FindNet("GND")
if net is None:
    raise SystemExit(f"no net named GND; have: {sorted(board.GetNetsByName())}")
zone.SetNet(net)
```

Observed directly: a board with no `GND` net produced two 3432 mm² unnetted planes and
the script reported success.

## DRC exit code is not a pass/fail signal

`kicad-cli pcb drc` exits **0 even with violations**. It prints `Found N violations` and
writes them to the JSON. Parse the report; do not trust `$?`.

## Bounding box from Edge.Cuts is wrong for arcs and circles

The common idiom samples only `GetStart()`, `GetEnd()`, and `GetCenter()` of each
Edge.Cuts drawing. For a circle or a wide arc the true extent lies **between** those
points, so the box comes out too small and any zone inset from it under-covers the
board. Rectangular and rounded-rectangle outlines are fine (corner arc endpoints are on
the extremes). For curved outlines use `board.GetBoardEdgesBoundingBox()` instead.

## Orphan nets are pruned on save

`pcbnew.NETINFO_ITEM(board, "GND")` + `board.Add(net)` persists through `SaveBoard`
**only if something references the net**. A net with no pads on it is dropped silently;
the reloaded board contains just the unnamed net. Both behaviours confirmed here.

So to script a board with nets, add footprints and assign their pads first:

```python
pad.SetNet(board.FindNet("GND"))
```

Real boards get their netlist from the schematic — prefer that.

## Board bounding box includes the Edge.Cuts stroke width

`GetBoardEdgesBoundingBox()` measures the outer edge of the drawn line, not its
centreline. A 50.000 mm outline drawn with 0.1 mm segments reports **50.100 mm**.
Subtract the line width if you need the true mechanical dimension, and remember the
half-width is already eating into any zone inset measured from this box.

## Harmless stderr noise

`Adding duplicate image handler for 'XPM file'` / `'WebP file'` is printed by wxWidgets
on interpreter start. It is not an error — do not treat it as script failure.

## The GUI will clobber scripted writes

KiCad does not watch files for external changes. If a board is open in pcbnew while a
script rewrites it, the GUI still holds the old content and will overwrite your changes
on its next save. Close the board first.

## Type checks on tracks

`type(track).__name__ == "PCB_VIA"` appears in the wild but is fragile. Prefer
`isinstance(track, pcbnew.PCB_VIA)`.

## Units

`pcbnew` works in internal units (nanometres). Always convert:

```python
pcbnew.FromMM(1.5)      # mm -> internal
pcbnew.ToMM(value)      # internal -> mm
pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y))
```

`GetFilledArea()` returns area in internal units squared — converting needs
`ToMM` applied **twice** to get mm².

## SWIG vs IPC

The `pcbnew` SWIG module is the legacy binding. It works fully in KiCad 10 and is what
this skill uses, but upstream direction is toward the IPC API. Do not mix the two in one
script.

## Schematic version vs. embedded stock symbols (KiCad 10)

A generated `.kicad_sch` that declares `(version 20231120)` but embeds KiCad 10 stock
symbols in `lib_symbols` **loads fine under `kicad-cli` and is rejected by the GUI**:

```
Expecting 'pin_names, pin_numbers, arc, bezier, circle, pin, polyline, rectangle,
or text' in ... line 19, offset 5
```

Line 19 is `(in_pos_files yes)`, a token legal only from schematic version
`20260101`. ERC, netlist export and PDF export all succeed, so nothing in a scripted
workflow surfaces it — you find out when someone opens the file.

Use `(version 20260101)` with `(generator_version "10.0")`, `(body_style 1)` on each
symbol instance, and `(embedded_fonts no)` as the final child.

## A wire that misses a pin forms no net, silently

The single most dangerous failure in scripted schematic generation. A wire endpoint
one grid step off a pin produces no connection; the pin simply reads as unconnected,
which on a board with 60 parts is easy to skim past in an ERC report. Nothing in the
toolchain flags it as an error.

The only reliable check is a round trip: `kicad-cli sch export netlist`, parse it, and
diff against the table the schematic was generated from.

Related: a pin sitting on the **middle** of a wire does not connect without a junction
dot, and that includes the pin of a power symbol or `PWR_FLAG`. A `PWR_FLAG` dropped
onto the middle of a rail with no junction produces `power_pin_not_driven` on a net
that visually looks driven.

## `hash()` is salted per process

Deriving UUIDs or `#PWR` reference designators from Python's `hash()` makes a
"deterministic" generator emit a different file on every run. Use `hashlib` over
stable inputs. Verify with `PYTHONHASHSEED=<n> ... && diff`.

## `export svg --mode-single` with a directory writes nothing

`kicad-cli pcb export svg --mode-single -o svg/ board.kicad_pcb` prints `Done.` and
creates no file. In single mode `-o` must be a **file** (`-o top.svg`). In
`--mode-multi`, `-o` is a directory and gets one SVG per layer. Omitting `--mode-*`
gives single mode plus a deprecation warning: the default switches to multi in a later
release.

## Imported LCSC parts (easyeda2kicad)

All observed on 2026-10-04 with easyeda2kicad 1.0.1:

- **The 3D model path is absolute by default.** Without `--project-relative` the
  footprint stores `/tmp/.../lcsc.3dshapes/X.wrl`, which breaks on any other machine
  and in the release package. `--project-relative` writes `${KIPRJMOD}/lib/...`, but
  only if the library sits at `<project>/lib/`. `lcsc_import.py` enforces this layout.
- **The output folder must exist**, or the tool prints `[ERROR] Can't find the folder`
  and exits 0. A wrapper must check stdout, not just the exit code.
- **Old file formats.** Symbols come out as `(version 20211014)` and footprints in the
  legacy `(module ...)` form. KiCad 10 loads them, but the first GUI save rewrites the
  whole file, which buries real changes in the diff. Run `kicad-cli sym upgrade` /
  `fp upgrade` once at import time.
- **Exposed pads are numbered as an extra pin** (the RP2040 QFN-56 EP is pad and pin
  57). That is consistent within the part, but it disagrees with KiCad stock symbols
  that put the EP on a GND pin number. Never mix an EasyEDA symbol with a stock
  footprint, or the reverse, without running `check_part.py`.
- **Symbol and footprint agreeing is not the same as correct.** EasyEDA land patterns
  are community-drawn. Compare pad size, pitch, EP size and pin-1 position against the
  datasheet's recommended land pattern for every new fine-pitch, QFN, BGA or power
  package. `check_part.py --pinout` compares only pin names.
- **The Manufacturer field can contain Chinese text** (`Raspberry Pi(树莓派)`). This is
  harmless for KiCad, but BOM scripts must write UTF-8.
