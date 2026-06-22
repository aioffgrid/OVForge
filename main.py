#!/usr/bin/env python3
"""
OVForge — OpenVINO Model Manager
Entrypoint: /home/samu/progetti/openvino_env/bin/python3 main.py
Struttura flat: tutti i moduli nella stessa cartella.
"""

import sys
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

ROOT_DIR = Path(__file__).parent
DATA_DIR = ROOT_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        RotatingFileHandler(
            DATA_DIR / "ovforge.log",
            maxBytes=5 * 1024 * 1024,   # 5 MB
            backupCount=3,
            encoding="utf-8",
        ),
    ]
)
log = logging.getLogger("ovforge")

try:
    from PyQt6.QtWidgets import QApplication
except ImportError:
    print("ERRORE: PyQt6 non trovato. Usa openvino_env.", file=sys.stderr)
    sys.exit(1)

# aggiunge la cartella del progetto al path per import flat
sys.path.insert(0, str(ROOT_DIR))

from hf_client import HFClient
from profile_resolver import ProfileResolver
from main_window import MainWindow


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("OVForge")
    app.setApplicationDisplayName("OVForge")
    app.setApplicationVersion("0.1.0")

    # icona applicazione — usata da taskbar, alt-tab, titolo finestra
    icon_path = ROOT_DIR / "assets" / "ovforge_256.png"
    if icon_path.exists():
        from PyQt6.QtGui import QIcon
        app.setWindowIcon(QIcon(str(icon_path)))

    # nome processo visibile in taskbar Wayland e ps/top
    try:
        import ctypes
        libc = ctypes.CDLL("libc.so.6", use_errno=True)
        PR_SET_NAME = 15
        libc.prctl(PR_SET_NAME, b"ovforge", 0, 0, 0)
    except Exception:
        pass   # non critico — fallback silenzioso su sistemi senza prctl

    db_path       = DATA_DIR / "cache.db"
    profiles_path = ROOT_DIR / "profiles.json"

    if not profiles_path.exists():
        log.error(f"profiles.json non trovato in {ROOT_DIR}")
        sys.exit(1)

    client   = HFClient(db_path)
    resolver = ProfileResolver(profiles_path)

    window = MainWindow(client, resolver, DATA_DIR)
    window.show()

    log.info("OVForge avviato")
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
