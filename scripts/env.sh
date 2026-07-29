# Source me:  source .claude/skills/kicad-pcb/scripts/env.sh
# Sets KICAD_CLI / KICAD_PY / KICAD_SYMBOL_DIR / KICAD_FOOTPRINT_DIR and defines `kcpy`.
# Prefers a native Linux KiCad on PATH; falls back to the Windows install if absent.

if command -v kicad-cli >/dev/null 2>&1; then
    export KICAD_CLI="$(command -v kicad-cli)"
    export KICAD_PY="python3"
    export KICAD_SYMBOL_DIR="/usr/share/kicad/symbols"
    export KICAD_FOOTPRINT_DIR="/usr/share/kicad/footprints"

    # Run a pcbnew script under the native interpreter:  kcpy board_info.py board.kicad_pcb
    kcpy() { python3 "$@"; }

    echo "KiCad $("$KICAD_CLI" version 2>/dev/null) (native) -> \$KICAD_CLI \$KICAD_PY, kcpy()"
else
    KICAD_VERSION="${KICAD_VERSION:-10.0}"
    KICAD_BIN="/mnt/c/Program Files/KiCad/${KICAD_VERSION}/bin"

    if [ ! -d "$KICAD_BIN" ]; then
        echo "env.sh: no native kicad-cli and no KiCad at $KICAD_BIN" >&2
        echo "available: $(ls -d /mnt/c/Program\ Files/KiCad/*/ 2>/dev/null | xargs -n1 basename | tr '\n' ' ')" >&2
        return 1 2>/dev/null || exit 1
    fi

    export KICAD_CLI="$KICAD_BIN/kicad-cli.exe"
    export KICAD_PY="$KICAD_BIN/python.exe"
    export KICAD_SYMBOL_DIR="/mnt/c/Program Files/KiCad/${KICAD_VERSION}/share/kicad/symbols"
    export KICAD_FOOTPRINT_DIR="/mnt/c/Program Files/KiCad/${KICAD_VERSION}/share/kicad/footprints"

    # Run a pcbnew script under the Windows interpreter:  kcpy board_info.py board.kicad_pcb
    kcpy() { "$KICAD_PY" "$@"; }

    echo "KiCad $("$KICAD_CLI" version 2>/dev/null) (Windows fallback) -> \$KICAD_CLI \$KICAD_PY, kcpy()"
fi
