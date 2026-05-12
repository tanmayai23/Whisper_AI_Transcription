#!/usr/bin/env python3
"""Run the Whisper transcription web app locally — no ngrok, just localhost.

    python run_local.py

Tips
----
* Pick a smaller model for a quick start:   WHISPER_MODEL_SIZE=tiny python run_local.py
  (options: tiny, base, small, medium, large-v2, large-v3 — bigger = more accurate, slower)
* Force CPU/GPU:                             WHISPER_DEVICE=cpu python run_local.py
* Change the port:                           PORT=8000 python run_local.py

On Windows PowerShell use:  $env:WHISPER_MODEL_SIZE="tiny"; python run_local.py
"""
import os

# Friendly defaults for local use (real env vars / .env still win — these only fill blanks).
os.environ.setdefault("WHISPER_MODEL_SIZE", "small")
os.environ.setdefault("HOST", "127.0.0.1")
os.environ.setdefault("PORT", "5000")

from backend.app import main  # noqa: E402  (must come after the env defaults above)

if __name__ == "__main__":
    main()
