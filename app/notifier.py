import subprocess
import zipfile
from pathlib import Path
from typing import Optional

import httpx

from app.config import FFMPEG_THREADS, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
from app.models import Project, project_dir

MAX_TG_BYTES = 48 * 1024 * 1024  # 48 MB safe limit under 50 MB Bot API limit


def is_telegram_configured() -> bool:
    return bool(TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID)


def build_export_pack(project: Project) -> Path:
    pdir = project_dir(project.id)
    zip_path = pdir / "export_pack.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        final_mp4 = pdir / "output_final.mp4"
        draft_mp4 = pdir / "output_draft.mp4"
        if final_mp4.exists():
            zf.write(final_mp4, "final_1080x1920.mp4")
        elif draft_mp4.exists():
            zf.write(draft_mp4, "draft_540x960.mp4")

        thumb = pdir / "thumbnail.jpg"
        if thumb.exists():
            zf.write(thumb, "thumbnail.jpg")

        srt = pdir / "caption.srt"
        if srt.exists():
            zf.write(srt, "caption.srt")

        meta_txt = (
            f"Judul:\n" + "\n".join(f"- {t}" for t in project.metadata.titles) + "\n\n"
            f"Caption:\n{project.metadata.caption}\n\n"
            f"Hashtags:\n{project.metadata.hashtags}\n"
        )
        zf.writestr("metadata.txt", meta_txt)
    return zip_path


def compress_for_telegram(video_path: Path, out_path: Path) -> Path:
    """Create a <=48MB 720x1280 review copy for Telegram Bot API."""
    cmd = [
        "ffmpeg",
        "-y",
        "-threads",
        str(FFMPEG_THREADS),
        "-i",
        str(video_path),
        "-vf",
        "scale=720:1280:force_original_aspect_ratio=decrease,pad=720:1280:(ow-iw)/2:(oh-ih)/2",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "28",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "96k",
        "-movflags",
        "+faststart",
        str(out_path),
    ]
    subprocess.run(cmd, capture_output=True, check=True)
    return out_path


def send_to_telegram(
    project: Project,
    video_path: Optional[Path] = None,
    thumb_path: Optional[Path] = None,
) -> dict:
    if not is_telegram_configured():
        raise RuntimeError("TELEGRAM_BOT_TOKEN atau TELEGRAM_CHAT_ID belum diset di .env.")

    base_url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}"
    caption = (
        f"*{project.name}*\n"
        f"{project.metadata.caption}\n"
        f"{project.metadata.hashtags}"
    ).strip()[:1000]

    sent_video = False
    compressed_note = ""

    with httpx.Client(timeout=120.0) as client:
        if thumb_path and thumb_path.exists():
            with open(thumb_path, "rb") as f:
                client.post(
                    f"{base_url}/sendPhoto",
                    data={"chat_id": TELEGRAM_CHAT_ID, "caption": f"Thumbnail: {project.name}"},
                    files={"photo": (thumb_path.name, f, "image/jpeg")},
                )

        if video_path and video_path.exists():
            target_vid = video_path
            if video_path.stat().st_size > MAX_TG_BYTES:
                tg_copy = video_path.parent / "telegram_review_720p.mp4"
                target_vid = compress_for_telegram(video_path, tg_copy)
                compressed_note = "\n(Versi 720p untuk review; 1080x1920 asli tersimpan lokal)"

            with open(target_vid, "rb") as f:
                resp = client.post(
                    f"{base_url}/sendVideo",
                    data={"chat_id": TELEGRAM_CHAT_ID, "caption": (caption + compressed_note)[:1024]},
                    files={"video": (target_vid.name, f, "video/mp4")},
                )
                resp.raise_for_status()
                sent_video = True
        else:
            resp = client.post(
                f"{base_url}/sendMessage",
                data={"chat_id": TELEGRAM_CHAT_ID, "text": caption or f"Proyek {project.name} siap."},
            )
            resp.raise_for_status()

    return {"ok": True, "sent_video": sent_video, "compressed": bool(compressed_note)}
