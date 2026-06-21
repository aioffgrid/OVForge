"""
Flag panel — pannello a scomparsa per i flag opzionali optimum-cli.
Sostituisce il campo "FLAG EXTRA" libero con chip grafici interattivi.

Ogni flag ha:
  - nome CLI  (es. "--trust-remote-code")
  - label     (es. "Trust Remote Code")
  - descrizione breve
  - tipo: bool | int | float | choice
  - default   (valore di default se abilitato)
  - choices   (lista opzioni se tipo=choice)
"""

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QCheckBox,
    QPushButton, QFrame, QSpinBox, QDoubleSpinBox, QComboBox,
    QSizePolicy, QScrollArea
)
from PyQt6.QtCore import Qt, pyqtSignal, QPropertyAnimation, QEasingCurve
from PyQt6.QtGui import QFont

# ── Catalogo flag disponibili ─────────────────────────────────────────────────
# Ordine: prima i più utili/comuni
FLAG_CATALOG = [
    {
        "flag":    "--trust-remote-code",
        "label":   "Trust Remote Code",
        "desc":    "Necessario per modelli con codice personalizzato (Phi-3, MiniCPM…)",
        "type":    "bool",
        "default": False,
    },
    {
        "flag":    "--ratio",
        "label":   "Ratio INT4",
        "desc":    "Frazione layer compressi in INT4 (0.0–1.0). 1.0 = tutti, 0.8 = qualità migliore",
        "type":    "float",
        "default": 1.0,
        "min":     0.0,
        "max":     1.0,
        "step":    0.05,
    },
    {
        "flag":    "--group-size",
        "label":   "Group Size",
        "desc":    "Granularità compressione INT4. 128 = default, 64 = qualità +, 32 = qualità ++",
        "type":    "choice",
        "default": "128",
        "choices": ["32", "64", "128"],
    },
    {
        "flag":    "--awq",
        "label":   "AWQ Calibration",
        "desc":    "Activation-aware Weight Quantization. Migliora qualità INT4, richiede dataset",
        "type":    "bool",
        "default": False,
    },
    {
        "flag":    "--scale-estimation",
        "label":   "Scale Estimation",
        "desc":    "Stima scale ottimali per AWQ. Usare insieme a --awq",
        "type":    "bool",
        "default": False,
    },
    {
        "flag":    "--dataset",
        "label":   "Dataset Calibrazione",
        "desc":    "Dataset per AWQ/smooth-quant. wikitext2 = LLM, librispeech = Whisper",
        "type":    "choice",
        "default": "wikitext2",
        "choices": ["wikitext2", "c4", "librispeech", "none"],
    },
    {
        "flag":    "--num-samples",
        "label":   "Campioni Calibrazione",
        "desc":    "Numero campioni del dataset per calibrazione (32–512)",
        "type":    "int",
        "default": 32,
        "min":     8,
        "max":     512,
        "step":    8,
    },
    {
        "flag":    "--smooth-quant-alpha",
        "label":   "SmoothQuant Alpha",
        "desc":    "Bilancia migrazione difficoltà quantizzazione (0.0–1.0). 0.9 = default Whisper",
        "type":    "float",
        "default": 0.5,
        "min":     0.0,
        "max":     1.0,
        "step":    0.05,
    },
    {
        "flag":    "--quant-mode",
        "label":   "Quant Mode",
        "desc":    "Modalità quantizzazione attivazioni+pesi. int8 = consigliato per Whisper",
        "type":    "choice",
        "default": "int8",
        "choices": ["int4", "int8", "int4_sym", "int8_sym"],
    },
    {
        "flag":    "--disable-stateful",
        "label":   "Disable Stateful",
        "desc":    "Disabilita KV-cache stateful. Utile per debug o modelli con problemi di shape",
        "type":    "bool",
        "default": False,
    },
    {
        "flag":    "--task",
        "label":   "Task Override",
        "desc":    "Forza il task di esportazione (es. image-text-to-text per VLM non rilevati)",
        "type":    "choice",
        "default": "text-generation-with-past",
        "choices": [
            "text-generation-with-past", "text-generation",
            "image-text-to-text", "automatic-speech-recognition",
            "feature-extraction", "text-classification",
        ],
    },
]


# ── Singolo widget flag ────────────────────────────────────────────────────────
class FlagWidget(QWidget):
    changed = pyqtSignal()

    def __init__(self, spec: dict):
        super().__init__()
        self._spec = spec
        self._enabled = False

        self.setStyleSheet("""
            FlagWidget {
                border: 1px solid #1E1E1E;
                background: #0D0D0D;
            }
            FlagWidget[active="true"] {
                border: 1px solid #1A3A5A;
                background: #0A1520;
            }
        """)

        hl = QHBoxLayout(self)
        hl.setContentsMargins(8, 6, 8, 6)
        hl.setSpacing(8)

        # toggle checkbox
        self._cb = QCheckBox()
        self._cb.setFixedWidth(16)
        self._cb.stateChanged.connect(self._on_toggle)
        hl.addWidget(self._cb)

        # label + desc colonna
        info = QVBoxLayout()
        info.setSpacing(1)
        self._lbl = QLabel(spec["label"])
        self._lbl.setStyleSheet("color: #888; font-size: 10px; font-weight: bold;")
        self._flag_lbl = QLabel(spec["flag"])
        self._flag_lbl.setStyleSheet("color: #2A4A6A; font-size: 9px;")
        info.addWidget(self._lbl)
        info.addWidget(self._flag_lbl)
        hl.addLayout(info, stretch=1)

        # valore (visibile solo se abilitato e tipo != bool)
        self._val_widget = self._build_val_widget(spec)
        if self._val_widget:
            self._val_widget.setVisible(False)
            self._val_widget.setFixedWidth(76)
            hl.addWidget(self._val_widget)

        # tooltip descrizione
        self.setToolTip(spec["desc"])
        self._lbl.setToolTip(spec["desc"])

    def _build_val_widget(self, spec: dict) -> QWidget | None:
        t = spec.get("type", "bool")
        if t == "bool":
            return None
        if t == "int":
            w = QSpinBox()
            w.setRange(spec.get("min", 0), spec.get("max", 9999))
            w.setSingleStep(spec.get("step", 1))
            w.setValue(int(spec.get("default", 0)))
            w.valueChanged.connect(self.changed)
            w.setStyleSheet("background:#111; color:#CCC; border:1px solid #2A2A2A; padding:2px 4px;")
            return w
        if t == "float":
            w = QDoubleSpinBox()
            w.setRange(spec.get("min", 0.0), spec.get("max", 1.0))
            w.setSingleStep(spec.get("step", 0.1))
            w.setDecimals(2)
            w.setValue(float(spec.get("default", 0.0)))
            w.valueChanged.connect(self.changed)
            w.setStyleSheet("background:#111; color:#CCC; border:1px solid #2A2A2A; padding:2px 4px;")
            return w
        if t == "choice":
            w = QComboBox()
            for c in spec.get("choices", []):
                w.addItem(c, c)
            default = str(spec.get("default", ""))
            idx = w.findData(default)
            if idx >= 0:
                w.setCurrentIndex(idx)
            w.currentIndexChanged.connect(self.changed)
            w.setStyleSheet("background:#111; color:#CCC; border:1px solid #2A2A2A; padding:2px 4px;")
            return w
        return None

    def _on_toggle(self, state):
        self._enabled = bool(state)
        if self._val_widget:
            self._val_widget.setVisible(self._enabled)
        # aggiorna stile bordo
        self.setProperty("active", "true" if self._enabled else "false")
        self.style().unpolish(self)
        self.style().polish(self)
        self._lbl.setStyleSheet(
            f"color: {'#5FB3FF' if self._enabled else '#888'}; "
            "font-size: 10px; font-weight: bold;"
        )
        self._flag_lbl.setStyleSheet(
            f"color: {'#1A5A9A' if self._enabled else '#2A4A6A'}; font-size: 9px;"
        )
        self.changed.emit()

    def is_enabled(self) -> bool:
        return self._cb.isChecked()

    def get_flag_args(self) -> list[str]:
        """Ritorna la lista di args CLI per questo flag se abilitato."""
        if not self._enabled:
            return []
        t = self._spec.get("type", "bool")
        if t == "bool":
            return [self._spec["flag"]]
        val = None
        if isinstance(self._val_widget, QSpinBox):
            val = str(self._val_widget.value())
        elif isinstance(self._val_widget, QDoubleSpinBox):
            val = str(self._val_widget.value())
        elif isinstance(self._val_widget, QComboBox):
            val = self._val_widget.currentData()
        if val and val != "none":
            return [self._spec["flag"], val]
        return []

    def set_from_args(self, args: list[str]):
        """Pre-popola il widget dai flag già presenti nel preset."""
        flag = self._spec["flag"]
        if flag not in args:
            return
        idx = args.index(flag)
        self._cb.setChecked(True)   # triggers _on_toggle
        t = self._spec.get("type", "bool")
        if t == "bool":
            return
        if idx + 1 < len(args):
            val = args[idx + 1]
            if isinstance(self._val_widget, QSpinBox):
                try: self._val_widget.setValue(int(val))
                except: pass
            elif isinstance(self._val_widget, QDoubleSpinBox):
                try: self._val_widget.setValue(float(val))
                except: pass
            elif isinstance(self._val_widget, QComboBox):
                i = self._val_widget.findData(val)
                if i >= 0: self._val_widget.setCurrentIndex(i)


# ── Pannello collassabile ──────────────────────────────────────────────────────
class FlagPanel(QWidget):
    """
    Pannello a scomparsa con tutti i flag disponibili come chip grafici.
    Header cliccabile per espandere/collassare.
    """
    flags_changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self._flag_widgets: list[FlagWidget] = []
        self._expanded = False

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # header toggle
        self._header = QPushButton("▶  Flag opzionali")
        self._header.setCheckable(True)
        self._header.setStyleSheet("""
            QPushButton {
                background: #0D0D0D;
                border: 1px solid #1E1E1E;
                border-radius: 0;
                color: #555;
                font-size: 10px;
                letter-spacing: 0.08em;
                padding: 5px 10px;
                text-align: left;
            }
            QPushButton:checked {
                color: #5FB3FF;
                border-color: #1A3A5A;
                background: #0A1520;
            }
            QPushButton:hover { color: #AAA; }
        """)
        self._header.toggled.connect(self._toggle)
        root.addWidget(self._header)

        # corpo collassabile
        self._body = QFrame()
        self._body.setVisible(False)
        self._body.setStyleSheet("QFrame { border: 1px solid #1A3A5A; border-top: none; }")
        body_vl = QVBoxLayout(self._body)
        body_vl.setContentsMargins(6, 6, 6, 6)
        body_vl.setSpacing(3)

        # hint
        hint = QLabel("Spunta i flag da aggiungere al comando. I valori si aggiornano in tempo reale.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #444; font-size: 9px; padding: 2px 0 6px 0;")
        body_vl.addWidget(hint)

        # chip flag
        for spec in FLAG_CATALOG:
            fw = FlagWidget(spec)
            fw.changed.connect(self.flags_changed)
            self._flag_widgets.append(fw)
            body_vl.addWidget(fw)

        root.addWidget(self._body)

    def _toggle(self, checked: bool):
        self._expanded = checked
        self._body.setVisible(checked)
        self._header.setText(
            ("▼  Flag opzionali" if checked else "▶  Flag opzionali")
        )

    def get_extra_args(self) -> list[str]:
        """
        Ritorna tutti gli args CLI dai flag abilitati.
        --task è escluso: viene gestito esplicitamente da detail_panel/_do_conversion
        per evitare duplicati con l'arg base già presente nel comando.
        """
        args = []
        for fw in self._flag_widgets:
            fa = fw.get_flag_args()
            # salta --task: gestito a livello superiore (text_only logic, profile.task)
            if fa and fa[0] == "--task":
                continue
            args.extend(fa)
        return args

    def sync_from_preset(self, preset_extra_flags: list[str]):
        """
        Pre-spunta i flag già presenti nel preset selezionato,
        senza toccare quelli non presenti.
        """
        # reset tutti
        for fw in self._flag_widgets:
            fw._cb.blockSignals(True)
            fw._cb.setChecked(False)
            fw._cb.blockSignals(False)
            if fw._val_widget:
                fw._val_widget.setVisible(False)
            fw._enabled = False

        # re-applica dal preset
        for fw in self._flag_widgets:
            fw.set_from_args(preset_extra_flags)
