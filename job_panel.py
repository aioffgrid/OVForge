"""
Job Panel — striscia inferiore con job queue.
Ogni job ha: nome, progress bar, fase, pulsante cancel.
"""

import uuid
from pathlib import Path
from typing import Optional, Callable
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QProgressBar, QScrollArea, QFrame, QSizePolicy
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal

from conversion_engine import (
    ConversionJob, ConversionProgress,
    run_conversion, run_download
)


# ── Worker threads ─────────────────────────────────────────────────────────────
class ConversionWorker(QThread):
    progress_update = pyqtSignal(ConversionProgress)
    finished        = pyqtSignal(bool)

    def __init__(self, job: ConversionJob):
        super().__init__()
        self._job       = job
        self._cancelled = False

    def cancel(self): self._cancelled = True

    def run(self):
        ok = run_conversion(
            self._job,
            progress_cb     = lambda p: self.progress_update.emit(p),
            cancelled_flag  = lambda: self._cancelled
        )
        self.finished.emit(ok)


class DownloadWorker(QThread):
    progress_update = pyqtSignal(int, int, str)  # downloaded, total, filename
    finished        = pyqtSignal(bool)

    def __init__(self, repo_id: str, output_dir: Path, token: Optional[str]):
        super().__init__()
        self._repo_id   = repo_id
        self._output    = output_dir
        self._token     = token
        self._cancelled = False

    def cancel(self): self._cancelled = True

    def run(self):
        ok = run_download(
            self._repo_id, self._output, self._token,
            progress_cb    = lambda d, t, f: self.progress_update.emit(d, t, f),
            cancelled_flag = lambda: self._cancelled
        )
        self.finished.emit(ok)


# ── Singola riga job ──────────────────────────────────────────────────────────
_PHASE_LABELS = {
    "loading":    "Caricamento",
    "exporting":  "Esportazione",
    "quantizing": "Quantizzazione",
    "saving":     "Salvataggio",
    "done":       "Completato",
    "error":      "Errore",
    "download":   "Download",
}

class JobRow(QWidget):
    cancelled    = pyqtSignal(str)        # job_id
    test_request = pyqtSignal(str, str)   # output_dir, repo_id

    def __init__(self, job_id: str, title: str, repo_id: str = "",
                 output_dir: str = ""):
        super().__init__()
        self._job_id    = job_id
        self._repo_id   = repo_id
        self._output_dir = output_dir
        self._finished  = False

        self.setFixedHeight(54)
        self.setStyleSheet(
            "background: #0D0D0D; border-top: 1px solid #1A1A1A;"
        )

        hl = QHBoxLayout(self)
        hl.setContentsMargins(12, 4, 12, 4)
        hl.setSpacing(10)

        # colonna sinistra: titolo + fase
        info_col = QVBoxLayout()
        info_col.setSpacing(2)
        self._lbl_title = QLabel(title)
        self._lbl_title.setStyleSheet("color: #CCC; font-size: 11px;")
        self._lbl_title.setMaximumWidth(300)
        self._lbl_title.setWordWrap(False)
        # truncate con elipsis
        self._lbl_phase = QLabel("In coda…")
        self._lbl_phase.setStyleSheet("color: #555; font-size: 9px;")
        info_col.addWidget(self._lbl_title)
        info_col.addWidget(self._lbl_phase)
        hl.addLayout(info_col)

        # progress bar
        self._bar = QProgressBar()
        self._bar.setRange(0, 100)
        self._bar.setValue(0)
        self._bar.setFixedHeight(6)
        self._bar.setTextVisible(False)
        hl.addWidget(self._bar, stretch=1)

        # pct label
        self._lbl_pct = QLabel("0%")
        self._lbl_pct.setFixedWidth(36)
        self._lbl_pct.setStyleSheet("color: #555; font-size: 10px;")
        self._lbl_pct.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        hl.addWidget(self._lbl_pct)

        # cancel / close / test
        self._btn_action = QPushButton("✕")
        self._btn_action.setFixedSize(24, 24)
        self._btn_action.setToolTip("Annulla")
        self._btn_action.clicked.connect(self._on_cancel)
        hl.addWidget(self._btn_action)

        self._btn_test = QPushButton("⚡")
        self._btn_test.setFixedSize(24, 24)
        self._btn_test.setToolTip("Test Inferenza")
        self._btn_test.setVisible(False)
        self._btn_test.setStyleSheet(
            "background:#0A1A0A; border:1px solid #1A3A1A; color:#4CAF50;"
        )
        self._btn_test.clicked.connect(
            lambda: self.test_request.emit(self._output_dir, self._repo_id)
        )
        hl.addWidget(self._btn_test)

    def update_progress(self, pct: int, phase: str, msg: str):
        self._bar.setValue(pct)
        self._lbl_pct.setText(f"{pct}%")
        phase_lbl = _PHASE_LABELS.get(phase, phase)
        self._lbl_phase.setText(f"{phase_lbl}: {msg[:80]}")
        if phase == "done":
            self._bar.setStyleSheet("QProgressBar::chunk { background: #4CAF50; }")
            self._lbl_phase.setStyleSheet("color: #4CAF50; font-size: 9px;")
            self._btn_action.setToolTip("Chiudi")
            # mostra bottone test solo per conversioni (hanno output_dir)
            if self._output_dir:
                self._btn_test.setVisible(True)
            self._finished = True
        elif phase == "error":
            self._bar.setObjectName("bar_error")
            self._bar.setStyleSheet("QProgressBar::chunk { background: #FF5252; }")
            self._lbl_phase.setStyleSheet("color: #FF5252; font-size: 9px;")
            self._btn_action.setToolTip("Chiudi")
            self._finished = True

    def _on_cancel(self):
        if self._finished:
            self.setVisible(False)
        else:
            self.cancelled.emit(self._job_id)
            self.update_progress(0, "error", "Annullato")


# ── Job Panel container ───────────────────────────────────────────────────────
class JobPanel(QWidget):
    test_requested = pyqtSignal(str, str)   # output_dir, repo_id → main_window apre il dialog

    def __init__(self):
        super().__init__()
        self._workers: dict = {}   # job_id → (worker, row)

        self.setMaximumHeight(200)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        root_vl = QVBoxLayout(self)
        root_vl.setContentsMargins(0, 0, 0, 0)
        root_vl.setSpacing(0)

        # header toggle
        hdr = QWidget()
        hdr.setFixedHeight(24)
        hdr.setStyleSheet("background: #080808; border-top: 1px solid #1A1A1A;")
        hdr_hl = QHBoxLayout(hdr)
        hdr_hl.setContentsMargins(12, 0, 12, 0)
        self._lbl_hdr = QLabel("JOB ATTIVI")
        self._lbl_hdr.setStyleSheet("color: #333; font-size: 9px; letter-spacing: 0.12em;")
        hdr_hl.addWidget(self._lbl_hdr)
        hdr_hl.addStretch()
        root_vl.addWidget(hdr)

        # scroll area per job rows
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet("QScrollArea { border: none; background: #0D0D0D; }")
        self._scroll.setVisible(False)

        self._jobs_widget = QWidget()
        self._jobs_vl = QVBoxLayout(self._jobs_widget)
        self._jobs_vl.setContentsMargins(0, 0, 0, 0)
        self._jobs_vl.setSpacing(0)
        self._jobs_vl.addStretch()

        self._scroll.setWidget(self._jobs_widget)
        root_vl.addWidget(self._scroll)

    def add_conversion_job(self, job: ConversionJob):
        row = JobRow(job.job_id, f"⟳ {job.repo_id.split('/')[-1]}",
                     repo_id=job.repo_id, output_dir=str(job.output_dir))
        self._add_row(job.job_id, row)

        worker = ConversionWorker(job)
        worker.progress_update.connect(
            lambda p, r=row: r.update_progress(p.percent, p.phase, p.message)
        )
        worker.finished.connect(
            lambda ok, jid=job.job_id: self._on_job_done(jid, ok)
        )
        row.cancelled.connect(lambda jid: self._cancel_job(jid))
        row.test_request.connect(self._on_test_request)

        self._workers[job.job_id] = (worker, row)
        worker.start()
        self._update_header()

    def add_download_job(self, repo_id: str, output_dir: Path, token: str | None):
        job_id = str(uuid.uuid4())[:8]
        row = JobRow(job_id, f"⬇ {repo_id.split('/')[-1]}",
                     repo_id=repo_id, output_dir="")  # no test per download IR
        self._add_row(job_id, row)

        worker = DownloadWorker(repo_id, output_dir, token)
        worker.progress_update.connect(
            lambda d, t, f, r=row: r.update_progress(
                int(d / t * 100) if t > 0 else 0, "download", f
            )
        )
        worker.finished.connect(
            lambda ok, jid=job_id: self._on_job_done(jid, ok)
        )
        row.cancelled.connect(lambda jid: self._cancel_job(jid))

        self._workers[job_id] = (worker, row)
        worker.start()
        self._update_header()

    def _add_row(self, job_id: str, row: JobRow):
        # inserisce prima dello stretch
        insert_pos = max(0, self._jobs_vl.count() - 1)
        self._jobs_vl.insertWidget(insert_pos, row)
        self._scroll.setVisible(True)
        active = sum(1 for jid, (w, _) in self._workers.items() if w.isRunning())
        self.setMaximumHeight(min(200, 24 + (active + 1) * 56))

    def _cancel_job(self, job_id: str):
        if job_id in self._workers:
            worker, _ = self._workers[job_id]
            worker.cancel()

    def _on_job_done(self, job_id: str, ok: bool):
        self._update_header()

    def _on_test_request(self, output_dir: str, repo_id: str):
        self.test_requested.emit(output_dir, repo_id)

    def _update_header(self):
        active = sum(1 for _, (w, _) in self._workers.items() if w.isRunning())
        if active:
            self._lbl_hdr.setText(f"JOB ATTIVI — {active} in corso")
            self._lbl_hdr.setStyleSheet("color: #5FB3FF; font-size: 9px; letter-spacing: 0.12em;")
        else:
            self._lbl_hdr.setText("JOB ATTIVI")
            self._lbl_hdr.setStyleSheet("color: #333; font-size: 9px; letter-spacing: 0.12em;")
