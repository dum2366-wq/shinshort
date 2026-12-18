import subprocess
from pathlib import Path
from typing import Dict, List


def detect_font_name() -> str:
    try:
        res = subprocess.run(
            ["fc-match", "-f", "%{family}", "sans-serif"],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip().split(",")[0].strip()
    except Exception:
        pass
    return "DejaVu Sans"


def _fmt_ass_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    cs = int(round((seconds - int(seconds)) * 100))
    if cs >= 100:
        cs = 99
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _escape_ass(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def generate_ass_subtitle(
    output_path: Path,
    word_events: List[Dict],
    out_w: int = 1080,
    out_h: int = 1920,
    margin_v_pct: int = 22,
    font_size: int = 58,
    words_per_cue: int = 3,
    hook_text: str = "",
    hook_duration: float = 3.0,
) -> Path:
    font_name = detect_font_name()
    scale_factor = out_w / 1080.0
    scaled_font = max(24, int(font_size * scale_factor))
    hook_font = max(26, int((font_size + 4) * scale_factor))
    margin_v = max(40, int(out_h * (margin_v_pct / 100.0)))
    hook_margin_v = max(40, int(out_h * 0.09))
    outline = max(2, int(4 * scale_factor))

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {out_w}
PlayResY: {out_h}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font_name},{scaled_font},&H00FFFFFF,&H0000FFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,{outline},1,2,40,40,{margin_v},1
Style: Hook,{font_name},{hook_font},&H0000FFFF,&H00FFFFFF,&H00000000,&HB0000000,-1,0,0,0,100,100,0,0,3,{outline},0,8,50,50,{hook_margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    lines: List[str] = []

    if hook_text.strip():
        t0 = _fmt_ass_time(0.0)
        t1 = _fmt_ass_time(max(0.5, hook_duration))
        lines.append(f"Dialogue: 1,{t0},{t1},Hook,,0,0,0,,{_escape_ass(hook_text.strip())}")

    # Group words into chunks of words_per_cue
    chunk_size = max(1, min(6, words_per_cue))
    for i in range(0, len(word_events), chunk_size):
        chunk = word_events[i : i + chunk_size]
        if not chunk:
            continue
        for active_idx, active_w in enumerate(chunk):
            w_start = active_w["start"]
            w_end = active_w["end"]
            if active_idx + 1 < len(chunk):
                w_end = max(w_end, chunk[active_idx + 1]["start"])
            if w_end <= w_start:
                w_end = w_start + 0.12

            parts = []
            for j, w in enumerate(chunk):
                txt = _escape_ass(w["word"])
                if j == active_idx:
                    parts.append(r"{\c&H00FFFF&}" + txt + r"{\c&HFFFFFF&}")
                else:
                    parts.append(txt)
            line_txt = " ".join(parts)
            lines.append(
                f"Dialogue: 0,{_fmt_ass_time(w_start)},{_fmt_ass_time(w_end)},Default,,0,0,0,,{line_txt}"
            )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")
    return output_path
