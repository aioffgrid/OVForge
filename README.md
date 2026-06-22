# OVForge — OpenVINO Model Manager

GUI desktop (PyQt6) per navigare, scaricare e convertire modelli LLM per OpenVINO/Optimum-Intel.

## Struttura

```
ovforge/
├── main.py                     # Entrypoint
├── run.sh                      # Launcher (auto-discovery Python + Wayland/X11)
├── requirements.txt
├── profiles.json               # Profili architettura → flag optimum-cli
├── data/
│   ├── cache.db                # SQLite: catalogo modelli + settings + size cache
│   └── ovforge.log             # Log rotante (5MB × 3)
├── hf_client.py                # HF API + cache SQLite
├── profile_resolver.py         # Lookup architettura → profilo conversione
├── conversion_engine.py        # subprocess optimum-cli + download file-per-file
├── cache_manager.py            # Scanner cartelle locali: stato IR/RAW + integrità
├── cache_panel.py              # Dialog gestione cache locale
├── conversion_log_dialog.py    # Dialog log completo conversione (non modale)
├── main_window.py              # Finestra principale
├── filter_panel.py             # Sidebar filtri (sinistra)
├── catalog_panel.py            # Tabella modelli con ctx menu + doppio click
├── detail_panel.py             # Info + azioni (destra)
├── job_panel.py                # Coda job con progress bar (basso)
├── flag_panel.py               # Chip flag opzionali optimum-cli
├── readme_viewer.py            # Model card HF (WebEngine o QTextBrowser fallback)
├── inference_tester.py         # Test sintetico tok/s post-conversione
└── settings_dialog.py          # Token HF, path env, cartella output
```

## Setup

### Opzione A — virtualenv dedicato (raccomandato)

```bash
# Crea env nella cartella del progetto
python3 -m venv .venv
source .venv/bin/activate

# Dipendenze UI
pip install PyQt6 PyQt6-WebEngine huggingface_hub markdown

# Stack conversione OpenVINO
pip install "optimum-intel[openvino]" nncf

# Avvia
./run.sh
```

`run.sh` rileva automaticamente `.venv/bin/python3` nella stessa cartella.

### Opzione B — env esterno già attivato

```bash
# Attiva il tuo env (es. conda, virtualenv)
source /path/to/env/bin/activate

# Avvia (usa il python3 attivo nel PATH)
./run.sh
# oppure direttamente:
python3 main.py
```

### Configurazione path manuale (opzionale)

Se `optimum-cli` non viene trovato in automatico, vai in **⚙ Impostazioni**
e specifica il path manualmente. Il bottone "Verifica configurazione" esegue
`optimum-cli --version` e mostra la versione di OpenVINO installata.

## Funzionalità

### Catalogo modelli
- **IR OpenVINO** (org `OpenVINO/` su HF): già convertiti, download diretto con resume
- **Raw HuggingFace**: qualsiasi modello, con rilevamento architettura e profilo conversione

### Download con resume
I modelli IR vengono scaricati file per file con progress reale in byte.
Se il download viene interrotto, alla ripartenza i file già presenti
con dimensione corretta vengono saltati automaticamente.

### Cache locale
Il pannello **📁 Cache Locale** scansiona una cartella e classifica i modelli trovati:
- **IR completo** → pronto per test inferenza
- **IR parziale** → file mancanti, resume disponibile
- **RAW completo** → conversione da locale (no re-download)
- **RAW parziale** → download interrotto, resume disponibile

### Conversione
- Preset qualità: FP16, INT8, INT4 Bilanciato, INT4 Quality (AWQ)
- Flag opzionali via chip interattivi (ratio, group-size, AWQ, dataset…)
- Log completo in dialog dedicato, riaperto dal bottone 📋 nel job panel
- VLM: opzione "Solo LLM" per escludere il vision encoder (-60% dimensione)

### Output auto-organizzato
L'utente sceglie una **cartella base** — le sottocartelle vengono create automaticamente:
- Download IR: `{base}/{model_name}/`
- Conversione: `{base}/{model_name}-{format}-ov/`

### Filtri catalogo
- Fonte: IR convertito / Raw da convertire
- Categoria: LLM Chat, Embedding, STT, VLM, Diffusion
- Formato: FP32, FP16, INT8, INT4, ONNX, SafeTensors
- Fascia parametri: 0–4B | 5–9B | 10–14B | 15–36B
- Dimensione file (GB): slider range
- Doppio click sulla riga → apre Model Card
- Tasto destro → menu contestuale (Model Card, apri su HF, copia ID, scarica/converti)

## Note tecniche

- **Auto-discovery** `optimum-cli`: cerca prima in `bin/` accanto a `sys.executable`,
  poi nel PATH di sistema, poi usa il path manuale da Settings se configurato
- **Size resolution**: lazy al click sul modello, cachata in SQLite
- **Catalogo OpenVINO**: refresh ogni 6h, forzabile dal pulsante ↻
- **Database**: SQLite WAL mode in `data/cache.db` — safe per accessi concorrenti
- **Log**: `data/ovforge.log` rotante 5MB × 3 backup
