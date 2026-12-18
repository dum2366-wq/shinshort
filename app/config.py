import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

BASE_DIR = Path(__file__).resolve().parent.parent

HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "8080"))
FFMPEG_THREADS = int(os.environ.get("FFMPEG_THREADS", "4"))

PROJECTS_DIR = Path(os.environ.get("PROJECTS_DIR", str(BASE_DIR / "projects")))
BGM_DIR = Path(os.environ.get("BGM_DIR", str(BASE_DIR / "bgm")))
SFX_DIR = Path(os.environ.get("SFX_DIR", str(BASE_DIR / "sfx")))
PRESETS_DIR = Path(os.environ.get("PRESETS_DIR", str(BASE_DIR / "presets")))
ASSETS_DIR = Path(os.environ.get("ASSETS_DIR", str(BASE_DIR / "assets")))
DEFAULT_INPUT_DIR = BASE_DIR / "inputs"

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-4-hydrogen").strip() or "gemini-4-hydrogen"

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()

RENDER_COOLDOWN_SEC = int(os.environ.get("RENDER_COOLDOWN_SEC", "25"))
THERMAL_PAUSE_C = float(os.environ.get("THERMAL_PAUSE_C", "75.0"))
MIN_FREE_GB = float(os.environ.get("MIN_FREE_GB", "3.0"))


def detect_input_dir() -> Path:
    candidates = []
    env_input = os.environ.get("INPUT_DIR")
    if env_input:
        candidates.append(Path(env_input))
    candidates.extend([
        Path("/mnt/downloads"),
        Path("/sdcard/Download"),
        Path("/root/storage/downloads"),
        DEFAULT_INPUT_DIR,
    ])
    for p in candidates:
        try:
            if p.exists() and p.is_dir():
                return p
        except PermissionError:
            continue
    DEFAULT_INPUT_DIR.mkdir(parents=True, exist_ok=True)
    return DEFAULT_INPUT_DIR


INPUT_DIR = detect_input_dir()

VIDEO_EXTENSIONS = {".mp4", ".mkv", ".mov", ".webm"}
AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a", ".aac", ".ogg"}


def ensure_dirs() -> None:
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    BGM_DIR.mkdir(parents=True, exist_ok=True)
    SFX_DIR.mkdir(parents=True, exist_ok=True)
    PRESETS_DIR.mkdir(parents=True, exist_ok=True)
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    DEFAULT_INPUT_DIR.mkdir(parents=True, exist_ok=True)
