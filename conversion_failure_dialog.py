"""
ConversionFailureDialog — dialog modale post-errore conversione.

Appare quando conversion_engine ritorna False (returncode != 0).
Mostra percentuale raggiunta, countdown 10s, due azioni:
  - Riprova: cleanup output parziale + rilancia stesso job
  - Annulla: cleanup output parziale + rimuove il job dalla coda

Default allo scadere del timer: Annulla (evita loop automatici).
"""

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QProgressBar
)
from PyQt6.QtCore import Qt, QTimer, pyqtSignal


_COUNTDOWN_SECS = 10


class ConversionFailureDialog(QDialog):
    """
    Dialog modale con countdown.
    Emette retry_requested o cancel_requested in base alla scelta utente.
    """
    retry_requested  = pyqtSignal()
    cancel_requested = pyqtSignal()

    def __init__(self, model_name: str, reached_pct: int, parent=None):
        super().__init__(parent)
        self._remaining  = _COUNTDOWN_SECS
        self._pct        = reached_pct
        self._resolved   = False   # guard: emette il signal una sola volta

        self.setWindowTitle("Conversione fallita")
        self.setModal(True)
        self.setFixedSize(420, 220)
        self.setStyleSheet("""
            QDialog   { background: #0D0D0D; }
            QLabel    { color: #CCC; }
            QPushButton {
                background: #1A1A1A; border: 1px solid #333;
                padding: 7px 18px; color: #CCC; font-size: 11px;
            }
            QPushButton:hover { background: #222; border-color: #555; color: #FFF; }
        """)
        # non chiudibile con X durante il countdown — l'utente deve scegliere
        self.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)

        self._build_ui(model_name)

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    # ── UI ────────────────────────────────────────────────────────────────────
    def _build_ui(self, model_name: str):
        vl = QVBoxLayout(self)
        vl.setContentsMargins(24, 20, 24, 16)
        vl.setSpacing(12)

        # icona + titolo
        title = QLabel(f"✗  Conversione fallita")
        title.setStyleSheet("color: #FF5252; font-size: 13px; font-weight: bold;")
        vl.addWidget(title)

        # nome modello
        name_lbl = QLabel(model_name)
        name_lbl.setStyleSheet("color: #555; font-size: 10px;")
        name_lbl.setWordWrap(True)
        vl.addWidget(name_lbl)

        # percentuale raggiunta
        pct_lbl = QLabel(
            f"Processo interrotto al  {self._pct}%  —  "
            "i file parziali verranno rimossi."
        )
        pct_lbl.setStyleSheet("color: #888; font-size: 10px;")
        pct_lbl.setWordWrap(True)
        vl.addWidget(pct_lbl)

        vl.addStretch()

        # countdown bar
        self._countdown_bar = QProgressBar()
        self._countdown_bar.setRange(0, _COUNTDOWN_SECS)
        self._countdown_bar.setValue(_COUNTDOWN_SECS)
        self._countdown_bar.setFixedHeight(4)
        self._countdown_bar.setTextVisible(False)
        self._countdown_bar.setStyleSheet(
            "QProgressBar { background: #1A1A1A; border: none; border-radius: 2px; }"
            "QProgressBar::chunk { background: #FF5252; border-radius: 2px; }"
        )
        vl.addWidget(self._countdown_bar)

        # label countdown
        self._lbl_countdown = QLabel(
            f"Annullamento automatico tra  {_COUNTDOWN_SECS}s…"
        )
        self._lbl_countdown.setStyleSheet("color: #444; font-size: 9px;")
        self._lbl_countdown.setAlignment(Qt.AlignmentFlag.AlignCenter)
        vl.addWidget(self._lbl_countdown)

        # bottoni
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        self._btn_retry = QPushButton("↻  Riprova")
        self._btn_retry.setStyleSheet(
            "background: #0A2A4A; border: 1px solid #1A5A9A; "
            "color: #5FB3FF; font-size: 11px; padding: 7px 18px;"
        )
        self._btn_retry.clicked.connect(self._on_retry)

        self._btn_cancel = QPushButton(f"✕  Annulla  [{_COUNTDOWN_SECS}s]")
        self._btn_cancel.setStyleSheet(
            "background: #2A0A0A; border: 1px solid #6A1A1A; "
            "color: #FF6B6B; font-size: 11px; padding: 7px 18px;"
        )
        self._btn_cancel.clicked.connect(self._on_cancel)

        btn_row.addWidget(self._btn_retry)
        btn_row.addStretch()
        btn_row.addWidget(self._btn_cancel)
        vl.addLayout(btn_row)

    # ── Timer ─────────────────────────────────────────────────────────────────
    def _tick(self):
        self._remaining -= 1
        self._countdown_bar.setValue(self._remaining)
        self._btn_cancel.setText(f"✕  Annulla  [{self._remaining}s]")
        self._lbl_countdown.setText(
            f"Annullamento automatico tra  {self._remaining}s…"
        )
        if self._remaining <= 0:
            self._timer.stop()
            self._on_cancel()

    # ── Azioni ────────────────────────────────────────────────────────────────
    def _on_retry(self):
        if self._resolved:
            return
        self._resolved = True
        self._timer.stop()
        self.retry_requested.emit()
        self.accept()

    def _on_cancel(self):
        if self._resolved:
            return
        self._resolved = True
        self._timer.stop()
        self.cancel_requested.emit()
        self.accept()
