import subprocess
from pathlib import Path
from typing import List

from app.models import Project, project_dir
from app.renderer import extract_preview_frame

try:
    import cv2  # type: ignore
    HAS_OPENCV = True
except Exception:
    cv2 = None
    HAS_OPENCV = False

try:
    from PIL import Image, ImageDraw, ImageFont  # type: ignore
    HAS_PIL = True
except Exception:
    HAS_PIL = False


def _laplacian_sharpness(img_path: Path) -> float:
    if not HAS_OPENCV or not img_path.exists():
        return 0.0
    img = cv2.imread(str(img_path), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return 0.0
    return float(cv2.Laplacian(img, cv2.CV_64F).var())


def extract_thumbnail_candidates(
    project: Project,
    video_path: Path,
    max_candidates: int = 4,
) -> List[Dict_or_str := dict]:
    pdir = project_dir(project.id)
    thumb_dir = pdir / "cache" / "thumb_candidates"
    thumb_dir.mkdir(parents=True, exist_ok=True)

    candidates = []
    for idx, beat in enumerate(project.beats[:max_candidates]):
        mid = (beat.start + beat.end) / 2.0
        out_jpg = thumb_dir / f"cand_{idx}_{beat.id}.jpg"
        if not out_jpg.exists():
            extract_preview_frame(video_path, mid, out_jpg)
        score = _laplacian_sharpness(out_jpg)
        candidates.append({
            "index": idx,
            "beat_code": beat.code,
            "filename": out_jpg.name,
            "sharpness": round(score, 1),
        })
    candidates.sort(key=lambda x: x["sharpness"], reverse=True)
    return candidates


def render_thumbnail(
    source_frame: Path,
    output_jpg: Path,
    headline_text: str = "",
) -> Path:
    """Render 1080x1920 thumbnail.jpg with bold headline text on dark contrast box."""
    output_jpg.parent.mkdir(parents=True, exist_ok=True)
    if HAS_PIL:
        img = Image.open(source_frame).convert("RGB")
        # Fit 1080x1920 with dark blurred/padded background
        bg = img.resize((1080, 1920))
        # Darken background
        bg = Image.eval(bg, lambda p: int(p * 0.35))
        fg_w = 1080
        fg_h = int(img.height * (fg_w / max(img.width, 1)))
        fg = img.resize((fg_w, fg_h))
        bg.paste(fg, (0, (1920 - fg_h) // 2))

        if headline_text.strip():
            draw = ImageDraw.Draw(bg)
            try:
                font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 64)
            except Exception:
                font = ImageFont.load_default()
            txt = headline_text.strip()
            bbox = draw.textbbox((0, 0), txt, font=font)
            tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
            tx = max(40, (1080 - tw) // 2)
            ty = 180
            draw.rectangle([tx - 24, ty - 20, tx + tw + 24, ty + th + 24], fill=(0, 0, 0))
            draw.text((tx, ty), txt, font=font, fill=(250, 204, 21))

        bg.save(output_jpg, "JPEG", quality=92)
        return output_jpg

    # Fallback FFmpeg
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(source_frame),
        "-vf",
        "scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2:black",
        str(output_jpg),
    ]
    subprocess.run(cmd, capture_output=True, check=True)
    return output_jpg
