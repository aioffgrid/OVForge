"""
Inference tester — test sintetico post-conversione/download.
Carica il modello OV, genera token con prompt fisso, misura tokens/sec.
Gira in QThread per non bloccare la UI.
"""

import time
import logging
from pathlib import Path
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QProgressBar, QTextEdit, QComboBox, QWidget
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QFont

log = logging.getLogger(__name__)

_TEST_PROMPT   = "The future of artificial intelligence is"
_TEST_TOKENS   = 32
_UNSUPPORTED_CATEGORIES = {"stt", "diffusion", "embedding"}

# ── Worker ────────────────────────────────────────────────────────────────────
class InferenceWorker(QThread):
    log_line  = pyqtSignal(str)          # riga di output
    finished  = pyqtSignal(dict)         # risultati: tokens, elapsed, tps, device

    def __init__(self, model_path: str, device: str):
        super().__init__()
        self._model_path = model_path
        self._device     = device
        self._cancelled  = False

    def cancel(self): self._cancelled = True

    def run(self):
        try:
            self._run()
        except Exception as e:
            log.exception("Inference test failed")
            self.log_line.emit(f"\n✗ ERRORE: {e}")
            self.finished.emit({"error": str(e)})

    def _run(self):
        self.log_line.emit(f"Device target: {self._device}")
        self.log_line.emit(f"Model path:    {self._model_path}")
        self.log_line.emit(f"Prompt:        \"{_TEST_PROMPT}\"")
        self.log_line.emit(f"Max tokens:    {_TEST_TOKENS}\n")

        if self._cancelled: return

        # import qui per non rallentare il boot dell'app
        self.log_line.emit("→ Import OpenVINO GenAI / Optimum Intel…")
        try:
            # prova prima openvino_genai (più veloce da caricare per test)
            import openvino_genai as ov_genai
            self._run_genai(ov_genai)
        except ImportError:
            self.log_line.emit("  openvino_genai non disponibile, uso Optimum Intel…")
            self._run_optimum()

    def _run_genai(self, ov_genai):
        """Path veloce: openvino_genai.LLMPipeline"""
        self.log_line.emit(f"→ Caricamento pipeline ({self._device})…")
        t0 = time.perf_counter()
        pipe = ov_genai.LLMPipeline(self._model_path, self._device)
        load_time = time.perf_counter() - t0
        self.log_line.emit(f"  Caricato in {load_time:.1f}s")

        if self._cancelled: return

        self.log_line.emit("→ Generazione…")
        cfg = ov_genai.GenerationConfig()
        cfg.max_new_tokens = _TEST_TOKENS
        cfg.do_sample = False   # greedy — deterministico

        tokens_generated = 0
        output_text = ""

        def streamer(token_text: str) -> bool:
            nonlocal tokens_generated, output_text
            if self._cancelled:
                return True   # True = stop
            tokens_generated += 1
            output_text += token_text
            self.log_line.emit(f"\r  [{tokens_generated}/{_TEST_TOKENS}] {output_text[-60:]}")
            return False

        t1 = time.perf_counter()
        pipe.generate(_TEST_PROMPT, cfg, streamer)
        elapsed = time.perf_counter() - t1

        tps = tokens_generated / elapsed if elapsed > 0 else 0
        self.log_line.emit(f"\n→ Output: {output_text[:200]}")
        self.finished.emit({
            "tokens":   tokens_generated,
            "elapsed":  round(elapsed, 2),
            "tps":      round(tps, 1),
            "device":   self._device,
            "load_time": round(load_time, 1),
        })

    def _run_optimum(self):
        """Fallback: OVModelForCausalLM da optimum-intel"""
        from optimum.intel import OVModelForCausalLM
        from transformers import AutoTokenizer

        self.log_line.emit(f"→ Caricamento tokenizer…")
        tokenizer = AutoTokenizer.from_pretrained(self._model_path)

        self.log_line.emit(f"→ Caricamento modello OV ({self._device})…")
        t0 = time.perf_counter()
        model = OVModelForCausalLM.from_pretrained(
            self._model_path,
            device=self._device,
        )
        load_time = time.perf_counter() - t0
        self.log_line.emit(f"  Caricato in {load_time:.1f}s")

        if self._cancelled: return

        self.log_line.emit("→ Generazione…")
        inputs = tokenizer(_TEST_PROMPT, return_tensors="pt")

        t1 = time.perf_counter()
        outputs = model.generate(
            **inputs,
            max_new_tokens=_TEST_TOKENS,
            do_sample=False,
        )
        elapsed = time.perf_counter() - t1

        generated = outputs[0][inputs["input_ids"].shape[1]:]
        text = tokenizer.decode(generated, skip_special_tokens=True)
        tokens_generated = len(generated)
        tps = tokens_generated / elapsed if elapsed > 0 else 0

        self.log_line.emit(f"\n→ Output: {text[:200]}")
        self.finished.emit({
            "tokens":    tokens_generated,
            "elapsed":   round(elapsed, 2),
            "tps":       round(tps, 1),
            "device":    self._device,
            "load_time": round(load_time, 1),
        })


# ── Dialog ────────────────────────────────────────────────────────────────────
class InferenceTestDialog(QDialog):
    def __init__(self, model_path: str, repo_id: str,
                 category: str = "llm_chat", parent=None):
        super().__init__(parent)
        self._model_path = model_path
        self._repo_id    = repo_id
        self._category   = category
        self._worker: InferenceWorker | None = None

        self.setWindowTitle(f"Test Inferenza — {repo_id.split('/')[-1]}")
        self.resize(680, 500)
        self.setModal(True)
        self.setStyleSheet("QDialog { background: #0D0D0D; }")

        vl = QVBoxLayout(self)
        vl.setContentsMargins(0, 0, 0, 0)
        vl.setSpacing(0)

        vl.addWidget(self._build_header())
        vl.addWidget(self._build_controls())
        vl.addWidget(self._build_log(), stretch=1)
        vl.addWidget(self._build_results())
        vl.addWidget(self._build_footer())

        # check supporto categoria
        if category in _UNSUPPORTED_CATEGORIES:
            self._log(f"⚠ Categoria '{category}' non supportata dal test sintetico LLM.\n"
                      f"  Il test è progettato per modelli text-generation.")
            self._btn_run.setEnabled(False)

    # ── UI builders ───────────────────────────────────────────────────────────
    def _build_header(self) -> QWidget:
        hdr = QWidget()
        hdr.setFixedHeight(42)
        hdr.setStyleSheet("background: #080808; border-bottom: 1px solid #1A1A1A;")
        hl = QHBoxLayout(hdr)
        hl.setContentsMargins(16, 0, 16, 0)
        lbl = QLabel(f"⚡  Test inferenza sintetica")
        lbl.setStyleSheet("color: #5FB3FF; font-size: 12px; font-weight: bold;")
        sub = QLabel(self._repo_id)
        sub.setStyleSheet("color: #333; font-size: 10px;")
        hl.addWidget(lbl)
        hl.addSpacing(12)
        hl.addWidget(sub)
        hl.addStretch()
        return hdr

    def _build_controls(self) -> QWidget:
        row = QWidget()
        row.setFixedHeight(44)
        row.setStyleSheet("background: #0A0A0A; border-bottom: 1px solid #1A1A1A;")
        hl = QHBoxLayout(row)
        hl.setContentsMargins(16, 0, 16, 0)
        hl.setSpacing(10)

        lbl_dev = QLabel("Device:")
        lbl_dev.setStyleSheet("color: #555; font-size: 10px;")
        hl.addWidget(lbl_dev)

        self._combo_device = QComboBox()
        self._combo_device.addItems(["AUTO", "GPU", "CPU"])
        self._combo_device.setFixedWidth(90)
        self._combo_device.setStyleSheet(
            "background:#141414; color:#CCC; border:1px solid #2A2A2A; padding:3px 6px;"
        )
        hl.addWidget(self._combo_device)

        lbl_info = QLabel(
            f'  prompt: "{_TEST_PROMPT[:40]}…"  ·  {_TEST_TOKENS} token'
        )
        lbl_info.setStyleSheet("color: #333; font-size: 10px;")
        hl.addWidget(lbl_info)
        hl.addStretch()

        self._btn_run = QPushButton("▶  Avvia Test")
        self._btn_run.setObjectName("btn_primary")
        self._btn_run.setFixedWidth(120)
        self._btn_run.setStyleSheet(
            "background:#0A2A4A; border:1px solid #1A5A9A; "
            "color:#5FB3FF; font-weight:bold; padding:6px 14px;"
        )
        self._btn_run.clicked.connect(self._start)
        hl.addWidget(self._btn_run)
        return row

    def _build_log(self) -> QTextEdit:
        self._log_edit = QTextEdit()
        self._log_edit.setReadOnly(True)
        self._log_edit.setStyleSheet(
            "background:#080808; color:#888; font-size:10px; "
            "border:none; padding:12px 16px;"
        )
        self._log_edit.setFont(QFont("JetBrains Mono, Fira Mono, monospace", 10))
        return self._log_edit

    def _build_results(self) -> QWidget:
        self._results_bar = QWidget()
        self._results_bar.setFixedHeight(0)   # nascosto finché non ci sono risultati
        self._results_bar.setStyleSheet(
            "background:#0A1520; border-top:1px solid #1A3A5A;"
        )
        hl = QHBoxLayout(self._results_bar)
        hl.setContentsMargins(16, 0, 16, 0)
        hl.setSpacing(24)

        self._lbl_tps     = self._stat_label("—", "tokens/sec")
        self._lbl_elapsed = self._stat_label("—", "tempo gen.")
        self._lbl_load    = self._stat_label("—", "caricamento")
        self._lbl_device  = self._stat_label("—", "device")

        for w in [self._lbl_tps, self._lbl_elapsed,
                  self._lbl_load, self._lbl_device]:
            hl.addWidget(w)
        hl.addStretch()
        return self._results_bar

    def _build_footer(self) -> QWidget:
        foot = QWidget()
        foot.setFixedHeight(36)
        foot.setStyleSheet("background:#080808; border-top:1px solid #1A1A1A;")
        hl = QHBoxLayout(foot)
        hl.setContentsMargins(16, 0, 16, 0)
        self._lbl_state = QLabel("Pronto")
        self._lbl_state.setStyleSheet("color:#444; font-size:10px;")
        hl.addWidget(self._lbl_state)
        hl.addStretch()
        btn_close = QPushButton("Chiudi")
        btn_close.setFixedWidth(80)
        btn_close.clicked.connect(self.close)
        hl.addWidget(btn_close)
        return foot

    @staticmethod
    def _stat_label(value: str, caption: str) -> QWidget:
        w = QWidget()
        vl = QVBoxLayout(w)
        vl.setContentsMargins(0, 6, 0, 6)
        vl.setSpacing(1)
        lbl_val = QLabel(value)
        lbl_val.setObjectName("stat_value")
        lbl_val.setStyleSheet("color:#5FB3FF; font-size:16px; font-weight:bold;")
        lbl_cap = QLabel(caption)
        lbl_cap.setStyleSheet("color:#444; font-size:9px; letter-spacing:0.08em;")
        vl.addWidget(lbl_val)
        vl.addWidget(lbl_cap)
        w._val = lbl_val   # ref per aggiornamento
        return w

    # ── Logica ────────────────────────────────────────────────────────────────
    def _log(self, text: str):
        self._log_edit.append(text)

    def _start(self):
        if self._worker and self._worker.isRunning():
            self._worker.cancel()
            self._btn_run.setText("▶  Avvia Test")
            self._lbl_state.setText("Annullato")
            return

        self._log_edit.clear()
        self._results_bar.setFixedHeight(0)
        device = self._combo_device.currentText()
        self._btn_run.setText("■  Annulla")
        self._lbl_state.setText(f"In esecuzione su {device}…")

        self._worker = InferenceWorker(self._model_path, device)
        self._worker.log_line.connect(self._on_log_line)
        self._worker.finished.connect(self._on_finished)
        self._worker.start()

    def _on_log_line(self, line: str):
        if line.startswith("\r"):
            # aggiorna ultima riga invece di appendere
            cursor = self._log_edit.textCursor()
            cursor.movePosition(cursor.MoveOperation.End)
            cursor.movePosition(cursor.MoveOperation.StartOfLine,
                                cursor.MoveMode.KeepAnchor)
            cursor.insertText(line[1:])
        else:
            self._log_edit.append(line)

    def _on_finished(self, results: dict):
        self._btn_run.setText("▶  Avvia Test")

        if "error" in results:
            self._lbl_state.setText(f"✗ Errore: {results['error']}")
            return

        # mostra barra risultati
        self._results_bar.setFixedHeight(58)
        self._lbl_tps._val.setText(f"{results['tps']:.1f}")
        self._lbl_elapsed._val.setText(f"{results['elapsed']}s")
        self._lbl_load._val.setText(f"{results['load_time']}s")
        self._lbl_device._val.setText(results["device"])

        tps = results["tps"]
        color = "#4CAF50" if tps > 10 else "#FF9800" if tps > 3 else "#FF5252"
        self._lbl_tps._val.setStyleSheet(
            f"color:{color}; font-size:16px; font-weight:bold;"
        )
        self._lbl_state.setText(
            f"✓ Completato — {results['tokens']} token in {results['elapsed']}s"
        )

    def closeEvent(self, event):
        if self._worker is not None and self._worker.isRunning():
            self._worker.cancel()
            self._worker.wait(2000)
        event.accept()
