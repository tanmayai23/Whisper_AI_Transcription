"""Environment-driven configuration.

Every setting can be overridden via an environment variable (or a `.env` file in
the project root — see `.env.example`). Sensible defaults are chosen so the app
works out of the box on both CPU and GPU.
"""
from __future__ import annotations

import os

try:  # optional, but recommended
    from dotenv import load_dotenv

    load_dotenv()
except Exception:  # pragma: no cover - dotenv is optional
    pass


def parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on", "y"}


_bool = parse_bool  # internal alias used below


def _int(value: str | None, default: int) -> int:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return default


def _float(value: str | None, default: float) -> float:
    try:
        return float(str(value))
    except (TypeError, ValueError):
        return default


# ── Model ────────────────────────────────────────────────────────────────────
MODEL_SIZE = os.environ.get("WHISPER_MODEL_SIZE", "large-v3").strip()
DEVICE = os.environ.get("WHISPER_DEVICE", "auto").strip().lower()  # auto | cpu | cuda
COMPUTE_TYPE = os.environ.get("WHISPER_COMPUTE_TYPE", "auto").strip().lower()  # auto picks per device
BEAM_SIZE = _int(os.environ.get("WHISPER_BEAM_SIZE"), 5)
BATCHED = _bool(os.environ.get("WHISPER_BATCHED"), False)  # BatchedInferencePipeline (GPU speed-up)
BATCH_SIZE = _int(os.environ.get("WHISPER_BATCH_SIZE"), 16)
DOWNLOAD_ROOT = os.environ.get("WHISPER_DOWNLOAD_ROOT", "./whisper_models")

# ── Server / IO ──────────────────────────────────────────────────────────────
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = _int(os.environ.get("PORT"), 5000)
MAX_UPLOAD_MB = _int(os.environ.get("MAX_UPLOAD_MB"), 500)
OUTPUT_DIR = os.path.abspath(os.environ.get("OUTPUT_DIR", "outputs"))
OUTPUT_TTL_HOURS = _float(os.environ.get("OUTPUT_TTL_HOURS"), 6.0)

# ── ngrok (used only by the Colab notebook, never hard-coded) ────────────────
NGROK_AUTHTOKEN = os.environ.get("NGROK_AUTHTOKEN", "").strip()

# ── OpenAI Whisper API (alternative backend for Vercel / API-only deployments) ─
# When set, the app routes all transcription through the OpenAI API instead of
# loading a local faster-whisper model. Obtain a key at platform.openai.com.
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "").strip()

# ── Allowed uploads ──────────────────────────────────────────────────────────
ALLOWED_EXTENSIONS = {
    # audio
    "mp3", "wav", "m4a", "m4b", "flac", "ogg", "oga", "opus", "aac", "wma", "aiff", "aif",
    # video (audio track is extracted automatically)
    "mp4", "m4v", "mkv", "mov", "webm", "avi", "wmv", "flv", "3gp", "ts", "mpg", "mpeg",
}

# ── Choices surfaced to the frontend via /api/config ─────────────────────────
AVAILABLE_MODELS = ["tiny", "base", "small", "medium", "large-v2", "large-v3"]

# Curated dropdown for the "Audio language" select ("auto" is always offered).
LANGUAGES = {
    "auto": "Auto-detect",
    "en": "English", "es": "Spanish", "fr": "French", "de": "German", "it": "Italian",
    "pt": "Portuguese", "nl": "Dutch", "ru": "Russian", "uk": "Ukrainian", "pl": "Polish",
    "tr": "Turkish", "ar": "Arabic", "fa": "Persian", "hi": "Hindi", "bn": "Bengali",
    "ur": "Urdu", "ta": "Tamil", "te": "Telugu", "mr": "Marathi", "zh": "Chinese",
    "ja": "Japanese", "ko": "Korean", "vi": "Vietnamese", "id": "Indonesian", "ms": "Malay",
    "th": "Thai", "he": "Hebrew", "el": "Greek", "sv": "Swedish", "fi": "Finnish",
    "no": "Norwegian", "da": "Danish", "cs": "Czech", "sk": "Slovak", "ro": "Romanian",
    "hu": "Hungarian", "bg": "Bulgarian", "hr": "Croatian", "sr": "Serbian", "ca": "Catalan",
}

# Full(er) code → name map, used to display the *detected* language nicely.
LANGUAGE_NAMES = {
    "af": "Afrikaans", "am": "Amharic", "ar": "Arabic", "as": "Assamese", "az": "Azerbaijani",
    "ba": "Bashkir", "be": "Belarusian", "bg": "Bulgarian", "bn": "Bengali", "bo": "Tibetan",
    "br": "Breton", "bs": "Bosnian", "ca": "Catalan", "cs": "Czech", "cy": "Welsh",
    "da": "Danish", "de": "German", "el": "Greek", "en": "English", "es": "Spanish",
    "et": "Estonian", "eu": "Basque", "fa": "Persian", "fi": "Finnish", "fo": "Faroese",
    "fr": "French", "gl": "Galician", "gu": "Gujarati", "ha": "Hausa", "haw": "Hawaiian",
    "he": "Hebrew", "hi": "Hindi", "hr": "Croatian", "ht": "Haitian Creole", "hu": "Hungarian",
    "hy": "Armenian", "id": "Indonesian", "is": "Icelandic", "it": "Italian", "ja": "Japanese",
    "jw": "Javanese", "ka": "Georgian", "kk": "Kazakh", "km": "Khmer", "kn": "Kannada",
    "ko": "Korean", "la": "Latin", "lb": "Luxembourgish", "ln": "Lingala", "lo": "Lao",
    "lt": "Lithuanian", "lv": "Latvian", "mg": "Malagasy", "mi": "Maori", "mk": "Macedonian",
    "ml": "Malayalam", "mn": "Mongolian", "mr": "Marathi", "ms": "Malay", "mt": "Maltese",
    "my": "Myanmar (Burmese)", "ne": "Nepali", "nl": "Dutch", "nn": "Norwegian Nynorsk",
    "no": "Norwegian", "oc": "Occitan", "pa": "Punjabi", "pl": "Polish", "ps": "Pashto",
    "pt": "Portuguese", "ro": "Romanian", "ru": "Russian", "sa": "Sanskrit", "sd": "Sindhi",
    "si": "Sinhala", "sk": "Slovak", "sl": "Slovenian", "sn": "Shona", "so": "Somali",
    "sq": "Albanian", "sr": "Serbian", "su": "Sundanese", "sv": "Swedish", "sw": "Swahili",
    "ta": "Tamil", "te": "Telugu", "tg": "Tajik", "th": "Thai", "tk": "Turkmen",
    "tl": "Tagalog", "tr": "Turkish", "tt": "Tatar", "uk": "Ukrainian", "ur": "Urdu",
    "uz": "Uzbek", "vi": "Vietnamese", "yi": "Yiddish", "yo": "Yoruba", "zh": "Chinese",
}

# format key → (label, file extension)
OUTPUT_FORMATS = {
    "srt":    {"label": "SRT subtitles (.srt)",        "ext": "srt"},
    "vtt":    {"label": "WebVTT subtitles (.vtt)",     "ext": "vtt"},
    "txt":    {"label": "Plain text (.txt)",           "ext": "txt"},
    "txt_ts": {"label": "Text with timestamps (.txt)", "ext": "txt"},
    "tsv":    {"label": "Tab-separated values (.tsv)",  "ext": "tsv"},
    "json":   {"label": "JSON (.json)",                "ext": "json"},
}
DEFAULT_FORMAT = "srt"


def resolve_device() -> str:
    """Return the effective device, honoring WHISPER_DEVICE / availability.

    Auto-detection probes CTranslate2 first (it's faster-whisper's actual backend
    and always installed), then falls back to torch if it happens to be present.
    """
    if DEVICE in {"cpu", "cuda"}:
        return DEVICE
    try:
        import ctranslate2

        if ctranslate2.get_cuda_device_count() > 0:
            return "cuda"
    except Exception:
        pass
    try:
        import torch

        if torch.cuda.is_available():
            return "cuda"
    except Exception:
        pass
    return "cpu"


def resolve_compute_type(device: str) -> str:
    """Pick a safe compute type for the device (float16 isn't valid on CPU)."""
    if COMPUTE_TYPE != "auto":
        return COMPUTE_TYPE
    return "float16" if device == "cuda" else "int8"
