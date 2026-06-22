#!/bin/bash
# OVForge launcher — auto-discovery Python env, Wayland/X11

# Cartella dello script (funziona anche con symlink)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

cd "$SCRIPT_DIR"

# ── Seleziona il Python da usare ─────────────────────────────────────────────
# Priorità:
#   1. .venv/ nella cartella del progetto (standard venv locale)
#   2. venv/ nella cartella del progetto (alias comune)
#   3. OVFORGE_PYTHON env var (override esplicito dell'utente)
#   4. openvino_env nella stessa cartella padre del progetto (layout default OVForge)
#   5. python3 nel PATH (fallback sistema)
if [ -f "$SCRIPT_DIR/.venv/bin/python3" ]; then
    PYTHON="$SCRIPT_DIR/.venv/bin/python3"
elif [ -f "$SCRIPT_DIR/venv/bin/python3" ]; then
    PYTHON="$SCRIPT_DIR/venv/bin/python3"
elif [ -n "$OVFORGE_PYTHON" ] && [ -f "$OVFORGE_PYTHON" ]; then
    PYTHON="$OVFORGE_PYTHON"
elif [ -f "$(dirname "$SCRIPT_DIR")/openvino_env/bin/python3" ]; then
    PYTHON="$(dirname "$SCRIPT_DIR")/openvino_env/bin/python3"
elif command -v python3 &>/dev/null; then
    PYTHON="$(command -v python3)"
else
    echo "ERRORE: python3 non trovato." >&2
    echo "Imposta OVFORGE_PYTHON=/path/al/tuo/env/bin/python3 e riprova." >&2
    exit 1
fi

# ── Display / platform Qt ─────────────────────────────────────────────────────
if [ -n "$WAYLAND_DISPLAY" ] || [ "$XDG_SESSION_TYPE" = "wayland" ]; then
    export QT_QPA_PLATFORM=wayland
    # XDG_RUNTIME_DIR è standard systemd; calcola WAYLAND_DISPLAY se mancante
    if [ -z "$WAYLAND_DISPLAY" ]; then
        export WAYLAND_DISPLAY=wayland-0
    fi
else
    export QT_QPA_PLATFORM=xcb
fi

exec "$PYTHON" main.py "$@"
