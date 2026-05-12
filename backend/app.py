"""Flask web app: serves the frontend and the transcription API.

Endpoints
---------
GET  /                     → the single-page frontend
GET  /assets/<path>        → frontend static assets (css/js)
GET  /health               → liveness + device info
GET  /api/config           → models / languages / formats for the UI
POST /transcribe           → start a job, returns ``{"job_id": ...}`` (202)
GET  /progress/<job_id>    → Server-Sent Events stream of progress, ending in
                              an ``event: done`` (with the result) or ``event: error``
GET  /download/<filename>  → download a generated transcript (safe-joined)
"""
from __future__ import annotations

import json
import logging
import os
import sys
import tempfile
import threading
import time
import uuid

from flask import Flask, Response, jsonify, request, send_from_directory, stream_with_context
from flask_cors import CORS
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.utils import secure_filename

from . import config
from . import transcriber as T

try:  # make log output UTF-8 safe on Windows consoles (cp1252) too
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # pragma: no cover
    pass

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    stream=sys.stdout,
)
logger = logging.getLogger("whisper.app")

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")
OUTPUT_DIR = config.OUTPUT_DIR  # already absolute
os.makedirs(OUTPUT_DIR, exist_ok=True)

app = Flask(__name__, static_folder=None)
CORS(app)
app.config["MAX_CONTENT_LENGTH"] = max(1, config.MAX_UPLOAD_MB) * 1024 * 1024

# ── in-process job registry (lightweight; not a distributed queue) ───────────
JOBS: dict[str, dict] = {}
JOBS_LOCK = threading.Lock()
_JOB_TTL = 3600  # forget finished jobs after an hour
_SSE_TICK = 0.4
_SSE_MAX_TICKS = int(2 * 3600 / _SSE_TICK)  # stop streaming after ~2h


def _create_job(job_id: str, **fields) -> None:
    with JOBS_LOCK:
        JOBS[job_id] = dict(fields)


def _set_job(job_id: str, **fields) -> None:
    """Update an existing job; quietly ignore one that's already been pruned."""
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if job is not None:
            job.update(fields)


def _get_job(job_id: str) -> dict | None:
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        return dict(job) if job else None


def _prune_jobs() -> None:
    cutoff = time.time() - _JOB_TTL
    with JOBS_LOCK:
        stale = [jid for jid, j in JOBS.items()
                 if j.get("created", 0) < cutoff and j.get("state") in {"done", "error"}]
        for jid in stale:
            JOBS.pop(jid, None)


def _extension(filename: str) -> str:
    return os.path.splitext(filename)[1].lstrip(".").lower()


# ── frontend ─────────────────────────────────────────────────────────────────
@app.get("/")
def index():
    return send_from_directory(FRONTEND_DIR, "index.html")


@app.get("/assets/<path:filename>")
def assets(filename: str):
    return send_from_directory(FRONTEND_DIR, filename)


@app.get("/favicon.ico")
def favicon():
    return ("", 204)


# ── meta ─────────────────────────────────────────────────────────────────────
@app.get("/health")
def health():
    info = T.device_info()
    return jsonify(
        status="ok",
        device=info["device"],
        compute_type=info["compute_type"],
        default_model=config.MODEL_SIZE,
        loaded_models=T.loaded_models(),
    )


@app.get("/api/config")
def api_config():
    backend = "openai" if config.OPENAI_API_KEY else "local"
    return jsonify(
        models=config.AVAILABLE_MODELS,
        default_model=config.MODEL_SIZE,
        languages=config.LANGUAGES,
        language_names=config.LANGUAGE_NAMES,
        formats={k: v["label"] for k, v in config.OUTPUT_FORMATS.items()},
        default_format=config.DEFAULT_FORMAT,
        max_upload_mb=config.MAX_UPLOAD_MB,
        allowed_extensions=sorted(config.ALLOWED_EXTENSIONS),
        device=T.device_info()["device"],
        transcription_backend=backend,
    )


# ── transcription ────────────────────────────────────────────────────────────
@app.post("/transcribe")
def transcribe():
    _prune_jobs()
    T.cleanup_outputs()

    if "file" not in request.files:
        return jsonify(error="No file uploaded — the multipart field 'file' is missing."), 400
    upload = request.files["file"]
    if not upload or not upload.filename:
        return jsonify(error="No file selected."), 400

    ext = _extension(upload.filename)
    if ext not in config.ALLOWED_EXTENSIONS:
        allowed = ", ".join(f".{e}" for e in sorted(config.ALLOWED_EXTENSIONS))
        return jsonify(error=f"Unsupported file type '.{ext or '?'}'. Allowed: {allowed}."), 415

    form = request.form
    language = (form.get("language") or "auto").strip()
    translate = config.parse_bool(form.get("translate"))
    fmt = (form.get("format") or config.DEFAULT_FORMAT).strip()
    if fmt not in config.OUTPUT_FORMATS:
        fmt = config.DEFAULT_FORMAT
    model_size = (form.get("model_size") or config.MODEL_SIZE).strip()
    if model_size not in config.AVAILABLE_MODELS:
        model_size = config.MODEL_SIZE
    word_timestamps = config.parse_bool(form.get("word_timestamps"))
    condition = not config.parse_bool(form.get("no_condition"))
    task = "translate" if translate else "transcribe"

    safe_name = secure_filename(upload.filename) or f"upload.{ext}"
    tmp_dir = tempfile.mkdtemp(prefix="whisper_")
    audio_path = os.path.join(tmp_dir, safe_name)
    upload.save(audio_path)
    size_mb = os.path.getsize(audio_path) / 1e6

    job_id = uuid.uuid4().hex
    _create_job(job_id, state="queued", percent=0.0, eta=None, status="Queued…",
                filename=safe_name, created=time.time())
    logger.info("[%s] queued file=%s (%.1f MB) task=%s lang=%s fmt=%s model=%s words=%s",
                job_id, safe_name, size_mb, task, language, fmt, model_size, word_timestamps)

    opts = dict(task=task, language=language, model_size=model_size,
                beam_size=config.BEAM_SIZE, word_timestamps=word_timestamps,
                condition=condition, fmt=fmt)
    threading.Thread(target=_worker, args=(job_id, audio_path, tmp_dir, opts), daemon=True).start()
    return jsonify(job_id=job_id), 202


def _worker(job_id: str, audio_path: str, tmp_dir: str, opts: dict) -> None:
    try:
        _set_job(job_id, state="processing", status="Hashing file…", percent=0.0)
        file_hash = T.file_sha256(audio_path)
        key = T.cache_key(file_hash, opts)
        ext = T.EXTENSIONS.get(opts["fmt"], "srt")
        out_name = f"{key}.{ext}"
        out_path = os.path.join(OUTPUT_DIR, out_name)
        meta_path = os.path.join(OUTPUT_DIR, f"{key}.meta.json")

        try:
            if os.path.exists(out_path) and os.path.exists(meta_path):
                with open(meta_path, encoding="utf-8") as fh:
                    meta = json.load(fh)
                # refresh mtime so the cached files survive a concurrent TTL sweep
                os.utime(out_path, None)
                os.utime(meta_path, None)
                logger.info("[%s] cache hit -> %s", job_id, out_name)
                _finish(job_id, out_name, meta, cached=True)
                return
        except OSError as _e:
            logger.debug("[%s] cache read failed: %s — re-transcribing", job_id, _e)

        def progress_cb(pct: float, eta):
            _set_job(job_id, state="processing", percent=round(pct, 1), eta=eta, status="Transcribing…")

        _set_job(job_id, status="Loading model…")
        segments, info = T.run_transcription(
            audio_path,
            task=opts["task"],
            language=opts["language"],
            model_size=opts["model_size"],
            beam_size=opts["beam_size"],
            word_timestamps=opts["word_timestamps"],
            condition_on_previous_text=opts["condition"],
            progress_cb=progress_cb,
        )

        _set_job(job_id, status="Writing output…", percent=99.0)
        plain_text = T.render_txt(segments).strip() if segments else ""
        content = (plain_text + "\n") if opts["fmt"] == "txt" else T.render(opts["fmt"], segments, info)
        with open(out_path, "w", encoding="utf-8") as fh:
            fh.write(content)

        meta = {
            "language": info["language"],
            "language_probability": info["language_probability"],
            "duration": info["duration"],
            "task": opts["task"],
            "format": opts["fmt"],
            "model_size": opts["model_size"],
            "word_timestamps": opts["word_timestamps"],
            "text": plain_text,
            "segments": segments,
            "n_segments": len(segments),
        }
        with open(meta_path, "w", encoding="utf-8") as fh:
            json.dump(meta, fh, ensure_ascii=False)
        logger.info("[%s] done -> %s (%d segments)", job_id, out_name, len(segments))
        _finish(job_id, out_name, meta, cached=False)
    except Exception as exc:  # noqa: BLE001 - surface any failure to the client
        logger.exception("[%s] transcription failed", job_id)
        _set_job(job_id, state="error", status="Error", error=str(exc) or exc.__class__.__name__,
                 percent=100.0)
    finally:
        try:
            os.remove(audio_path)
        except OSError:
            pass
        try:
            os.rmdir(tmp_dir)
        except OSError:
            pass


def _finish(job_id: str, out_name: str, meta: dict, *, cached: bool) -> None:
    _set_job(
        job_id,
        state="done",
        percent=100.0,
        eta=0,
        status="Cached result" if cached else "Complete",
        result={
            "filename": out_name,
            "download_url": f"/download/{out_name}",
            "language": meta.get("language"),
            "language_probability": meta.get("language_probability"),
            "duration": meta.get("duration"),
            "task": meta.get("task"),
            "format": meta.get("format"),
            "model_size": meta.get("model_size"),
            "word_timestamps": meta.get("word_timestamps", False),
            "text": meta.get("text", ""),
            "segments": meta.get("segments", []),
            "n_segments": meta.get("n_segments", len(meta.get("segments", []))),
            "cached": cached,
        },
    )


@app.get("/progress/<job_id>")
def progress(job_id: str):
    if _get_job(job_id) is None:
        return jsonify(error="Unknown job id (it may have expired)."), 404

    @stream_with_context
    def stream():
        last_payload = None
        for _ in range(_SSE_MAX_TICKS):
            job = _get_job(job_id)
            if job is None:
                yield 'event: error\ndata: {"error": "job expired"}\n\n'
                return
            payload = {
                "state": job.get("state"),
                "percent": job.get("percent", 0),
                "eta": job.get("eta"),
                "status": job.get("status", ""),
                "filename": job.get("filename"),
            }
            data = json.dumps(payload)
            if data != last_payload:
                yield f"data: {data}\n\n"
                last_payload = data
            else:
                yield ": ping\n\n"

            state = job.get("state")
            if state == "done":
                yield f"event: done\ndata: {json.dumps(job.get('result', {}))}\n\n"
                return
            if state == "error":
                yield f"event: error\ndata: {json.dumps({'error': job.get('error', 'unknown error')})}\n\n"
                return
            time.sleep(_SSE_TICK)
        yield 'event: error\ndata: {"error": "progress stream timed out"}\n\n'

    return Response(
        stream(),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
    )


# ── download ─────────────────────────────────────────────────────────────────
@app.get("/download/<path:filename>")
def download(filename: str):
    name = secure_filename(filename)
    if not name:
        return jsonify(error="Invalid filename."), 400
    if not os.path.isfile(os.path.join(OUTPUT_DIR, name)):
        return jsonify(error="File not found — it may have expired."), 404
    return send_from_directory(OUTPUT_DIR, name, as_attachment=True)


# ── error handlers ───────────────────────────────────────────────────────────
@app.errorhandler(RequestEntityTooLarge)
def _too_large(_err):
    return jsonify(error=f"File is larger than the {config.MAX_UPLOAD_MB} MB limit."), 413


@app.errorhandler(404)
def _not_found(_err):
    return jsonify(error="Not found."), 404


# ── entrypoint ───────────────────────────────────────────────────────────────
def create_app():
    return app


def main():
    T.cleanup_outputs()
    info = T.device_info()
    logger.info(
        "Whisper web app -> http://%s:%d   (device=%s/%s, default model=%s, max upload=%d MB)",
        config.HOST, config.PORT, info["device"], info["compute_type"],
        config.MODEL_SIZE, config.MAX_UPLOAD_MB,
    )
    app.run(host=config.HOST, port=config.PORT, threaded=True)


if __name__ == "__main__":
    main()
