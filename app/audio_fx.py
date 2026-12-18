import subprocess
from pathlib import Path
from typing import List

from app.config import AUDIO_EXTENSIONS, SFX_DIR


def list_sfx_files() -> List[str]:
    SFX_DIR.mkdir(parents=True, exist_ok=True)
    return [
        f.name
        for f in sorted(SFX_DIR.iterdir())
        if f.is_file() and f.suffix.lower() in AUDIO_EXTENSIONS
    ]


def convert_mic_recording(input_path: Path, output_mp3: Path) -> Path:
    """Convert browser MediaRecorder webm/ogg/wav upload to standard 44.1kHz stereo MP3."""
    output_mp3.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(input_path),
        "-ar",
        "44100",
        "-ac",
        "2",
        "-c:a",
        "libmp3lame",
        "-b:a",
        "128k",
        str(output_mp3),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"Gagal konversi rekaman mic: {res.stderr[-600:]}")
    return output_mp3
