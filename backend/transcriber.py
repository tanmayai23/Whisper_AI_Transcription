"""Whisper model management, transcription, output rendering, and result cache.

Two transcription backends are supported:
  - faster-whisper  (default) — local CTranslate2 model, used for local/Docker/Render
  - OpenAI Whisper API        — cloud, used on Vercel; set OPENAI_API_KEY to enable
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
from typing import Callable

from . import config

logger = logging.getLogger("whisper.transcriber")

# Loaded models are cached per size. CTranslate2 models are expensive to build
# and safe to reuse; we serialise the actual transcribe() calls with a lock
# because we run on the single-process dev server.
_models: dict[str, object] = {}
_models_lock = threading.Lock()
_inference_lock = threading.Lock()

_DEVICE = config.resolve_device()
_COMPUTE_TYPE = config.resolve_compute_type(_DEVICE)

EXTENSIONS = {key: spec["ext"] for key, spec in config.OUTPUT_FORMATS.items()}


# ── model management ─────────────────────────────────────────────────────────
def device_info() -> dict:
    return {"device": _DEVICE, "compute_type": _COMPUTE_TYPE}


def loaded_models() -> list[str]:
    with _models_lock:
        return sorted(_models)


def get_model(size: str | None):
    size = (size or config.MODEL_SIZE).strip()
    with _models_lock:
        if size in _models:
            return _models[size]
        from faster_whisper import WhisperModel

        logger.info("Loading Whisper model %r on %s (%s)...", size, _DEVICE, _COMPUTE_TYPE)
        started = time.time()
        model = WhisperModel(
            size,
            device=_DEVICE,
            compute_type=_COMPUTE_TYPE,
            download_root=config.DOWNLOAD_ROOT,
        )
        if config.BATCHED and _DEVICE == "cuda":
            try:
                from faster_whisper import BatchedInferencePipeline
                model = BatchedInferencePipeline(model=model)
                logger.info("Using BatchedInferencePipeline (batch_size=%d)", config.BATCH_SIZE)
            except (ImportError, Exception) as _e:
                logger.warning("BatchedInferencePipeline unavailable (%s) — using standard pipeline.", _e)
        logger.info("Model %r ready in %.1fs", size, time.time() - started)
        _models[size] = model
        return model


# ── timestamp + output rendering ─────────────────────────────────────────────
def _fmt_ts(seconds: float | None, *, vtt: bool = False) -> str:
    """Format seconds as HH:MM:SS,mmm (SRT) or HH:MM:SS.mmm (VTT).

    Uses the raw float — never `timedelta.seconds`, which wraps every 24h.
    """
    if not seconds or seconds < 0:
        seconds = 0.0
    total_ms = int(round(float(seconds) * 1000))
    ms = total_ms % 1000
    total_s = total_ms // 1000
    h, rem = divmod(total_s, 3600)
    m, s = divmod(rem, 60)
    sep = "." if vtt else ","
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def _segments_payload(segments, word_timestamps: bool) -> list[dict]:
    out: list[dict] = []
    for seg in segments:
        item = {"start": round(seg.start, 3), "end": round(seg.end, 3), "text": seg.text.strip()}
        words = getattr(seg, "words", None)
        if word_timestamps and words:
            item["words"] = [
                {"start": round(w.start, 3), "end": round(w.end, 3),
                 "word": w.word, "probability": round(getattr(w, "probability", 0.0) or 0.0, 3)}
                for w in words
            ]
        out.append(item)
    return out


def render_srt(segments: list[dict]) -> str:
    blocks = []
    for i, s in enumerate(segments, start=1):
        blocks.append(f"{i}\n{_fmt_ts(s['start'])} --> {_fmt_ts(s['end'])}\n{s['text'].strip()}\n")
    return "\n".join(blocks).strip() + "\n"


def render_vtt(segments: list[dict]) -> str:
    blocks = ["WEBVTT", ""]
    for s in segments:
        blocks.append(f"{_fmt_ts(s['start'], vtt=True)} --> {_fmt_ts(s['end'], vtt=True)}")
        blocks.append(s["text"].strip())
        blocks.append("")
    return "\n".join(blocks).strip() + "\n"


def render_txt(segments: list[dict]) -> str:
    return " ".join(s["text"].strip() for s in segments if s["text"].strip()).strip() + "\n"


def render_txt_ts(segments: list[dict]) -> str:
    lines = [f"[{_fmt_ts(s['start'])} --> {_fmt_ts(s['end'])}]  {s['text'].strip()}" for s in segments]
    return "\n".join(lines) + "\n"


def render_tsv(segments: list[dict]) -> str:
    rows = ["start\tend\ttext"]
    for s in segments:
        rows.append(f"{int(s['start'] * 1000)}\t{int(s['end'] * 1000)}\t{s['text'].strip()}")
    return "\n".join(rows) + "\n"


def render_json(segments: list[dict], info: dict) -> str:
    return json.dumps(
        {
            "language": info.get("language"),
            "language_probability": info.get("language_probability"),
            "duration": info.get("duration"),
            "task": info.get("task"),
            "segments": segments,
        },
        ensure_ascii=False,
        indent=2,
    )


_RENDERERS: dict[str, Callable[[list[dict]], str]] = {
    "srt": render_srt,
    "vtt": render_vtt,
    "txt": render_txt,
    "txt_ts": render_txt_ts,
    "tsv": render_tsv,
}


def render(fmt: str, segments: list[dict], info: dict) -> str:
    if fmt == "json":
        return render_json(segments, info)
    return _RENDERERS.get(fmt, render_srt)(segments)


# ── cache helpers ────────────────────────────────────────────────────────────
def file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def cache_key(file_hash: str, opts: dict) -> str:
    raw = file_hash + "|" + json.dumps(opts, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def cleanup_outputs() -> int:
    """Delete files in OUTPUT_DIR older than OUTPUT_TTL_HOURS. Returns count removed."""
    removed = 0
    cutoff = time.time() - config.OUTPUT_TTL_HOURS * 3600
    try:
        names = os.listdir(config.OUTPUT_DIR)
    except FileNotFoundError:
        return 0
    for name in names:
        path = os.path.join(config.OUTPUT_DIR, name)
        try:
            if os.path.isfile(path) and os.path.getmtime(path) < cutoff:
                os.remove(path)
                removed += 1
        except OSError:
            pass
    if removed:
        logger.info("Cleaned %d expired output file(s)", removed)
    return removed


# ── OpenAI API backend (used on Vercel where local models can't be installed) ──
def _run_transcription_openai(
    audio_path: str,
    *,
    task: str = "transcribe",
    language: str | None = "auto",
    progress_cb: Callable[[float, float | None], None] | None = None,
) -> tuple[list[dict], dict]:
    """Transcribe via the OpenAI Whisper API (requires OPENAI_API_KEY)."""
    from openai import OpenAI  # noqa: PLC0415
    client = OpenAI(api_key=config.OPENAI_API_KEY)
    lang = None if (not language or language == "auto") else language

    if progress_cb:
        progress_cb(5.0, None)

    logger.info("Calling OpenAI Whisper API (task=%s lang=%s)…", task, lang or "auto")
    started = time.time()
    with open(audio_path, "rb") as fh:
        response = client.audio.transcriptions.create(
            model="whisper-1",
            file=fh,
            response_format="verbose_json",
            language=lang,
            task=task,
            timestamp_granularities=["segment"],
        )

    if progress_cb:
        progress_cb(90.0, 0)

    raw_segs = getattr(response, "segments", None) or []
    segments = [
        {"start": round(float(s.start), 3), "end": round(float(s.end), 3), "text": s.text.strip()}
        for s in raw_segs
    ]
    info_d = {
        "language": getattr(response, "language", None),
        "language_probability": 1.0,
        "duration": float(getattr(response, "duration", 0.0) or 0.0),
        "task": task,
    }
    logger.info(
        "OpenAI API: %d segment(s) in %.1fs (lang=%s dur=%.1fs)",
        len(segments), time.time() - started, info_d["language"], info_d["duration"],
    )
    return segments, info_d


# ── transcription dispatcher ─────────────────────────────────────────────────
def run_transcription(
    audio_path: str,
    *,
    task: str = "transcribe",
    language: str | None = "auto",
    model_size: str | None = None,
    beam_size: int | None = None,
    word_timestamps: bool = False,
    condition_on_previous_text: bool = True,
    progress_cb: Callable[[float, float | None], None] | None = None,
) -> tuple[list[dict], dict]:
    """Transcribe (or translate) ``audio_path``.

    Routing:
      - OPENAI_API_KEY is set → OpenAI Whisper API (cloud, works on Vercel)
      - Otherwise             → local faster-whisper model

    ``progress_cb(percent, eta_seconds)`` is called periodically.
    Returns ``(segments, info)`` — plain JSON-serialisable dicts.
    """
    if config.OPENAI_API_KEY:
        return _run_transcription_openai(
            audio_path, task=task, language=language, progress_cb=progress_cb
        )
    return _run_transcription_local(
        audio_path, task=task, language=language, model_size=model_size,
        beam_size=beam_size, word_timestamps=word_timestamps,
        condition_on_previous_text=condition_on_previous_text, progress_cb=progress_cb,
    )


def _run_transcription_local(
    audio_path: str,
    *,
    task: str = "transcribe",
    language: str | None = "auto",
    model_size: str | None = None,
    beam_size: int | None = None,
    word_timestamps: bool = False,
    condition_on_previous_text: bool = True,
    progress_cb: Callable[[float, float | None], None] | None = None,
) -> tuple[list[dict], dict]:
    """Transcribe using a local faster-whisper model."""
    try:
        model = get_model(model_size)
    except ImportError:
        raise RuntimeError(
            "faster_whisper is not installed on this deployment. "
            "Set the OPENAI_API_KEY environment variable to use the OpenAI Whisper API instead, "
            "or use the Docker / Render deployment for local model inference."
        )
    lang = None if (not language or language == "auto") else language
    beam = beam_size if beam_size and beam_size > 0 else config.BEAM_SIZE

    with _inference_lock:
        kwargs = dict(task=task, language=lang, beam_size=beam, vad_filter=True,
                      word_timestamps=word_timestamps)
        batched = config.BATCHED and _DEVICE == "cuda"
        if batched:
            kwargs["batch_size"] = config.BATCH_SIZE
        else:
            kwargs["condition_on_previous_text"] = condition_on_previous_text

        started = time.time()
        seg_iter, info = model.transcribe(audio_path, **kwargs)
        info_d = {
            "language": getattr(info, "language", None),
            "language_probability": float(getattr(info, "language_probability", 0.0) or 0.0),
            "duration": float(getattr(info, "duration", 0.0) or 0.0),
            "task": task,
        }
        duration = info_d["duration"]

        collected = []
        for seg in seg_iter:
            collected.append(seg)
            if progress_cb and duration > 0:
                frac = min(0.999, max(0.0, seg.end / duration))
                pct = max(1.0, min(99.0, frac * 100.0))
                elapsed = time.time() - started
                eta = elapsed * (1.0 - frac) / frac if frac > 0 else None
                if eta is not None:
                    eta = min(eta, 6 * 3600)
                progress_cb(pct, eta)

        segments = _segments_payload(collected, word_timestamps)
        logger.info(
            "Transcribed %d segment(s) in %.1fs (lang=%s %.0f%%, dur=%.1fs, task=%s)",
            len(segments), time.time() - started, info_d["language"],
            info_d["language_probability"] * 100, duration, task,
        )
    return segments, info_d
