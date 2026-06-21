"""
Cache Panel — dialog per la gestione dei modelli locali.
Scansiona una cartella scelta dall'utente e mostra stato/azioni per ogni modello trovato.
"""

import subprocess
from pathlib import Path
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QHeaderView, QFileDialog,
    QWidget, QProgressBar, QAbstractItemView, QMessageBox,
    QLineEdit, QFrame
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QTimer
from PyQt6.QtGui import QColor, QFont

from cache_manager import CachedModel, ModelState, Action, scan_cache_dir


# ── Worker scansione ──────────────────────────────────────────────────────────
class ScanWorker(QThread):
    done  = pyqtSignal(list)   # list[CachedModel]
    error = pyqtSignal(str)

    def __init__(self, path: Path):
        super().__init__()
        self._path = path

    def run(self):
        try:
            results = scan_cache_dir(self._path, max_depth=3)
            self.done.emit(results)
        except Exception as e:
            self.error.emit(str(e))


# ── Dialog principale ─────────────────────────────────────────────────────────
class CachePanel(QDialog):
    # emessi verso main_window per azioni che richiedono il sistema Job
    convert_requested   = pyqtSignal(str, str)   # local_path, repo_id (o "")
    test_requested      = pyqtSignal(str, str)   # model_path, repo_id
    download_requested  = pyqtSignal(str, str)   # repo_id, output_dir (resume)

    def __init__(self, hf_token: str = "", last_dir: str = "", parent=None):
        super().__init__(parent)
        self._hf_token  = hf_token
        self._models: list[CachedModel] = []
        self._scan_worker: ScanWorker | None = None

        self.setWindowTitle("Cache Locale — Gestione Modelli")
        self.resize(1020, 620)
        self.setModal(True)
        self.setStyleSheet("QDialog { background: #0D0D0D; }")

        vl = QVBoxLayout(self)
        vl.setContentsMargins(0, 0, 0, 0)
        vl.setSpacing(0)

        vl.addWidget(self._build_header())
        vl.addWidget(self._build_toolbar(last_dir))
        vl.addWidget(self._build_table(), stretch=1)
        vl.addWidget(self._build_footer())

    # ── Header ────────────────────────────────────────────────────────────────
    def _build_header(self) -> QWidget:
        hdr = QWidget()
        hdr.setFixedHeight(44)
        hdr.setStyleSheet("background: #080808; border-bottom: 1px solid #1A1A1A;")
        hl = QHBoxLayout(hdr)
        hl.setContentsMargins(16, 0, 16, 0)
        lbl = QLabel("📁  Cache Locale — Modelli Scaricati e Convertiti")
        lbl.setStyleSheet("color: #5FB3FF; font-size: 12px; font-weight: bold;")
        hl.addWidget(lbl)
        hl.addStretch()
        return hdr

    # ── Toolbar: selezione cartella + scan ────────────────────────────────────
    def _build_toolbar(self, last_dir: str) -> QWidget:
        bar = QWidget()
        bar.setFixedHeight(44)
        bar.setStyleSheet("background: #0A0A0A; border-bottom: 1px solid #1A1A1A;")
        hl = QHBoxLayout(bar)
        hl.setContentsMargins(12, 0, 12, 0)
        hl.setSpacing(8)

        lbl = QLabel("Cartella:")
        lbl.setStyleSheet("color: #555; font-size: 10px;")
        hl.addWidget(lbl)

        self._dir_edit = QLineEdit()
        self._dir_edit.setText(last_dir or str(Path.home()))
        self._dir_edit.setStyleSheet(
            "background:#141414; border:1px solid #2A2A2A; "
            "color:#CCC; padding:3px 8px; font-size: 11px;"
        )
        self._dir_edit.returnPressed.connect(self._do_scan)
        hl.addWidget(self._dir_edit, stretch=1)

        btn_browse = QPushButton("…")
        btn_browse.setFixedWidth(28)
        btn_browse.clicked.connect(self._browse)
        hl.addWidget(btn_browse)

        self._btn_scan = QPushButton("↻  Scansiona")
        self._btn_scan.setObjectName("btn_primary")
        self._btn_scan.setFixedWidth(120)
        self._btn_scan.setStyleSheet(
            "background:#0A2A4A; border:1px solid #1A5A9A; "
            "color:#5FB3FF; font-weight:bold; padding:5px 14px;"
        )
        self._btn_scan.clicked.connect(self._do_scan)
        hl.addWidget(self._btn_scan)

        self._bar = QProgressBar()
        self._bar.setRange(0, 0)
        self._bar.setFixedWidth(80)
        self._bar.setFixedHeight(6)
        self._bar.setTextVisible(False)
        self._bar.setVisible(False)
        self._bar.setStyleSheet(
            "QProgressBar{background:#141414;border:1px solid #2A2A2A;}"
            "QProgressBar::chunk{background:#1A5A9A;}"
        )
        hl.addWidget(self._bar)
        return bar

    # ── Tabella ───────────────────────────────────────────────────────────────
    def _build_table(self) -> QWidget:
        self._table = QTableWidget()
        self._table.setColumnCount(6)
        self._table.setHorizontalHeaderLabels([
            "Modello", "Stato", "Categoria", "Architettura", "Dim (GB)", "Azioni"
        ])
        self._table.setAlternatingRowColors(True)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.setShowGrid(False)
        self._table.setStyleSheet("""
            QTableWidget {
                background: #111; alternate-background-color: #141414;
                border: none; gridline-color: #1E1E1E;
                selection-background-color: #0A2A4A;
            }
            QTableWidget::item { padding: 3px 8px; color: #CCC; }
            QHeaderView::section {
                background: #161616; color: #888; font-size: 10px;
                border: none; border-right: 1px solid #222;
                border-bottom: 1px solid #222; padding: 4px 8px;
                letter-spacing: 0.08em;
            }
        """)
        hh = self._table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed); self._table.setColumnWidth(1, 130)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed); self._table.setColumnWidth(2, 90)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed); self._table.setColumnWidth(3, 200)
        hh.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed); self._table.setColumnWidth(4, 75)
        hh.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed); self._table.setColumnWidth(5, 200)
        self._table.verticalHeader().setDefaultSectionSize(36)
        return self._table

    # ── Footer ────────────────────────────────────────────────────────────────
    def _build_footer(self) -> QWidget:
        foot = QWidget()
        foot.setFixedHeight(36)
        foot.setStyleSheet("background:#080808; border-top:1px solid #1A1A1A;")
        hl = QHBoxLayout(foot)
        hl.setContentsMargins(16, 0, 16, 0)
        self._lbl_status = QLabel("Seleziona una cartella e premi Scansiona")
        self._lbl_status.setStyleSheet("color:#444; font-size:10px;")
        hl.addWidget(self._lbl_status)
        hl.addStretch()
        btn_close = QPushButton("Chiudi")
        btn_close.setFixedWidth(80)
        btn_close.clicked.connect(self.accept)
        hl.addWidget(btn_close)
        return foot

    # ── Logica scansione ──────────────────────────────────────────────────────
    def _browse(self):
        d = QFileDialog.getExistingDirectory(
            self, "Seleziona cartella", self._dir_edit.text()
        )
        if d:
            self._dir_edit.setText(d)

    def _do_scan(self):
        if self._scan_worker and self._scan_worker.isRunning():
            return
        path = Path(self._dir_edit.text().strip())
        if not path.exists():
            self._lbl_status.setText(f"⚠ Cartella non trovata: {path}")
            return

        self._btn_scan.setEnabled(False)
        self._bar.setVisible(True)
        self._lbl_status.setText(f"Scansione in corso: {path}…")
        self._table.setRowCount(0)

        self._scan_worker = ScanWorker(path)
        self._scan_worker.done.connect(self._on_scan_done)
        self._scan_worker.error.connect(self._on_scan_error)
        self._scan_worker.start()

    def _on_scan_done(self, models: list[CachedModel]):
        self._models = models
        self._bar.setVisible(False)
        self._btn_scan.setEnabled(True)
        self._populate_table(models)
        tot_gb = sum(m.size_gb for m in models)
        self._lbl_status.setText(
            f"{len(models)} modelli trovati  ·  {tot_gb:.1f} GB totali"
        )

    def _on_scan_error(self, msg: str):
        self._bar.setVisible(False)
        self._btn_scan.setEnabled(True)
        self._lbl_status.setText(f"⚠ Errore scansione: {msg}")

    # ── Popola tabella ────────────────────────────────────────────────────────
    def _populate_table(self, models: list[CachedModel]):
        self._table.setRowCount(0)
        _CAT_LABELS = {
            "llm_chat": "LLM Chat", "vlm": "VLM", "stt": "STT",
            "embedding": "Embedding", "diffusion": "Diffusion", "unknown": "—",
        }
        for row, m in enumerate(models):
            self._table.insertRow(row)

            # nome modello
            name_item = QTableWidgetItem(m.display_name)
            name_item.setToolTip(str(m.path))
            if m.issues:
                name_item.setForeground(QColor("#FF9800"))
            self._table.setItem(row, 0, name_item)

            # stato con colore
            state_item = QTableWidgetItem(m.state_label)
            state_item.setForeground(QColor(m.state_color))
            if m.issues:
                state_item.setToolTip("\n".join(m.issues))
            self._table.setItem(row, 1, state_item)

            # categoria
            cat_item = QTableWidgetItem(_CAT_LABELS.get(m.category, m.category))
            cat_item.setForeground(QColor("#888"))
            self._table.setItem(row, 2, cat_item)

            # architettura
            arch_item = QTableWidgetItem(m.architecture or "—")
            arch_item.setForeground(QColor("#555"))
            self._table.setItem(row, 3, arch_item)

            # dimensione
            size_item = QTableWidgetItem(f"{m.size_gb:.2f}")
            size_item.setForeground(QColor("#5FB3FF"))
            size_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter)
            self._table.setItem(row, 4, size_item)

            # bottoni azioni
            self._table.setCellWidget(row, 5, self._build_action_buttons(m))

    def _build_action_buttons(self, m: CachedModel) -> QWidget:
        w = QWidget()
        w.setStyleSheet("background: transparent;")
        hl = QHBoxLayout(w)
        hl.setContentsMargins(4, 2, 4, 2)
        hl.setSpacing(4)

        _BTN_STYLES = {
            Action.TEST_INFERENCE:  ("⚡ Test",    "#0A1A0A", "#1A3A1A", "#4CAF50"),
            Action.CONVERT_LOCAL:   ("⟳ Converti", "#0A1A2A", "#1A3A5A", "#5FB3FF"),
            Action.RESUME_DOWNLOAD: ("↓ Resume",   "#1A1200", "#3A2A00", "#FF9800"),
            Action.OPEN_FOLDER:     ("📁 Apri",    "#111",    "#222",    "#888"),
            Action.DELETE:          ("✕ Elimina",  "#1A0A0A", "#3A1A1A", "#FF5252"),
        }

        for action in m.available_actions:
            label, bg, border, color = _BTN_STYLES[action]
            btn = QPushButton(label)
            btn.setFixedHeight(22)
            btn.setStyleSheet(
                f"background:{bg}; border:1px solid {border}; "
                f"color:{color}; font-size:9px; padding:2px 6px;"
            )
            btn.clicked.connect(lambda checked, a=action, model=m: self._on_action(a, model))
            hl.addWidget(btn)

        hl.addStretch()
        return w

    # ── Gestione azioni ───────────────────────────────────────────────────────
    def _on_action(self, action: Action, m: CachedModel):
        if action == Action.TEST_INFERENCE:
            repo_id = m.repo_id or m.display_name
            self.test_requested.emit(str(m.path), repo_id)
            self.accept()

        elif action == Action.CONVERT_LOCAL:
            # converti da path locale: main_window aprirà il detail panel
            # con --model /path/locale nel CLI invece di repo_id HF
            repo_id = m.repo_id or ""
            self.convert_requested.emit(str(m.path), repo_id)
            self.accept()

        elif action == Action.RESUME_DOWNLOAD:
            if not m.repo_id:
                QMessageBox.warning(
                    self, "repo_id mancante",
                    "Impossibile fare resume: repo_id non trovato nel config.json.\n"
                    "Specifica manualmente il repo e riscarica dalla schermata principale."
                )
                return
            # estrai solo l'org/nome (scarta path assoluti di cache)
            repo_id = m.repo_id
            if repo_id.startswith("/"):
                QMessageBox.warning(
                    self, "repo_id non valido",
                    f"Il repo_id rilevato è un path locale:\n{repo_id}\n\n"
                    "Impossibile fare resume automatico. Riscarica manualmente."
                )
                return
            self.download_requested.emit(repo_id, str(m.path))
            self.accept()

        elif action == Action.OPEN_FOLDER:
            import subprocess as sp
            sp.Popen(["xdg-open", str(m.path)])

        elif action == Action.DELETE:
            reply = QMessageBox.question(
                self, "Conferma eliminazione",
                f"Eliminare definitivamente:\n{m.path}\n\n"
                f"({m.size_gb:.2f} GB)",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply == QMessageBox.StandardButton.Yes:
                self._delete_model(m)

    def _delete_model(self, m: CachedModel):
        import shutil
        try:
            shutil.rmtree(m.path)
            # rimuovi riga dalla tabella
            for row in range(self._table.rowCount()):
                item = self._table.item(row, 0)
                if item and item.toolTip() == str(m.path):
                    self._table.removeRow(row)
                    break
            remaining = self._table.rowCount()
            tot_gb = sum(mod.size_gb for mod in self._models if mod.path != m.path)
            self._lbl_status.setText(
                f"{remaining} modelli  ·  {tot_gb:.1f} GB totali  "
                f"(eliminato: {m.display_name})"
            )
            self._models = [mod for mod in self._models if mod.path != m.path]
        except Exception as e:
            QMessageBox.critical(self, "Errore eliminazione", str(e))

    def get_scan_dir(self) -> str:
        """Ritorna la cartella correntemente visualizzata (per persistenza in settings)."""
        return self._dir_edit.text().strip()
