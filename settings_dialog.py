"""
Settings dialog — token HF, path env OpenVINO, cartella output base.
"""

import shutil
import sys
from pathlib import Path
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QGroupBox, QDialogButtonBox, QFileDialog,
    QWidget
)
from PyQt6.QtCore import Qt
from hf_client import HFClient


class SettingsDialog(QDialog):
    def __init__(self, client: HFClient, parent=None):
        super().__init__(parent)
        self._client = client
        self.setWindowTitle("Impostazioni OVForge")
        self.setMinimumWidth(540)
        self.setModal(True)

        vl = QVBoxLayout(self)
        vl.setSpacing(12)

        vl.addWidget(self._build_hf_group())
        vl.addWidget(self._build_env_group())
        vl.addWidget(self._build_output_group())

        # OK / Cancel
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        vl.addWidget(buttons)

    # ── HuggingFace token ─────────────────────────────────────────────────────
    def _build_hf_group(self) -> QGroupBox:
        grp = QGroupBox("HuggingFace")
        vl  = QVBoxLayout(grp)

        lbl = QLabel(
            "Token HF (opzionale — necessario per modelli gated).\n"
            "Ottieni da: huggingface.co/settings/tokens"
        )
        lbl.setWordWrap(True)
        lbl.setStyleSheet("color: #666; font-size: 10px;")
        vl.addWidget(lbl)

        row = QHBoxLayout()
        self._token_edit = QLineEdit()
        self._token_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._token_edit.setPlaceholderText("hf_xxxxxxxxxxxxxxxx")
        self._token_edit.setText(self._client.get_hf_token())
        btn_show = QPushButton("👁")
        btn_show.setFixedWidth(32)
        btn_show.setCheckable(True)
        btn_show.toggled.connect(
            lambda on: self._token_edit.setEchoMode(
                QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password
            )
        )
        row.addWidget(self._token_edit)
        row.addWidget(btn_show)
        vl.addLayout(row)
        return grp

    # ── Env OpenVINO ──────────────────────────────────────────────────────────
    def _build_env_group(self) -> QGroupBox:
        grp = QGroupBox("Ambiente OpenVINO (optimum-cli)")
        vl  = QVBoxLayout(grp)
        vl.setSpacing(8)

        # auto-discovery info
        cli_auto  = self._autodiscover_cli()
        py_auto   = sys.executable
        info_text = (
            f"Auto-discovery:\n"
            f"  optimum-cli → {cli_auto or '✗ non trovato'}\n"
            f"  python3     → {py_auto}"
        )
        lbl_auto = QLabel(info_text)
        lbl_auto.setStyleSheet("color: #555; font-size: 9px; font-family: monospace;")
        lbl_auto.setWordWrap(True)
        vl.addWidget(lbl_auto)

        hint = QLabel(
            "Lascia vuoto per usare l'auto-discovery. "
            "Specifica solo se ottieni errori di versione o path sbagliati."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #444; font-size: 9px;")
        vl.addWidget(hint)

        # optimum-cli override
        vl.addWidget(self._field_label("Path optimum-cli (opzionale)"))
        cli_row = QHBoxLayout()
        self._cli_edit = QLineEdit()
        self._cli_edit.setPlaceholderText("es. /home/utente/env/bin/optimum-cli")
        self._cli_edit.setText(self._client.get_env_cli_path())
        btn_cli = QPushButton("…")
        btn_cli.setFixedWidth(28)
        btn_cli.clicked.connect(lambda: self._browse_file(self._cli_edit))
        cli_row.addWidget(self._cli_edit)
        cli_row.addWidget(btn_cli)
        vl.addLayout(cli_row)

        # python override
        vl.addWidget(self._field_label("Path python3 dell'env (opzionale)"))
        py_row = QHBoxLayout()
        self._py_edit = QLineEdit()
        self._py_edit.setPlaceholderText("es. /home/utente/env/bin/python3")
        self._py_edit.setText(self._client.get_env_python_path())
        btn_py = QPushButton("…")
        btn_py.setFixedWidth(28)
        btn_py.clicked.connect(lambda: self._browse_file(self._py_edit))
        py_row.addWidget(self._py_edit)
        py_row.addWidget(btn_py)
        vl.addLayout(py_row)

        # bottone verifica
        self._btn_verify = QPushButton("✓  Verifica configurazione")
        self._btn_verify.clicked.connect(self._verify_env)
        vl.addWidget(self._btn_verify)

        self._lbl_verify = QLabel("")
        self._lbl_verify.setWordWrap(True)
        self._lbl_verify.setStyleSheet("font-size: 10px;")
        vl.addWidget(self._lbl_verify)

        return grp

    # ── Cartella output base ──────────────────────────────────────────────────
    def _build_output_group(self) -> QGroupBox:
        grp = QGroupBox("Cartella Base Download / Conversioni")
        vl  = QVBoxLayout(grp)

        lbl = QLabel(
            "I modelli vengono scaricati/convertiti in sottocartelle "
            "auto-generate rispetto a questa cartella base."
        )
        lbl.setWordWrap(True)
        lbl.setStyleSheet("color: #666; font-size: 10px;")
        vl.addWidget(lbl)

        row = QHBoxLayout()
        self._output_edit = QLineEdit()
        self._output_edit.setPlaceholderText(str(Path.home()))
        self._output_edit.setText(self._client.get_output_base_dir())
        btn = QPushButton("…")
        btn.setFixedWidth(28)
        btn.clicked.connect(lambda: self._browse_dir(self._output_edit))
        row.addWidget(self._output_edit)
        row.addWidget(btn)
        vl.addLayout(row)
        return grp

    # ── Helpers UI ────────────────────────────────────────────────────────────
    @staticmethod
    def _field_label(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet("color: #555; font-size: 9px; padding-top: 4px;")
        return lbl

    def _browse_file(self, edit: QLineEdit):
        path, _ = QFileDialog.getOpenFileName(
            self, "Seleziona eseguibile", edit.text() or str(Path.home())
        )
        if path:
            edit.setText(path)

    def _browse_dir(self, edit: QLineEdit):
        d = QFileDialog.getExistingDirectory(
            self, "Seleziona cartella", edit.text() or str(Path.home())
        )
        if d:
            edit.setText(d)

    @staticmethod
    def _autodiscover_cli() -> str:
        """Stessa logica di _find_optimum_cli() senza override."""
        candidate = Path(sys.executable).parent / "optimum-cli"
        if candidate.exists():
            return str(candidate)
        return shutil.which("optimum-cli") or ""

    def _verify_env(self):
        """Lancia optimum-cli --version e mostra il risultato."""
        import subprocess
        cli = self._cli_edit.text().strip() or self._autodiscover_cli()
        if not cli:
            self._lbl_verify.setText("✗ optimum-cli non trovato")
            self._lbl_verify.setStyleSheet("color: #FF5252; font-size: 10px;")
            return

        py  = self._py_edit.text().strip() or sys.executable
        try:
            # verifica optimum-cli
            r_cli = subprocess.run(
                [cli, "--version"], capture_output=True, text=True, timeout=10
            )
            cli_ver = r_cli.stdout.strip() or r_cli.stderr.strip() or "ok"

            # verifica openvino via python
            r_ov = subprocess.run(
                [py, "-c",
                 "import openvino; print('openvino', openvino.__version__)"],
                capture_output=True, text=True, timeout=10
            )
            ov_ver = r_ov.stdout.strip() if r_ov.returncode == 0 else "non trovato"

            msg = f"✓ {cli_ver}\n  {ov_ver}"
            self._lbl_verify.setText(msg)
            self._lbl_verify.setStyleSheet("color: #4CAF50; font-size: 10px;")
        except FileNotFoundError:
            self._lbl_verify.setText(f"✗ File non trovato: {cli}")
            self._lbl_verify.setStyleSheet("color: #FF5252; font-size: 10px;")
        except subprocess.TimeoutExpired:
            self._lbl_verify.setText("✗ Timeout — processo non risponde")
            self._lbl_verify.setStyleSheet("color: #FF5252; font-size: 10px;")
        except Exception as e:
            self._lbl_verify.setText(f"✗ {e}")
            self._lbl_verify.setStyleSheet("color: #FF5252; font-size: 10px;")

    # ── Salvataggio ───────────────────────────────────────────────────────────
    def _save(self):
        # token HF
        tok = self._token_edit.text().strip()
        if tok:
            self._client.set_hf_token(tok)

        # env paths (salva anche stringa vuota — significa "usa auto-discovery")
        self._client.set_env_cli_path(self._cli_edit.text().strip())
        self._client.set_env_python_path(self._py_edit.text().strip())

        # cartella output base
        out = self._output_edit.text().strip()
        if out:
            self._client.set_output_base_dir(out)

        self.accept()
