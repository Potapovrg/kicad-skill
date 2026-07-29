# Source me:  source .claude/skills/kicad-pcb/scripts/env.sh
# Sets KICAD_CLI / KICAD_PY for the Windows KiCad install and defines `kcpy`.

KICAD_VERSION="${KICAD_VERSION:-10.0}"
KICAD_BIN="/mnt/c/Program Files/KiCad/${KICAD_VERSION}/bin"

if [ ! -d "$KICAD_BIN" ]; then
    echo "env.sh: no KiCad at $KICAD_BIN" >&2
    echo "available: $(ls -d /mnt/c/Program\ Files/KiCad/*/ 2>/dev/null | xargs -n1 basename | tr '\n' ' ')" >&2
    return 1 2>/dev/null || exit 1
fi

export KICAD_CLI="$KICAD_BIN/kicad-cli.exe"
export KICAD_PY="$KICAD_BIN/python.exe"

# Run a pcbnew script under the Windows interpreter:  kcpy board_info.py board.kicad_pcb
kcpy() { "$KICAD_PY" "$@"; }

echo "KiCad $("$KICAD_CLI" version 2>/dev/null) -> \$KICAD_CLI \$KICAD_PY, kcpy()"
