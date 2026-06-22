"""
Job Panel — striscia inferiore con job queue.
Ogni job ha: nome, progress bar compatta, fase, pulsanti cancel/log/test.

Conversioni: aprono automaticamente ConversionLogDialog (non modale).
             Il bottone 📋 lo riapre se chiuso.
Download: solo riga compatta (nessun log dialog).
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
    run_conversion, run_download, _cleanup_partial_output
)
from conversion_log_dialog import ConversionLogDialog
from conversion_failure_dialog import ConversionFailureDialog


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
                 output_dir: str = "", is_conversion: bool = False):
        super().__init__()
        self._job_id     = job_id
        self._repo_id    = repo_id
        self._output_dir = output_dir
        self._finished   = False
        self._log_dialog: Optional[ConversionLogDialog] = None  # solo per conversioni

        self.setFixedHeight(54)
        self.setStyleSheet("background: #0D0D0D; border-top: 1px solid #1A1A1A;")

        hl = QHBoxLayout(self)
        hl.setContentsMargins(12, 4, 12, 4)
        hl.setSpacing(8)

        # colonna sinistra: titolo + fase
        info_col = QVBoxLayout()
        info_col.setSpacing(2)
        self._lbl_title = QLabel(title)
        self._lbl_title.setStyleSheet("color: #CCC; font-size: 11px;")
        self._lbl_title.setMaximumWidth(280)
        self._lbl_phase = QLabel("In coda…")
        self._lbl_phase.setStyleSheet("color: #555; font-size: 9px;")
        info_col.addWidget(self._lbl_title)
        info_col.addWidget(self._lbl_phase)
        hl.addLayout(info_col)

        # progress bar compatta
        self._bar = QProgressBar()
        self._bar.setRange(0, 100)
        self._bar.setValue(0)
        self._bar.setFixedHeight(6)
        self._bar.setTextVisible(False)
        hl.addWidget(self._bar, stretch=1)

        # percentuale
        self._lbl_pct = QLabel("0%")
        self._lbl_pct.setFixedWidth(34)
        self._lbl_pct.setStyleSheet("color: #555; font-size: 10px;")
        self._lbl_pct.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        hl.addWidget(self._lbl_pct)

        # bottone log — solo per conversioni
        self._btn_log = QPushButton("📋")
        self._btn_log.setFixedSize(24, 24)
        self._btn_log.setToolTip("Apri log conversione")
        self._btn_log.setVisible(is_conversion)
        self._btn_log.setStyleSheet(
            "background:#0A1520; border:1px solid #1A3A5A; color:#5FB3FF;"
        )
        self._btn_log.clicked.connect(self._on_open_log)
        hl.addWidget(self._btn_log)

        # cancel / close
        self._btn_action = QPushButton("✕")
        self._btn_action.setFixedSize(24, 24)
        self._btn_action.setToolTip("Annulla")
        self._btn_action.clicked.connect(self._on_cancel)
        hl.addWidget(self._btn_action)

        # test inferenza (appare a completamento conversione)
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

    def set_log_dialog(self, dialog: ConversionLogDialog):
        """Collega il dialog di log a questa riga."""
        self._log_dialog = dialog

    def update_progress(self, pct: int, phase: str, msg: str):
        self._bar.setValue(pct)
        self._lbl_pct.setText(f"{pct}%")
        phase_lbl = _PHASE_LABELS.get(phase, phase)
        # messaggio breve nella riga — dettaglio nel dialog
        short_msg = msg[:60] + "…" if len(msg) > 60 else msg
        self._lbl_phase.setText(f"{phase_lbl}: {short_msg}")

        if phase == "done":
            self._bar.setStyleSheet("QProgressBar::chunk { background: #4CAF50; }")
            self._lbl_phase.setStyleSheet("color: #4CAF50; font-size: 9px;")
            self._btn_action.setToolTip("Chiudi")
            if self._output_dir:
                self._btn_test.setVisible(True)
            self._finished = True
        elif phase == "error":
            self._bar.setStyleSheet("QProgressBar::chunk { background: #FF5252; }")
            self._lbl_phase.setStyleSheet("color: #FF5252; font-size: 9px;")
            self._btn_action.setToolTip("Chiudi")
            self._finished = True

    def _on_open_log(self):
        if self._log_dialog:
            self._log_dialog.show_and_raise()

    def _on_cancel(self):
        if self._finished:
            if self._log_dialog:
                self._log_dialog.close()
            self.setVisible(False)
        else:
            self.cancelled.emit(self._job_id)
            self.update_progress(0, "error", "Annullato")


# ── Job Panel container ───────────────────────────────────────────────────────
class JobPanel(QWidget):
    test_requested           = pyqtSignal(str, str)   # output_dir, repo_id → main_window apre il dialog
    conversion_active_changed = pyqtSignal(bool)       # True=conversione attiva, False=libero

    def __init__(self):
        super().__init__()
        # conversioni: job_id → (worker, row, log_dlg, job)
        # download:    job_id → (worker, row)
        self._workers: dict = {}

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
        model_name = job.repo_id.split("||")[0].split("/")[-1]

        # ── crea la riga compatta nel job panel ───────────────────────────────
        row = JobRow(
            job.job_id, f"⟳ {model_name}",
            repo_id    = job.repo_id,
            output_dir = str(job.output_dir),
            is_conversion = True,
        )
        self._add_row(job.job_id, row)

        # ── crea il dialog di log (non modale, parent=None per essere indipendente) ──
        log_dlg = ConversionLogDialog(
            job_id     = job.job_id,
            title      = model_name,
            output_dir = str(job.output_dir),
            parent     = None,
        )
        row.set_log_dialog(log_dlg)

        # ── worker ───────────────────────────────────────────────────────────
        worker = ConversionWorker(job)

        # progress → riga compatta (fase + %) + dialog (log completo)
        def _on_progress(p: ConversionProgress, r=row, d=log_dlg):
            r.update_progress(p.percent, p.phase, p.message)
            d.on_progress(p)

        worker.progress_update.connect(_on_progress)
        worker.finished.connect(log_dlg.on_finished)
        worker.finished.connect(
            lambda ok, jid=job.job_id: self._on_job_done(jid, ok)
        )
        row.cancelled.connect(lambda jid: self._cancel_job(jid))
        # annulla dal dialog → stesso meccanismo del ✕ nella riga
        log_dlg.cancel_requested.connect(lambda jid=job.job_id: self._cancel_job(jid))
        row.test_request.connect(self._on_test_request)

        self._workers[job.job_id] = (worker, row, log_dlg, job)   # 4-tuple: include job per retry
        worker.start()
        self._update_header()
        self.conversion_active_changed.emit(True)

        # apri il dialog automaticamente
        log_dlg.show_and_raise()

    def add_download_job(self, repo_id: str, output_dir: Path, token: str | None):
        job_id = str(uuid.uuid4())[:8]
        row = JobRow(job_id, f"⬇ {repo_id.split('/')[-1]}",
                     repo_id=repo_id, output_dir="",
                     is_conversion=False)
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

        self._workers[job_id] = (worker, row)   # download: solo coppia
        worker.start()
        self._update_header()

    def _add_row(self, job_id: str, row: JobRow):
        insert_pos = max(0, self._jobs_vl.count() - 1)
        self._jobs_vl.insertWidget(insert_pos, row)
        self._scroll.setVisible(True)
        active = sum(1 for entry in self._workers.values() if entry[0].isRunning())
        self.setMaximumHeight(min(200, 24 + (active + 1) * 56))

    def _cancel_job(self, job_id: str):
        if job_id in self._workers:
            self._workers[job_id][0].cancel()

    def _on_job_done(self, job_id: str, ok: bool):
        self._update_header()

        if ok:
            # conversione riuscita → sblocca controlli
            self.conversion_active_changed.emit(False)
            return

        # fallita: è un job di conversione (4-tuple) o download (2-tuple)?
        entry = self._workers.get(job_id)
        if not entry or len(entry) < 4:
            # download fallito — nessun dialog speciale
            self.conversion_active_changed.emit(False)
            return

        _, row, log_dlg, job = entry

        # trova percentuale raggiunta dall'ultimo stato del log dialog
        reached_pct = log_dlg._last_pct

        model_name = job.repo_id.split("||")[0].split("/")[-1]
        dlg = ConversionFailureDialog(
            model_name  = model_name,
            reached_pct = reached_pct,
            parent      = None,   # non modale rispetto alla finestra principale — è già setModal(True)
        )

        def _do_retry():
            # cleanup output parziale
            removed, n = _cleanup_partial_output(job.output_dir)
            if removed:
                log_dlg._append_log(
                    f"⚠ Output parziale rimosso: {job.output_dir} ({n} file)",
                    "error"
                )
            # ricrea il worker con lo stesso job e rewira tutti i signal
            new_worker = ConversionWorker(job)

            def _on_progress(p: ConversionProgress, r=row, d=log_dlg):
                r.update_progress(p.percent, p.phase, p.message)
                d.on_progress(p)

            new_worker.progress_update.connect(_on_progress)
            new_worker.finished.connect(log_dlg.on_finished)
            new_worker.finished.connect(
                lambda ok2, jid=job_id: self._on_job_done(jid, ok2)
            )
            # aggiorna entry con nuovo worker, mantieni log_dlg e job
            self._workers[job_id] = (new_worker, row, log_dlg, job)
            # reset visivo della row e del log dialog
            row.update_progress(0, "loading", "Nuovo tentativo…")
            row._finished = False
            row._btn_action.setToolTip("Annulla")
            row._btn_test.setVisible(False)
            log_dlg._finished = False
            log_dlg._elapsed_timer.start()
            log_dlg._start_time = __import__("time").monotonic()
            log_dlg._btn_cancel.setVisible(True)
            log_dlg._btn_cancel.setEnabled(True)
            log_dlg._btn_cancel.setText("■  Annulla")
            log_dlg._lbl_status.setText("In corso…")
            log_dlg._lbl_status.setStyleSheet("color: #444; font-size: 10px;")
            log_dlg._append_log("─── Nuovo tentativo ───", "")
            log_dlg.show_and_raise()
            new_worker.start()
            self._update_header()

        def _do_cancel():
            removed, n = _cleanup_partial_output(job.output_dir)
            if removed:
                log_dlg._append_log(
                    f"⚠ Output parziale rimosso: {job.output_dir} ({n} file)",
                    "error"
                )
            self.conversion_active_changed.emit(False)

        dlg.retry_requested.connect(_do_retry)
        dlg.cancel_requested.connect(_do_cancel)
        dlg.exec()   # bloccante — modale

    def _on_test_request(self, output_dir: str, repo_id: str):
        self.test_requested.emit(output_dir, repo_id)

    def _update_header(self):
        active = sum(1 for entry in self._workers.values() if entry[0].isRunning())
        if active:
            self._lbl_hdr.setText(f"JOB ATTIVI — {active} in corso")
            self._lbl_hdr.setStyleSheet("color: #5FB3FF; font-size: 9px; letter-spacing: 0.12em;")
        else:
            self._lbl_hdr.setText("JOB ATTIVI")
            self._lbl_hdr.setStyleSheet("color: #333; font-size: 9px; letter-spacing: 0.12em;")
