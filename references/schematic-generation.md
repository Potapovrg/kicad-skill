# Generating a schematic from a data model

Use this when a schematic is too large to place by hand (hundreds of parts, repeated
channels) or must stay in step with a machine-readable design (BOM, firmware pin map,
spec tables). The generated `.kicad_sch` is build output; the data modules are the source.

## Readability is part of done

A generated sheet that hangs a stub and a net label on every pin is *correct* and still
fails review: the reader cannot see which parts form a circuit, and has to rebuild the
netlist in their head from label text. Ship grouped, wired sheets, not a labelled grid.

Two layers, in this order:

1. **Group by function, and wire what stays inside a group.** A block declares
   `GROUPS = [(title, [refs...]), ...]` — one cluster per repeated channel or per sub-circuit
   (a cell filter pair, a balancing channel, one divider chain). Clusters are packed as
   blocks with their own title, not as cells of a uniform grid. Every net whose pins all sit
   in one group is drawn as real wire. Only nets that cross a cluster boundary, and power
   nets, keep labels / power symbols. Read `schematic-layout.md` for the eight rules and the
   naming rule that makes a wired island keep its name.
2. **The netlist round trip still gates everything.** Grouping changes the drawing, never
   the tables: KiCad extracts the netlist and every pin is compared with the source table
   (see "Verification"). A wire that misses a pin fails the build instead of becoming an
   orphan net.

Label count is the first thing a reviewer counts. "Grouped, but still a cluster of parts with
net labels" is a failed sheet even though every rule above was followed: what was missing was
placement. When a repeated net still needs a trunk or a label per pin, move the parts — align
the repeats to the IC's pin rows so the shared node *is* the row, or stack the pair so their
pins face — and the net becomes one short wire. Never answer "too many labels" by loosening a
wiring guard; answer it by changing the geometry that forced the labels.

### Wiring guard rules (auto-routing within a cluster)

Automatic routing inside a cluster is where shorts are born, and a short is invisible on a
printed sheet. Accept a candidate wire only when **all** hold, else leave the pins labelled:

- the net has exactly **two** pins, both in the same group (multi-point nets stay labelled:
  a trunk fan between neighbouring clusters is what creates the shorts);
- the net is **not** in `POWER_NETS` and **not** in `GLOBAL_NETS`. Wiring a global net
  deletes the label that carries its name to the other sheet, and KiCad re-names the island
  `Net-(T1-Pad10)` — the netlist check reports it as a missing net, not as a bad wire;
- the two pins are within ~26 mm, i.e. genuinely neighbours, so the wire is not a detour;
- the route crosses no other symbol's body box;
- it passes through no **pin tip** that is not one of its own two. A route that merely ends
  on a neighbouring symbol's pin joins that pin to the net, which is a short with no visual
  cue; test every segment against every placed pin tip, not only against body boxes;
- it crosses no already-drawn wire, **and** shares no collinear stretch with one — a
  collinear overlap merges two nets with no visual cue at all;
- the route leaves each pin along its own axis (`geom.route`).

Cluster padding must exceed the longest staggered stub, or labels leave their own cell:
with `STUB 3.81 + level*5.08` and five levels the reach is ~24 mm, so a 9 mm pad puts a
label exactly on the next symbol's pin (seen as an "extra pin" on an unrelated net). Pad
by the max stub reach + a margin, not by the part's size.

Take the cluster layout as far as it goes, then stop: the reference projects
(`PDESC_gate_drive_phase`, `PDESC_isolated_vsense`) reach the last step with explicit,
hand-authored coordinates and pin-level `Link`/`Trunk`/`Port` wiring per group. Auto-packing
gets the structure right; per-block explicit placement gets the sheet right.

A large imported IC (a 64-pin monitor, an MCU) is the one case auto-layout cannot fix: with
pins in package order on all four sides its labels crowd the body, and no support part can
ever sit on a pin's row, so the sheet comes out as one stub label per pin. Redraw the symbol
in the project library first, ordered by function:

- left column = what the IC drives, right column = what it senses plus its supplies at the top,
  bottom bar = the ground pins ending in one port, and the unused pins continuing down one
  column after a gap, typed `unconnected`, so a no-connect marker each closes them;
- **publish the rows.** A `row(pin)` helper returns that pin's library y from the same table
  that draws the pins, and a block places a part on the row with `y = ic_y - row(pin)`. Never
  hardcode a pin position in a block: the helper is what lets the drawing survive the next
  symbol edit, and what lets a delegated agent align a cluster without measuring anything;
- assert the symbol at build time — no two pins on one point, and nothing outside the pin
  columns. Both fire in the second before a sheet is drawn, instead of as a wire that ends
  2.54 mm from the pin it was meant to reach.

### The ladder: repeated channels wired into one IC

This is the shape every repeated-channel sheet wants (cell filters, divider chains, gate
networks), and it is worth building the symbol around it:

1. **Draw the IC symbol as a schematic symbol: pins ordered by function, not by package.**
   House style still decides the *look* — 2.54 mm pin length, body rectangle around the pins,
   pin types from the datasheet (supplies `power_in`, regulator outputs `power_out`, open-drain
   outputs `open_collector`); copy a comparable part from
   `/usr/share/kicad/symbols/*.kicad_sym`. The *order* comes from the drawing that will attach
   to it (`schematic-layout.md`, "Symbols are logical, not packages"): supplies at the top,
   ground and exposed pad at the bottom, the repeated inputs in channel order. On a cell monitor
   that means V+ at the top and C0 at the **bottom**, so the filter ladder climbs from pack
   minus to the stack top and the ground-ended capacitor is the lowest row — drawing it the
   other way forces the single ground in the ladder to point up, which is the reviewer's first
   red flag. Keep the die's numbers on the pins. On an 18-cell monitor the inputs descend:
   pin 2 = C18, 3 = S18, 4 = C17 … 38 = C0, so the top cell has the *lowest* pin number and
   consecutive pins are a 2.54 mm pair while consecutive *cells* are 5.08 mm apart — the pitch
   a ladder wants.
   **Take that mapping from the KB entry's `pinout:` list, not from memory and not from a commit
   message.** A change described as "fixed the reversed numbering" can itself be the inversion,
   and every gate stays green while it is wrong: the symbol, the block table and the drawing
   agree with each other and disagree with the die. The board then reads cell 1 as cell 32, or
   puts pack minus on a pin whose absolute maximum is a few volts above V−. Fix the block's own
   pin-number helper in the same commit as the symbol and guard it
   (`assert c_pin(0) == "38" and c_pin(18) == "2" and s_pin(1) == "37"`).
   Correcting a pin map is a **geometry** change too: rows placed from a pin's y move, while
   labels and shunt parts anchored by index do not, so the gate returns auto-named islands
   (`Net-(U2-C1)`) that still reach the right pins. Read that as "re-fit the drawing", not as a
   wiring bug, and budget the re-fit in the same pass as the mapping fix.
2. **Match the passive to the pin pitch.** Symbol pin span decides what fits between rows:
   `Device:R` / `Device:C` span 7.62 mm, `R_Small` / `C_Small` span 5.08 mm. With a 5.08 mm
   IC pitch use the small variants — the large ones cannot bridge two rows and nothing
   connects.
3. **One row per channel, one wire per row.** `[CELL_n label] — R — node — C — IC C(n) pin`.
   The capacitor's far pin is dropped one row so it lands on the *previous* row's wire; that
   shared point is the cell node. No vertical bus is needed and only the outer tap keeps a
   label. Number the rows in index order and the shunt part needs rotating 180°: its pin 1
   belongs on its own row, pin 2 one row back. The wrong orientation swaps every node with
   its neighbour, and the check reports member-set mismatches rather than an unconnected pin
   — easy to misread as a netlist-check bug.
4. **Every manual coordinate must be a multiple of the placement grid** (1.27 mm). The
   emitter snaps placements, so an off-grid origin (y = 300) leaves every part ~0.3 mm short
   of its wire: the netlist reports all rows unconnected and the drawing looks perfect. The
   IC's own anchor is part of this and is the expensive case — an off-grid anchor puts every
   pin off grid at once (`schematic-layout.md`, "The anchor decides the grid").
5. **Cover pins, not net names.** When deciding which pins are already wired, match the pin
   tips against the wire endpoints / label anchors. Marking a whole net "covered" strips the
   power symbols and stubs from every unrelated pin of that net (a `PGND` label on one pin
   disconnects 20 others).
6. **A net spanning two copper islands needs a label in each island.** Two monitors sharing
   node 16 are two separate copper groups with one intended net; name one side only and the
   other comes back as `Net-(U1-C16)` and the check reports the net as missing. Add a
   no-stub label anchored on the wire for the second island rather than a second stub. The
   island that is only a label stub today should instead be a real wire from the shared cap
   pin to the IC pin, so the second monitor's ladder has no orphan stub either.
7. **Give the row a text lane, and build the hook for it first.** At 5.08 mm pitch the
   emitter's default (reference above the body, value below) puts the value on the next row's
   wire. Emit the four texts of each row — R ref, R value, C ref, C value — as explicit
   properties in the middle of the gap, on one line, 2.54 mm off the wire (`schematic-layout.md`,
   "Property text"). Do this by adding a per-part override (`MANUAL["props"]`) before
   hand-placing anything; retrofitting a text API after the geometry is fixed costs a full
   re-layout pass. Mind the mirrored justification on the 180° capacitor: centred text cannot
   flip.
8. **A ground symbol on a two-pin part's far pin points away from the part.** Node 0's filter
   cap returns to pack minus; dropping the GND stub "down" from the cap's top pin runs the
   wire through the capacitor body. Put the power symbol on the pin, rotated 180°, and let the
   two pins meet at a point — the drawing check flags the stub-through-body case as
   `WIRE*BODY`.

## Structure that survives many blocks

- `gen/board.py` — project/rev, `POWER_NETS` -> power-symbol map, `GLOBAL_NETS` (everything
  that leaves a sheet), block order, per-block reference ranges, and any shared pin map
  (e.g. `MCU_PINS`). Two modules that each define their own copy of the MCU pinout will
  disagree; keep one table and build both blocks from it.
- `gen/blocks/<name>.py` — one sheet as pure data: `NAME/TITLE/PAGE`, `PARTS` (ref, lib_id,
  value, footprint, lcsc, mpn, spec, dnp),  `CONNECTIONS {(ref, "pin"): net}`, `NC`, `NOTES`.
  Loops are allowed and expected (`for n in range(1, 33): ...`). Optional `GROUPS` gives the
  cluster layout, and optional `MANUAL = dict(placement={ref: (x, y, rot)}, wires=[(net,
  [(x, y), ...])], labels=[(net, (x, y), side)], props={ref: {"Reference": {"at": (x, y),
  "angle": a, "justify": j}, "Value": {...}}}, origin=(x, y))` pins the placement of
  specific parts, draws named nets as explicit wire, and overrides reference/value text where
  the default position would land on a wire — that is how a ladder is authored. `origin`
  moves the auto-packed clusters clear of the hand-placed ones; without it they overlap the
  ladder. Delete a cluster's `GROUPS` entry once it grows into a hand-drawn block, and give every
  remaining group an explicit `origins` entry in the same edit — the rest re-stack from the
  default origin and land on the new block otherwise. `labels` entries must also accept a labelled power symbol at an exact point (a
  ground on a cap pin needs no stub) and a horizontal name anchored on a wire; a stub-only
  label API forces connectors and power symbols back onto guessed geometry.
- `gen/emit.py` — shelf-packs parts into a grid sized from each symbol's body box, picks the
  smallest sheet size that fits, emits stubs/labels, no-connect markers, junctions, title.
  Stagger stub length per pin side when neighbours are closer than ~6.35 mm, or labels
  overprint on a 2.54 mm-pitch symbol. Two passes are worth building in from the start:
  a **text pass** that places every reference/value around its body, testing candidates
  against wires, bodies, labels and other text, and reporting (not silently overlapping) the
  parts where none fits; and a rule that labels on **vertical** stubs are drawn horizontally,
  anchored at the stub end with the justification away from the wire — a 90° label's box runs
  back along the stub into the part.
- `gen/check_netlist.py`, `gen/report.py` — the gates below; the parts list and BOM are
  derived from the same tables so they cannot drift.
- Known-good starting point for `sexpr.py` / `geom.py` / `symlib.py` (S-expression I/O, pin
  transform with rotation+mirror, wire helpers): the `gen/` directory of the `PDESC_gate_drive_phase`
  and `PDESC_isolated_vsense` projects on this machine.

## KiCad 10 format traps

Each of these costs a full rebuild, not a warning:

- `(version N)` must be a **bare token**. `(version "20260101")` makes `kicad-cli` reject the
  whole project with "Failed to load schematic", with no line number.
- A child sheet's local nets are qualified by the sheet's **Name property**, not the file
  name, and `/` inside that name is escaped as `{slash}`. Build the checker's name map from
  the sheet names you emit.
- The same net is bare in a flat sheet (`CF_0`) and prefixed in a hierarchy
  (`/03 Balance bank/CF_0`). Accept both.
- A power symbol names its net from the instance's **Value** property. For stock symbols
  (`power:GNDPWR`, `power:+5V`) write the intended net name into Value, or a `PGND` rail
  becomes a `GNDPWR` net.
- `PWR_FLAG` only on a net with no `power_out` pin. A flag on a net already driven by a
  module's power_out is an ERC error, and hanging the flag off power-symbol geometry is
  fragile — put the flag on a short stub that ends in a global label naming the net.
- Sheet symbols need
  `(instances (project P (path "<containing-sheet-path>" (page "N"))))` — the path of the sheet
  that **holds** the symbol, not the child's own path; symbols inside a leaf use
  `(path "/<root-uuid>/<parent-uuid>/<sheet-uuid>" (reference R) (unit U))` at three levels.
  Get it wrong and the netlist still loads, with the references attributed to a sheet instance
  that does not exist.

## Imported (EasyEDA / easyeda2kicad) symbols

- `easyeda2kicad --lcsc_id C123 C456 --symbol --footprint --overwrite --output <proj>.kicad_sym`
  writes footprints into `<proj>.pretty/` and records each footprint name in the symbol's
  Footprint property — read it from there (`gen/pins.py`-style helper) instead of guessing.
- It writes the 2021 format with `(id N)` property fields. Drop them before embedding, or
  KiCad 10 refuses the schematic.
- Two-pin passives arrive with `input` pins -> "input pin not driven" on every divider and
  pull-up. Retype to `passive`.
- Outputs arrive `unspecified`. Retype the ones ERC needs: open-drain comparator/OR outputs to
  `open_collector` (wired-OR into one net is then legal), module outputs to `power_out`.
- Multi-unit symbols: an emitter that draws one instance per reference cannot hold two units
  of one part. Either support units explicitly (`inst` distinct from `ref`, `unit` 1..n) or
  flatten the part to one unit in the project library. Two refdes for one package is a BOM
  error KiCad reports as "has input power pins in units [A] that are not placed".
- Imported symbols can carry silent pin-name typos (a duplicate name where a different pin
  was meant). Connect by pin **number** and verify the numbers against the datasheet pin
  table; never trust the names.
- Imported symbols also mis-*place* pins: functional groups sit on the wrong side of the body,
  or the numbering runs against the part's real order. Check every pin number against the
  datasheet pin table before drawing, then rebuild the symbol instead of working around it.

## Verification gates (before a human looks at it)

**The round trip proves the drawing matches the tables — never that the tables match the
datasheets.** A part hung on the wrong pins passes every gate below, because the block table
and the sheet are wrong in the same way; the defect surfaces only as a circuit that does not
work, months later. For any part with more than one internal element — a dual transformer, a
dual diode, a multi-unit op-amp, a relay with two windings — compare each net against the
datasheet's own schematic/pin table, and compare again whenever the symbol is redrawn or pins
are reassigned. Two traps make that check fail silently at pin level: a **winding is only in
circuit when both of its ends are wired** (one end plus the centre tap halves the inductance in
the path and still passes every gate), and the elements inside one package are **independent** —
a net that enters one core's winding and leaves another core's is not connected at all. Take the
winding names from the supplier's own pin table, not from the net names: on Ethernet magnetics
`TRANSMIT`/`RECEIVE` are the 10/100 *pair* names, so a bidirectional link legitimately uses one
core and leaves the other no-connect. Confirm from the interface datasheet how many transformers
the link needs — one per pair per barrier is the common case, and a second one in series adds
loss and bias without adding function. A series part that must keep its pin 1 on one side (facing the source, pin 2
facing the device) is the same check: the rotated passive's pin order is not what you assume
(`Device:R` at 90° puts pin 1 left, at 270° pin 1 right), so let the netlist say which side it
landed on instead of reasoning about it. Two identical two-pin parts on opposite sides of one
shared node are the same trap mirrored: one needs 90° and the other 270° for both pin 1s to face
the node, and getting it backwards produces a pair of invented nets (`Net-(C1-Pad2)`) instead of
the intended one, not a short.

1. `kicad-cli sch export netlist -o build/net.txt <root>.kicad_sch`, then compare pin by pin
   with the tables. Fail on: a missing net, an extra pin on a net, an unexpected net, a pin
   KiCad sees as unconnected that is not in the block's `NC` list, or a footprint/LCSC field
   that differs from the table. kicad-cli names single-pin nets
   `unconnected-(REF-PinName-PadN)` even when a `no_connect` marker is present, so a
   deliberate NC pin must be tolerated by name, not by marker. A sheet-local net that is drawn
   entirely as wire and carries no label comes back under KiCad's own name
   (`Net-(R101-Pad2)`); accept it **only** when its pin set matches the expected net exactly,
   and key that match by the bare net name — in a hierarchy the same net is prefixed with the
   sheet name, so an owner-insensitive match is required or every wired row fails. A
   single-sheet export (`gen.py --block <name>`) is the special case with no sheet segment at
   all: its local nets arrive as `/NAME`, so attribute a bare name to the one block being
   checked — otherwise every local net is reported twice (missing + unexpected) and the
   per-block gate looks broken while the project-level export is clean.
2. `kicad-cli sch erc --severity-error -o build/erc.rpt <root>.kicad_sch`; iterate to 0
   errors. Fix the symbol pin type at the library, not the rule. Warnings
   (unspecified-vs-passive pairs) are expected with imported symbols and are not evidence of
   a fault; a warning count in the hundreds is normal for a 400-part imported board.
3. Generate `parts.md` + BOM from the same tables, then run the project tracker's check
   (`hw-dev`: `hwp.py check 2`). Its parts-table contract: column 0 = ref, column 2 = LCSC
   (must match `C\d+`), column 3 = KB id (`-` when none). List actives only in the parts
   table; group passives separately or the checker errors on every resistor.
4. **Count the stub labels on every sheet, not the labels.** `check_draw` audits *collisions*,
   so a sheet that names every connection with a label passes it with zero hits: the labelled
   grid is invisible to all three gates above. What separates a wired sheet from a labelled one
   is *where* the name sits — a name within 3.81 mm of a pin is a stub, a name in the middle of
   its longest run is a caption on real copper. Two facts pull in opposite directions and both
   hold: every local net needs exactly one name, or the netlist check cannot tell it from
   `Net-(R101-Pad2)` (a fully wired but unnamed net comes back as "missing from the
   schematic"), and no name may sit on a stub. Drive the **stub** count to zero
   (`scripts/check_labels.py` reports the split) and expect one name per local net on a good
   sheet. Power, global and hierarchical symbols are not counted either way — those nets really
   do leave the sheet.
5. **Look at the sheet before reporting it done.** `kicad-cli sch export pdf` then rasterise
   (`pdftoppm -r 300 -png`) and inspect the image block by block. At 300 dpi the raster is
   11.8 px/mm, so a sheet region `[x0, y0, x1, y1]` in mm crops as `[x0*11.8, y0*11.8,
   x1*11.8, y1*11.8]` — crop to one ladder or cluster rather than squinting at the whole A1.
   The netlist and ERC gates say nothing about legibility: a sheet can pass both and still be
   a uniform grid with a label on every pin. Report the render path with the result so the
   reviewer can check the same picture, and budget for a rework pass on layout after the first
   render — that is normal, not a failure.

## Parallel block work

- Write one block yourself first as the reference implementation, then one subagent per
  block file with: the reference file path, the `POWER_NETS`/`GLOBAL_NETS` list, its own
  reference range, the parts already selected (LCSC ids), and one mandatory command
  (`gen.py --block <name>`) whose last line must be the netlist-OK line. Forbid edits to
  `board.py`, `gen/` and the shared library.
- Size reference ranges by counting parts. A 32-channel block needs ~130 R-band references
  and will overrun a 99-slot range and collide with a sibling range; recount when the block
  changes shape, and run a cross-block duplicate-reference loop after the merge.
- Every cross-sheet signal must be in the one shared-net table: the global list for the
  repeated channels, the hierarchical set for everything else (see "Hierarchy" below). A net
  two sheets use but the table omits becomes sheet-local and silently does not connect — give
  the agent the table and it will report the gap instead of inventing a private net.
- Before a structural change — merging two blocks, renaming a sheet, renumbering pages — **stop
  the agents whose files it touches**. They hold those modules, and their gate commands name
  blocks that are about to stop existing. To merge two blocks while an agent still edits them,
  add `blocks/<combined>.py` that imports both modules and concatenates `PARTS`, `CONNECTIONS`,
  `NC` and `NOTES` — and the optional `MANUAL`/`GROUPS` as well: a wrapper that forgets `MANUAL`
  silently loses the hand placement, and a group entry that carries its description crashes a
  group-index helper written for 2-tuples. The agent's edits keep landing in the files it owns and neither side stalls.
- Give each block agent its **own** netlist file (`build/net-<block>.txt`). With one shared
  path, two agents exporting at once overwrite each other between the export and the
  comparison, and the loser reports nets that are not missing.
- Delegated *drawing* work needs a **countable** structural gate, not an adjective. "Group the
  parts by function and wire them" reliably comes back as a labelled grid from a competent
  agent, because a stub label per pin is the shortest path through the emitter and every
  automated gate stays green. Give the agent (a) the count to drive to zero — the stub-label
  counter on its own sheet, next to the netlist line and `check_draw` — (b) a file in the repo
  that already meets that count (a hand-drawn sheet at 0 stub labels with >100 wire segments)
  as the pattern to copy, (c) a **pre-flight clash scan** that runs straight off the block
  module — power port on a foreign pin, wire through a foreign pin — so it converges locally
  instead of paying a full regenerate per hypothesis, and (d) a restore line (`git checkout --
  <file>`) as the fallback, so a stalled attempt cannot leave the tree failing. Then read its
  self-report against the artifact: "wired" plus a green netlist is not evidence.
- Cheap-model subagents can call the pcbparts MCP (`tool_search` -> `tool_describe` ->
  `tool_call`), so component search is delegable per the hw-dev rule.

## Hierarchy: sheet pins, wires, and what the net names become

A flat project hung on global labels connects every sheet to every other and hides where the
board split is. Build the tree the hardware has — one sheet symbol per physical PCB, the
functional blocks under it — and join the two levels with **sheet pins and wire**. Keep global
labels for repeated identical channels only (32 cell taps, 32 balance gates: 64 pins would bury
the real wiring) and power ports for rails.

Emission, verified on KiCad 10: the child names a net with
`(hierarchical_label "NET" (shape input|output|bidirectional) (at x y angle) (effects ...) (uuid ...))`;
the parent's sheet symbol carries
`(pin "NET" <shape> (at x y angle) (uuid ...) (effects (font (size 1.27 1.27)) (justify left|right)))`
with the point **on** the rectangle edge — left edge at angle 180 with `justify left`, right edge
at angle 0 with `justify right`. Then draw a plain wire between the two pins. A pin off the edge
is drawn and connects to nothing.

Layout that reads: choose the pin rows first, one net per row, and place the sheets so each
connection is one straight horizontal segment (hub sheet in the middle, its pins facing the
sheets it talks to). Have the builder assert that every net has exactly two ends, that no wire
crosses a sheet body, and that no two sheet rectangles overlap — a parent sheet that is merely
plausible is a picture that does not connect.

Net names decide the gate's shape: a global label's net stays bare, a hierarchical label's net
is path-qualified (`"/02 Main board/03 Cell monitors/SPI1_SCK"`), a local net is
`"/<path>/<net>"`. So key global and hierarchical nets by bare name only, and treat the same
bare name arriving twice with different members as a failure — that is a parent sheet missing
its wire, and it is the only symptom: each half looks complete on its own sheet.

Two silent-drift traps, one debug round each:

- **One table owns sheet names and page numbers.** A block module that keeps its own `PAGE`
  constant does not follow a renumbering, and the netlist gate then reports a hundred "net
  missing" lines that read like wiring bugs, because every local net lost its expected owner.
  The name on the **sheet symbol in the parent** is what prefixes every local net of that child,
  so a literal string in the root layout (`"10 Contactor PCB"`) detaches the checker the same
  way once the block table renumbers: the netlist then shows a burst of `unexpected net
  global:'HALL_CMP'`-style lines, because each local net arrives under a prefix the name map
  does not contain. Derive the parent-side name from the block table too, never type it twice.
- **Snap every coordinate the emitter invents** — rectangle, pin, label anchor, text. A round
  25 mm is not on the 1.27 mm grid, and ERC reports `endpoint_off_grid` for each one.

Reserve the notes: a sheet that draws `NOTES` at the top-left must start its layout below them
(`margin + title + 3.2 * len(notes)`). Notes overlapping part values are text-on-text hits that
`check_draw` counts and nothing else notices; fixing the origin once took one design from 196
readability hits to 6.

ERC at the boundary, and the pin types that feed it: retype only the pins that **drive** — an
imported analog or GPIO pin marked `input` turns every divider into `pin_not_driven`, and a
dual-function pin (SPI and isoSPI on the same die pins) is `passive`. `open_collector` against an
`output` on one net is a `pin_to_pin` error; if the pin is really an input, say so. A `power_in`
pin fed only through a series passive (a monitor's V+ behind its 10 R, a shared cell node) needs
`PWR_FLAG` on that net, and the flag's stub must end in a label of the **same class** as the net
— a global label on a sheet-local net invents a second net that never connects.

## Reworking an existing generated project for readability

When the generator already exists and the ask is "make this sheet readable" rather than "generate
it", the work is a rework loop, and the order of the gates is what keeps it cheap.

- **Prove the copy reproduces before changing anything.** Copy the project to a sibling directory
  (exclude VCS and build output), regenerate every sheet there, and diff each `.kicad_sch`
  against the original. Byte-identical output means the generator in the copy is the one that
  produced the originals, so every later diff is attributable to your change — and the originals
  stay untouched because the rework happens in the copy.
- **Gate in this order: netlist equality → `check_draw.py` → `check_labels.py` → render.** The
  netlist gate is the fast one, and a geometry mistake arrives as a *short*: a part placed with
  the wrong rotation reports `net X has extra pins`, which reads like a wiring bug and is not.
  Do not open a render until the netlist is equal again.
- **Sweep `__pycache__` before you believe an edit took effect.** A block module edited on disk can
  still execute from a stale `.pyc`, and an editor kernel holds the old module in `sys.modules`:
  the generator writes, prints nothing unusual, and the sheet comes out as the previous layout.
  `find . -name __pycache__ -prune -exec rm -rf {} +`, then verify in a fresh process. Recognise it
  by edits that appear to do nothing and a generated file still carrying old coordinates.
- **Confirm the path you think ran actually ran.** Grep the generated `.kicad_sch` for one
  coordinate taken from your template. A run that ends `netlist OK` can still have ignored the
  hand placement entirely.
- **A hand-placed block must not be re-gridded by the auto path.** In an emitter with
  grouped / manual / grid branches, `if groups: … else: layout(all_parts)` silently discards
  `MANUAL["placement"]` for any block that defines placement but no `GROUPS` — the parts come out
  as a labelled grid with the template's wires dangling. Pack only
  `free = [p for p in parts if p["ref"] not in manual["placement"]]`, and take the sheet extents
  from all parts, fixed ones included.
- **Compute pin tips from the symbol, never from the package.** Every connection point comes from
  `Placement(lib, x, y, rot).pin(sym.pin(number))`. Two-terminal parts are not all drawn
  vertically: a 2512 power resistor and a thermistor symbol arrive horizontal, pins at ±5.08 mm,
  so standing one up is `rot 270` (pin 1 then faces down) and its body box is 2.54 mm tall, not
  10 mm. Assuming "vertical resistor = ±3.81 mm in y" routed a bar through a body and shorted two
  nets — caught by the netlist gate, not by the drawing.
- **A multi-pin node wants a bar, not a router.** Auto-wiring inside a cluster handles two-point
  nets only, so a discrete FET's gate node (gate + series R + gate-source R + zener = 4 pins)
  returns as four stub labels per channel — 16 stubs on a 32-channel sheet. The readable shape is
  a parametric designed row: one bar per shared node (gate, source, drain, out), the in-row nets
  wired onto the bars, and labels only on the nets that leave the row (the global repeated-cell
  nets). That took the sheet from 16 stub labels to 0 with the netlist still equal.
- **Text is the last mile, and the one thing not to guess.** Leave reference/value at the default
  and let the text pass place them; hand-authored `props` offsets measured roughly 5x worse,
  because the lane has to be derived from geometry rather than eyeballed. When a part still sits
  at its default (`no free spot beside the body`), the row is too dense for the candidates the
  pass proposes — they are all horizontal and near the body — so a dense row needs vertical
  (`angle 90`) text or a lane reserved for it, verified with `check_draw` rather than by eye.
  Widening the row pitch alone does not clear it. Report the remaining text collisions explicitly:
  correct wiring plus two labels lying on wires is not a finished sheet.
