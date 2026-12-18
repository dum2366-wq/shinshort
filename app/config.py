import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "8080"))
FFMPEG_THREADS = int(os.environ.get("FFMPEG_THREADS", "4"))

PROJECTS_DIR = Path(os.environ.get("PROJECTS_DIR", str(BASE_DIR / "projects")))
BGM_DIR = Path(os.environ.get("BGM_DIR", str(BASE_DIR / "bgm")))
DEFAULT_INPUT_DIR = BASE_DIR / "inputs"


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
    DEFAULT_INPUT_DIR.mkdir(parents=True, exist_ok=True)
