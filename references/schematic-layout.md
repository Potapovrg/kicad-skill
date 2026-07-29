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
   It may carry *one* label, to name it — see "Naming" below.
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

Reference and value rotate **with** the symbol, so a part turned 90° or 270°
needs its text counter-rotated to stay horizontal. KiCad normalises 180° itself
(it never draws text upside down), so counter-rotating that one puts it back.

Place text beside an upright two-pin part — its wires leave top and bottom — and
above anything with more pins, where "beside" lands on the pin names.

### Junctions

KiCad needs a junction dot in exactly three cases:

- three or more wire ends meeting at a point;
- a wire end landing part-way along another wire (a T-tap);
- **a pin landing part-way along a wire.** A pin at a wire's *end* connects on
  its own; one touching the middle does not, and forms no net silently.

Power symbols and `PWR_FLAG`s connect through a pin like anything else — leave
them out of that third rule and a flag dropped onto the middle of a rail
connects to nothing, and ERC reports the rail as undriven with no hint why.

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

```bash
python3 gen/gen_sch.py
"$KICAD_CLI" sch export netlist --format kicadsexpr -o net.txt board.kicad_sch
python3 gen/check_netlist.py net.txt       # netlist == source of truth
python3 gen/check_sch.py board.kicad_sch   # drawing is readable
"$KICAD_CLI" sch erc --format json --severity-all -o erc.json board.kicad_sch
```

The netlist round-trip is the load-bearing check and must come first: a wire that
misses a pin by one grid step forms no net, and **nothing else in the toolchain
will notice**. ERC will not — the pin just looks unconnected, which on a
61-component board is easy to skim past.

Then look at the PDF. Export it, rasterise it, and actually read it block by
block — text collisions and crowding are real readability defects that no checker
catches.
