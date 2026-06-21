"""Settings dialog — token HF e configurazione base."""

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QGroupBox, QDialogButtonBox
)
from PyQt6.QtCore import Qt
from hf_client import HFClient


class SettingsDialog(QDialog):
    def __init__(self, client: HFClient, parent=None):
        super().__init__(parent)
        self._client = client
        self.setWindowTitle("Impostazioni OVForge")
        self.setMinimumWidth(460)
        self.setModal(True)

        vl = QVBoxLayout(self)

        # HF Token
        grp_hf = QGroupBox("HuggingFace")
        gvl = QVBoxLayout(grp_hf)

        lbl_tok = QLabel(
            "Token HF (opzionale — necessario per modelli gated).\n"
            "Ottieni da: huggingface.co/settings/tokens"
        )
        lbl_tok.setWordWrap(True)
        lbl_tok.setStyleSheet("color: #666; font-size: 10px;")
        gvl.addWidget(lbl_tok)

        tok_row = QHBoxLayout()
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
        tok_row.addWidget(self._token_edit)
        tok_row.addWidget(btn_show)
        gvl.addLayout(tok_row)
        vl.addWidget(grp_hf)

        # OK / Cancel
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        vl.addWidget(buttons)

    def _save(self):
        tok = self._token_edit.text().strip()
        if tok:
            self._client.set_hf_token(tok)
        self.accept()
