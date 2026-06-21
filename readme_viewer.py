"""
README viewer — popup per il rendering markdown del model card HF.
Backend: QWebEngineView se disponibile, QTextBrowser come fallback.
Stile scuro custom, nessuna dipendenza esterna obbligatoria oltre a markdown.
"""

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QPushButton,
    QLabel, QProgressBar, QSizePolicy, QWidget, QTextBrowser
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QUrl
from PyQt6.QtGui import QFont, QDesktopServices

# Import condizionale WebEngine: mancante → fallback a QTextBrowser
_WEBENGINE_AVAILABLE = False
try:
    from PyQt6.QtWebEngineWidgets import QWebEngineView
    from PyQt6.QtWebEngineCore import QWebEngineSettings
    _WEBENGINE_AVAILABLE = True
except ImportError:
    pass

# ── CSS tema scuro per il README ──────────────────────────────────────────────
_CSS = """
:root {
    --bg:       #0D0D0D;
    --bg2:      #141414;
    --border:   #1E1E1E;
    --text:     #C8C8C8;
    --muted:    #555;
    --accent:   #5FB3FF;
    --green:    #4CAF50;
    --orange:   #FF9800;
    --code-bg:  #0A0A0A;
}
* { box-sizing: border-box; margin: 0; padding: 0; }
html, body {
    background: var(--bg);
    color: var(--text);
    font-family: "JetBrains Mono", "Fira Mono", "Cascadia Code", monospace;
    font-size: 13px;
    line-height: 1.7;
    padding: 28px 36px 48px;
    max-width: 860px;
    margin: 0 auto;
}
h1, h2, h3, h4 {
    color: #E0E0E0;
    font-weight: bold;
    margin: 1.4em 0 0.4em;
    padding-bottom: 0.2em;
}
h1 { font-size: 1.5em; border-bottom: 1px solid var(--border); color: var(--accent); }
h2 { font-size: 1.2em; border-bottom: 1px solid var(--border); }
h3 { font-size: 1.05em; color: #AAA; }
h4 { font-size: 0.95em; color: var(--muted); }
p  { margin: 0.6em 0; }
a  { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
code {
    background: var(--code-bg);
    border: 1px solid var(--border);
    padding: 1px 5px;
    border-radius: 2px;
    font-size: 0.88em;
    color: #5FB3FF;
}
pre {
    background: var(--code-bg);
    border: 1px solid var(--border);
    border-left: 3px solid #1A3A5A;
    padding: 14px 16px;
    margin: 0.8em 0;
    overflow-x: auto;
    line-height: 1.5;
}
pre code {
    background: none;
    border: none;
    padding: 0;
    color: #AAA;
    font-size: 0.85em;
}
blockquote {
    border-left: 3px solid var(--muted);
    padding: 4px 16px;
    margin: 0.8em 0;
    color: var(--muted);
    background: var(--bg2);
}
table {
    border-collapse: collapse;
    width: 100%;
    margin: 0.8em 0;
    font-size: 0.9em;
}
th {
    background: var(--bg2);
    color: var(--muted);
    font-size: 0.78em;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    padding: 6px 12px;
    border: 1px solid var(--border);
    text-align: left;
}
td {
    padding: 5px 12px;
    border: 1px solid var(--border);
    vertical-align: top;
}
tr:nth-child(even) td { background: var(--bg2); }
ul, ol { padding-left: 1.6em; margin: 0.4em 0; }
li { margin: 0.2em 0; }
hr {
    border: none;
    border-top: 1px solid var(--border);
    margin: 1.4em 0;
}
img { max-width: 100%; border-radius: 3px; }
/* badge HF */
img[src*="badge"], img[src*="shield"], img[src*="img.shields"] {
    display: inline;
    vertical-align: middle;
    margin: 0 3px;
    filter: brightness(0.85) saturate(0.7);
}
/* YAML frontmatter — nascondo il blocco --- */
.frontmatter { display: none; }
</style>
"""

_HTML_TEMPLATE = """<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>{css}</style>
</head>
<body>
{body}
</body>
</html>"""


# ── Worker: scarica README da HF ─────────────────────────────────────────────
class ReadmeWorker(QThread):
    ready  = pyqtSignal(str)   # html pronto
    error  = pyqtSignal(str)   # messaggio errore

    def __init__(self, repo_id: str, hf_token: str | None):
        super().__init__()
        self._repo_id = repo_id
        self._token   = hf_token

    def run(self):
        try:
            from huggingface_hub import hf_hub_download
            import markdown as md_lib
            import re

            path = hf_hub_download(
                repo_id  = self._repo_id,
                filename = "README.md",
                token    = self._token or None,
            )
            with open(path, encoding="utf-8", errors="replace") as f:
                raw = f.read()

            # rimuove YAML frontmatter (tra --- iniziale e ---)
            raw = re.sub(r'^---\s*\n.*?\n---\s*\n', '', raw,
                         count=1, flags=re.DOTALL)

            html_body = md_lib.markdown(
                raw,
                extensions=["fenced_code", "tables", "nl2br", "sane_lists"],
            )
            html = _HTML_TEMPLATE.format(css=_CSS, body=html_body)
            self.ready.emit(html)

        except Exception as e:
            self.error.emit(str(e))


# ── Dialog popup ──────────────────────────────────────────────────────────────
class ReadmeViewer(QDialog):
    def __init__(self, repo_id: str, hf_token: str | None = None,
                 parent=None):
        super().__init__(parent)
        self._repo_id  = repo_id
        self._hf_token = hf_token
        self._worker: ReadmeWorker | None = None

        self.setWindowTitle(f"Model Card — {repo_id}")
        self.resize(900, 720)
        self.setModal(False)
        self.setStyleSheet("QDialog { background: #0D0D0D; }")

        vl = QVBoxLayout(self)
        vl.setContentsMargins(0, 0, 0, 0)
        vl.setSpacing(0)

        vl.addWidget(self._build_header(repo_id))

        self._bar = QProgressBar()
        self._bar.setRange(0, 0)
        self._bar.setFixedHeight(3)
        self._bar.setTextVisible(False)
        self._bar.setStyleSheet(
            "QProgressBar { background: #0D0D0D; border: none; }"
            "QProgressBar::chunk { background: #1A5A9A; }"
        )
        vl.addWidget(self._bar)

        # backend rendering: WebEngine preferito, QTextBrowser come fallback
        if _WEBENGINE_AVAILABLE:
            self._web = QWebEngineView()
            self._web.settings().setAttribute(
                QWebEngineSettings.WebAttribute.JavascriptEnabled, False
            )
            self._web.settings().setAttribute(
                QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True
            )
            self._content_widget = self._web
            self._use_webengine = True
        else:
            self._browser = QTextBrowser()
            self._browser.setOpenExternalLinks(True)
            self._browser.setStyleSheet(
                "QTextBrowser { background: #0D0D0D; color: #C8C8C8; "
                "border: none; font-size: 12px; padding: 20px; }"
            )
            self._content_widget = self._browser
            self._use_webengine = False

        vl.addWidget(self._content_widget, stretch=1)

        self._lbl_status = QLabel(f"  Caricamento model card per {repo_id}…")
        self._lbl_status.setStyleSheet(
            "background: #080808; color: #444; font-size: 10px; padding: 4px 0;"
            "border-top: 1px solid #1A1A1A;"
        )
        vl.addWidget(self._lbl_status)

        if not _WEBENGINE_AVAILABLE:
            self._lbl_status.setText(
                f"  {repo_id}  ·  PyQt6-WebEngine non installato — rendering testo"
            )

        self._fetch()

    def _build_header(self, repo_id: str) -> QWidget:
        hdr = QWidget()
        hdr.setFixedHeight(42)
        hdr.setStyleSheet("background: #080808; border-bottom: 1px solid #1A1A1A;")
        hl = QHBoxLayout(hdr)
        hl.setContentsMargins(16, 0, 12, 0)

        lbl = QLabel(f"📄  {repo_id}")
        lbl.setStyleSheet("color: #5FB3FF; font-size: 12px; font-weight: bold;")
        hl.addWidget(lbl)
        hl.addStretch()

        btn_hf = QPushButton("Apri su HuggingFace ↗")
        btn_hf.setStyleSheet(
            "background: transparent; border: 1px solid #1A3A5A; "
            "color: #1A5A9A; font-size: 10px; padding: 4px 10px;"
        )
        hf_url = f"https://huggingface.co/{repo_id}"
        btn_hf.clicked.connect(
            lambda: (
                self._web.load(QUrl(hf_url)) if self._use_webengine
                else QDesktopServices.openUrl(QUrl(hf_url))
            )
        )
        hl.addWidget(btn_hf)
        return hdr

    def _fetch(self):
        self._worker = ReadmeWorker(self._repo_id, self._hf_token)
        self._worker.ready.connect(self._on_ready)
        self._worker.error.connect(self._on_error)
        self._worker.start()

    def _on_ready(self, html: str):
        self._bar.setVisible(False)
        if self._use_webengine:
            self._web.setHtml(html, QUrl("about:blank"))
        else:
            # QTextBrowser: fallback a testo markdown grezzo (no HTML ricco)
            # Il worker emette HTML, ma QTextBrowser supporta HTML di base
            self._browser.setHtml(html)
        self._lbl_status.setText(f"  {self._repo_id}")

    def _on_error(self, msg: str):
        self._bar.setVisible(False)
        err_html = _HTML_TEMPLATE.format(
            css=_CSS,
            body=(
                f'<p style="color:#FF5252;">Impossibile caricare il README:<br>{msg}</p>'
                f'<p><a href="https://huggingface.co/{self._repo_id}">'
                f'Apri su HuggingFace</a></p>'
            )
        )
        if self._use_webengine:
            self._web.setHtml(err_html)
        else:
            self._browser.setHtml(
                f"<p style='color:#FF5252;'>Errore: {msg}</p>"
                f"<p><a href='https://huggingface.co/{self._repo_id}'>Apri su HuggingFace</a></p>"
            )
        self._lbl_status.setText(f"  Errore: {msg}")

    def closeEvent(self, event):
        if self._worker and self._worker.isRunning():
            self._worker.terminate()
        event.accept()
