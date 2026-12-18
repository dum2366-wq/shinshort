import json
import re
import subprocess
from pathlib import Path
from typing import Dict, List

from app.config import FFMPEG_THREADS


def inspect_media_streams(video_path: Path) -> Dict:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration,size:stream=index,codec_type,codec_name,width,height:stream_tags=language,title",
        "-of",
        "json",
        str(video_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        return {"duration": 0.0, "audio_tracks": [], "subtitle_tracks": [], "video": {}}

    try:
        data = json.loads(res.stdout)
    except Exception:
        return {"duration": 0.0, "audio_tracks": [], "subtitle_tracks": [], "video": {}}

    fmt = data.get("format", {})
    streams = data.get("streams", [])
    audio_tracks = []
    subtitle_tracks = []
    video_info = {}

    a_idx = 0
    s_idx = 0
    for s in streams:
        ctype = s.get("codec_type")
        tags = s.get("tags") or {}
        if ctype == "video" and not video_info:
            video_info = {
                "codec": s.get("codec_name", ""),
                "width": int(s.get("width", 0) or 0),
                "height": int(s.get("height", 0) or 0),
            }
        elif ctype == "audio":
            audio_tracks.append({
                "index": a_idx,
                "stream_index": s.get("index"),
                "codec": s.get("codec_name", ""),
                "language": tags.get("language", "und"),
                "title": tags.get("title", f"Audio #{a_idx + 1}"),
            })
            a_idx += 1
        elif ctype == "subtitle":
            subtitle_tracks.append({
                "index": s_idx,
                "stream_index": s.get("index"),
                "codec": s.get("codec_name", ""),
                "language": tags.get("language", "und"),
                "title": tags.get("title", f"Subtitle #{s_idx + 1}"),
            })
            s_idx += 1

    return {
        "duration": float(fmt.get("duration", 0.0) or 0.0),
        "video": video_info,
        "audio_tracks": audio_tracks,
        "subtitle_tracks": subtitle_tracks,
    }


def extract_subtitle_track(
    video_path: Path,
    sub_index: int,
    output_path: Path,
) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(video_path),
        "-map",
        f"0:s:{sub_index}",
        str(output_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"Gagal ekstrak subtitle: {res.stderr[-800:]}")
    return output_path


def detect_segments(
    video_path: Path,
    min_black_dur: float = 0.4,
    silence_dur: float = 0.8,
) -> List[Dict]:
    """
    Lightweight commercial-break / segment boundary detection using blackdetect.
    Returns list of segments [{"label": "Segmen 1", "start": 0.0, "end": ...}, ...].
    """
    info = inspect_media_streams(video_path)
    total_dur = info.get("duration", 0.0)
    if total_dur <= 0:
        return []

    cmd = [
        "ffmpeg",
        "-threads",
        str(FFMPEG_THREADS),
        "-i",
        str(video_path),
        "-vf",
        f"blackdetect=d={min_black_dur}:pix_th=0.10",
        "-an",
        "-f",
        "null",
        "-",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    cuts: List[float] = []
    for m in re.finditer(r"black_start:([\d.]+)\s+black_end:([\d.]+)", res.stderr):
        b_start = float(m.group(1))
        b_end = float(m.group(2))
        mid = (b_start + b_end) / 2.0
        if 5.0 < mid < total_dur - 5.0:
            if not cuts or (mid - cuts[-1]) > 15.0:
                cuts.append(round(mid, 2))

    points = [0.0] + cuts + [round(total_dur, 2)]
    segments = []
    for i in range(len(points) - 1):
        segments.append({
            "label": f"Segmen {i + 1}",
            "start": points[i],
            "end": points[i + 1],
        })
    return segments


def split_video_segment(
    video_path: Path,
    start: float,
    end: float,
    output_path: Path,
    precise_reencode: bool = False,
) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    dur = max(0.5, end - start)
    if precise_reencode:
        cmd = [
            "ffmpeg",
            "-y",
            "-threads",
            str(FFMPEG_THREADS),
            "-ss",
            f"{start:.3f}",
            "-t",
            f"{dur:.3f}",
            "-i",
            str(video_path),
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "23",
            "-c:a",
            "aac",
            str(output_path),
        ]
    else:
        cmd = [
            "ffmpeg",
            "-y",
            "-ss",
            f"{start:.3f}",
            "-t",
            f"{dur:.3f}",
            "-i",
            str(video_path),
            "-c",
            "copy",
            str(output_path),
        ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"Gagal potong segmen: {res.stderr[-800:]}")
    return output_path


def create_ai_proxy(video_path: Path, output_path: Path) -> Path:
    """Create lightweight 480p proxy for quota-efficient AI video analysis."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-threads",
        str(FFMPEG_THREADS),
        "-i",
        str(video_path),
        "-vf",
        "scale=-2:480",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "32",
        "-c:a",
        "aac",
        "-b:a",
        "64k",
        "-ac",
        "1",
        str(output_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"Gagal membuat proxy 480p: {res.stderr[-800:]}")
    return output_path
