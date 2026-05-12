"""Vercel entry point — exposes the Flask WSGI app.

Transcription backend: OpenAI Whisper API (set OPENAI_API_KEY in Vercel settings).
Local faster-whisper models cannot be used on Vercel — see README § Deploy.
"""
import sys
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# Vercel's only writable directory is /tmp
os.environ.setdefault("OUTPUT_DIR", "/tmp/whisper-outputs")
os.environ.setdefault("WHISPER_MODEL_SIZE", "small")
os.environ.setdefault("HOST", "0.0.0.0")

from backend.app import app  # noqa: E402  (env vars must be set first)
