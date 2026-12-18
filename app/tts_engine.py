import asyncio
import inspect
import json
import subprocess
from pathlib import Path
from typing import Dict, List, Tuple


def probe_audio_duration(audio_path: Path) -> float:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "json",
        str(audio_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        return 0.0
    try:
        data = json.loads(res.stdout)
        return float(data.get("format", {}).get("duration", 0.0) or 0.0)
    except Exception:
        return 0.0


def proportional_word_timings(text: str, duration: float) -> List[Dict]:
    words = [w for w in text.strip().split() if w]
    if not words or duration <= 0:
        return []
    total_chars = sum(max(len(w), 1) for w in words)
    timings: List[Dict] = []
    cursor = 0.0
    for w in words:
        w_dur = duration * (max(len(w), 1) / total_chars)
        timings.append(
            {
                "word": w,
                "start": round(cursor, 3),
                "end": round(cursor + w_dur, 3),
            }
        )
        cursor += w_dur
    return timings


async def _generate_edge_tts_async(
    text: str,
    output_path: Path,
    voice: str = "id-ID-ArdiNeural",
    rate: str = "+0%",
) -> Tuple[float, List[Dict]]:
    import edge_tts

    kwargs = {"text": text, "voice": voice, "rate": rate}
    sig = inspect.signature(edge_tts.Communicate.__init__)
    if "boundary" in sig.parameters:
        kwargs["boundary"] = "WordBoundary"

    communicate = edge_tts.Communicate(**kwargs)
    raw_words: List[Dict] = []

    with open(output_path, "wb") as f:
        async for chunk in communicate.stream():
            ctype = chunk.get("type")
            if ctype == "audio":
                f.write(chunk["data"])
            elif ctype == "WordBoundary":
                offset_s = chunk.get("offset", 0) / 10_000_000.0
                dur_s = chunk.get("duration", 0) / 10_000_000.0
                word_txt = chunk.get("text", "").strip()
                if word_txt:
                    raw_words.append(
                        {
                            "word": word_txt,
                            "start": round(offset_s, 3),
                            "end": round(offset_s + max(dur_s, 0.05), 3),
                        }
                    )

    duration = probe_audio_duration(output_path)
    if not raw_words and duration > 0:
        raw_words = proportional_word_timings(text, duration)
    return duration, raw_words


def generate_tts(
    text: str,
    output_path: Path,
    voice: str = "id-ID-ArdiNeural",
    rate: str = "+0%",
) -> Tuple[float, List[Dict]]:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    clean = text.strip()
    if not clean:
        # Generate 1.0s silence if VO is empty
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "anullsrc=r=44100:cl=stereo",
                "-t",
                "1.0",
                "-c:a",
                "libmp3lame",
                str(output_path),
            ],
            capture_output=True,
            check=True,
        )
        return 1.0, []

    return asyncio.run(_generate_edge_tts_async(clean, output_path, voice=voice, rate=rate))
