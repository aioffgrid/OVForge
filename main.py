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
    # argv[0] deve essere il nome app prima di creare QApplication —
    # alcuni compositor Wayland leggono argv[0] per il WM_CLASS
    if sys.argv:
        sys.argv[0] = "ovforge"

    app = QApplication(sys.argv)
    app.setApplicationName("ovforge")          # WM_CLASS instance
    app.setApplicationDisplayName("OVForge")   # nome visibile in taskbar
    app.setApplicationVersion("0.1.0")

    # collega la finestra al file .desktop — critico su Wayland per
    # nome processo e icona in taskbar (GNOME, KDE, ecc.)
    app.setDesktopFileName("ovforge")

    # icona runtime — titolo finestra, alt-tab, dialog di sistema
    icon_path = ROOT_DIR / "assets" / "ovforge_256.png"
    if icon_path.exists():
        from PyQt6.QtGui import QIcon
        app.setWindowIcon(QIcon(str(icon_path)))

    # rinomina il processo in ps/top (non influenza Wayland, ma utile)
    try:
        import ctypes
        ctypes.CDLL("libc.so.6").prctl(15, b"ovforge", 0, 0, 0)
    except Exception:
        pass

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
