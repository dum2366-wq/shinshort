from pathlib import Path
from typing import Dict, Optional

try:
    import cv2  # type: ignore
    import numpy as np  # type: ignore
    HAS_OPENCV = True
except Exception:
    cv2 = None
    np = None
    HAS_OPENCV = False


def compute_track_profile(
    video_path: Path,
    start: float,
    end: float,
    lock_manual_x: Optional[float] = None,
) -> Dict:
    """
    Lightweight motion + edge centroid tracker for 2D anime.
    Returns dict with offset_x (-1..1), start_x, end_x, and method.
    Gracefully falls back to 0.0 if OpenCV is unavailable or video cannot be read.
    """
    if lock_manual_x is not None:
        clamped = max(-1.0, min(1.0, float(lock_manual_x)))
        return {
            "offset_x": round(clamped, 3),
            "start_x": round(clamped, 3),
            "end_x": round(clamped, 3),
            "method": "manual",
        }

    if not HAS_OPENCV or not video_path.exists():
        return {"offset_x": 0.0, "start_x": 0.0, "end_x": 0.0, "method": "fallback"}

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return {"offset_x": 0.0, "start_x": 0.0, "end_x": 0.0, "method": "fallback"}

    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
        duration = max(0.2, end - start)
        sample_fps = 2.0
        num_samples = max(2, min(20, int(duration * sample_fps)))
        step = duration / num_samples

        prev_gray = None
        ema_x = 0.0
        deadzone = 0.06
        alpha = 0.35
        xs = []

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

            # Edge energy (helps static anime scenes pick foreground over flat sky)
            gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
            gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
            edge_energy = np.abs(gx) + np.abs(gy)

            if prev_gray is not None:
                diff = cv2.absdiff(gray, prev_gray).astype(np.float32)
                energy = diff * 0.75 + edge_energy * 0.25
            else:
                energy = edge_energy

            prev_gray = gray

            col_weights = energy.sum(axis=0)
            total_w = float(col_weights.sum())
            if total_w > 1e-3:
                cols = np.arange(target_w, dtype=np.float32)
                centroid = float((cols * col_weights).sum() / total_w)
                norm_x = (centroid / (target_w - 1)) * 2.0 - 1.0  # -1..1
                if abs(norm_x - ema_x) > deadzone:
                    ema_x = alpha * norm_x + (1.0 - alpha) * ema_x
            xs.append(max(-1.0, min(1.0, ema_x)))

        if not xs:
            return {"offset_x": 0.0, "start_x": 0.0, "end_x": 0.0, "method": "fallback"}

        avg_x = sum(xs) / len(xs)
        return {
            "offset_x": round(avg_x, 3),
            "start_x": round(xs[0], 3),
            "end_x": round(xs[-1], 3),
            "method": "opencv",
        }
    except Exception:
        return {"offset_x": 0.0, "start_x": 0.0, "end_x": 0.0, "method": "fallback"}
    finally:
        cap.release()


def build_framing_filter(
    mode: str,
    out_w: int,
    out_h: int,
    offset_x: float = 0.0,
    hflip: bool = False,
    color_tweak: bool = False,
    zoom_pulse: bool = False,
) -> str:
    """
    Build an FFmpeg filtergraph string for 9:16 portrait framing.
    Outputs [vframed] pad.
    """
    clamped_x = max(-1.0, min(1.0, offset_x))
    pos_ratio = (clamped_x + 1.0) / 2.0  # 0.0 (left) .. 1.0 (right)

    pre_filters = []
    if hflip:
        pre_filters.append("hflip")
    if color_tweak:
        pre_filters.append("eq=contrast=1.04:brightness=0.02:saturation=1.08")
    pre_chain = ",".join(pre_filters)
    pre_prefix = f"{pre_chain}," if pre_chain else ""

    if mode in ("crop_center", "crop_track"):
        rx = 0.5 if mode == "crop_center" else pos_ratio
        zoom_expr = "1.0"
        if zoom_pulse:
            zoom_expr = "1.0+0.03*sin(t*1.2)"
        return (
            f"[0:v]{pre_prefix}"
            f"scale=-2:{out_h}:force_original_aspect_ratio=increase,"
            f"crop={out_w}:{out_h}:max(0\\,min(iw-{out_w}\\,(iw-{out_w})*{rx:.3f})):(ih-{out_h})/2,"
            f"setsar=1[vframed]"
        )

    # Blur modes: blur_fit, blur_zoom, smart_track
    if mode == "blur_fit":
        fg_scale = f"scale={out_w}:-2:force_original_aspect_ratio=decrease"
        fg_crop = ""
    else:
        # blur_zoom (1.25x) or smart_track (1.32x)
        zoom = 1.25 if mode == "blur_zoom" else 1.32
        fg_w = int(out_w * zoom)
        fg_h = int(out_w * 0.75)  # 4:3-ish safe box
        rx = pos_ratio
        fg_scale = f"scale={fg_w}:-2:force_original_aspect_ratio=increase"
        fg_crop = f",crop={out_w}:min(ih\\,{fg_h}):max(0\\,min(iw-{out_w}\\,(iw-{out_w})*{rx:.3f})):(ih-min(ih\\,{fg_h}))/2"

    return (
        f"[0:v]{pre_prefix}split=2[bgsrc][fgsrc];"
        f"[bgsrc]scale={out_w}:{out_h}:force_original_aspect_ratio=increase,"
        f"crop={out_w}:{out_h},gblur=sigma=18,eq=brightness=-0.12[bg];"
        f"[fgsrc]{fg_scale}{fg_crop}[fg];"
        f"[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1[vframed]"
    )
