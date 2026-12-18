from pathlib import Path
from typing import Dict, Optional

from app.config import ASSETS_DIR

try:
    import cv2  # type: ignore
    import numpy as np  # type: ignore
    HAS_OPENCV = True
except Exception:
    cv2 = None
    np = None
    HAS_OPENCV = False


ANIMEFACE_XML = ASSETS_DIR / "lbpcascade_animeface.xml"


def has_animeface_cascade() -> bool:
    return HAS_OPENCV and ANIMEFACE_XML.exists()


def compute_track_profile(
    video_path: Path,
    start: float,
    end: float,
    lock_manual_x: Optional[float] = None,
) -> Dict:
    """
    Hybrid 2D anime tracker:
    1) lbpcascade_animeface.xml if available
    2) fallback to motion + edge centroid
    3) fallback to 0.0 if OpenCV unavailable
    """
    if lock_manual_x is not None:
        clamped = max(-1.0, min(1.0, float(lock_manual_x)))
        return {
            "offset_x": round(clamped, 3),
            "offset_y": 0.0,
            "start_x": round(clamped, 3),
            "end_x": round(clamped, 3),
            "method": "manual",
        }

    if not HAS_OPENCV or not video_path.exists():
        return {"offset_x": 0.0, "offset_y": 0.0, "start_x": 0.0, "end_x": 0.0, "method": "fallback"}

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return {"offset_x": 0.0, "offset_y": 0.0, "start_x": 0.0, "end_x": 0.0, "method": "fallback"}

    cascade = None
    if ANIMEFACE_XML.exists():
        try:
            c = cv2.CascadeClassifier(str(ANIMEFACE_XML))
            if not c.empty():
                cascade = c
        except Exception:
            cascade = None

    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
        duration = max(0.2, end - start)
        num_samples = max(2, min(18, int(duration * 2.0)))
        step = duration / num_samples

        prev_gray = None
        ema_x = 0.0
        ema_y = 0.0
        deadzone = 0.06
        alpha = 0.35
        xs = []
        ys = []
        used_animeface = False

        for i in range(num_samples):
            t = start + i * step
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(t * fps))
            ok, frame = cap.read()
            if not ok or frame is None:
                continue

            h, w = frame.shape[:2]
            target_w = 192
            target_h = max(64, int(h * (target_w / max(w, 1))))
            small = cv2.resize(frame, (target_w, target_h), interpolation=cv2.INTER_AREA)
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)

            norm_x = None
            norm_y = None

            if cascade is not None:
                faces = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=3, minSize=(18, 18))
                if len(faces) > 0:
                    # Pick largest face
                    fx, fy, fw, fh = max(faces, key=lambda r: r[2] * r[3])
                    cx = fx + fw / 2.0
                    cy = fy + fh / 2.0
                    norm_x = (cx / max(target_w - 1, 1)) * 2.0 - 1.0
                    norm_y = (cy / max(target_h - 1, 1)) * 2.0 - 1.0
                    used_animeface = True

            if norm_x is None:
                gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
                gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
                edge_energy = np.abs(gx) + np.abs(gy)
                if prev_gray is not None:
                    diff = cv2.absdiff(gray, prev_gray).astype(np.float32)
                    energy = diff * 0.75 + edge_energy * 0.25
                else:
                    energy = edge_energy
                col_weights = energy.sum(axis=0)
                total_w = float(col_weights.sum())
                if total_w > 1e-3:
                    cols = np.arange(target_w, dtype=np.float32)
                    centroid = float((cols * col_weights).sum() / total_w)
                    norm_x = (centroid / max(target_w - 1, 1)) * 2.0 - 1.0

            prev_gray = gray

            if norm_x is not None and abs(norm_x - ema_x) > deadzone:
                ema_x = alpha * norm_x + (1.0 - alpha) * ema_x
            if norm_y is not None and abs(norm_y - ema_y) > deadzone:
                ema_y = alpha * norm_y + (1.0 - alpha) * ema_y

            xs.append(max(-1.0, min(1.0, ema_x)))
            ys.append(max(-1.0, min(1.0, ema_y)))

        if not xs:
            return {"offset_x": 0.0, "offset_y": 0.0, "start_x": 0.0, "end_x": 0.0, "method": "fallback"}

        return {
            "offset_x": round(sum(xs) / len(xs), 3),
            "offset_y": round(sum(ys) / len(ys), 3),
            "start_x": round(xs[0], 3),
            "end_x": round(xs[-1], 3),
            "method": "anime_face" if used_animeface else "motion",
        }
    except Exception:
        return {"offset_x": 0.0, "offset_y": 0.0, "start_x": 0.0, "end_x": 0.0, "method": "fallback"}
    finally:
        cap.release()


def build_framing_filter(
    mode: str,
    out_w: int,
    out_h: int,
    offset_x: float = 0.0,
    offset_y: float = 0.0,
    zoom: float = 1.0,
    hflip: bool = False,
    color_tweak: bool = False,
    zoom_pulse: bool = False,
    vignette: bool = False,
    grain: bool = False,
) -> str:
    """Build clamped 9:16 FFmpeg filtergraph outputting [vframed]."""
    rx = (max(-1.0, min(1.0, offset_x)) + 1.0) / 2.0
    ry = (max(-1.0, min(1.0, offset_y)) + 1.0) / 2.0
    z = max(1.0, min(2.0, zoom))

    pre_filters = []
    if hflip:
        pre_filters.append("hflip")
    if color_tweak:
        pre_filters.append("eq=contrast=1.04:brightness=0.02:saturation=1.08")
    if vignette:
        pre_filters.append("vignette=PI/5")
    if grain:
        pre_filters.append("noise=alls=6:allf=t")
    pre_chain = ",".join(pre_filters)
    pre_prefix = f"{pre_chain}," if pre_chain else ""

    if mode in ("crop_center", "crop_track"):
        cx = 0.5 if mode == "crop_center" else rx
        cy = 0.5 if mode == "crop_center" else ry
        scaled_h = int(out_h * z)
        return (
            f"[0:v]{pre_prefix}"
            f"scale=-2:{scaled_h}:force_original_aspect_ratio=increase,"
            f"crop={out_w}:{out_h}:max(0\\,min(iw-{out_w}\\,(iw-{out_w})*{cx:.3f})):"
            f"max(0\\,min(ih-{out_h}\\,(ih-{out_h})*{cy:.3f})),"
            f"setsar=1[vframed]"
        )

    if mode == "blur_fit" and z <= 1.01:
        fg_scale = f"scale={out_w}:-2:force_original_aspect_ratio=decrease"
        fg_crop = ""
    else:
        base_z = 1.0 if mode == "blur_fit" else (1.25 if mode == "blur_zoom" else 1.32)
        eff_z = max(base_z, z)
        fg_w = int(out_w * eff_z)
        fg_h = int(out_w * 0.75)
        fg_scale = f"scale={fg_w}:-2:force_original_aspect_ratio=increase"
        fg_crop = (
            f",crop={out_w}:min(ih\\,{fg_h}):"
            f"max(0\\,min(iw-{out_w}\\,(iw-{out_w})*{rx:.3f})):"
            f"max(0\\,min(ih-min(ih\\,{fg_h})\\,(ih-min(ih\\,{fg_h}))*{ry:.3f}))"
        )

    return (
        f"[0:v]{pre_prefix}split=2[bgsrc][fgsrc];"
        f"[bgsrc]scale={out_w}:{out_h}:force_original_aspect_ratio=increase,"
        f"crop={out_w}:{out_h},gblur=sigma=18,eq=brightness=-0.12[bg];"
        f"[fgsrc]{fg_scale}{fg_crop}[fg];"
        f"[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1[vframed]"
    )
