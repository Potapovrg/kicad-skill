# kicad-skill — KiCad 10 boards and schematics from an agent

Design and iterate on KiCad **boards and schematics** from the command line: live layout edits
through the Konnect MCP server when a KiCad editor is running, and script-first generation,
checking and export when it is not.

Two facts drive the shape of this skill:

- **KiCad 10 has no schematic IPC.** The IPC API covers the PCB editor only; schematic commands
  and plugins arrive in KiCad 11. So board work can be live and UUID-preserving, while every
  schematic change is file-level — emit `.kicad_sch` S-expressions yourself, with the placement
  transform and junction rules to get right.
- **The easy way to generate a schematic produces an unreadable one.** Connecting every pin with
  a short stub and a net label passes ERC and yields a perfect netlist — and shows the reader no
  circuit at all. `scripts/check_labels.py` and `references/schematic-layout.md` exist because of
  that.

## Install

Clone it into wherever your agent loads skills from — a user-level install, e.g.:

```bash
git clone https://github.com/Potapovrg/kicad-skill.git ~/.hermes/skills/hardware/kicad-skill
pip install --user easyeda2kicad          # only for lcsc_import.py
```

A project-only install works the same way (`<project>/.hermes/skills/kicad-skill`, or whatever
directory your agent scans) — anything that reads `SKILL.md` and resolves `references/` and
`scripts/` beside it. Then check the paths for your machine in `scripts/env.sh` and re-run the
probes in `references/environment.md` if your KiCad version differs.

Live editing additionally needs the **Konnect-EDA** MCP server (release binary from
[Orchis-ai-LLC/Konnect-EDA](https://github.com/Orchis-ai-LLC/Konnect-EDA), x86_64 glibc 2.35+)
registered with the agent, and a KiCad editor holding the target board. Setup, the socket/TMPDIR
trap, toolset loading and the "which build is actually serving" check are in `SKILL.md` under
"Setup under an agent".

## Layout

| Path | What |
|---|---|
| `SKILL.md` | The skill itself — loaded into context, kept short on purpose |
| `references/environment.md` | Verified host layout, path translation, the IPC API gap |
| `references/gotchas.md` | Silent-failure modes, board and schematic |
| `references/design-rules.md` | DRC rules and netclass practice |
| `references/trace-width-table.md` | Current vs width vs temperature |
| `references/layer-reference.md` | Stackup and layer conventions |
| `references/schematic-layout.md` | How to generate a schematic that is readable |
| `references/schematic-generation.md` | Emitting `.kicad_sch` at scale, and the rework loop |
| `scripts/env.sh` | Sets `KICAD_CLI` / `KICAD_PY`, defines `kcpy` |
| `scripts/board_info.py` | Board summary: outline, layers, nets, footprints, zones, tracks |
| `scripts/drc_summary.py` | Runs DRC, collapses the JSON into a short grouped report |
| `scripts/add_ground_planes.py` | Filled F.Cu/B.Cu zones on a named net |
| `scripts/new_board.py` | Blank board with a rectangular Edge.Cuts outline |
| `scripts/lcsc_import.py` | LCSC parts → project `lib/`, format upgrade, lib-table registration, check |
| `scripts/check_part.py` | Symbol ↔ footprint ↔ reference-pinout consistency check |
| `scripts/check_labels.py` | Stub-label / run-name count on a generated sheet — the readability gate |
| `scripts/geom.py` | Schematic geometry: placement transform, routing, junctions, body boxes |
| `scripts/symlib.py` | Reads `.kicad_sym`: locate symbols, extract pin geometry |
| `scripts/sexpr.py` | S-expression reader/writer for KiCad files |

The board scripts are `pcbnew` scripts and take `--help`. `geom.py`, `symlib.py` and `sexpr.py`
are a reusable core meant to be copied into a project's generator. `check_draw.py`, referenced by
`schematic-layout.md`, is a project-side script that the generator emits — not part of this skill.

## The core idea

Design work is **script-first and file-based**: write a generator, run it, check the result
mechanically, fix the generator, re-run. Never hand-patch the output — the generator is the source
of truth, and the board must be reproducible from it. Live MCP edits are for placement, routing
and zones on a board a human is also looking at; they are not a licence to skip the checks.

The check step is where the value is, because both file formats fail quietly:

- `kicad-cli` returns **exit 0 with DRC violations present**. Parse the JSON.
- A schematic wire that misses a pin by one grid step forms **no net**, silently. ERC does not
  catch it. The only reliable check is exporting the netlist and diffing it against the table the
  schematic was generated from.
- A sheet that labels every pin and wires nothing passes both of the above. Count **stub labels**
  (a name within 3.81 mm of its pin) with `check_labels.py` — on a hub or cluster sheet it must be
  zero.

## Schematic layout rules

`references/schematic-layout.md` documents the rules for a generated schematic, all of them
machine-checkable:

1. Every component belongs to exactly one group.
2. Flow runs left to right; power symbols point up, grounds down.
3. A net whose pins all sit in one group is drawn as **wire**, never as labels.
4. A net spanning groups gets one label per group per wire island.
5. GND and the rails are power symbols at every pin, exempt from 3 and 4.
6. Rotate and mirror symbols so a pin faces its partner.
7. Wires are orthogonal, on the 1.27 mm grid, and never cross a symbol body.
8. Crossings are counted against a budget.

Rule 3 carries a wrinkle worth stating up front: a wire run that nobody labels does **not** keep
the name your source table gave it — KiCad invents `Net-(C3-Pad1)`, and any check that looks nets
up by name quietly stops meaning anything. So each wire island still carries exactly one label.
The wire shows the connection; the label only says what to call it.

Applied to a 61-component board, this took the sheet from 97 net labels and zero wires to 54
labels, 14 nets drawn as wire, 28 junctions and 5 crossings — with a byte-identical netlist and
ERC still clean.

## Verified against

KiCad **10.0.5** native in WSL2 (Ubuntu 22.04), and KiCad 10.0.5 on Windows driven from WSL as a
fallback; Konnect-EDA 0.25.0 for the live path. Every path and command in `references/environment.md`
was executed on that machine. Re-probe before trusting them on yours.

The placement transform in `geom.py` is verified against KiCad's own demo schematics: 208
fully-wired symbol instances covering all eight rotation/mirror combinations, every pin landing
exactly on a wire endpoint.

## Licence

MIT.
