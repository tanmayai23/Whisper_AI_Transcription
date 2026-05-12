# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Running the app

```powershell
pip install -r requirements.txt

# Quick start (small model, avoids the 3 GB large-v3 download)
$env:WHISPER_MODEL_SIZE="tiny"; python run_local.py

# Default run (uses small model locally, see run_local.py defaults)
python run_local.py
```

Open <http://127.0.0.1:5000>.

`run_local.py` sets `WHISPER_MODEL_SIZE=small` as a fallback default only — real env vars and `.env` take precedence. The `.env.example` defaults to `large-v3`.

## Regenerating the Colab notebook

Whenever `backend/` or `frontend/` changes, regenerate the notebook so it stays in sync:

```bash
python build_notebook.py
```

## Architecture

This is a single-process Flask app with an in-memory job registry, served behind the Flask dev server (`threaded=True`).

### Request flow

1. **`POST /transcribe`** — saves the upload to a temp dir, creates a job entry in `JOBS` dict, spawns a `threading.Thread` running `_worker()`, returns `202 {"job_id": "..."}`.
2. **`GET /progress/<job_id>`** (SSE) — streams `_SSE_TICK`-interval `data:` ticks from `JOBS`; ends with `event: done` (full result payload) or `event: error`.
3. **`GET /download/<filename>`** — safe-joined serve from `OUTPUT_DIR`.

### Key modules

| File | Role |
|---|---|
| `backend/config.py` | All settings read from env/`.env` at import time. `resolve_device()` and `resolve_compute_type()` pick CUDA vs CPU at startup. |
| `backend/transcriber.py` | Model cache (`_models` dict, `_models_lock`), `_inference_lock` (serialises transcriptions), output renderers (`render_srt/vtt/txt/txt_ts/tsv/json`), SHA-256 file cache (`file_sha256` → `cache_key`), `cleanup_outputs()` TTL sweeper. |
| `backend/app.py` | Flask routes, `JOBS` registry with `_create_job/_set_job/_get_job/_prune_jobs`, SSE stream generator. |
| `frontend/app.js` | Fetches `/api/config` on load to populate dropdowns dynamically. Submits via `FormData` → `POST /transcribe`, then opens an `EventSource` on `/progress/<job_id>`. |
| `run_local.py` | Entry point for local dev; sets env defaults then calls `backend.app.main()`. |
| `build_notebook.py` | Generates `whisper_ai_with_beautifull_web_ui.ipynb` by `%%writefile`-ing the real source into Colab cells. |

### Caching

Results are keyed by `SHA-256(file bytes) + JSON(transcription options)` — a cache hit skips the model entirely and returns the previously written output file. Cache files live in `OUTPUT_DIR` (default `./outputs`) and are swept on each request and at startup after `OUTPUT_TTL_HOURS`.

### Model loading

`get_model(size)` is lazy and lock-guarded — the model is downloaded and built once per size per process lifetime and reused. With `WHISPER_BATCHED=true` on CUDA, the model is wrapped in `BatchedInferencePipeline` for ~3–4× throughput.

### Concurrency limits

The single `_inference_lock` serialises all transcription calls. This is intentional for the single-process dev server; it is not suitable for multi-user deployments (see README "Going further").

## Environment variables

See `.env.example` for the full list. The most-used ones:

| Variable | Default | Notes |
|---|---|---|
| `WHISPER_MODEL_SIZE` | `large-v3` | `tiny/base/small/medium/large-v2/large-v3` |
| `WHISPER_DEVICE` | `auto` | `auto/cpu/cuda` |
| `WHISPER_BATCHED` | `false` | GPU speed-up via `BatchedInferencePipeline` |
| `MAX_UPLOAD_MB` | `500` | Enforced by Flask `MAX_CONTENT_LENGTH` |
| `OUTPUT_TTL_HOURS` | `6` | Expired files swept on each request |
| `PORT` | `5000` | |
| `NGROK_AUTHTOKEN` | _(empty)_ | Only used by the Colab notebook |
