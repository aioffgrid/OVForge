"""
Detail Panel — pannello destro.
Mostra info modello selezionato + controlli per download/conversione.

Gestione cartella output:
  L'utente sceglie una cartella BASE. OVForge genera automaticamente
  una sottocartella con nome derivato da model_name + preset.
  Il path finale viene mostrato in tempo reale prima di avviare.
"""

import re
from pathlib import Path
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QComboBox, QLineEdit, QFileDialog, QGroupBox, QFrame,
    QScrollArea, QSizePolicy, QTextEdit
)
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont, QColor

from hf_client import ModelEntry
from profile_resolver import ConversionProfile
from flag_panel import FlagPanel
from readme_viewer import ReadmeViewer
from inference_tester import InferenceTestDialog


# ── Generazione nome sottocartella ────────────────────────────────────────────
_SAFE_RE = re.compile(r'[^\w\-.]')

def _safe_name(s: str) -> str:
    """Converte una stringa in nome cartella safe (no slash, no spazi)."""
    return _SAFE_RE.sub("_", s).strip("_")

def make_download_subdir(base_dir: str, model_name: str) -> str:
    """
    Sottocartella per un modello IR già convertito.
    Es.: /modelli  +  Qwen2.5-7B-Instruct-int4-ov
      →  /modelli/Qwen2.5-7B-Instruct-int4-ov
    """
    return str(Path(base_dir) / _safe_name(model_name))

def make_conversion_subdir(base_dir: str, model_name: str,
                            weight_format: str) -> str:
    """
    Sottocartella per un modello da convertire.
    Es.: /modelli  +  Qwen2.5-7B-Instruct  +  int4
      →  /modelli/Qwen2.5-7B-Instruct-int4-ov
    """
    name = _safe_name(model_name)
    # evita doppio suffisso se il nome contiene già int4/int8/fp16
    fmt_lower = weight_format.lower()
    if fmt_lower not in name.lower():
        name = f"{name}-{fmt_lower}"
    if not name.lower().endswith("-ov"):
        name = f"{name}-ov"
    return str(Path(base_dir) / name)


class DetailPanel(QWidget):
    download_requested   = pyqtSignal(str, str)        # repo_id, output_dir
    conversion_requested = pyqtSignal(str, list, str)  # repo_id, cli_args, output_dir
    size_resolve_requested = pyqtSignal(str)            # repo_id

    def __init__(self, resolver):
        super().__init__()
        self._resolver = resolver
        self._current_entry: ModelEntry | None = None
        self._current_profile: ConversionProfile | None = None
        self._base_dir: str = str(Path.home())   # impostato da main_window al boot

        self.setMinimumWidth(340)
        self.setMaximumWidth(480)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")

        self._inner = QWidget()
        self._vl = QVBoxLayout(self._inner)
        self._vl.setContentsMargins(14, 14, 14, 14)
        self._vl.setSpacing(10)

        self._build_empty_state()

        scroll.setWidget(self._inner)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(scroll)

    def set_base_dir(self, path: str):
        """Imposta la cartella base output (persistita da main_window)."""
        if path:
            self._base_dir = path

    # ── Stato vuoto ───────────────────────────────────────────────────────────
    def _build_empty_state(self):
        self._clear_inner()
        lbl = QLabel("← Seleziona un modello")
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setStyleSheet("color: #333; font-size: 13px; padding: 60px 0;")
        self._vl.addWidget(lbl)
        self._vl.addStretch()

    def _clear_inner(self):
        def _clear_layout(layout):
            while layout.count():
                item = layout.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
                elif item.layout():
                    _clear_layout(item.layout())
        _clear_layout(self._vl)

    # ── Carica modello ────────────────────────────────────────────────────────
    def load(self, entry: ModelEntry, profile: ConversionProfile):
        self._current_entry  = entry
        self._current_profile = profile
        self._clear_inner()
        self._build_header(entry, profile)
        self._build_meta(entry)
        self._build_profile_info(profile)
        if entry.is_converted:
            self._build_download_section(entry)
        else:
            self._build_conversion_section(entry, profile)
        self._vl.addStretch()

    # ── Header ────────────────────────────────────────────────────────────────
    def _build_header(self, e: ModelEntry, p: ConversionProfile):
        name_lbl = QLabel(e.model_name)
        name_lbl.setWordWrap(True)
        name_lbl.setStyleSheet("color: #E0E0E0; font-size: 13px; font-weight: bold;")
        self._vl.addWidget(name_lbl)

        author_lbl = QLabel(f"by {e.author}")
        author_lbl.setStyleSheet("color: #444; font-size: 10px;")
        self._vl.addWidget(author_lbl)

        # badge fonte
        badge_text = "✓  IR OpenVINO — pronto per il download" if e.is_converted \
                     else "⟳  Raw HuggingFace — richiede conversione"
        badge_color = "#4CAF50" if e.is_converted else "#FF9800"
        badge = QLabel(badge_text)
        badge.setStyleSheet(
            f"color: {badge_color}; font-size: 10px; "
            f"border: 1px solid {badge_color}33; padding: 3px 8px; "
            f"background: {badge_color}11;"
        )
        self._vl.addWidget(badge)

        # match confidence per modelli raw
        if not e.is_converted:
            conf_map = {
                "exact":   ("● Match esatto architettura", "#4CAF50"),
                "family":  ("◐ Match famiglia (profilo derivato)", "#FF9800"),
                "unknown": ("○ Architettura sconosciuta — profilo generico", "#FF5252"),
            }
            conf_text, conf_color = conf_map.get(p.match_confidence, ("?", "#888"))
            if p.official_reference:
                conf_text += f"\n  ref: {p.official_reference}"
            conf_lbl = QLabel(conf_text)
            conf_lbl.setWordWrap(True)
            conf_lbl.setStyleSheet(f"color: {conf_color}; font-size: 10px; padding: 4px 0;")
            self._vl.addWidget(conf_lbl)

        self._vl.addWidget(self._separator())

        # bottone README — sempre visibile
        btn_readme = QPushButton("📄  Model Card")
        btn_readme.setStyleSheet(
            "background: transparent; border: 1px solid #1E1E1E; "
            "color: #444; font-size: 10px; padding: 4px 10px; text-align: left;"
        )
        btn_readme.clicked.connect(lambda: self._open_readme(e))
        self._vl.addWidget(btn_readme)
        self._current_hf_token: str = ""  # aggiornato da main_window

    # ── Metadati ──────────────────────────────────────────────────────────────
    def _build_meta(self, e: ModelEntry):
        grid = [
            ("Architettura", e.architecture or "—"),
            ("Categoria",    e.category),
            ("Parametri",    f"{e.param_billions*1000:.0f}M" if 0 < e.param_billions < 1 else
                             f"{e.param_billions:.1f}B" if e.param_billions > 0 else "?"),
            ("Formato",      e.quant_format.upper()),
            ("Gated",        "Sì (token HF richiesto)" if e.gated else "No"),
            ("❤ Like",       str(e.likes)),
            ("⬇ Download",   str(e.downloads)),
        ]

        for key, val in grid:
            row = QHBoxLayout()
            lk = QLabel(key)
            lk.setStyleSheet("color: #555; font-size: 10px; min-width: 100px;")
            lv = QLabel(val)
            lv.setStyleSheet("color: #BBB; font-size: 10px;")
            lv.setWordWrap(True)
            row.addWidget(lk)
            row.addWidget(lv)
            row.addStretch()
            self._vl.addLayout(row)

        # dimensione — riga separata, risolta automaticamente al click sul modello
        size_row = QHBoxLayout()
        size_key = QLabel("Dimensione")
        size_key.setStyleSheet("color: #555; font-size: 10px; min-width: 100px;")
        size_row.addWidget(size_key)

        if e.size_gb > 0:
            self._size_val_lbl = QLabel(f"{e.size_gb:.2f} GB")
            self._size_val_lbl.setStyleSheet("color: #5FB3FF; font-size: 11px;")
        else:
            # size non ancora in cache — partirà risoluzione automatica
            self._size_val_lbl = QLabel("…")
            self._size_val_lbl.setStyleSheet("color: #333; font-size: 10px;")

        size_row.addWidget(self._size_val_lbl)
        size_row.addStretch()
        self._vl.addLayout(size_row)
        self._vl.addWidget(self._separator())

    def update_size(self, gb: float):
        """Aggiorna il label dimensione dopo risoluzione lazy."""
        if hasattr(self, "_size_val_lbl"):
            if gb > 0:
                self._size_val_lbl.setText(f"{gb:.2f} GB")
                self._size_val_lbl.setStyleSheet("color: #5FB3FF; font-size: 11px;")
            else:
                self._size_val_lbl.setText("—")
                self._size_val_lbl.setStyleSheet("color: #444; font-size: 10px;")

    # ── Info profilo conversione ───────────────────────────────────────────────
    def _build_profile_info(self, p: ConversionProfile):
        if not p:
            return
        lbl = QLabel(f"FAMIGLIA: {p.family_display}")
        lbl.setStyleSheet("color: #555; font-size: 9px; letter-spacing: 0.1em;")
        self._vl.addWidget(lbl)
        if p.notes:
            note = QLabel(f"ℹ {p.notes}")
            note.setWordWrap(True)
            note.setStyleSheet("color: #444; font-size: 9px; padding: 2px 0 4px;")
            self._vl.addWidget(note)

    # ── Sezione download (modelli già convertiti) ─────────────────────────────
    def _build_download_section(self, e: ModelEntry):
        grp = QGroupBox("DOWNLOAD")
        vl  = QVBoxLayout(grp)

        # cartella BASE — sottocartella generata automaticamente
        vl.addWidget(self._section_lbl("CARTELLA BASE"))
        base_row = QHBoxLayout()
        self._dl_base_edit = QLineEdit()
        self._dl_base_edit.setText(self._base_dir)
        self._dl_base_edit.setPlaceholderText("/scegli/cartella/base")
        self._dl_base_edit.textChanged.connect(self._update_dl_preview)
        btn_browse = QPushButton("…")
        btn_browse.setFixedWidth(28)
        btn_browse.clicked.connect(lambda: self._browse_base(self._dl_base_edit))
        base_row.addWidget(self._dl_base_edit)
        base_row.addWidget(btn_browse)
        vl.addLayout(base_row)

        # preview path finale (read-only, aggiornato in tempo reale)
        vl.addWidget(self._section_lbl("CARTELLA DESTINAZIONE"))
        self._dl_dest_lbl = QLabel()
        self._dl_dest_lbl.setWordWrap(True)
        self._dl_dest_lbl.setStyleSheet(
            "color: #5FB3FF; font-size: 9px; "
            "background: #080808; border: 1px solid #1A1A1A; "
            "padding: 4px 6px;"
        )
        vl.addWidget(self._dl_dest_lbl)
        self._update_dl_preview()   # popola subito

        btn_dl = QPushButton(f"⬇  Scarica  {e.model_name}")
        btn_dl.setObjectName("btn_primary")
        btn_dl.clicked.connect(self._do_download)
        vl.addWidget(btn_dl)

        self._btn_test = QPushButton("⚡  Test Inferenza")
        self._btn_test.setStyleSheet(
            "background: #0A1A0A; border: 1px solid #1A3A1A; "
            "color: #4CAF50; font-size: 10px; padding: 5px 10px;"
        )
        self._btn_test.clicked.connect(self._open_inference_test)
        vl.addWidget(self._btn_test)

        hf_url = f"https://huggingface.co/{e.repo_id}"
        lbl_hf = QLabel(f'<a href="{hf_url}" style="color:#1A5A9A;">Apri su HuggingFace ↗</a>')
        lbl_hf.setOpenExternalLinks(True)
        lbl_hf.setStyleSheet("font-size: 10px;")
        vl.addWidget(lbl_hf)

        self._vl.addWidget(grp)

    def _update_dl_preview(self):
        if not hasattr(self, "_dl_base_edit") or not self._current_entry:
            return
        base = self._dl_base_edit.text().strip() or self._base_dir
        dest = make_download_subdir(base, self._current_entry.model_name)
        self._dl_dest_lbl.setText(dest)

    def _get_dl_dest(self) -> str:
        if not hasattr(self, "_dl_base_edit") or not self._current_entry:
            return ""
        base = self._dl_base_edit.text().strip() or self._base_dir
        return make_download_subdir(base, self._current_entry.model_name)

    # ── Sezione conversione (modelli raw) ─────────────────────────────────────
    def _build_conversion_section(self, e: ModelEntry, p: ConversionProfile):
        # banner "conversione in corso" — visibile solo durante job attivo
        self._conversion_banner = QLabel("⟳  Conversione in corso — controlli disabilitati")
        self._conversion_banner.setStyleSheet(
            "color: #FF9800; font-size: 10px; background: #1A0E00; "
            "border: 1px solid #FF980033; padding: 5px 10px;"
        )
        self._conversion_banner.setVisible(False)
        self._vl.addWidget(self._conversion_banner)

        grp = QGroupBox("CONVERSIONE OPENVINO")
        self._conversion_group = grp   # riferimento per set_conversion_active()
        vl  = QVBoxLayout(grp)

        # toggle "Solo LLM" — solo per VLM
        self._chk_text_only = None
        if e.category == "vlm":
            from PyQt6.QtWidgets import QCheckBox
            self._chk_text_only = QCheckBox("✂  Solo LLM  (escludi vision encoder)")
            self._chk_text_only.setToolTip(
                "Esporta solo il transformer testuale del VLM.\n"
                "Dimensione -60%, compatibile con tutti i runtime LLM OV.\n"
                "Perde la capacità di elaborare immagini."
            )
            self._chk_text_only.setStyleSheet(
                "color: #FF9800; font-size: 10px; padding: 4px 0;"
            )
            self._chk_text_only.toggled.connect(self._update_cli_preview)
            vl.addWidget(self._chk_text_only)

        # preset selector
        vl.addWidget(self._section_lbl("PRESET QUALITÀ"))
        self._combo_preset = QComboBox()
        for preset in p.presets:
            self._combo_preset.addItem(preset.display_label, preset.name)
        for i in range(self._combo_preset.count()):
            if self._combo_preset.itemData(i) == p.default_preset:
                self._combo_preset.setCurrentIndex(i)
                break
        self._combo_preset.currentIndexChanged.connect(self._on_preset_changed)
        vl.addWidget(self._combo_preset)

        # flag panel a scomparsa
        self._flag_panel = FlagPanel()
        self._flag_panel.flags_changed.connect(self._update_cli_preview)
        vl.addWidget(self._flag_panel)
        self._sync_flags_from_preset()

        # cartella BASE
        vl.addWidget(self._section_lbl("CARTELLA BASE OUTPUT"))
        cv_base_row = QHBoxLayout()
        self._cv_base_edit = QLineEdit()
        self._cv_base_edit.setText(self._base_dir)
        self._cv_base_edit.setPlaceholderText("/scegli/cartella/base")
        self._cv_base_edit.textChanged.connect(self._update_cli_preview)
        btn_browse_cv = QPushButton("…")
        btn_browse_cv.setFixedWidth(28)
        btn_browse_cv.clicked.connect(lambda: self._browse_base(self._cv_base_edit))
        cv_base_row.addWidget(self._cv_base_edit)
        cv_base_row.addWidget(btn_browse_cv)
        vl.addLayout(cv_base_row)

        # preview CLI (include path finale generato)
        vl.addWidget(self._section_lbl("COMANDO GENERATO"))
        self._cli_preview = QTextEdit()
        self._cli_preview.setReadOnly(True)
        self._cli_preview.setFixedHeight(80)
        self._cli_preview.setStyleSheet(
            "background: #080808; color: #5FB3FF; font-size: 10px; "
            "border: 1px solid #1A1A1A; padding: 4px;"
        )
        vl.addWidget(self._cli_preview)

        btn_cv = QPushButton("▶  Avvia Conversione")
        btn_cv.setObjectName("btn_primary")
        btn_cv.clicked.connect(self._do_conversion)
        vl.addWidget(btn_cv)

        self._vl.addWidget(grp)
        self._update_cli_preview()

    def _on_preset_changed(self):
        """Cambio preset: sincronizza flag panel e aggiorna preview."""
        self._sync_flags_from_preset()
        self._update_cli_preview()

    def _sync_flags_from_preset(self):
        """Legge i flag extra dal preset corrente e li pre-spunta nel flag panel."""
        if not hasattr(self, "_flag_panel") or not self._current_profile:
            return
        preset_name = self._combo_preset.currentData()
        preset = self._current_profile.get_preset(preset_name)
        if preset:
            # blocca signal durante sync per evitare _update_cli_preview
            # prima che _cli_preview esista nel layout
            self._flag_panel.blockSignals(True)
            self._flag_panel.sync_from_preset(preset.extra_flags)
            self._flag_panel.blockSignals(False)

    def _update_cli_preview(self):
        if not self._current_profile or not hasattr(self, "_combo_preset"):
            return
        if not hasattr(self, "_cli_preview"):
            return
        p = self._current_profile
        preset_name = self._combo_preset.currentData()
        text_only   = self._chk_text_only is not None and self._chk_text_only.isChecked()

        try:
            preset  = p.get_preset(preset_name)
            base    = self._cv_base_edit.text().strip() if hasattr(self, "_cv_base_edit") else self._base_dir
            out_path = make_conversion_subdir(
                base or self._base_dir,
                self._current_entry.model_name,
                preset.weight_format,
            )
            task = "text-generation-with-past" if text_only else p.task
            args = [
                "optimum-cli", "export", "openvino",
                "--model", self._current_entry.repo_id,
                "--task",  task,
                "--weight-format", preset.weight_format,
            ]
            extra = self._flag_panel.get_extra_args() if hasattr(self, "_flag_panel") else []
            args.extend(extra)
            args.append(out_path)
            preview = " \\\n  ".join(args)
            if text_only:
                preview += "\n\n# ✂ vision encoder escluso"
            self._cli_preview.setText(preview)
        except Exception as ex:
            self._cli_preview.setText(f"Errore: {ex}")

    def _get_cv_dest(self) -> str:
        """Path output finale per la conversione (cartella base + nome generato)."""
        if not self._current_profile or not hasattr(self, "_combo_preset"):
            return ""
        preset_name = self._combo_preset.currentData()
        preset      = self._current_profile.get_preset(preset_name)
        if not preset:
            return ""
        base = self._cv_base_edit.text().strip() if hasattr(self, "_cv_base_edit") else self._base_dir
        return make_conversion_subdir(base or self._base_dir,
                                      self._current_entry.model_name,
                                      preset.weight_format)

    # ── Azioni ────────────────────────────────────────────────────────────────
    def _open_readme(self, e: ModelEntry):
        token = getattr(self, "_current_hf_token", "") or None
        dlg = ReadmeViewer(e.repo_id, hf_token=token, parent=self)
        dlg.show()   # non modale — rimane aperto mentre navighi

    def set_hf_token(self, token: str):
        """Chiamato da MainWindow dopo init o cambio token in settings."""
        self._current_hf_token = token

    def set_conversion_active(self, active: bool):
        """
        Disabilita/abilita i controlli di conversione.
        Chiamato da main_window in risposta a JobPanel.conversion_active_changed.
        Non tocca i controlli di download né il browse catalogo.
        """
        if not hasattr(self, "_conversion_group"):
            return
        self._conversion_group.setEnabled(not active)
        if active:
            self._conversion_banner.setVisible(True)
        else:
            self._conversion_banner.setVisible(False)

    def _open_inference_test(self):
        if not self._current_entry:
            return
        # usa il path destinazione già calcolato
        path = self._get_dl_dest()
        if not path:
            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.information(
                self, "Percorso mancante",
                "Specifica la cartella base prima di avviare il test."
            )
            return
        dlg = InferenceTestDialog(
            model_path = path,
            repo_id    = self._current_entry.repo_id,
            category   = self._current_entry.category,
            parent     = self,
        )
        dlg.exec()

    def open_inference_test_path(self, model_path: str, repo_id: str,
                                  category: str = "llm_chat"):
        """Chiamabile dal job panel dopo conversione completata."""
        dlg = InferenceTestDialog(model_path, repo_id, category, parent=self)
        dlg.exec()

    def _do_download(self):
        if not self._current_entry:
            return
        dest = self._get_dl_dest()
        if not dest:
            return
        # persisti la cartella base scelta
        base = self._dl_base_edit.text().strip()
        if base:
            self._base_dir = base
        self.download_requested.emit(self._current_entry.repo_id, dest)

    def _do_conversion(self):
        if not self._current_entry or not self._current_profile:
            return
        preset_name = self._combo_preset.currentData()
        preset = self._current_profile.get_preset(preset_name)
        if not preset:
            return

        dest = self._get_cv_dest()
        if not dest:
            return

        # persisti la cartella base scelta
        base = self._cv_base_edit.text().strip() if hasattr(self, "_cv_base_edit") else ""
        if base:
            self._base_dir = base

        text_only = self._chk_text_only is not None and self._chk_text_only.isChecked()
        task = "text-generation-with-past" if text_only else self._current_profile.task

        args = [
            "optimum-cli", "export", "openvino",
            "--model", self._current_entry.repo_id,
            "--task",  task,
            "--weight-format", preset.weight_format,
        ]
        extra = self._flag_panel.get_extra_args() if hasattr(self, "_flag_panel") else []
        args.extend(extra)
        args.append(dest)

        repo_id = self._current_entry.repo_id
        if text_only:
            repo_id = f"{repo_id}||text_only"

        self.conversion_requested.emit(repo_id, args, dest)

    # ── Helpers UI ────────────────────────────────────────────────────────────
    def _browse_base(self, edit: QLineEdit):
        """Apre il file dialog per selezionare la cartella base."""
        d = QFileDialog.getExistingDirectory(
            self, "Seleziona cartella base", edit.text() or self._base_dir
        )
        if d:
            edit.setText(d)
            self._base_dir = d   # aggiorna subito per coerenza

    @staticmethod
    def _section_lbl(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet("color: #444; font-size: 9px; letter-spacing: 0.1em; padding-top: 6px;")
        return lbl

    @staticmethod
    def _separator() -> QFrame:
        f = QFrame()
        f.setFrameShape(QFrame.Shape.HLine)
        f.setStyleSheet("color: #1A1A1A; margin: 4px 0;")
        return f
