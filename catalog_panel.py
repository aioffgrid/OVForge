"""
Catalog Panel — tabella principale modelli.
QAbstractTableModel virtuale: regge 500+ righe senza stress.
Supporta: doppio click → README viewer, tasto dx → context menu.
"""

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QTableView, QHeaderView,
    QLabel, QHBoxLayout, QAbstractItemView, QMenu
)
from PyQt6.QtCore import (
    Qt, pyqtSignal, QAbstractTableModel, QModelIndex,
    QSortFilterProxyModel, QPoint
)
from PyQt6.QtGui import QColor, QFont, QAction

from hf_client import ModelEntry

# ── Colonne ────────────────────────────────────────────────────────────────────
COLS = [
    ("Modello",      "model_name",      300),
    ("Tipo",         "is_converted",    80),
    ("Categoria",    "category",        110),
    ("Formato",      "quant_format",    70),
    ("Param (B)",    "param_billions",  80),
    ("Dim (GB)",     "size_gb",         75),
    ("❤",            "likes",           55),
    ("⬇",            "downloads",       65),
]

# colori per tipo
_COL_CONVERTED = QColor("#4CAF50")
_COL_RAW       = QColor("#FF9800")
_COL_NA        = QColor("#555")

_CATEGORY_LABELS = {
    "llm_chat":  "LLM Chat",
    "embedding": "Embedding",
    "stt":       "STT",
    "vlm":       "VLM",
    "diffusion": "Diffusion",
}

_QUANT_COLORS = {
    "fp32":        QColor("#888"),
    "fp16":        QColor("#AAA"),
    "int8":        QColor("#5FB3FF"),
    "int4":        QColor("#4CAF50"),
    "onnx":        QColor("#FF9800"),
    "safetensors": QColor("#FF9800"),
    "pytorch":     QColor("#FF9800"),
    "raw":         QColor("#555"),
}


class CatalogModel(QAbstractTableModel):
    def __init__(self):
        super().__init__()
        self._entries: list[ModelEntry] = []
        self._sort_col: int = 6          # default: likes
        self._sort_asc: bool = False     # default: discendente

    def load(self, entries: list[ModelEntry]):
        self.beginResetModel()
        self._entries = list(entries)
        self.endResetModel()
        # riapplica sort corrente dopo ogni load
        self._do_sort()

    def update_size(self, repo_id: str, gb: float):
        for i, e in enumerate(self._entries):
            if e.repo_id == repo_id:
                e.size_gb = gb
                idx = self.index(i, 5)
                self.dataChanged.emit(idx, idx)
                break

    def rowCount(self, parent=QModelIndex()):    return len(self._entries)
    def columnCount(self, parent=QModelIndex()): return len(COLS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return COLS[section][0]
        return None

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder):
        """Chiamato dalla QTableView al click sull'header."""
        self._sort_col = column
        self._sort_asc = (order == Qt.SortOrder.AscendingOrder)
        self.layoutAboutToBeChanged.emit()
        self._do_sort()
        self.layoutChanged.emit()

    def _sort_key(self, e: ModelEntry, col: int):
        """
        Chiave di sort per colonna. I valori sentinella (-1.0) vanno sempre
        in fondo, indipendentemente dalla direzione di sort.
        Ritorna (is_sentinel, sort_value) — il sort primario su is_sentinel
        garantisce che i sentinel finiscano sempre ultimi.
        """
        attr = COLS[col][1]
        if attr == "model_name":
            return (0, e.repo_id.lower())
        if attr == "is_converted":
            return (0, 0 if e.is_converted else 1)
        if attr == "category":
            return (0, e.category)
        if attr == "quant_format":
            return (0, e.quant_format)
        if attr == "param_billions":
            v = e.param_billions
            return (1, 0.0) if v < 0 else (0, v)
        if attr == "size_gb":
            v = e.size_gb
            return (1, 0.0) if v < 0 else (0, v)
        if attr == "likes":
            return (0, e.likes)
        if attr == "downloads":
            return (0, e.downloads)
        return (0, str(getattr(e, attr, "")))

    def _do_sort(self):
        """Esegue il sort in-place sugli entries."""
        col = self._sort_col
        asc = self._sort_asc
        # i sentinel (is_sentinel=1) vanno sempre in fondo:
        # in ASC:  sort normale su (sentinel, val)
        # in DESC: invertiamo solo il val, non il sentinel
        self._entries.sort(
            key=lambda e: (self._sort_key(e, col)[0],
                           self._sort_key(e, col)[1] if asc
                           else self._negate(self._sort_key(e, col)[1])),
        )

    @staticmethod
    def _negate(v):
        """Inverte il valore per il sort discendente senza toccare i sentinel."""
        if isinstance(v, (int, float)):
            return -v
        if isinstance(v, str):
            # inverti stringa: usa il complemento dei codepoint
            return tuple(-ord(c) for c in v)
        return v

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        e = self._entries[index.row()]
        col = index.column()
        attr = COLS[col][1]

        if role == Qt.ItemDataRole.DisplayRole:
            return self._display(e, col, attr)
        if role == Qt.ItemDataRole.ForegroundRole:
            return self._foreground(e, col, attr)
        if role == Qt.ItemDataRole.UserRole:
            return e.repo_id
        if role == Qt.ItemDataRole.TextAlignmentRole:
            if col in (4, 5, 6, 7):
                return Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter
        return None

    def _display(self, e: ModelEntry, col: int, attr: str) -> str:
        if attr == "is_converted":
            return "IR ✓" if e.is_converted else "RAW"
        if attr == "category":
            return _CATEGORY_LABELS.get(e.category, e.category)
        if attr == "quant_format":
            labels = {
                "safetensors": "SF",
                "pytorch":     "PT",
                "onnx":        "ONNX",
                "raw":         "—",
            }
            return labels.get(e.quant_format, e.quant_format.upper())
        if attr == "param_billions":
            v = e.param_billions
            if v < 0: return "?"          # -1.0 = sconosciuto
            if v < 1.0: return f"{v*1000:.0f}M"   # es. 0.35 → "350M"
            return f"{v:.1f}B"
        if attr == "size_gb":
            if e.size_gb < 0: return "…"
            return f"{e.size_gb:.1f}"
        if attr == "likes":
            return f"{e.likes:,}" if e.likes else "0"
        if attr == "downloads":
            if e.downloads >= 1000:
                return f"{e.downloads/1000:.1f}k"
            return str(e.downloads)
        if attr == "model_name":
            # mostra "autor/nome" abbreviato
            return e.repo_id if not e.is_converted else e.model_name
        return str(getattr(e, attr, ""))

    def _foreground(self, e: ModelEntry, col: int, attr: str):
        if attr == "is_converted":
            return _COL_CONVERTED if e.is_converted else _COL_RAW
        if attr == "quant_format":
            return _QUANT_COLORS.get(e.quant_format, _COL_NA)
        if attr == "size_gb" and e.size_gb < 0:
            return _COL_NA
        return None

    def entry_at(self, row: int) -> ModelEntry | None:
        if 0 <= row < len(self._entries):
            return self._entries[row]
        return None


# ── QTableView con doppio click e context menu ────────────────────────────────
class CatalogTableView(QTableView):
    """
    Estende QTableView con:
    - doppio click → apre README viewer
    - tasto dx → context menu contestuale
    """
    readme_requested    = pyqtSignal(str)   # repo_id
    selection_requested = pyqtSignal(str)   # repo_id (da context menu "Seleziona")

    def __init__(self, catalog_model: CatalogModel, parent=None):
        super().__init__(parent)
        self._catalog_model = catalog_model

    def mouseDoubleClickEvent(self, event):
        idx = self.indexAt(event.pos())
        if idx.isValid():
            repo_id = self._catalog_model.data(idx, Qt.ItemDataRole.UserRole)
            if repo_id:
                self.readme_requested.emit(repo_id)
        # non chiamare super() — evita che il doppio click selezioni due volte

    def contextMenuEvent(self, event: any):
        idx = self.indexAt(event.pos())
        if not idx.isValid():
            return
        repo_id = self._catalog_model.data(idx, Qt.ItemDataRole.UserRole)
        entry   = self._catalog_model.entry_at(idx.row())
        if not repo_id or not entry:
            return

        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu {
                background: #141414;
                border: 1px solid #2A2A2A;
                color: #CCC;
                font-size: 11px;
                padding: 4px 0;
            }
            QMenu::item { padding: 6px 20px 6px 12px; }
            QMenu::item:selected { background: #0A2A4A; color: #5FB3FF; }
            QMenu::separator { height: 1px; background: #1E1E1E; margin: 3px 0; }
        """)

        act_readme = QAction("📄  Apri Model Card", self)
        act_readme.triggered.connect(lambda: self.readme_requested.emit(repo_id))
        menu.addAction(act_readme)

        menu.addSeparator()

        act_hf = QAction("🌐  Apri su HuggingFace", self)
        hf_url = f"https://huggingface.co/{repo_id}"
        act_hf.triggered.connect(lambda: self._open_url(hf_url))
        menu.addAction(act_hf)

        act_copy = QAction("📋  Copia repo ID", self)
        act_copy.triggered.connect(lambda: self._copy_to_clipboard(repo_id))
        menu.addAction(act_copy)

        if entry.is_converted:
            menu.addSeparator()
            act_dl = QAction("⬇  Scarica modello IR", self)
            act_dl.triggered.connect(lambda: self.selection_requested.emit(repo_id))
            menu.addAction(act_dl)
        else:
            menu.addSeparator()
            act_cv = QAction("⟳  Converti per OpenVINO", self)
            act_cv.triggered.connect(lambda: self.selection_requested.emit(repo_id))
            menu.addAction(act_cv)

        menu.exec(event.globalPos())

    @staticmethod
    def _open_url(url: str):
        from PyQt6.QtGui import QDesktopServices
        from PyQt6.QtCore import QUrl
        QDesktopServices.openUrl(QUrl(url))

    @staticmethod
    def _copy_to_clipboard(text: str):
        from PyQt6.QtWidgets import QApplication
        QApplication.clipboard().setText(text)


class CatalogPanel(QWidget):
    model_selected        = pyqtSignal(str)   # repo_id — click singolo
    model_readme_requested = pyqtSignal(str)  # repo_id — doppio click o ctx menu

    def __init__(self):
        super().__init__()
        self._model = CatalogModel()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # info bar
        self._info_bar = self._build_info_bar()
        layout.addWidget(self._info_bar)

        # table — sottoclasse con doppio click e context menu
        self._table = CatalogTableView(self._model)
        self._table.setModel(self._model)
        self._table.setAlternatingRowColors(True)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.setShowGrid(False)
        self._table.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._table.setWordWrap(False)

        hh = self._table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        hh.setStretchLastSection(False)
        hh.setSortIndicatorShown(True)
        # sort abilitato: delega a CatalogModel.sort() che gestisce i sentinel
        self._table.setSortingEnabled(True)
        # indicatore iniziale: likes discendente (colonna 6)
        hh.setSortIndicator(6, Qt.SortOrder.DescendingOrder)

        # larghezze colonne iniziali
        for i, (_, _, w) in enumerate(COLS):
            self._table.setColumnWidth(i, w)
        # colonna modello si allunga
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)

        # click singolo → seleziona modello nel detail panel
        self._table.selectionModel().currentRowChanged.connect(self._on_row_changed)
        # doppio click / context menu "Model Card" → README viewer
        self._table.readme_requested.connect(self.model_readme_requested)
        # context menu "Scarica/Converti" → seleziona prima il modello
        self._table.selection_requested.connect(self._on_context_selection)

        layout.addWidget(self._table)

    def _build_info_bar(self) -> QWidget:
        bar = QWidget()
        bar.setFixedHeight(28)
        bar.setStyleSheet("background: #0A0A0A; border-bottom: 1px solid #1A1A1A;")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(10, 0, 10, 0)
        self._lbl_count = QLabel("0 modelli")
        self._lbl_count.setStyleSheet("color: #555; font-size: 10px;")
        lbl_hint = QLabel("doppio click → Model Card  ·  tasto dx → menu")
        lbl_hint.setStyleSheet("color: #2A2A2A; font-size: 9px;")
        layout.addWidget(self._lbl_count)
        layout.addStretch()
        layout.addWidget(lbl_hint)
        return bar

    def load_entries(self, entries: list[ModelEntry]):
        self._model.load(entries)
        self._lbl_count.setText(f"{len(entries)} modelli")

    def update_size(self, repo_id: str, gb: float):
        self._model.update_size(repo_id, gb)

    def _on_context_selection(self, repo_id: str):
        """
        Dal context menu 'Scarica/Converti': seleziona la riga corrispondente
        nella tabella (così il detail panel si aggiorna) poi emette il signal.
        """
        for row in range(self._model.rowCount()):
            idx = self._model.index(row, 0)
            if self._model.data(idx, Qt.ItemDataRole.UserRole) == repo_id:
                self._table.selectRow(row)
                break
        self.model_selected.emit(repo_id)

    def _on_row_changed(self, current, _previous):
        if not current.isValid():
            return
        repo_id = self._model.data(current, Qt.ItemDataRole.UserRole)
        if repo_id:
            self.model_selected.emit(repo_id)
