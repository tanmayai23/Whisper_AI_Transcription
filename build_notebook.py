#!/usr/bin/env python3
"""Regenerate the Colab notebook from the source files in backend/ and frontend/.

The notebook is just a thin Colab wrapper: it installs deps, ``%%writefile``s the
exact same backend + frontend code into ``/content/whisper-app/``, and launches
the app behind an ngrok tunnel. Run this whenever the source changes::

    python build_notebook.py
"""
from __future__ import annotations

import json
import pathlib

ROOT = pathlib.Path(__file__).parent
NB_PATH = ROOT / "whisper_ai_with_beautifull_web_ui.ipynb"


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def md(*lines: str) -> dict:
    return {"cell_type": "markdown", "metadata": {}, "source": "\n".join(lines)}


def code(src: str) -> dict:
    return {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": src}


def writefile_cell(dest: str, rel_source: str) -> dict:
    return code(f"%%writefile {dest}\n" + read(rel_source))


RUN_PY = '''\
"""Colab launcher — serves the Whisper Transcribe app behind an ngrok tunnel.

Reads two settings from environment variables (set by the notebook's settings
cell): WHISPER_MODEL_SIZE and NGROK_AUTHTOKEN.
"""
import os
import sys

os.environ.setdefault("WHISPER_MODEL_SIZE", "large-v3")
os.environ.setdefault("HOST", "0.0.0.0")
os.environ.setdefault("PORT", "5000")

from backend import config                # noqa: E402  (env must be set first)
from backend.app import app, logger       # noqa: E402
import backend.transcriber as T           # noqa: E402
from pyngrok import ngrok                  # noqa: E402


def main():
    token = os.environ.get("NGROK_AUTHTOKEN", "").strip()
    if token:
        ngrok.set_auth_token(token)
    else:
        print("WARNING: NGROK_AUTHTOKEN is not set — falling back to ngrok's anonymous "
              "tier, which is rate-limited and may fail. See the settings cell above.")
    try:
        public_url = ngrok.connect(config.PORT).public_url
    except Exception as exc:
        print("Could not open an ngrok tunnel:", exc)
        print("Add your own auth token in the settings cell and run this cell again.")
        raise

    print("\\n" + "=" * 64)
    print(f"   Whisper Transcribe is live  ->  {public_url}")
    print("=" * 64 + "\\n")

    T.cleanup_outputs()
    print(f"Pre-loading the '{config.MODEL_SIZE}' model (the first run downloads the weights)...")
    T.get_model(config.MODEL_SIZE)
    print("Model ready. Open the URL above. Stop this cell to shut the server down.\\n")

    app.run(host=os.environ["HOST"], port=config.PORT, threaded=True)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\\nShutting down.")
    except Exception:
        logger.exception("Fatal error while starting the app")
        sys.exit(1)
'''

SETTINGS_CELL = '''\
# ============================ SETTINGS ============================
# Whisper model — bigger is more accurate but slower / needs more VRAM.
#   tiny | base | small | medium | large-v2 | large-v3
MODEL_SIZE = "large-v3"

# Your ngrok auth token. RECOMMENDED: add it as a Colab Secret (left sidebar,
# the key icon) named  NGROK_AUTHTOKEN  and leave the line below empty.
# Get a free token at: https://dashboard.ngrok.com/get-started/your-authtoken
NGROK_AUTHTOKEN = ""
# =================================================================

import os
token = NGROK_AUTHTOKEN.strip()
if not token:
    try:
        from google.colab import userdata
        token = (userdata.get("NGROK_AUTHTOKEN") or "").strip()
    except Exception:
        token = ""
os.environ["WHISPER_MODEL_SIZE"] = MODEL_SIZE
os.environ["NGROK_AUTHTOKEN"] = token
print("Model:", MODEL_SIZE)
print("ngrok token:", "found" if token else "NOT SET — will use ngrok's anonymous tier")
'''


def build() -> dict:
    cells = [
        md(
            "# Whisper Transcribe — AI Audio & Video Transcription",
            "",
            "Fast, accurate transcription & translation powered by "
            "[`faster-whisper`](https://github.com/SYSTRAN/faster-whisper), with a polished "
            "web UI (drag & drop, live progress, SRT / VTT / TXT / TSV / JSON downloads).",
            "",
            "**How to run:** set the runtime to **GPU** (`Runtime → Change runtime type`), then "
            "**`Runtime → Run all`** (or press **`Ctrl + F9`**). The last cell prints a public URL.",
        ),
        md(
            "## 🔐 Important — bring your own ngrok token",
            "",
            "Older versions of this notebook had a personal ngrok auth token hard-coded here. "
            "It has been removed. **If that token was ever yours, revoke it now** at "
            "<https://dashboard.ngrok.com/tunnels/authtokens>.",
            "",
            "In the **settings cell** below, either paste your own token or (better) add it as a "
            "Colab **Secret** named `NGROK_AUTHTOKEN`.",
        ),
        md("### 1 · Install dependencies"),
        code("!pip install -q faster-whisper flask flask-cors pyngrok python-dotenv"),
        md("### 2 · Settings (model + ngrok token)"),
        code(SETTINGS_CELL),
        md("### 3 · Write the app files",
           "",
           "These cells write the **exact same** backend (`backend/`) and frontend (`frontend/`) "
           "code that ships in the repo into `/content/whisper-app/`."),
        code("!mkdir -p /content/whisper-app/backend "
             "/content/whisper-app/frontend /content/whisper-app/outputs"),
        writefile_cell("/content/whisper-app/backend/__init__.py", "backend/__init__.py"),
        writefile_cell("/content/whisper-app/backend/config.py", "backend/config.py"),
        writefile_cell("/content/whisper-app/backend/transcriber.py", "backend/transcriber.py"),
        writefile_cell("/content/whisper-app/backend/app.py", "backend/app.py"),
        writefile_cell("/content/whisper-app/frontend/index.html", "frontend/index.html"),
        writefile_cell("/content/whisper-app/frontend/styles.css", "frontend/styles.css"),
        writefile_cell("/content/whisper-app/frontend/app.js", "frontend/app.js"),
        code("%%writefile /content/whisper-app/run.py\n" + RUN_PY),
        md("### 4 · Launch 🚀",
           "",
           "Open the printed URL in your browser. **Stop this cell** to shut the server down."),
        code("%cd /content/whisper-app\n!python run.py"),
    ]
    return {
        "cells": cells,
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python"},
            "colab": {"provenance": []},
            "accelerator": "GPU",
        },
        "nbformat": 4,
        "nbformat_minor": 4,
    }


if __name__ == "__main__":
    NB_PATH.write_text(json.dumps(build(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    nb = json.loads(NB_PATH.read_text(encoding="utf-8"))
    print(f"Wrote {NB_PATH.name}: {len(nb['cells'])} cells "
          f"({sum(c['cell_type'] == 'code' for c in nb['cells'])} code).")
