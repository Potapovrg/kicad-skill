# Generating a readable schematic

Reference for producing `.kicad_sch` by script. There is no Python API for
schematics — `pcbnew` is boards only — so this is S-expression emission, and the
geometry is yours to get right.

The trap this file exists to prevent: it is far easier to connect every pin with
a short stub and a net label than to route wires, and the result passes ERC and
produces a perfect netlist. It is also unreadable. A sheet where nothing is
joined to anything shows the reader no circuit at all — they have to rebuild the
netlist in their head from label text.

Worked implementation: `Project_Frontera/angel_10_pcb/gen/` — `design.py`
(`GROUPS`), `gen_sch.py` (emitter), `geom.py` (transform + router),
`check_sch.py` (the rule checker).

---

## The eight rules

1. **Every component belongs to exactly one group.** A group is one anchor (IC,
   connector, switch) plus every part whose nets are a subset of the anchor's
   nets ∪ {GND, rails}. Place members relative to the group's anchor, not in
   absolute sheet coordinates.
2. **Flow runs left to right; power up, ground down.** Inputs enter a group's
   left edge, outputs leave its right. Rail symbols point up, grounds down.
3. **A net whose pins all sit in one group is drawn as wire, never as labels.**
   It may carry *one* label, to name it — see "Naming" below. In a *generator*, where
   placement is automatic, a multi-point net that cannot be wired without crossing a body,
   another net's wire or a collinear stretch keeps its labels — accept that trade rather than
   shipping a guessed route (`schematic-generation.md`, wiring guard rules). Hand placement
   should not need the escape.
4. **A net spanning groups gets exactly one label per group per wire island**,
   on a port stub at the group boundary. Not one label per pin.
5. **GND and the rails are power symbols at every pin**, exempt from 3 and 4.
   This is KiCad's convention and the readable choice: it keeps power off the
   sheet entirely instead of running rails across it.
6. **Rotate and mirror symbols so a pin faces its partner.** A series part takes
   the axis of the signal it sits in; a shunt part is upright with pin 1 to the
   node and pin 2 down to its ground symbol.
7. **Wires are orthogonal, on the 1.27 mm grid, and never cross a symbol body.**
8. **Crossings are counted against a budget** (5 % of segments works). Some are
   unavoidable — a stacked differential pair with shunt ESD diodes always costs
   one — so budget them rather than pretending they can be zero.

## The anchor decides the grid

Pins live where the symbol puts them, so **the part's anchor must itself be a multiple of
1.27 mm**: pin offsets are already grid multiples, and an off-grid anchor drags every pin off
by the same fraction. The emitter snaps the coordinates it invents (wire ends, label anchors,
placements) back onto the grid, so each of those ends stops a step short of the pin it was
meant to reach and every net opens at once. The symptom is a wall of `net 'X' is missing from
the schematic` over a drawing that looks perfect, which reads exactly like a wiring bug and is
not one. Round numbers are the trap: `(250, 180)` is off grid, `(250.19, 180.34)` is on it.
Check the anchor before touching a single route — a 64-pin part multiplies the error by 64.

## Symbols are logical, not packages

A symbol whose pins follow the package — 1..N down the left, N+1..M up the right —
forces every drawing around it to be wrong, and traces the reference designators a
reviewer reads straight onto the wrong net. For a part with repeated channels (cell
monitors, ADCs, port expanders) order the pins by function:

- power at the top, ground and exposed pad at the bottom;
- the repeated inputs in **signal order, ascending towards the top**, so a divider or
  ladder drawn beside the part climbs from node 0 at the bottom to the rail at the top;
- control and status grouped on the opposite side: references, enables, then the bus;
- keep the die's pin *numbers*; only the positions move.

That is what lets grounds point down and supplies point up without flipped symbols, and
it removes the 2.54 mm stub fan a package-ordered side forces. Re-importing such a
symbol is a symbol rewrite, not a placement tweak — budget for it before the sheet.

Spacing inside a group is a design variable too. Choose it for the parts that will hang
off the side, not for the die:

- a net that one two-pin 0603 part bridges — a filter node to the node below it, a divider
tap to its return — sits **5.08 mm** from its neighbour, so the part spans exactly one row
gap (which part variants span 5.08 and which 7.62 is in `schematic-generation.md`, "The
ladder" step 2: choose the part to the gap, not the gap to the part);
- a net reached by a part's **middle leg** (a transistor base, an op-amp input) needs a free
row between its neighbours: `Q_NPN`'s collector is 5.08 mm above its base, so leave one row
empty above the base or the collector lands on the next net's wire;
- plain status, GPIO and debug pins keep 2.54 mm and their stub labels.

With the pitch right, a support network lands on the part's own rows with no jog; with it
wrong, every connection needs an elbow, a crossing or a label — and a label there is the
thing the review rejects.

## Blocks, titles and descriptions

- Every functional block carries a title **and** a line saying what it does and what it
  is required to do (rail, current, purpose). Reserve the space in the packer: a
  description line needs about 4.6 mm between the title and the first part.
- Stack blocks in a column and let each take the height of its tallest part. Hardcoding
  an origin per block silently overlaps the next one as soon as a part is taller than
  expected — a transformer symbol is 40 mm, not 15.
- Turn connectors whose contacts sit in a row by 90°, so four signals leave sideways with
  one readable label each instead of four stubs stacked into the description above.

## Wiring a block beside its part

A support network — pass transistor, references, pull-ups, bias divider — belongs on the
IC it serves, wired on that IC's own pin rows. Parked at the bottom of the sheet behind
labels it reads as a parts bin, not as a circuit. With the pin spacing above the work is:

1. **One net, one row, one column.** Put the part that carries a net on that net's row and
   order parts the same way as rows, so no two connections have to cross.
2. **Grounds go sideways, not down, in a dense stack.** A capacitor hanging *down* from row
   *n* puts its ground on row *n-1* — onto that net's wire if the row reaches that x, and
   across it in any case. Run the ground out along its own row to a symbol at the row's end,
   with each row ending short of the symbol above it (a right-aligned staircase).
3. **A vertical rail is only clean on the far side of every row.** Rails between the part
   and its rows get crossed by every row that reaches them, so the supply rail belongs past
   the outermost part and its runs come in above or below the block.
4. **A pin on the opposite side of the IC gets its own run over or under the body**, never
   through it: V+ leaves its top-left pin upward, runs above the package, and joins the
   block above its top edge. Keep that run 2.54 mm clear of any other horizontal run.
5. **One port per common net.** Several returns share one ground symbol at the end of the
   last row, not one symbol each.
6. **A pin you claim to have wired must be an endpoint of a listed wire.** The emitter
   decides "is this pin wired?" by testing each pin tip against the set of endpoints of the
   wires it drew — a pin that lands part-way along a run is still unclaimed, so the
   stub-and-label fallback lays a stub and a label across the net you just drew. Split the
   run at that pin (two segments sharing the point, or a polyline whose vertex is the tip) and
   both the junction pass and the claim test see it. Symptom of getting it wrong: the block
   looks wired yet carries one stray label beside each part pin and the net answers to two
   names at once.

7. **Place a two-pin part by the net, not by the pin number.** "Rotate 90 so pin 1 faces the
   node" is a guess about the symbol, and `Device:R`, `Device:C` and `LED_Small` do not agree
   with each other. Place the pin that *carries the node's net* on the node, then measure where
   the other pin landed and flip the rotation 90↔270 if it points into the part or the next
   row. The guessed version puts pin 2 of every decoupling cap exactly on the IC's supply pin:
   the cap's ground pad lands on the rail and fuses supply to ground, which the netlist reports
   as one net with most of the board on it.

What does not survive review, so do not start there: a ground symbol per pin 2.54 mm apart
(the graphics pile up), a decoupling cap dropped straight into the gap below its row
(crosses the next row), and any rail drawn parallel to a row inside the block.

## Review pass

The visual half of what a schematic reviewer checks, before a sheet is called done.
Distilled from the two standards this project is held to — the readability article at
`blog.poly.nomial.co.uk` (grid, straight runs, cardinal angles, net labels, power up /
ground down, no spaghetti, logical symbols, route out of pins, label switches and
connectors, give yourself space) and Andrew Greenberg's *Checklist for Schematics*:

- supply symbols on every supply, named for the rail, pointing up; grounds down;
- every net that leaves the sheet has a global label with the direction flag
  (input/output/bidirectional), not a plain passive tag;
- a support or auxiliary block sits **beside the part it serves and is wired to it** — a
  block across the sheet joined by labels is the first thing a reviewer moves;
- each block has a title and a requirements line; each connector says where it goes and
  what its signals are;
- no wire through a body, no text on a wire, no text on a body, no collinear copper
  shared by two nets, uniform wire spacing, few crossings, no zig-zag detours;
- notes carry the numbers behind the values — divider maths, bias currents, voltage
  classes — not just the value;
- symbol pins grouped by function, not in package order;
- ERC clean, or every exception annotated with why it is approved.

## Naming: why rule 3 still needs a label

A run of wire that nobody labels does **not** keep the name your source table
gave it. KiCad invents `Net-(C3-Pad1)`, and any check that looks nets up by name
silently stops meaning anything.

So: every wire island carries exactly one label. The wire is what shows the
connection; the label only says what to call it. That is not a retreat to
label-everything — on the reference board it is 54 labels where the stub-and-label
version needed 97, with 14 nets turned into drawn wires.

Corollary worth knowing: a **series pass-through part** (a USBLC6 ESD array, a
common-mode choke) puts pins of the same net on opposite sides of its body. Those
are two wire islands, and each needs its own label. Budget for it.

Distance matters as much as count. A name **within 3.81 mm of a pin is a stub label** — the
thing review rejects, because at that range the copper is only a stub — while a run name sits
in the middle of its longest segment, clear of every pin. So the gate is *not* "no local
labels": every local net needs its name or the netlist check cannot tell it from
`Net-(R101-Pad2)`, and a fully wired but unnamed net fails as "missing from the schematic".
The gate is "**no name closer than 3.81 mm to a pin**", and `scripts/check_labels.py` reports
that split, so the stub count — not the label count — is what goes to zero.

---

## Geometry you must get right

### Placement transform

```
sheet = (X, Y) + S · R(-rot) · F · (px, py)
```

- `(px, py)` — library coordinate
- `F = [[1,0],[0,-1]]` — the library's Y-up → sheet Y-down flip
- `R` — ordinary CCW rotation matrix
- `S` — the mirror, applied **in sheet space, after the rotation**:
  `[[1,0],[0,1]]` none, `[[1,0],[0,-1]]` for `(mirror x)`, `[[-1,0],[0,1]]` for
  `(mirror y)`

Mirroring the library coordinates instead gets `(mirror y)` wrong at every
rotation. Verified by matching computed pin positions against wire endpoints
across every KiCad 10 demo schematic: 208 fully-wired instances covering all
eight rotation/mirror combinations, every pin exact.

`rot = 0`, unmirrored reduces to `(X + px, Y - py)`.

### Pins

A pin's `(at x y angle)` **is** its connection point. `length` only describes
how far the graphic reaches back toward the body — never offset by it. `angle`
points *into* the body, so outward is `angle + 180`, then transformed.

### Property text

A stored property angle is **added to the symbol's rotation**, not used as the
drawn angle. A part turned 90° needs its text stored at 270° to look horizontal,
and a sum of 180°/270° is drawn upright with the justification **mirrored** — so
`justify left` on a part placed at 180° renders the string backwards. Therefore:

- Counter-rotate with `(360 - rot) % 360`; never hand-pick 0 for a rotated part.
- When a part is always placed at 180° (a shunt capacitor that needs pin 1 on the
  row below), use **centred** justification. A flipped centre is still the centre;
  a flipped left edge is not. Set the anchor to `left_edge + width/2` from the
  same text-extent model the checker uses.
- Emit **no** `justify` token for centred text. KiCad has no `center` value: writing
  `(justify center)` makes `kicad-cli` stop with a bare `Failed to load schematic`
  and no line number, while the file still parses fine as an S-expression — so a
  parser-based check passes and only the loader rejects it. Only `left`, `right`,
  `top`, `bottom` exist; centre is the absence of the token.

Place text beside an upright two-pin part — its wires leave top and bottom — and
above anything with more pins, where "beside" lands on the pin names.

**Never leave the default "reference above the body, value below it" on a dense
row.** At a 5.08 mm pin pitch the value lands on the next row's wire and the next
part's reference lands on this one. Draw a ladder with one **text lane through the
middle of every gap** instead: reference and value side by side on one line,
2.54 mm off the wire, each part's pair starting at its own column —
`R101 100R … [C] C101 10n`. One line per part per gap is the only arrangement that
fits; two stacked lines need ~3.2 mm of the 5.08 mm gap and end up 0.5 mm off the
wire.

When text is placed by a heuristic rather than by hand, try candidates in order
(stacked above, stacked below, a column either side, one line beside, ref above /
value beside), test each against every wire, symbol body, label and already-placed
text, and **report the parts where none fits** instead of letting them land on the
wire silently.

### Power symbols and labels

- A power or ground symbol at a pin must **point away from its part**: a GND stub
  dropped "down" from a capacitor's top pin runs straight through the capacitor
  body. Put the symbol on the pin and rotate it 180°, or route the stub up first.
  The symbol's own pin connects to the part pin at the same point — no wire needed.
- Rotating the symbol is the local patch; the convention it breaks is the real one:
  grounds point **down**, supplies **up**, always. When a ladder's ground-ended part
  ends up at the top, fix the symbol's pin order (see "Symbols are logical, not
  packages" above) rather than flipping the ground symbol — a ground that points up is
  the standard reviewer's first red flag.
- Several ground pins on one part get one **tie bar** and one port: a wire from each
  pin to a common bar, then a short drop to a single ground symbol. One symbol per pin
  at 2.54 mm pitch piles the graphics on each other. The rule is about **pitch, not about
  grouping**: any two ground-tied pins that end up one row apart share the bar, even when they
  come from different functional groups (a mode strap next to a tied-off input). With one
  symbol each, the upper port's name has nowhere to sit and lands on the lower pin's wire —
  and a checker still passes it, because the name's box only grazes the wire's boundary.
- Two pins meeting at a point connect in KiCad but are not a wire; the sheet reads as
  if something is missing, and the connection survives no edit. Give every pin a wire,
  even 2.54 mm.
- Label orientation follows the pin **arrangement**, not the stub direction. A 90°
  label's ~5 mm box runs back along its own stub into the part or the neighbouring
  row, where it reads as continued copper, and two of them on adjacent stubs overlap
  outright. So:
  - pins spread along **y** (a column: a two-pin part, one side of an IC): draw the
    label horizontally at the stub's end, with the vertical justification away from
    the wire (`bottom` above an upward stub, `top` below a downward one);
  - pins spread along **x** (a row: connector contacts side by side): keep the label
    at 90°, because a horizontal one is drawn straight across the neighbouring pins'
    stubs. Decide per symbol side, by whether the stub ends differ in x.
  The **anchor** connects either way; the text angle is free.
- A hand-placed label connects **only at its anchor**. Offsetting the text "next to" the
  wire to keep it clear leaves the label unattached: `kicad-cli` reports `label_dangling`
  and the net silently keeps its `Net-(U1-Pad7)` name. Put the anchor on the wire or on a
  wire end and let the justification carry the text away from the copper.
- A power port's **own value text is text like any other** — fit it against wires, bodies
  and neighbouring labels. Its body box is the symbol graphic, so "below the symbol" means
  below the graphic, not below the connection point; on a dense pin row the only free spot
  is usually beside it.

### Junctions

KiCad needs a junction dot in exactly three cases:

- three or more wire ends meeting at a point;
- a wire end landing part-way along another wire (a T-tap);
- **a pin landing part-way along a wire.** A pin at a wire's *end* connects on
  its own; one touching the middle does not, and forms no net silently.

Power symbols and `PWR_FLAG`s connect through a pin like anything else — leave
them out of that third rule and a flag dropped onto the middle of a rail
connects to nothing, and ERC reports the rail as undriven with no hint why.

That third case is also how a **short** happens with no visual cue: a wire routed through a
pin belonging to another net joins that pin to the net. Hand-placed coordinates produce it
constantly, because a cluster parked on an IC's pin row puts its parts on the same y as the
neighbours' runs. Netlist symptom: `net 'RAIL' has extra pins` listing most of the sheet,
because the two nets fused and each absorbed the other's pins. Scan for it before generating —
for every segment in the hand layout, test every *foreign* pin tip against the segment,
endpoints **and interior**, and print each hit with ref, pin and both nets. Run it from the
block module (which already holds the layout, the parts and the pin transform) or as a small
script beside the generator: seconds, and it names the defect, where the netlist gate costs a
full regeneration and reports only the fused net's membership.

The same scan covers the other silent fusion: a **power port placed on a foreign pin**. A port
is one pin at one point, so a `+3V3` symbol dropped onto a ground pad fuses the rails for the
whole sheet, and the report shows the rail carrying most of the board.

A plain crossing — two segments passing over each other, no endpoint involved —
is *not* a connection and must never get a dot.

Compute junctions in one pass over the finished segment list. Deciding them
per-route cannot see T-taps that form between routes.

### Routing

Three primitives cover everything:

- **straight** — pins already facing each other on a shared axis;
- **elbow** — leave `a` the way it faces, arrive at `b` the way it faces; pick
  whichever of the two corners satisfies both;
- **trunk** — a straight rail plus one perpendicular drop per tap, for any node
  with three or more pins.

Fall back to escaping both pins along their own axis and joining the escape
points only when neither elbow works. Always leave a pin along its own axis, so
a route can never dive back through the body it started from.

Watch out when simplifying a polyline: a collinear middle point is only
redundant if the line actually passes *through* it. Where a route doubles back,
that point is load-bearing, and dropping it sends the wire straight through the
symbol.

---

## Format notes (KiCad 10)

- Schematic version is `(version 20260101)` with `(generator_version "10.0")`.
  Stock symbols embedded in `lib_symbols` carry `(in_pos_files yes)`, legal only
  from that version. Declare an older one and `kicad-cli` still reads the file
  **but the GUI refuses to open it** — see `gotchas.md`.
- Symbol instances carry `(body_style 1)`; the file ends with
  `(embedded_fonts no)`.
- `lib_symbols` child unit names keep their **bare** form (`Name_0_1`), even
  though the outer symbol is renamed to `"Lib:Name"`.
- Derived symbols (`extends`) must be flattened: parent supplies graphics, pins
  and flags; child supplies properties; units come from the parent and must be
  re-prefixed with the derived name. Miss any of it and ERC reports
  `lib_symbol_mismatch`.
- Do **not** merge symbol children by key for non-derived symbols — some stock
  symbols carry repeated property names (`Device:Crystal_GND24` has two called
  `private`) and dedup silently drops one.
- Nets driven only by passive pins need a `PWR_FLAG` — including GND.
- Derive UUIDs and `#PWR` reference numbers from a hash of stable inputs, not
  from Python's `hash()`, which is salted per process and will churn the diff on
  every regeneration.

## Verify in this order

**First prove the edit landed.** `str.replace()` on a generator source is silent when the
pattern does not match — nothing downstream complains, the sheet keeps the old geometry, and
a part placed by the new numbers lands on an old row that then reports as "on the wrong net",
which reads exactly like a wiring bug. Assert the match (`assert old in text`) or have the
editor report a diff, then grep the *regenerated* library or sheet for the coordinate you
meant to move before running any checker.

```bash
python3 gen/gen_sch.py
"$KICAD_CLI" sch export netlist --format kicadsexpr -o net.txt board.kicad_sch
python3 gen/check_netlist.py net.txt       # netlist == source of truth
python3 gen/check_draw.py board.kicad_sch  # wires through bodies, text on wires/bodies/text
python3 gen/check_sch.py board.kicad_sch   # drawing is readable
"$KICAD_CLI" sch erc --format json --severity-all -o erc.json board.kicad_sch
```

`check_draw.py` is the audit ERC cannot do. It re-reads the saved sheet and
reports `WIRE*BODY`, `TEXT*WIRE`, `TEXT*BODY`, `TEXT*TEXT` and collinear
`WIRE*WIRE`, exiting non-zero when anything is found. Text extents come from a
stroke-font estimate — advance `0.86 × size` per character, line height
`1.35 × size`, plus `0.25 mm` for the pen — and the same estimate must drive the
emitter's own placement, or emitters and checker disagree and every fix becomes a
guess. Keep the justification sign in one place and probe it with a one-call check
before trusting any placement result: a **bottom**-justified anchor carries its text
*above* itself (`y-h .. y`), a **top**-justified one below (`y .. y+h`). Invert that and
every box in both tools is displaced by its own height, which surfaces as dozens of
phantom collisions far from the real defect — including a "no free spot" verdict on a
part that plainly has room. Properties are measured using the **visual** angle (symbol rotation +
stored angle, with 180°/270° drawn upright and justify mirrored); labels at
180° are horizontal with their text ending at the anchor.

Treat its count as the progress metric while fixing a sheet — it is cheap to run
and turns "text overlaps" into a number that goes down. A clean report is the
meaningful result; individual hits near a boundary can be false positives.

**When the count will not come down, audit the extent model before moving parts.** A rotated
string is one line-height *across* the text direction and as long as its own text *along* it;
building its box `w` wide by `h` tall instead transposes it, so every 90° label claims a strip
as wide as its whole name. That invents hits against the neighbouring stubs and — the part
that matters — hides the real free space from the emitter's text fitter, so it also stops
avoiding places that are genuinely occupied. Prove it on a one-label sheet (a 90° label beside
a vertical wire 3 mm away): if that is reported as a collision, fix `box()` — one function,
shared by emitter and checker, so both move together — and re-run before touching geometry.
On a dense sheet this single swap accounted for most of the hits, and the rest disappeared once
the fitter saw its real free space. Attribute a phantom class to the checker, a real one to the
drawing, and never widen a margin to close a gap the model got wrong.

When an emitter change touches every sheet, prove it changed nothing electrically:
regenerate the whole project (one block at a time hides cross-sheet effects), run the
netlist check over all sheets, then `git checkout` the sheets you did not mean to change.
For ERC, run it in a `git worktree` of the previous commit and compare — equal counts in
equal categories is the evidence that a visual edit introduced no new finding, and it takes
one command instead of reading the report twice.

A CLI ERC run on one sheet can also report `lib_symbol_issues` and `footprint_link_issues`
for every project-local symbol and footprint, because the library nickname does not resolve
outside a GUI session. Those sit in the same report as the real findings: check whether the
category is also in the baseline before chasing it, and compare categories, never the raw
total. Dense stub-and-label sheets are likewise dominated by `isolated_pin_label` — that is
the style, not a defect, and it is what the "annotate every exclusion" rule is for.

The netlist round-trip is the load-bearing check and must come first: a wire that
misses a pin by one grid step forms no net, and **nothing else in the toolchain
will notice**. ERC will not — the pin just looks unconnected, which on a
61-component board is easy to skim past.

Then look at the PDF. Export it, rasterise it, and actually read it block by
block — text collisions and crowding are real readability defects that no checker
catches. What to hunt for specifically, because a clean `check_draw` count says
nothing about any of it:

- two parts' texts on adjacent rows that do not overlap but read as one token — a
  capacitor's `1u` landing against the next part's `PGND` reads `1uPGND`;
- a power symbol whose **graphic** ends exactly on the next row's wire (the checker
  tests text against copper, not symbol bodies, so a glyph nested in the row below
  passes);
- a port name fitted into the middle of a run that was drawn by hand afterwards;
- a label whose box is crossed by a wire added after the text pass, and a pin name
  left a hairline from a body (`0.05 mm` overlap is invisible in the report and
  obvious at 300 dpi).

When one of these turns up, move the part or the port — do not widen the checker's
margins to hide it.

# Wiring a big IC's support network (the labelled-grid failure)

A 40+ pin part drawn from its package pinout cannot be wired: pins on four sides,
every one needing a staggered stub, so every support part ends up parked away and
joined by name. Draw the part as a **logical symbol** instead — pins grouped by
function on two sides, supplies at the top, grounds on the bottom bar, unused pins in
one `unconnected` block — and publish each pin's row (`stm32_row(pin)`), so a block
can place a part on that row and wire straight across. Two sides is what makes the
sheet drawable.

Five rules, each one learned by breaking it:

1. **The symbol anchor must be on the drawing grid.** An anchor at `(250, 180)` with
   a `1.27` grid puts every pin tip off-grid; the emitter snaps wire ends, so all 55
   nets open and the netlist reports them "missing from the schematic". Place the part
   at an exact multiple of the grid (`250.19`, `180.34`) and assert it.
2. **A pin must be a wire endpoint, not a point on a segment.** Split a polyline at
   every pin tip it crosses when you build it, otherwise the emitter sees an
   uncovered pin and draws a stub label on top of your wire.
3. **Place two-pin parts by net, never by pin number.** Solve the rotation by
   measuring which pin carries the net being joined (`put2(ref, node, net, away)`).
   A guessed rotation put pin 2 of every decoupling cap exactly on a VDD pin and
   fused +3V3 to PGND — one short that swallowed every net on the sheet into one rail.
4. **A net name belongs on its own run, and never on a crossing.** A name anchored
   where two runs cross fuses them. A name one grid step off its run is a dangling
   label, not a name. Labels need not be on the drawing grid, only on the wire.
5. **Edge pins sit outside the body.** A bottom bar whose pins are drawn 2.54 inside
   the body rectangle gives every ground stub a `WIRE*BODY` hit; put the body edge
   one pin length above the row (library y `+ 2.54`, since y points up).

`gen/check_layout.py <block>` catches (2)-(4) statically — a port on a foreign pin, a
wire through a foreign pin, a name off its run or on a crossing — before KiCad reports
them as a wall of missing nets. Run it in the inner loop; the netlist round trip is
for the final check only.

## Spacing a hub sheet (a separate gate from every other one)

Crowding is not a collision. A hub sheet passes `check_labels` (names are on runs, not
stubs), `check_draw` (nothing overlaps), `check_layout` (no shorts) and ERC, and is still
sent back because every name has a wire within a millimetre of it and the clusters touch.
None of those checkers measure *distance*. So spacing gets its own pass: render the sheet,
look at it, and judge it — "a bit more air, move things off the IC so names are not against
wires" is a review finding like any other, and the answer is a layout change, not a
checker setting.

**Get the space by re-deriving coordinates, never by transforming the finished drawing.**
A scale or offset map applied to a completed layout (placements + wire points + labels +
texts) looks safe — it maps every point of a vertical run to the same x, so runs stay
straight — and it fails at the joints. A corner written as a bare coordinate and the pin
it must meet reach the map through two different paths (one is a number in the source, the
other is taken from the placed symbol), so anything that makes those paths disagree —
rounding back onto the grid, a fixed gap added on one side, a y-rule applied to one point
and not its neighbour — moves them apart by a fraction of a millimetre. The L becomes a
diagonal, the emitter's 3.81 mm stubs stop aligning with the moved copper, and the netlist
opens. Recognise it instantly by the ERC signature: **dozens of `unconnected_wire_endpoint`
items 0.02–1.5 mm long, together with `pin_not_connected` on exactly the pins whose runs
start at the IC.** Three variants of the map (uniform scale, scale plus gap, integer scale
with pin-aware joints) produced that same signature. Re-place instead: put each part by the
pin it serves, route on explicit columns, and let the numbers be re-authored.

Spacing that reads well on a hub sheet:

- **The gap before the ladder is what makes labels possible.** If the nearest riser sits
  2.5 mm from the pin column, no name on that side can ever clear it — its text is ~10 mm
  long and runs straight into the bundle. Reserve a fixed clear band (≥ 25 mm) between the
  pin column and the first riser, *then* start the ladder.
- **Risers at 5.08 mm, not 2.54 mm.** A dozen verticals at 2.54 mm read as one bundle
  whatever their names say; every riser needs its own column and no column may pass
  through a part.
- **Clusters get their own bands**: ≥ 12.7 mm gutter between neighbours, and no part
  closer than ~25 mm to the IC body. A 594 × 420 mm sheet holding 55 parts still has two
  thirds free — the clusters are cramped because they were packed, not because they did
  not fit.
- **A name needs clear run in its reading direction**, not just distance from a pin.
  Anchor it mid-segment, on grid where possible, and never at a point where another net's
  wire passes (that fuses the nets). When the middle of the longest segment is taken, try
  other fractions of it before accepting an off-grid point.

The emitter's automatic fallback lays a stub and a label **3.81 mm from the pin**, and that
position cannot be adjusted. Any pin whose name must sit further out — clear of a corridor,
in the empty band below the part — has to be drawn explicitly: a wire from the pin to the
place the label belongs, with the label anchored at its end. Choosing between "automatic
name in the wrong place" and "drawn run with the name where it reads" is a decision per
pin, and on a 19-pin sheet it is most of the layout work.

One consequence worth planning for: a `power_in` pin fed through a series passive (a 10 Ω
into `VDDA`) is undriven as far as ERC is concerned. Either draw a `PWR_FLAG` — which the
harness emits as a stub plus a name, i.e. one more label on a sheet being held at zero
stub labels — or retype that pin `passive` when the supply genuinely arrives through a
resistor. Decide per net; do not add flags reflexively to silence ERC.
