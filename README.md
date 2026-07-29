# kicad-pcb — a Claude Code skill for KiCad 10

Design and iterate on KiCad boards **and schematics** by script, from WSL, driving a
Windows KiCad 10 install. No bridge, no daemon, no MCP server — just the two binaries
KiCad already ships.

The skill exists because two things about scripted KiCad work are non-obvious and
expensive to rediscover:

- **`pcbnew` covers boards only.** There is no Python API for schematics, so a
  generated `.kicad_sch` means emitting S-expressions yourself, with the placement
  transform and junction rules to get right.
- **The easy way to generate a schematic produces an unreadable one.** Connecting
  every pin with a short stub and a net label passes ERC and yields a perfect
  netlist — and shows the reader no circuit at all.

## Install

Skills live in `.claude/skills/`. Clone this repo directly into place:

```bash
mkdir -p ~/your-project/.claude/skills
git clone git@github.com:Potapovrg/kicad-skill.git ~/your-project/.claude/skills/kicad-pcb
```

Or put it in `~/.claude/skills/kicad-pcb` to make it available in every project.

Then set the paths for your machine in `scripts/env.sh` and re-run the probes in
`references/environment.md` if your KiCad version differs.

## Layout

| Path | What |
|---|---|
| `SKILL.md` | The skill itself — loaded into context, kept short on purpose |
| `references/environment.md` | Verified host layout, path translation, the IPC API gap |
| `references/gotchas.md` | Silent-failure modes, board and schematic |
| `references/schematic-layout.md` | How to generate a schematic that is readable |
| `scripts/env.sh` | Sets `KICAD_CLI` / `KICAD_PY`, defines `kcpy` |
| `scripts/board_info.py` | Board summary: outline, layers, nets, footprints, zones, tracks |
| `scripts/drc_summary.py` | Runs DRC, collapses the JSON into a short grouped report |
| `scripts/add_ground_planes.py` | Filled F.Cu/B.Cu zones on a named net |
| `scripts/new_board.py` | Blank board with a rectangular Edge.Cuts outline |
| `scripts/geom.py` | Schematic geometry: placement transform, routing, junctions, body boxes |
| `scripts/symlib.py` | Reads `.kicad_sym`: locate symbols, extract pin geometry |
| `scripts/sexpr.py` | S-expression reader/writer for KiCad files |

The board scripts are `pcbnew` scripts and take `--help`. `geom.py`, `symlib.py` and
`sexpr.py` are a reusable core meant to be copied into a project's generator.

## The core idea

Design work is **script-first and file-based**: write a generator, run it, check the
result mechanically, fix the generator, re-run. Never hand-patch the output — the
generator is the source of truth, and the board must be reproducible from it.

The check step is where the value is, because both file formats fail quietly:

- `kicad-cli` returns **exit 0 with DRC violations present**. Parse the JSON.
- A schematic wire that misses a pin by one grid step forms **no net**, silently.
  ERC does not catch it. The only reliable check is exporting the netlist and
  diffing it against the table the schematic was generated from.

## Schematic layout rules

`references/schematic-layout.md` documents eight rules for a generated schematic,
all of them machine-checkable:

1. Every component belongs to exactly one group.
2. Flow runs left to right; power symbols point up, grounds down.
3. A net whose pins all sit in one group is drawn as **wire**, never as labels.
4. A net spanning groups gets one label per group per wire island.
5. GND and the rails are power symbols at every pin, exempt from 3 and 4.
6. Rotate and mirror symbols so a pin faces its partner.
7. Wires are orthogonal, on the 1.27 mm grid, and never cross a symbol body.
8. Crossings are counted against a budget.

Rule 3 carries a wrinkle worth stating up front: a wire run that nobody labels does
**not** keep the name your source table gave it — KiCad invents `Net-(C3-Pad1)`, and
any check that looks nets up by name quietly stops meaning anything. So each wire
island still carries exactly one label. The wire shows the connection; the label only
says what to call it.

Applied to a 61-component board, this took the sheet from 97 net labels and zero
wires to 54 labels, 14 nets drawn as wire, 28 junctions and 5 crossings — with a
byte-identical netlist and ERC still clean.

## Verified against

KiCad **10.0.5** on Windows, driven from WSL2 (Ubuntu 22.04). KiCad 9.0 also present.
Every path and command in `references/environment.md` was executed on that machine —
re-probe before trusting them on yours.

The placement transform in `geom.py` is verified against KiCad's own demo schematics:
208 fully-wired symbol instances covering all eight rotation/mirror combinations, every
pin landing exactly on a wire endpoint.

## Licence

MIT.
