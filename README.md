# OVForge — OpenVINO Model Manager

GUI desktop (PyQt6) per navigare, scaricare e convertire modelli LLM per OpenVINO/Optimum-Intel.

## Struttura

```
ovforge/
├── main.py                    # Entrypoint: python main.py
├── requirements.txt
├── data/
│   ├── profiles.json          # Profili architettura → flag optimum-cli
│   ├── cache.db               # SQLite: catalogo modelli + size cache
│   └── ovforge.log
├── core/
│   ├── hf_client.py           # HF API + cache SQLite
│   ├── profile_resolver.py    # Lookup architettura → profilo conversione
│   └── conversion_engine.py   # subprocess optimum-cli + download
└── ui/
    ├── main_window.py         # Finestra principale
    ├── filter_panel.py        # Sidebar filtri (sinistra)
    ├── catalog_panel.py       # Tabella modelli (centro)
    ├── detail_panel.py        # Info + azioni (destra)
    ├── job_panel.py           # Coda job con progress bar (basso)
    └── settings_dialog.py     # Token HF e config
```

## Setup

```bash
# 1. Installa dipendenze UI
pip install PyQt6 huggingface_hub

# 2. Installa stack conversione (nell'env host)
pip install "optimum-intel[openvino]" nncf

# 3. Avvia
cd ovforge
python main.py
```

## Funzionalità

### Catalogo modelli
- **IR OpenVINO** (org `OpenVINO/` su HF): già convertiti, download diretto
- **Raw HuggingFace**: qualsiasi modello, con rilevamento architettura e profilo conversione consigliato

### Filtri
- Fonte: IR convertito / Raw da convertire
- Categoria: LLM Chat, Embedding, STT, VLM, Diffusion
- Formato: FP32, FP16, INT8, INT4, RAW
- Fascia parametri: 0–4B | 5–9B | 10–14B | 15–36B
- Dimensione file (GB): slider range
- Ricerca testo libera

### Dimensione modelli
La dimensione totale viene calcolata sommando i metadati LFS di ogni file
(`model_info(files_metadata=True)`) — stessa logica del tooltip HF.
Il calcolo è lazy (on-demand per click) e cachato in SQLite.

### Profili conversione
Per ogni architettura sono definiti preset:
- **FP16**: conversione diretta, qualità massima, più pesante
- **INT8**: compressione 8-bit, qualità alta
- **INT4 Bilanciato**: default, buona qualità/velocità
- **INT4 Quality**: AWQ + scale estimation, qualità massima (lento, richiede dataset calibrazione)

Per modelli raw senza architettura nota, il sistema fa match per famiglia
e propone il profilo del modello ufficiale più vicino.

### Jobs
Ogni download/conversione gira in QThread separato con:
- Progress bar live (parsing stdout optimum-cli)
- Fase corrente (loading / exporting / quantizing / saving / done)
- Pulsante annulla in qualsiasi momento

## Note tecniche

- **Size resolution**: `api.model_info(repo_id, files_metadata=True)` → `sum(s.lfs.size)`
- **Catalogo OpenVINO**: refresh ogni 6h (configurabile in `HFClient.CATALOG_TTL`)
- **Database**: SQLite locale in `data/cache.db`, nessuna dipendenza esterna
- **Subprocess**: optimum-cli deve essere nel PATH dell'ambiente Python host
