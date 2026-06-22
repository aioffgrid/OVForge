"""
Filter Panel — sidebar sinistra.
Emette filters_changed ogni volta che un filtro cambia.
"""

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QComboBox, QCheckBox, QGroupBox, QSlider, QPushButton,
    QButtonGroup, QRadioButton, QScrollArea, QSizePolicy
)
from PyQt6.QtCore import Qt, pyqtSignal, QTimer
from PyQt6.QtGui import QFont

from profile_resolver import ProfileResolver

# ── Fascia parametri B ─────────────────────────────────────────────────────────
PARAM_BANDS = [
    ("Tutti", 0.0, 1000.0),
    ("0 – 4B",  0.0, 4.9),
    ("5 – 9B",  5.0, 9.9),
    ("10 – 14B", 10.0, 14.9),
    ("15 – 36B", 15.0, 36.0),
]

QUANT_OPTIONS = [
    ("FP32",         "fp32"),
    ("FP16",         "fp16"),
    ("INT8",         "int8"),
    ("INT4",         "int4"),
    ("ONNX",         "onnx"),
    ("SafeTensors",  "safetensors"),
    ("PyTorch",      "pytorch"),
]


class FilterPanel(QWidget):
    filters_changed = pyqtSignal()

    def __init__(self, resolver: ProfileResolver):
        super().__init__()
        self._resolver = resolver
        self._debounce = QTimer()
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(300)
        self._debounce.timeout.connect(self.filters_changed)

        self.setFixedWidth(220)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")

        inner = QWidget()
        self._layout = QVBoxLayout(inner)
        self._layout.setContentsMargins(12, 12, 12, 12)
        self._layout.setSpacing(4)

        self._build_search()
        self._build_source_filter()
        self._build_category_filter()
        self._build_quant_filter()
        self._build_param_filter()
        self._build_size_filter()
        self._build_reset_btn()

        self._layout.addStretch()
        scroll.setWidget(inner)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(scroll)

    # ── Sezione: ricerca testo ────────────────────────────────────────────────
    def _build_search(self):
        self._layout.addWidget(self._section_label("CERCA"))
        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText("modello, architettura…")
        self._search_edit.setFixedHeight(28)
        self._search_edit.setStyleSheet(
            "QLineEdit { background: #141414; border: 1px solid #2A2A2A; "
            "color: #CCC; padding: 4px 8px; font-size: 11px; }"
            "QLineEdit:focus { border-color: #1A5A9A; }"
        )
        self._search_edit.textChanged.connect(self._debounce.start)
        self._layout.addWidget(self._search_edit)
        self._search_hint = QLabel("")
        self._search_hint.setWordWrap(True)
        self._search_hint.setStyleSheet("color: #555; font-size: 10px; padding: 2px 0 4px 0;")
        self._layout.addWidget(self._search_hint)
        self._layout.addSpacing(6)

    # ── Sezione: fonte (convertiti / raw / tutti) ─────────────────────────────
    def _build_source_filter(self):
        self._layout.addWidget(self._section_label("FONTE"))
        box = QGroupBox()
        box.setFlat(True)
        box.setStyleSheet("""
            QGroupBox {
                background: #111;
                border: 1px solid #1E1E1E;
                border-radius: 4px;
                margin-top: 2px;
                padding: 6px 4px;
            }
            QRadioButton {
                color: #888;
                font-size: 11px;
                padding: 3px 4px;
                spacing: 8px;
            }
            QRadioButton:checked {
                color: #E0E0E0;
            }
            QRadioButton::indicator {
                width: 13px;
                height: 13px;
                border: 1px solid #444;
                border-radius: 7px;
                background: #111;
            }
            QRadioButton::indicator:checked {
                background: #1A5A9A;
                border-color: #5FB3FF;
            }
            QRadioButton::indicator:hover {
                border-color: #5FB3FF;
            }
        """)
        vl = QVBoxLayout(box)
        vl.setContentsMargins(6, 4, 6, 4)
        vl.setSpacing(2)

        self._bg_source = QButtonGroup(self)
        opts = [("Tutti", "all"), ("✓  IR OpenVINO", "converted"), ("⟳  Da convertire", "raw")]
        for i, (label, key) in enumerate(opts):
            rb = QRadioButton(label)
            rb.setProperty("source_key", key)
            if i == 0:
                rb.setChecked(True)
            self._bg_source.addButton(rb, i)
            vl.addWidget(rb)

        self._bg_source.idToggled.connect(self._on_source_changed)
        self._layout.addWidget(box)
        self._layout.addSpacing(10)

    # ── Sezione: categoria ────────────────────────────────────────────────────
    def _build_category_filter(self):
        self._layout.addWidget(self._section_label("CATEGORIA"))
        self._combo_category = QComboBox()
        self._combo_category.addItem("Tutte", "")
        categories = self._resolver.list_categories()
        for key, label in categories:
            self._combo_category.addItem(label, key)
        self._combo_category.currentIndexChanged.connect(lambda _: self._debounce.start())
        self._layout.addWidget(self._combo_category)
        self._layout.addSpacing(8)

    # ── Sezione: formato quantizzazione ───────────────────────────────────────
    def _build_quant_filter(self):
        self._layout.addWidget(self._section_label("FORMATO / QUANT"))
        self._quant_checks: dict[str, QCheckBox] = {}
        for label, key in QUANT_OPTIONS:
            cb = QCheckBox(label)
            cb.stateChanged.connect(lambda _: self._debounce.start())
            self._quant_checks[key] = cb
            self._layout.addWidget(cb)
        self._layout.addSpacing(8)

    # ── Sezione: fascia parametri B ───────────────────────────────────────────
    def _build_param_filter(self):
        self._layout.addWidget(self._section_label("DIMENSIONE MODELLO"))
        self._bg_params = QButtonGroup(self)
        for i, (label, mn, mx) in enumerate(PARAM_BANDS):
            rb = QRadioButton(label)
            rb.setProperty("param_min", mn)
            rb.setProperty("param_max", mx)
            if i == 0:
                rb.setChecked(True)
            self._bg_params.addButton(rb, i)
            self._layout.addWidget(rb)
        self._bg_params.idToggled.connect(lambda _id, checked: checked and self._debounce.start())
        self._layout.addSpacing(8)

    # ── Sezione: dimensione file GB ───────────────────────────────────────────
    def _build_size_filter(self):
        self._layout.addWidget(self._section_label("DIMENSIONE FILE (GB)"))

        size_row = QHBoxLayout()
        self._lbl_size_val = QLabel("0 – ∞")
        self._lbl_size_val.setStyleSheet("color: #5FB3FF; font-size: 11px;")
        size_row.addStretch()
        size_row.addWidget(self._lbl_size_val)
        self._layout.addLayout(size_row)

        self._slider_size_min = QSlider(Qt.Orientation.Horizontal)
        self._slider_size_min.setRange(0, 80)
        self._slider_size_min.setValue(0)
        self._slider_size_max = QSlider(Qt.Orientation.Horizontal)
        self._slider_size_max.setRange(0, 80)
        self._slider_size_max.setValue(80)   # 80+ = ∞

        for sl in (self._slider_size_min, self._slider_size_max):
            sl.valueChanged.connect(self._on_size_slider)
        self._layout.addWidget(self._slider_size_min)
        self._layout.addWidget(self._slider_size_max)
        self._layout.addSpacing(8)

    def _on_size_slider(self):
        mn = self._slider_size_min.value()
        mx = self._slider_size_max.value()
        if mn > mx:
            # scambia se min supera max
            sender = self.sender()
            if sender is self._slider_size_min:
                self._slider_size_min.setValue(mx)
            else:
                self._slider_size_max.setValue(mn)
        mn_gb = self._slider_size_min.value()
        mx_gb = self._slider_size_max.value()
        mx_label = f"{mx_gb}" if mx_gb < 80 else "∞"
        self._lbl_size_val.setText(f"{mn_gb} – {mx_label} GB")
        self._debounce.start()

    # ── Source change → aggiorna hint ricerca ─────────────────────────────────
    def _on_source_changed(self, _id, checked):
        if not checked:
            return
        btn = self._bg_source.checkedButton()
        if not btn:
            return
        src = btn.property("source_key")
        if src == "raw":
            self._search_edit.setPlaceholderText("cerca su HuggingFace…")
            self._search_hint.setText("⟳  Digita per cercare modelli raw su HF")
            self._search_hint.setStyleSheet(
                "color: #FF9800; font-size: 10px; font-weight: bold; padding: 2px 0 4px 0;"
            )
        else:
            self._search_edit.setPlaceholderText("modello, architettura…")
            self._search_hint.setText("")
            self._search_hint.setStyleSheet("color: #555; font-size: 10px; padding: 2px 0 4px 0;")
        self._debounce.start()

    # ── Reset ─────────────────────────────────────────────────────────────────
    def _build_reset_btn(self):
        btn = QPushButton("✕  Reset Filtri")
        btn.clicked.connect(self._reset_all)
        self._layout.addWidget(btn)

    def _reset_all(self):
        self._search_edit.clear()
        self._bg_source.button(0).setChecked(True)
        self._combo_category.setCurrentIndex(0)
        for cb in self._quant_checks.values():
            cb.setChecked(False)
        self._bg_params.button(0).setChecked(True)
        self._slider_size_min.setValue(0)
        self._slider_size_max.setValue(80)
        self.filters_changed.emit()

    # ── Lettura filtri correnti ───────────────────────────────────────────────
    def current_filters(self) -> dict:
        # source
        checked_src = self._bg_source.checkedButton()
        src_key = checked_src.property("source_key") if checked_src else "all"
        is_converted = None
        if src_key == "converted": is_converted = True
        elif src_key == "raw":     is_converted = False

        # category
        cat = self._combo_category.currentData()

        # quant
        selected_quants = [k for k, cb in self._quant_checks.items() if cb.isChecked()]

        # param band
        checked_param = self._bg_params.checkedButton()
        p_min = checked_param.property("param_min") if checked_param else 0.0
        p_max = checked_param.property("param_max") if checked_param else 1000.0

        # size
        size_min = float(self._slider_size_min.value())
        size_max = float(self._slider_size_max.value())
        if size_max >= 80: size_max = 9999.0

        return {
            "is_converted":  is_converted,
            "category":      cat or None,
            "quant_formats": selected_quants if selected_quants else None,
            "param_min":     p_min,
            "param_max":     p_max,
            "size_min_gb":   size_min,
            "size_max_gb":   size_max,
            "search_text":   self._search_edit.text().strip(),
        }

    # ── Helper ────────────────────────────────────────────────────────────────
    @staticmethod
    def _section_label(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName("label_section")
        lbl.setStyleSheet("color: #888; font-size: 10px; letter-spacing: 0.12em; padding-top: 6px;")
        return lbl
