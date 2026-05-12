# Whisper Transcribe

Fast, accurate audio & video **transcription and translation** powered by
[`faster-whisper`](https://github.com/SYSTRAN/faster-whisper) (CTranslate2 build of
OpenAI Whisper), with a premium glassmorphism web UI — drag & drop a file, watch
**live progress**, preview the transcript, and download it as **SRT / VTT / TXT /
TXT+timestamps / TSV / JSON**.

```
┌──────────────────────────────────────────────────┐
│  ◐  Whisper Transcribe                           │
│  ╭────────── Transcribe ──────────╮  ╭ Result ──╮│
│  │  ⬆  drag & drop audio/video   │  │ lang …   ││
│  │  [language ▾] [format ▾] [⚙ model ▾]        ││
│  │  ◯ translate   ▸ advanced      │  │ text …   ││
│  │  ▓▓▓▓▓▓▓░░░  62%  · ~1:12 left │  │ copy ⧉  ││
│  ╰────────────────────────────────╯  │ down ⬇  ││
│                                       ╰──────────╯│
└──────────────────────────────────────────────────┘
```

---

## What's in here

```
backend/
  config.py        env-driven settings (.env supported)
  transcriber.py   model loading (lazy, lock-guarded, cached per size),
                   transcription with progress callback, format writers
                   (srt/vtt/txt/txt_ts/tsv/json — fixed for >24h media),
                   SHA-256 result cache, output TTL cleanup
  app.py           Flask app: serves the frontend + the API (see below)
frontend/
  index.html       single page, inline SVG icons, no CDN JavaScript
  styles.css       glassmorphism, animated gradient, light/dark, a11y, reduced-motion
  app.js           drag&drop + validation, FormData → /transcribe, SSE progress, results
run_local.py       launch locally on http://127.0.0.1:5000 (no ngrok)
build_notebook.py  regenerates the Colab notebook from backend/ + frontend/ (run after any source change)
requirements.txt   Python deps
.env.example       copy to .env
samples/           test fixtures (gitignored)
whisper_ai_with_beautifull_web_ui.ipynb   modernized Google Colab notebook
```

### API

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/` | the web UI |
| `GET` | `/assets/<file>` | UI assets (`styles.css`, `app.js`) |
| `GET` | `/health` | liveness + device/model info |
| `GET` | `/api/config` | models, languages, formats, upload limit (the UI builds its dropdowns from this) |
| `POST` | `/transcribe` | multipart upload → `202 {"job_id": "..."}` |
| `GET` | `/progress/<job_id>` | **Server-Sent Events**: periodic `data:` ticks, then `event: done` (full result) or `event: error` |
| `GET` | `/download/<filename>` | download a generated transcript (path-traversal-safe) |

`POST /transcribe` form fields: `file` (required), `language` (`auto` or a code),
`format` (`srt`/`vtt`/`txt`/`txt_ts`/`tsv`/`json`), `model_size`, `translate` (`on`),
`word_timestamps` (`on`), `no_condition` (`on`, disables conditioning on previous text
to reduce hallucination loops).

---

## Run locally

Requires **Python 3.9+**. No system `ffmpeg` needed — PyAV (bundled with
`faster-whisper`) handles decoding. A CUDA GPU is optional but much faster.

```bash
pip install -r requirements.txt

# optional: copy .env.example to .env and edit it

# start (downloads the chosen model on first use)
python run_local.py
```

Open <http://127.0.0.1:5000>.

`run_local.py` defaults to the `small` model so the first run is quick. Override
it for higher accuracy:

**macOS / Linux**
```bash
WHISPER_MODEL_SIZE=large-v3 python run_local.py
```

**Windows PowerShell**
```powershell
$env:WHISPER_MODEL_SIZE="large-v3"; python run_local.py
```

Model sizes, smallest → largest: `tiny` (~75 MB, fastest) · `base` · `small` ·
`medium` · `large-v2` · `large-v3` (~3 GB, most accurate). You can also switch
models per request from the **Model** dropdown in the UI.

### Useful environment variables

See `.env.example` for the full list. Highlights: `WHISPER_MODEL_SIZE`,
`WHISPER_DEVICE` (`auto`/`cpu`/`cuda`), `WHISPER_COMPUTE_TYPE`, `MAX_UPLOAD_MB`,
`OUTPUT_TTL_HOURS`, `PORT`, and — GPU only — `WHISPER_BATCHED=true` to use
`faster-whisper`'s `BatchedInferencePipeline` for a ~3–4× speed-up.

### Troubleshooting

| Symptom | Fix |
|---|---|
| `ModuleNotFoundError` on startup | `pip install -r requirements.txt` |
| Model download stalls or fails | Check your internet connection and free disk space (`large-v3` needs ~3 GB) |
| `Address already in use` on port 5000 | `$env:PORT="8080"; python run_local.py` (PowerShell) or `PORT=8080 python run_local.py` (bash) |
| Transcription is very slow | Add `$env:WHISPER_MODEL_SIZE="tiny"` to use the fastest model |
| GPU not detected | Install CUDA-enabled `ctranslate2` and set `WHISPER_DEVICE=cuda` |

---

## Run on Google Colab (free GPU)

Open `whisper_ai_with_beautifull_web_ui.ipynb` in Colab, set the runtime to **GPU**,
then **Runtime → Run all** (or `Ctrl+F9`). The notebook writes the same backend +
frontend into `/content/whisper-app/`, loads the model, and prints an `ngrok` URL
you can open in your browser.

**You must provide your own ngrok auth token.** Either:

- add it as a Colab **Secret** named `NGROK_AUTHTOKEN` (recommended), or
- set the `NGROK_AUTHTOKEN` cell variable.

> 🔐 **Security note:** earlier versions of this notebook had a personal ngrok auth
> token hard-coded in the `run.py` cell. That has been removed. **If that token was
> ever yours, revoke it now** at <https://dashboard.ngrok.com/tunnels/authtokens>.

---

## Notes & limits

- **Concurrency:** this ships with Flask's single-process dev server (`threaded=True`)
  and an in-process job registry; transcriptions are serialised by a lock. Great for
  personal/Colab use — for a multi-user deployment, see "Going further" below.
- **Caching:** results are keyed by `SHA-256(file) + options`, so re-submitting the
  same file with the same settings returns instantly. Outputs older than
  `OUTPUT_TTL_HOURS` are swept on each request and at startup.
- **Security hardening already in place:** `secure_filename` on uploads,
  `send_from_directory` (safe-join) on downloads, `MAX_CONTENT_LENGTH` enforced,
  CPU-safe compute type, no secrets in source.

---

## Deploy to the cloud

### Render *(recommended — free tier, full transcription)*

1. Fork / push this repo to GitHub.
2. Create a new **Web Service** on [Render](https://render.com) and connect the repo.
3. Render auto-detects `render.yaml` — click **Deploy**.

The `render.yaml` in this repo sets `HOST=0.0.0.0`, `WHISPER_MODEL_SIZE=small`, and lets Render inject the correct `PORT`. The `small` model downloads on first transcription (~250 MB, one-time).

### Docker *(self-host anywhere)*

```bash
docker build -t whisper-transcribe .
docker run -p 7860:7860 -v whisper_models:/app/whisper_models whisper-transcribe
```

Open <http://localhost:7860>. The model cache is persisted in the `whisper_models` volume so it survives container restarts.

Override the model:

```bash
docker run -p 7860:7860 -e WHISPER_MODEL_SIZE=large-v3 \
  -v whisper_models:/app/whisper_models whisper-transcribe
```

### Vercel *(full transcription via OpenAI Whisper API)*

The `vercel.json` in this repo deploys the full app to Vercel. Because `faster-whisper`
(~300 MB of C++ libraries) exceeds Vercel's 250 MB bundle limit, the Vercel build uses
the **OpenAI Whisper API** instead of a local model — the package size drops to ~5 MB.

**One-time setup:**

1. Get a free API key at <https://platform.openai.com/api-keys>.
2. In your Vercel project → **Settings → Environment Variables**, add:
   ```
   OPENAI_API_KEY = sk-...your key...
   ```
3. Redeploy (or it applies automatically on next push).

Cost: ~$0.006 per minute of audio (OpenAI `whisper-1` model). A 2-minute file costs
less than $0.02. New OpenAI accounts get $5 of free credit.

**Without `OPENAI_API_KEY`:** the UI loads and the API config/health endpoints work,
but transcription returns an error with instructions to set the key.

---

## Going further

- FastAPI + a real job queue (Celery/Redis or RQ) for true multi-user concurrency
- Speaker diarization (`pyannote.audio`) and an in-browser subtitle editor
- API-key auth + rate limiting before exposing it publicly
- A `pytest` suite + CI

## License

Provided as-is for personal and educational use. Whisper models © OpenAI; review
their licenses and `faster-whisper`'s before commercial use.
