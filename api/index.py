"""Vercel entry point — exposes the Flask WSGI app.

NOTE: transcription is disabled on Vercel (see README § Deploy).
The UI and all meta endpoints (/health, /api/config) work normally.
"""
import sys
import os

# Resolve project root (this file lives in <root>/api/index.py)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# Vercel's only writable directory is /tmp
os.environ.setdefault("OUTPUT_DIR", "/tmp/whisper-outputs")
os.environ.setdefault("WHISPER_MODEL_SIZE", "small")
os.environ.setdefault("HOST", "0.0.0.0")

from backend.app import app  # noqa: E402  (env vars must be set first)
