"""
HF API client con cache SQLite locale.
- Catalogo OpenVINO org: refresh esplicito, dati completi
- Ricerca raw HF: query live, size lazy on-demand
- Size totale: sum(sibling.lfs.size) via model_info(files_metadata=True)
"""

import json
import sqlite3
import time
import re
import logging
from pathlib import Path
from typing import Optional
from dataclasses import dataclass, field

log = logging.getLogger(__name__)

# ── Dataclass canonico per un modello nel catalogo ────────────────────────────
@dataclass
class ModelEntry:
    repo_id: str
    author: str
    model_name: str
    is_converted: bool          # True = già IR OpenVINO
    architecture: str           # es. "Qwen3ForCausalLM"
    category: str               # llm_chat | embedding | stt | vlm | diffusion
    quant_format: str           # fp16 | int8 | int4 | fp32 | raw
    param_billions: float       # es. 3.8, 7.0, 0.0 se ignoto
    size_gb: float              # -1.0 = non ancora risolto
    tags: list = field(default_factory=list)
    gated: bool = False
    likes: int = 0
    downloads: int = 0
    last_modified: str = ""

# ── Regex per estrarre parametri dal nome del repo ────────────────────────────
_PARAM_B_RE = re.compile(r'(\d+\.?\d*)\s*[Bb](?:[_\-\s]|$|[a-z])', re.IGNORECASE)
_PARAM_M_RE = re.compile(r'(\d+\.?\d*)\s*[Mm](?:[_\-\s]|$|[a-z])', re.IGNORECASE)

def _parse_param_billions(repo_id: str) -> float:
    """
    Estrae B-params dal nome modello.
    Supporta: '4B' → 4.0, '350M' → 0.35, '1.5B' → 1.5
    Usa -1.0 come sentinella "non trovato" (distinto da 0.0 che non ha senso).
    """
    name = repo_id.split("/")[-1]

    # cerca Xb / X.Yb
    m = _PARAM_B_RE.search(name)
    if m:
        return float(m.group(1))

    # cerca XM / X.YM → converti in B
    m = _PARAM_M_RE.search(name)
    if m:
        return round(float(m.group(1)) / 1000.0, 3)

    # fallback keyword esplicite
    name_lower = name.lower()
    for token, val in [
        ("72b", 72.0), ("70b", 70.0), ("32b", 32.0), ("30b", 30.0),
        ("14b", 14.0), ("13b", 13.0), ("8b", 8.0), ("7b", 7.0),
        ("4b", 4.0), ("3b", 3.0), ("2b", 2.0), ("1b", 1.0),
    ]:
        if token in name_lower:
            return val

    return -1.0  # sconosciuto — distinto da 0.0

def _parse_quant_from_name(repo_id: str) -> str:
    """Deduce il formato di quantizzazione/libreria dal nome e dai tag del repo."""
    name = repo_id.lower()
    if "int4" in name or "4bit" in name: return "int4"
    if "int8" in name or "8bit" in name: return "int8"
    if "fp16" in name or "float16" in name: return "fp16"
    if "fp32" in name or "float32" in name: return "fp32"
    if "-ov" in name or "_ov" in name: return "fp16"
    return "raw"

def _detect_convertible_format(tags: list, repo_id: str) -> str:
    """
    Determina il formato convertibile di un modello raw HF.
    Ritorna: "onnx" | "safetensors" | "pytorch" | "raw"
    Priorità: onnx > safetensors > pytorch (tutti convertibili via optimum-cli)
    """
    tags_lower = [t.lower() for t in tags]
    name_lower = repo_id.lower()

    if "onnx" in tags_lower or "onnx" in name_lower:
        return "onnx"
    if "safetensors" in tags_lower:
        return "safetensors"
    if "pytorch" in tags_lower or "transformers" in tags_lower:
        return "pytorch"
    return "raw"

def _parse_category_from_tags(tags: list, arch: str) -> str:
    """Determina categoria da tags HF e/o architettura."""
    t = " ".join(tags).lower()
    arch_lower = (arch or "").lower()
    if any(x in t for x in ["automatic-speech-recognition", "asr"]) or "whisper" in arch_lower:
        return "stt"
    if any(x in t for x in ["image-text-to-text", "visual-question-answering"]) or \
       any(x in arch_lower for x in ["llava", "vl", "vision"]):
        return "vlm"
    if any(x in t for x in ["feature-extraction", "sentence-similarity", "embedding"]) or \
       "bert" in arch_lower:
        return "embedding"
    if any(x in t for x in ["text-to-image", "diffusion"]):
        return "diffusion"
    return "llm_chat"

# ── Schema SQLite ─────────────────────────────────────────────────────────────
_DDL = """
CREATE TABLE IF NOT EXISTS models (
    repo_id         TEXT PRIMARY KEY,
    author          TEXT NOT NULL,
    model_name      TEXT NOT NULL,
    is_converted    INTEGER NOT NULL DEFAULT 0,
    architecture    TEXT DEFAULT '',
    category        TEXT DEFAULT 'llm_chat',
    quant_format    TEXT DEFAULT 'raw',
    param_billions  REAL DEFAULT 0.0,
    size_gb         REAL DEFAULT -1.0,
    tags            TEXT DEFAULT '[]',
    gated           INTEGER DEFAULT 0,
    likes           INTEGER DEFAULT 0,
    downloads       INTEGER DEFAULT 0,
    last_modified   TEXT DEFAULT '',
    cached_at       REAL DEFAULT 0.0
);
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);
"""

# ── Client principale ─────────────────────────────────────────────────────────
class HFClient:
    OPENVINO_ORG = "OpenVINO"
    CATALOG_TTL  = 3600 * 6   # refresh ogni 6h se non forzato

    def __init__(self, db_path: Path):
        self.db_path = db_path
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        # WAL mode: read concorrenti sicure, write atomiche
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")   # WAL + NORMAL = safe + veloce
        self._conn.executescript(_DDL)
        # migrazione sentinel: param_billions=0.0 era il vecchio "sconosciuto",
        # ora -1.0. Corregge DB scritti prima della fix.
        self._conn.execute(
            "UPDATE models SET param_billions=-1.0 WHERE param_billions=0.0"
        )
        self._conn.commit()
        self._api = None   # lazy init — non importa huggingface_hub finché non serve

    def _get_api(self):
        if self._api is None:
            from huggingface_hub import HfApi
            token = self._get_meta("hf_token")
            self._api = HfApi(token=token or None)
        return self._api

    # ── Meta KV store ──────────────────────────────────────────────────────────
    def _get_meta(self, key: str) -> Optional[str]:
        row = self._conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row["value"] if row else None

    def _set_meta(self, key: str, value: str):
        self._conn.execute(
            "INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)", (key, value)
        )
        self._conn.commit()

    def set_hf_token(self, token: str):
        self._set_meta("hf_token", token.strip())
        self._api = None   # forza reinit con nuovo token

    def get_hf_token(self) -> str:
        return self._get_meta("hf_token") or ""

    def get_cache_scan_dir(self) -> str:
        """Ultima cartella scansionata dal CachePanel."""
        return self._get_meta("cache_scan_dir") or str(Path.home())

    def set_cache_scan_dir(self, path: str):
        if path:
            self._set_meta("cache_scan_dir", path)

    def get_output_base_dir(self) -> str:
        """Cartella radice per download e conversioni."""
        return self._get_meta("output_base_dir") or str(Path.home())

    def set_output_base_dir(self, path: str):
        if path:
            self._set_meta("output_base_dir", path)

    def get_env_cli_path(self) -> str:
        """Path manuale a optimum-cli (vuoto = auto-discovery)."""
        return self._get_meta("env_cli_path") or ""

    def set_env_cli_path(self, path: str):
        self._set_meta("env_cli_path", path.strip())

    def get_env_python_path(self) -> str:
        """Path manuale al Python dell'env (vuoto = sys.executable)."""
        return self._get_meta("env_python_path") or ""

    def set_env_python_path(self, path: str):
        self._set_meta("env_python_path", path.strip())

    # ── Refresh catalogo OpenVINO org ─────────────────────────────────────────
    def refresh_openvino_catalog(self, force: bool = False,
                                  progress_cb=None) -> int:
        """
        Scarica/aggiorna tutti i modelli dell'org OpenVINO da HF.
        Restituisce il numero di modelli aggiornati.
        progress_cb(current, total, repo_id) — opzionale per progress bar.
        """
        last = float(self._get_meta("catalog_refreshed_at") or 0)
        if not force and (time.time() - last) < self.CATALOG_TTL:
            log.info("Catalogo OpenVINO ancora fresco, skip refresh")
            return 0

        api = self._get_api()
        log.info("Fetching OpenVINO org models...")
        raw_models = list(api.list_models(
            author=self.OPENVINO_ORG,
            fetch_config=True,
            full=True
        ))

        total = len(raw_models)
        inserted = 0

        for i, m in enumerate(raw_models):
            if progress_cb:
                progress_cb(i + 1, total, m.id)

            arch = ""
            if m.config and isinstance(m.config, dict):
                archs = m.config.get("architectures", [])
                arch = archs[0] if archs else ""

            tags = list(m.tags or [])
            entry = ModelEntry(
                repo_id        = m.id,
                author         = self.OPENVINO_ORG,
                model_name     = m.id.split("/")[-1],
                is_converted   = True,
                architecture   = arch,
                category       = _parse_category_from_tags(tags, arch),
                quant_format   = _parse_quant_from_name(m.id),
                param_billions = _parse_param_billions(m.id),
                size_gb        = -1.0,   # resolved lazy
                tags           = tags,
                gated          = bool(getattr(m, "gated", False)),
                likes          = getattr(m, "likes", 0) or 0,
                downloads      = getattr(m, "downloads", 0) or 0,
                last_modified  = str(getattr(m, "lastModified", "")),
            )
            self._upsert_model(entry)
            inserted += 1

        self._set_meta("catalog_refreshed_at", str(time.time()))
        self._conn.commit()
        log.info(f"Catalogo OpenVINO: {inserted} modelli aggiornati")
        return inserted

    # ── Ricerca raw HF ────────────────────────────────────────────────────────
    def search_raw_models(self, query: str, limit: int = 80) -> list[ModelEntry]:
        """
        Cerca modelli convertibili su HF per la query data.
        Include: transformers (safetensors/pytorch), onnx.
        Esclude: org OpenVINO (già nel catalogo IR).
        Deduplicato per repo_id.
        """
        api = self._get_api()
        seen = {}   # repo_id → ModelEntry, per dedup

        # Ricerca 1: modelli con safetensors (transformers standard, il bulk)
        # Ricerca 2: modelli onnx puri
        search_configs = [
            {"search": query, "filter": ["safetensors"], "limit": limit},
            {"search": query, "filter": ["onnx"],        "limit": limit // 2},
        ]

        for cfg in search_configs:
            try:
                raw = list(api.list_models(
                    search       = cfg["search"],
                    filter       = cfg["filter"],
                    fetch_config = True,
                    full         = True,
                    limit        = cfg["limit"],
                ))
            except Exception as e:
                log.warning(f"HF search ({cfg['filter']}) error: {e}")
                continue

            for m in raw:
                if m.id in seen:
                    continue
                if m.id.startswith("OpenVINO/"):
                    continue
                # MLX = Apple Silicon only, non convertibile con optimum-cli
                tags_set = {t.lower() for t in (m.tags or [])}
                if "mlx" in tags_set or "-mlx" in m.id.lower():
                    continue

                arch = ""
                if m.config and isinstance(m.config, dict):
                    archs = m.config.get("architectures", [])
                    arch = archs[0] if archs else ""

                tags = list(m.tags or [])
                fmt = _detect_convertible_format(tags, m.id)

                entry = ModelEntry(
                    repo_id        = m.id,
                    author         = m.id.split("/")[0] if "/" in m.id else "",
                    model_name     = m.id.split("/")[-1],
                    is_converted   = False,
                    architecture   = arch,
                    category       = _parse_category_from_tags(tags, arch),
                    quant_format   = fmt,   # onnx | safetensors | pytorch | raw
                    param_billions = _parse_param_billions(m.id),
                    size_gb        = -1.0,
                    tags           = tags,
                    gated          = bool(getattr(m, "gated", False)),
                    likes          = getattr(m, "likes", 0) or 0,
                    downloads      = getattr(m, "downloads", 0) or 0,
                    last_modified  = str(getattr(m, "lastModified", "")),
                )
                seen[m.id] = entry
                self._upsert_model(entry)

        self._conn.commit()
        # ordina per likes desc
        return sorted(seen.values(), key=lambda e: e.likes, reverse=True)

    # ── Size resolution lazy ──────────────────────────────────────────────────
    def resolve_size(self, repo_id: str) -> float:
        """
        Calcola la dimensione totale del repo sommando i .lfs.size di ogni file.
        Risultato cachato in SQLite. Ritorna GB (float) o -1.0 su errore.
        """
        # controlla cache
        row = self._conn.execute(
            "SELECT size_gb FROM models WHERE repo_id=?", (repo_id,)
        ).fetchone()
        if row and row["size_gb"] > 0:
            return row["size_gb"]

        api = self._get_api()
        try:
            info = api.model_info(repo_id, files_metadata=True)
            total_bytes = 0
            for sibling in (info.siblings or []):
                if sibling.lfs:
                    total_bytes += sibling.lfs.size
                elif hasattr(sibling, "size") and sibling.size:
                    total_bytes += sibling.size
            size_gb = round(total_bytes / (1024 ** 3), 2) if total_bytes > 0 else -1.0
        except Exception as e:
            log.warning(f"Size resolution failed for {repo_id}: {e}")
            size_gb = -1.0

        self._conn.execute(
            "UPDATE models SET size_gb=? WHERE repo_id=?", (size_gb, repo_id)
        )
        self._conn.commit()
        return size_gb

    # ── Query catalogo locale ─────────────────────────────────────────────────
    def query_catalog(self,
                       is_converted: Optional[bool] = None,
                       category: Optional[str] = None,
                       quant_formats: Optional[list] = None,
                       param_min: float = 0.0,
                       param_max: float = 1000.0,
                       size_min_gb: float = 0.0,
                       size_max_gb: float = 9999.0,
                       search_text: str = "") -> list[ModelEntry]:
        """
        Filtra il catalogo locale SQLite.
        size_max_gb: ignora modelli con size -1 (non ancora risolti) solo se
                     il filtro è più restrittivo di 9999.
        """
        conditions = []
        params = []

        if is_converted is not None:
            conditions.append("is_converted = ?")
            params.append(1 if is_converted else 0)

        if category:
            conditions.append("category = ?")
            params.append(category)

        if quant_formats:
            placeholders = ",".join("?" * len(quant_formats))
            conditions.append(f"quant_format IN ({placeholders})")
            params.extend(quant_formats)

        if param_min > 0 or param_max < 1000.0:
            # -1.0 = sconosciuto: incluso solo nella fascia 0-4B
            if param_min == 0.0:
                conditions.append(
                    "((param_billions >= ? AND param_billions <= ?) OR param_billions = -1.0)"
                )
            else:
                conditions.append(
                    "(param_billions >= ? AND param_billions <= ?)"
                )
            params.extend([param_min, param_max])

        if size_max_gb < 9999.0:
            # include anche quelli non risolti (-1) se filtro non è rigido
            conditions.append("(size_gb <= ? OR size_gb = -1.0)")
            params.append(size_max_gb)
        if size_min_gb > 0:
            conditions.append("(size_gb >= ? OR size_gb = -1.0)")
            params.append(size_min_gb)

        if search_text.strip():
            conditions.append("(repo_id LIKE ? OR architecture LIKE ?)")
            pat = f"%{search_text.strip()}%"
            params.extend([pat, pat])

        where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
        sql = f"SELECT * FROM models {where} ORDER BY likes DESC, param_billions DESC LIMIT 500"

        rows = self._conn.execute(sql, params).fetchall()
        return [self._row_to_entry(r) for r in rows]

    def get_model(self, repo_id: str) -> Optional[ModelEntry]:
        row = self._conn.execute(
            "SELECT * FROM models WHERE repo_id=?", (repo_id,)
        ).fetchone()
        return self._row_to_entry(row) if row else None

    def catalog_count(self) -> dict:
        rows = self._conn.execute(
            "SELECT is_converted, COUNT(*) as n FROM models GROUP BY is_converted"
        ).fetchall()
        result = {"converted": 0, "raw": 0}
        for r in rows:
            if r["is_converted"]:
                result["converted"] = r["n"]
            else:
                result["raw"] = r["n"]
        return result

    def last_refresh_ts(self) -> float:
        v = self._get_meta("catalog_refreshed_at")
        return float(v) if v else 0.0

    # ── Helpers ───────────────────────────────────────────────────────────────
    def _upsert_model(self, e: ModelEntry):
        self._conn.execute("""
            INSERT OR REPLACE INTO models
                (repo_id, author, model_name, is_converted, architecture,
                 category, quant_format, param_billions, size_gb, tags,
                 gated, likes, downloads, last_modified, cached_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            e.repo_id, e.author, e.model_name,
            1 if e.is_converted else 0,
            e.architecture, e.category, e.quant_format,
            e.param_billions, e.size_gb,
            json.dumps(e.tags),
            1 if e.gated else 0,
            e.likes, e.downloads, e.last_modified,
            time.time()
        ))

    def _row_to_entry(self, row) -> ModelEntry:
        return ModelEntry(
            repo_id        = row["repo_id"],
            author         = row["author"],
            model_name     = row["model_name"],
            is_converted   = bool(row["is_converted"]),
            architecture   = row["architecture"] or "",
            category       = row["category"] or "llm_chat",
            quant_format   = row["quant_format"] or "raw",
            param_billions = row["param_billions"] or 0.0,
            size_gb        = row["size_gb"] if row["size_gb"] is not None else -1.0,
            tags           = json.loads(row["tags"] or "[]"),
            gated          = bool(row["gated"]),
            likes          = row["likes"] or 0,
            downloads      = row["downloads"] or 0,
            last_modified  = row["last_modified"] or "",
        )

    def close(self):
        self._conn.close()
