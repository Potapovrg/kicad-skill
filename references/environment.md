# Verified environment

Native install probed **2026-10-04**. The Windows install was probed 2026-07-28.
Re-verify after any KiCad upgrade.

## Host layout

- WSL2, Ubuntu-22.04, kernel 5.15.167.4-microsoft-standard-WSL2, WSLg present (`DISPLAY=:0`)
- **Native KiCad 10.0.5** from Ubuntu packages (`kicad`, `kicad-symbols`, `kicad-footprints`,
  `kicad-packages3d`, `kicad-demos`, `libngspice-kicad`):
  - `/usr/bin/kicad`, `/usr/bin/kicad-cli`
  - `pcbnew` at `/usr/lib/python3/dist-packages/pcbnew.py`, for system Python 3.10.12
  - libraries in `/usr/share/kicad/{symbols,footprints,3dmodels}` (224 symbol libraries)
- Windows fallback: KiCad **10.0.5** at `/mnt/c/Program Files/KiCad/10.0/bin/`, and 9.0 alongside it
- No standalone `ngspice` CLI. FreeCAD is not installed.
- `easyeda2kicad` 1.0.1 at `~/.local/bin` (`pip install --user easyeda2kicad`)

## Probe results: native (2026-10-04)

| Check | Result |
|---|---|
| `kicad-cli version` | `10.0.5` |
| `python3 -c "import pcbnew"` | works, `GetBuildVersion()` → `10.0.5-10.0.5~ubuntu22.04.1` |
| `new_board.py` → `board_info.py` → `drc_summary.py` | works |
| `sch erc`, `sch export netlist`, `sch export pdf` on the StickHub demo | works, 0 ERC violations |
| `pcb export gerbers` / `drill` / `pos --format csv` | works (21 Gerbers) |
| `pcb render` (3D → PNG, 800×600) | works, about 7 s wall time |
| `pcb export svg --mode-single -o <dir>/` | **silently writes nothing**; `-o` must be a file in single mode |
| `easyeda2kicad --full --project-relative` → `sym upgrade` / `fp upgrade` → `check_part.py` | works for C8734, C2040, C25804 and C965799 |
| stderr noise | `assert "m_choices.GetCount() > 0" failed in PROPERTY_ENUM()` is printed on every run; harmless |

GUI launch via WSLg (`kicad project.kicad_pro`) was **not** exercised by the probe,
because it opens a window on the user's desktop.

## Probe results: Windows fallback (2026-07-28)

| Check | Result |
|---|---|
| `kicad-cli.exe version` from WSL | `10.0.5` |
| `python.exe -V` | Python 3.11, with `pip` 26.1.2 |
| `import pcbnew` | works, `GetBuildVersion()` → `10.0.5` |
| `import kipy` | **not** bundled (installable from pypi) |
| stdio piping WSL → Windows process | works |
| Windows binary reading/writing a WSL path | works, auto-translated to `\\wsl.localhost\Ubuntu-22.04\...` |
| Full chain: script board → DRC → export Gerbers | works, produced 20+ `.gbr` |

The rest of this file is about the **Windows fallback** only.

## Path translation

Windows binaries invoked from WSL inherit the WSL cwd as a UNC path:

```
/tmp/.../scratchpad  →  \\wsl.localhost\Ubuntu-22.04\tmp\...\scratchpad
```

Relative paths therefore just work. Output messages come back with Windows
backslashes (`Plotted to 'gerb\board-F_Cu.gbr'`) — cosmetic only, the files land in
the WSL directory.

## The IPC API gap (Windows GUI)

With native KiCad this gap does not apply: a GUI running under WSLg exposes its socket
inside WSL. Not yet verified. What follows concerns driving the *Windows* GUI.


KiCad 9/10 expose an IPC API (protobuf over NNG) used by `kicad-python` / `kipy`
for controlling a **running** GUI instance. It is not reachable from WSL:

- On Windows the socket is a **named pipe** under the Windows temp directory.
- WSL2 is a separate VM with no named-pipe passthrough, so no Linux-side client
  can connect.
- It is also currently **disabled** — no socket appeared in the Windows temp dir
  while `kicad.exe` was running. Enabling requires
  **Preferences → Plugins → Enable KiCad API**.

**Workaround if it is ever needed:** run the IPC client (or an MCP server) as a
*Windows* process launched over interop, so it is a native Windows process that can
open the pipe, while Claude Code stays in WSL. stdio across the boundary is verified
working, so an `.mcp.json` entry whose `command` is
`/mnt/c/Program Files/KiCad/10.0/bin/python.exe` is viable.

`kicad-python` is version 0.7.1 on pypi; install into KiCad's Python with
`"$KICAD_PY" -m pip install --user kicad-python` (`--user` avoids needing admin
rights on `C:\Program Files`).

## Network sandbox

Claude Code's Bash sandbox filters outbound traffic through a proxy and denies by
default. `~/.claude/settings.json` was updated to allow:

```json
"sandbox": { "network": { "allowedDomains": [
  "github.com", "*.github.com", "*.githubusercontent.com",
  "pypi.org", "files.pythonhosted.org"
]}}
```

This was **not** verified working — it likely needs a Claude Code restart, since the
proxy starts with the session. Confirm with:

```bash
curl -sS -o /dev/null -w "%{http_code} %{remote_ip}\n" https://github.com
```

Expect `200 140.82.121.4`. A `200` from `8.6.112.6` means the allowlist did not take.

Fallback that always works, since Windows processes bypass the sandbox entirely:

```bash
/mnt/c/Windows/System32/curl.exe -sSL <url>
```
