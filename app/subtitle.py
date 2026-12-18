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


def _fmt_srt_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int(round((seconds - int(seconds)) * 1000))
    if ms >= 1000:
        ms = 999
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _escape_ass(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def export_srt(
    output_path: Path,
    word_events: List[Dict],
    words_per_cue: int = 4,
) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    chunk_size = max(1, min(8, words_per_cue))
    blocks: List[str] = []
    idx = 1
    for i in range(0, len(word_events), chunk_size):
        chunk = word_events[i : i + chunk_size]
        if not chunk:
            continue
        start = chunk[0]["start"]
        end = max(chunk[-1]["end"], start + 0.2)
        txt = " ".join(w["word"] for w in chunk)
        blocks.append(f"{idx}\n{_fmt_srt_time(start)} --> {_fmt_srt_time(end)}\n{txt}\n")
        idx += 1
    output_path.write_text("\n".join(blocks), encoding="utf-8")
    return output_path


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
    style_preset: str = "karaoke_yellow",
    pop_anim: bool = False,
    cta_text: str = "",
    cta_duration: float = 2.5,
    total_duration: float = 0.0,
) -> Path:
    font_name = detect_font_name()
    scale_factor = out_w / 1080.0
    scaled_font = max(24, int(font_size * scale_factor))
    hook_font = max(26, int((font_size + 4) * scale_factor))
    margin_v = max(40, int(out_h * (margin_v_pct / 100.0)))
    hook_margin_v = max(40, int(out_h * 0.09))
    outline = max(2, int(4 * scale_factor))

    # Style preset colors (ASS BGR)
    if style_preset == "neon_box":
        border_style = 3
        primary_col = "&H00FFFF00"  # cyan
        highlight_col = "&H0000FFFF"
    elif style_preset == "bold_white_pop":
        border_style = 1
        primary_col = "&H00FFFFFF"
        highlight_col = "&H00FFFFFF"
    elif style_preset == "minimal":
        border_style = 1
        primary_col = "&H00E2E8F0"
        highlight_col = "&H00E2E8F0"
        outline = max(1, int(2 * scale_factor))
    else:  # karaoke_yellow
        border_style = 1
        primary_col = "&H00FFFFFF"
        highlight_col = "&H0000FFFF"

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {out_w}
PlayResY: {out_h}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font_name},{scaled_font},{primary_col},&H0000FFFF,&H00000000,&H99000000,-1,0,0,0,100,100,0,0,{border_style},{outline},1,2,40,40,{margin_v},1
Style: Hook,{font_name},{hook_font},&H0000FFFF,&H00FFFFFF,&H00000000,&HB0000000,-1,0,0,0,100,100,0,0,3,{outline},0,8,50,50,{hook_margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    lines: List[str] = []

    if hook_text.strip():
        t0 = _fmt_ass_time(0.0)
        t1 = _fmt_ass_time(max(0.5, hook_duration))
        lines.append(f"Dialogue: 1,{t0},{t1},Hook,,0,0,0,,{_escape_ass(hook_text.strip())}")

    if cta_text.strip() and total_duration > cta_duration:
        c0 = _fmt_ass_time(max(0.0, total_duration - cta_duration))
        c1 = _fmt_ass_time(total_duration)
        lines.append(f"Dialogue: 1,{c0},{c1},Hook,,0,0,0,,{_escape_ass(cta_text.strip())}")

    anim_tag = r"{\fscx110\fscy110\t(0,90,\fscx100\fscy100)}" if pop_anim else ""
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
                if j == active_idx and style_preset in ("karaoke_yellow", "neon_box"):
                    parts.append(f"{{\\c{highlight_col}&}}{txt}{{\\c{primary_col}&}}")
                else:
                    parts.append(txt)
            line_txt = anim_tag + " ".join(parts)
            lines.append(
                f"Dialogue: 0,{_fmt_ass_time(w_start)},{_fmt_ass_time(w_end)},Default,,0,0,0,,{line_txt}"
            )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")
    return output_path
