"""
ConversionLogDialog — dialog non modale per conversioni in corso.
Aperto automaticamente all'avvio di ogni conversione.
Riaperto dal bottone 📋 nella JobRow se chiuso.

Features:
- Log completo scrollabile (tutto l'stdout di optimum-cli)
- Progress bar grande con fase corrente e percentuale
- Timer elapsed in tempo reale
- Bottone Annulla (cancella il job)
- Bottone Chiudi (chiude solo il dialog, job continua in background)
- Colori fase: loading=#5FB3FF exporting=#FF9800 quantizing=#FFD700 saving=#AA80FF done=#4CAF50 error=#FF5252
"""

import time
from pathlib import Path
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QProgressBar, QPlainTextEdit, QWidget, QFrame
)
from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFont, QTextCursor, QColor

from conversion_engine import ConversionProgress


# ── Colori per fase ───────────────────────────────────────────────────────────
_PHASE_COLORS = {
    "loading":    "#5FB3FF",
    "exporting":  "#FF9800",
    "quantizing": "#FFD700",
    "saving":     "#AA80FF",
    "done":       "#4CAF50",
    "error":      "#FF5252",
}
_PHASE_LABELS = {
    "loading":    "Caricamento modello",
    "exporting":  "Esportazione OpenVINO IR",
    "quantizing": "Quantizzazione / Compressione",
    "saving":     "Salvataggio file",
    "done":       "Completato",
    "error":      "Errore",
}


class ConversionLogDialog(QDialog):
    """
    Dialog non modale che mostra il log completo di una conversione.
    Collegato a un ConversionWorker via on_progress() / on_finished().
    """
    cancel_requested = pyqtSignal()   # → JobPanel._cancel_job

    def __init__(self, job_id: str, title: str, output_dir: str, parent=None):
        super().__init__(parent)
        self._job_id     = job_id
        self._output_dir = output_dir
        self._start_time = time.monotonic()
        self._finished   = False
        self._last_pct   = 0
        self._last_phase = "loading"

        self.setWindowTitle(f"Conversione — {title}")
        self.resize(780, 560)
        self.setModal(False)
        self.setStyleSheet("QDialog { background: #0D0D0D; }")
        # non distrugge la finestra alla chiusura — rimane riaperta
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)

        vl = QVBoxLayout(self)
        vl.setContentsMargins(0, 0, 0, 0)
        vl.setSpacing(0)

        vl.addWidget(self._build_header(title, output_dir))
        vl.addWidget(self._build_progress_bar())
        vl.addWidget(self._build_log(), stretch=1)
        vl.addWidget(self._build_footer())

        # timer elapsed
        self._elapsed_timer = QTimer(self)
        self._elapsed_timer.setInterval(1000)
        self._elapsed_timer.timeout.connect(self._tick_elapsed)
        self._elapsed_timer.start()

    # ── Costruttori UI ────────────────────────────────────────────────────────
    def _build_header(self, title: str, output_dir: str) -> QWidget:
        hdr = QWidget()
        hdr.setFixedHeight(52)
        hdr.setStyleSheet("background: #080808; border-bottom: 1px solid #1A1A1A;")
        hl = QHBoxLayout(hdr)
        hl.setContentsMargins(16, 0, 16, 0)
        hl.setSpacing(10)

        left = QVBoxLayout()
        left.setSpacing(2)
        lbl_title = QLabel(f"⟳  {title}")
        lbl_title.setStyleSheet("color: #5FB3FF; font-size: 12px; font-weight: bold;")
        lbl_out = QLabel(output_dir)
        lbl_out.setStyleSheet("color: #333; font-size: 9px;")
        lbl_out.setWordWrap(False)
        left.addWidget(lbl_title)
        left.addWidget(lbl_out)
        hl.addLayout(left, stretch=1)

        right = QVBoxLayout()
        right.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._lbl_elapsed = QLabel("00:00")
        self._lbl_elapsed.setStyleSheet(
            "color: #444; font-size: 18px; font-family: monospace;"
        )
        self._lbl_elapsed.setAlignment(Qt.AlignmentFlag.AlignRight)
        right.addWidget(self._lbl_elapsed)
        hl.addLayout(right)
        return hdr

    def _build_progress_bar(self) -> QWidget:
        w = QWidget()
        w.setFixedHeight(52)
        w.setStyleSheet("background: #0A0A0A; border-bottom: 1px solid #1A1A1A;")
        hl = QHBoxLayout(w)
        hl.setContentsMargins(16, 8, 16, 8)
        hl.setSpacing(12)

        self._phase_lbl = QLabel("In avvio…")
        self._phase_lbl.setFixedWidth(220)
        self._phase_lbl.setStyleSheet("color: #5FB3FF; font-size: 10px;")
        hl.addWidget(self._phase_lbl)

        self._bar = QProgressBar()
        self._bar.setRange(0, 100)
        self._bar.setValue(0)
        self._bar.setFixedHeight(10)
        self._bar.setTextVisible(False)
        self._bar.setStyleSheet(
            "QProgressBar { background: #141414; border: 1px solid #2A2A2A; border-radius: 5px; }"
            "QProgressBar::chunk { background: #1A5A9A; border-radius: 5px; }"
        )
        hl.addWidget(self._bar, stretch=1)

        self._pct_lbl = QLabel("0%")
        self._pct_lbl.setFixedWidth(40)
        self._pct_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._pct_lbl.setStyleSheet("color: #888; font-size: 11px; font-family: monospace;")
        hl.addWidget(self._pct_lbl)
        return w

    def _build_log(self) -> QPlainTextEdit:
        self._log = QPlainTextEdit()
        self._log.setReadOnly(True)
        self._log.setMaximumBlockCount(4000)   # evita OOM su log lunghi
        self._log.setStyleSheet(
            "QPlainTextEdit { background: #080808; color: #888; "
            "border: none; padding: 10px 14px; font-size: 10px; }"
        )
        self._log.setFont(QFont("JetBrains Mono, Fira Mono, monospace", 10))
        return self._log

    def _build_footer(self) -> QWidget:
        foot = QWidget()
        foot.setFixedHeight(44)
        foot.setStyleSheet("background: #080808; border-top: 1px solid #1A1A1A;")
        hl = QHBoxLayout(foot)
        hl.setContentsMargins(16, 0, 16, 0)
        hl.setSpacing(8)

        self._lbl_status = QLabel("In corso…")
        self._lbl_status.setStyleSheet("color: #444; font-size: 10px;")
        hl.addWidget(self._lbl_status)
        hl.addStretch()

        self._btn_cancel = QPushButton("■  Annulla")
        self._btn_cancel.setFixedWidth(100)
        self._btn_cancel.setStyleSheet(
            "background: #2A0A0A; border: 1px solid #6A1A1A; "
            "color: #FF6B6B; padding: 5px 12px;"
        )
        self._btn_cancel.clicked.connect(self._on_cancel)
        hl.addWidget(self._btn_cancel)

        btn_close = QPushButton("Chiudi")
        btn_close.setFixedWidth(80)
        btn_close.setToolTip("Chiude il dialog — la conversione continua in background")
        btn_close.clicked.connect(self.hide)
        hl.addWidget(btn_close)
        return foot

    # ── Slot pubblici collegati al worker ─────────────────────────────────────
    def on_progress(self, p: ConversionProgress):
        """Chiamato da JobPanel ad ogni progress_update del worker."""
        self._last_pct   = p.percent
        self._last_phase = p.phase

        # aggiorna progress bar
        self._bar.setValue(p.percent)
        self._pct_lbl.setText(f"{p.percent}%")

        # aggiorna fase con colore
        color = _PHASE_COLORS.get(p.phase, "#888")
        label = _PHASE_LABELS.get(p.phase, p.phase)
        self._phase_lbl.setText(label)
        self._phase_lbl.setStyleSheet(f"color: {color}; font-size: 10px;")
        chunk_style = (
            f"QProgressBar::chunk {{ background: {color}; border-radius: 5px; }}"
        )
        self._bar.setStyleSheet(
            "QProgressBar { background: #141414; border: 1px solid #2A2A2A; border-radius: 5px; }"
            + chunk_style
        )

        # appendi riga al log (evita righe vuote consecutive)
        if p.message.strip():
            self._append_log(p.message, p.phase)

        if p.phase in ("done", "error"):
            self._on_finished(p.phase == "done", p.error)

    def on_finished(self, ok: bool):
        """Chiamato da JobPanel al finished del worker (fallback se on_progress non ha già gestito)."""
        if not self._finished:
            self._on_finished(ok, "")

    # ── Logica interna ────────────────────────────────────────────────────────
    def _append_log(self, text: str, phase: str = ""):
        """Appende una riga al log con colore opzionale per fase."""
        color = _PHASE_COLORS.get(phase, "#888") if phase in ("done", "error") else "#888"
        # colora solo le righe di stato finale, il resto rimane grigio
        if phase in ("done", "error"):
            self._log.appendHtml(f'<span style="color:{color};">{text}</span>')
        else:
            self._log.appendPlainText(text)
        # scroll automatico in fondo
        self._log.moveCursor(QTextCursor.MoveOperation.End)

    def _on_finished(self, ok: bool, error: str = ""):
        if self._finished:
            return
        self._finished = True
        self._elapsed_timer.stop()

        if ok:
            elapsed = self._elapsed_str()
            self._phase_lbl.setText("Completato")
            self._phase_lbl.setStyleSheet("color: #4CAF50; font-size: 10px;")
            self._bar.setValue(100)
            self._bar.setStyleSheet(
                "QProgressBar { background: #141414; border: 1px solid #2A2A2A; border-radius: 5px; }"
                "QProgressBar::chunk { background: #4CAF50; border-radius: 5px; }"
            )
            self._pct_lbl.setText("100%")
            self._lbl_status.setText(f"✓ Completato in {elapsed}")
            self._lbl_status.setStyleSheet("color: #4CAF50; font-size: 10px;")
            self._btn_cancel.setVisible(False)
        else:
            self._phase_lbl.setText("Errore")
            self._phase_lbl.setStyleSheet("color: #FF5252; font-size: 10px;")
            self._bar.setStyleSheet(
                "QProgressBar { background: #141414; border: 1px solid #2A2A2A; border-radius: 5px; }"
                "QProgressBar::chunk { background: #FF5252; border-radius: 5px; }"
            )
            self._lbl_status.setText("✗ Conversione fallita")
            self._lbl_status.setStyleSheet("color: #FF5252; font-size: 10px;")
            self._btn_cancel.setVisible(False)
            if error:
                self._append_log(f"\n--- ERRORE ---\n{error}", "error")

    def _on_cancel(self):
        if self._finished:
            return
        self._btn_cancel.setEnabled(False)
        self._btn_cancel.setText("Annullamento…")
        self._lbl_status.setText("Annullamento in corso…")
        self.cancel_requested.emit()

    def _tick_elapsed(self):
        self._lbl_elapsed.setText(self._elapsed_str())

    def _elapsed_str(self) -> str:
        secs = int(time.monotonic() - self._start_time)
        m, s = divmod(secs, 60)
        h, m = divmod(m, 60)
        if h:
            return f"{h:02d}:{m:02d}:{s:02d}"
        return f"{m:02d}:{s:02d}"

    # ── Riapri / porta in primo piano ─────────────────────────────────────────
    def show_and_raise(self):
        """Mostra il dialog e lo porta in primo piano."""
        self.show()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event):
        """Chiude solo il dialog — il job continua."""
        event.accept()   # non usa reject/hide, solo accept (WA_DeleteOnClose=False)
