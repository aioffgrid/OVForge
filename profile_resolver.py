"""
Profile resolver — Blocco A, modulo 2.
Dato un ModelEntry (raw o converted), restituisce:
- il profilo di conversione (flag optimum-cli)
- il modello di riferimento ufficiale OpenVINO, se esiste
- il grado di confidenza del match (exact | family | unknown)
"""

import json
import logging
from pathlib import Path
from dataclasses import dataclass
from typing import Optional

log = logging.getLogger(__name__)

# ── Strutture dati output ─────────────────────────────────────────────────────
@dataclass
class ConversionPreset:
    name: str                   # es. "int4_balanced"
    weight_format: str          # fp16 | int8 | int4 | fp32
    extra_flags: list[str]      # es. ["--ratio","1.0","--group-size","128"]
    display_label: str          # es. "INT4 Bilanciato (raccomandato)"

@dataclass
class ConversionProfile:
    architecture: str
    family_display: str
    category: str
    task: str
    presets: list[ConversionPreset]
    default_preset: str
    official_reference: Optional[str]
    match_confidence: str       # "exact" | "family" | "unknown"
    notes: str = ""
    supported_formats: list = None

    def get_preset(self, name: str) -> Optional[ConversionPreset]:
        for p in self.presets:
            if p.name == name:
                return p
        return self.presets[0] if self.presets else None

    def build_cli_args(self, preset_name: str, model_id: str,
                        output_dir: str, extra_trust_remote: bool = False) -> list[str]:
        """Costruisce la lista argv completa per optimum-cli."""
        preset = self.get_preset(preset_name)
        if not preset:
            raise ValueError(f"Preset '{preset_name}' non trovato")

        args = [
            "optimum-cli", "export", "openvino",
            "--model", model_id,
            "--task", self.task,
            "--weight-format", preset.weight_format,
        ]
        args.extend(preset.extra_flags)
        if extra_trust_remote and "--trust-remote-code" not in args:
            args.append("--trust-remote-code")
        args.append(output_dir)
        return args

# ── Preset display labels ─────────────────────────────────────────────────────
_PRESET_LABELS = {
    "fp32":           "FP32 — Precisione piena (CPU only, pesante)",
    "fp16":           "FP16 — Precisione media (GPU Arc raccomandato)",
    "int8":           "INT8 — Compresso 8-bit, qualità alta",
    "int4_balanced":  "INT4 Bilanciato — Veloce, qualità buona ✓ (default)",
    "int4_quality":   "INT4 Quality — AWQ calibration, qualità massima (lento)",
    "int4_npu":       "INT4 NPU-friendly — Channel-wise, per NPU",
}

# ── Loader profili ────────────────────────────────────────────────────────────
class ProfileResolver:
    def __init__(self, profiles_path: Path):
        with open(profiles_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        self._families: dict = data["families"]
        self._category_labels: dict = data.get("category_labels", {})

        # indice inverso: prefisso famiglia → arch_key
        # es. "llama" → "LlamaForCausalLM", "qwen2" → "Qwen2ForCausalLM"
        self._prefix_index: dict[str, str] = {}
        for arch_key in self._families:
            prefix = arch_key.lower().replace("forcausallm", "").replace(
                "forconditionalgeneration", "").replace("formaskedlm", "")
            self._prefix_index[prefix] = arch_key

    # ── Lookup principale ─────────────────────────────────────────────────────
    def resolve(self, architecture: str, repo_id: str = "") -> ConversionProfile:
        """
        Risolve il profilo migliore per un'architettura.
        Se architettura assente/sconosciuta, tenta match per prefisso nome modello.
        """
        match_confidence = "exact"

        # 1. Match esatto su architectures[0]
        family = self._families.get(architecture)

        # 2. Match per prefisso architettura (es. Phi3SmallForCausalLM → Phi3)
        if not family and architecture:
            arch_lower = architecture.lower()
            for prefix, key in self._prefix_index.items():
                if arch_lower.startswith(prefix) or prefix in arch_lower:
                    family = self._families[key]
                    match_confidence = "family"
                    log.info(f"Arch match per prefisso: {architecture} → {key}")
                    break

        # 3. Fallback su nome modello (es. "phi3.5" nel repo_id)
        if not family and repo_id:
            repo_lower = repo_id.lower()
            for prefix, key in self._prefix_index.items():
                if prefix in repo_lower:
                    family = self._families[key]
                    match_confidence = "family"
                    log.info(f"Arch match per nome repo: {repo_id} → {key}")
                    break

        # 4. Fallback generico LLM
        if not family:
            family = self._families.get("LlamaForCausalLM", {})
            match_confidence = "unknown"
            log.warning(f"Architettura sconosciuta '{architecture}' per {repo_id}, "
                        "uso profilo generico LLM")

        presets = self._build_presets(family)
        return ConversionProfile(
            architecture      = architecture,
            family_display    = family.get("display_name", architecture),
            category          = family.get("category", "llm_chat"),
            task              = family.get("task", "text-generation-with-past"),
            presets           = presets,
            default_preset    = family.get("default_preset", "int4_balanced"),
            official_reference= family.get("official_reference"),
            match_confidence  = match_confidence,
            notes             = family.get("notes", ""),
            supported_formats = family.get("supported_formats", ["fp16", "int8", "int4"]),
        )

    def _build_presets(self, family: dict) -> list[ConversionPreset]:
        raw_presets = family.get("presets", {})
        result = []
        for name, cfg in raw_presets.items():
            label = _PRESET_LABELS.get(name, name)
            result.append(ConversionPreset(
                name          = name,
                weight_format = cfg["weight_format"],
                extra_flags   = cfg.get("extra_flags", []),
                display_label = label,
            ))
        return result

    def list_categories(self) -> list[tuple[str, str]]:
        """Ritorna [(key, display_label), ...]"""
        seen = set()
        result = []
        for fam in self._families.values():
            cat = fam.get("category", "llm_chat")
            if cat not in seen:
                seen.add(cat)
                result.append((cat, self._category_labels.get(cat, cat)))
        return result

    def known_architectures(self) -> list[str]:
        return list(self._families.keys())
