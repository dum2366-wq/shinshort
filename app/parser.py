import re
from typing import Dict, List, Optional, Tuple

from app.models import Beat


INVISIBLE_CHARS_RE = re.compile(r"[\u200b\u200c\u200d\ufeff]")
UNICODE_DASH_RE = re.compile(r"[–—−]")
MULTI_SPACE_RE = re.compile(r"[ \t]+")

# Matches B1:, B01:, - B1:, * B1:, etc.
BEAT_VO_RE = re.compile(r"^\s*(?:[-*•]\s*)?(B0*(\d+))\s*[:：]\s*(.+)$", re.IGNORECASE)
# Matches H1:, H2:, etc.
HOOK_RE = re.compile(r"^\s*(?:[-*•]\s*)?(H0*(\d+))\s*[:：]\s*(.+)$", re.IGNORECASE)
# Matches beat code at start of Bagian C row
BEAT_CODE_START_RE = re.compile(r"^\s*\|?\s*(B0*(\d+))\b", re.IGNORECASE)
# Matches timestamp range MM:SS-MM:SS or HH:MM:SS-HH:MM:SS (with optional spaces around -)
TS_RANGE_RE = re.compile(
    r"((?:\d{1,2}:)?\d{1,2}:\d{2}(?:\.\d+)?)\s*-\s*((?:\d{1,2}:)?\d{1,2}:\d{2}(?:\.\d+)?)"
)
# Matches duration token like ~6 dtk, ~23 dtk, 6s, 6.5 detik
DUR_TOKEN_RE = re.compile(r"~?\s*\d+(?:[.,]\d+)?\s*(?:dtk|detik|s|sec)\b", re.IGNORECASE)


def clean_text(text: str) -> str:
    if not text:
        return ""
    text = INVISIBLE_CHARS_RE.sub("", text)
    text = UNICODE_DASH_RE.sub("-", text)
    text = text.replace("\xa0", " ")
    return text


def normalize_beat_code(raw_code: str) -> str:
    m = re.match(r"B0*(\d+)", raw_code.strip(), re.IGNORECASE)
    if m:
        return f"B{int(m.group(1))}"
    return raw_code.strip().upper()


def parse_timestamp(ts: str) -> float:
    ts = ts.strip()
    parts = ts.split(":")
    if len(parts) == 2:
        m, s = parts
        return int(m) * 60 + float(s)
    if len(parts) == 3:
        h, m, s = parts
        return int(h) * 3600 + int(m) * 60 + float(s)
    return float(ts)


def _is_separator_or_header(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return True
    if re.match(r"^\|?\s*[-:]+\s*(?:\|\s*[-:]+\s*)+\|?$", stripped):
        return True
    low = stripped.lower()
    if low.startswith("beat") and ("timestamp" in low or "durasi" in low or "aksi" in low):
        return True
    if low.startswith("| beat") or low.startswith("|beat"):
        return True
    return False


def _parse_pipe_row(line: str) -> Optional[Tuple[str, float, float, str, str, str]]:
    cells = [MULTI_SPACE_RE.sub(" ", c.strip()) for c in line.strip().strip("|").split("|")]
    if len(cells) < 2:
        return None
    m_code = re.match(r"^(B0*\d+)$", cells[0], re.IGNORECASE)
    if not m_code:
        return None
    code = normalize_beat_code(m_code.group(1))

    # Find timestamp in remaining cells
    start, end = 0.0, 0.0
    ts_idx = -1
    for idx, cell in enumerate(cells[1:], start=1):
        m_ts = TS_RANGE_RE.search(cell)
        if m_ts:
            start = parse_timestamp(m_ts.group(1))
            end = parse_timestamp(m_ts.group(2))
            ts_idx = idx
            break
    if ts_idx == -1:
        return None

    # Remaining cells after timestamp (skip duration cell if present)
    rest = cells[ts_idx + 1 :]
    if rest and DUR_TOKEN_RE.fullmatch(rest[0].strip()):
        rest = rest[1:]

    action_desc = rest[0] if len(rest) >= 1 else ""
    vo_fallback = rest[1] if len(rest) >= 2 else ""
    edit_note = rest[2] if len(rest) >= 3 else ""
    return code, start, end, action_desc, vo_fallback, edit_note


def _parse_plain_row(line: str) -> Optional[Tuple[str, float, float, str, str, str]]:
    m_code = BEAT_CODE_START_RE.match(line)
    if not m_code:
        return None
    code = normalize_beat_code(m_code.group(1))
    after_code = line[m_code.end() :]

    m_ts = TS_RANGE_RE.search(after_code)
    if not m_ts:
        return None
    start = parse_timestamp(m_ts.group(1))
    end = parse_timestamp(m_ts.group(2))

    after_ts = after_code[m_ts.end() :].strip()
    # Remove leading duration token like "~6 dtk"
    m_dur = DUR_TOKEN_RE.match(after_ts)
    if m_dur:
        after_ts = after_ts[m_dur.end() :].strip()

    # If tab-separated, split by tabs
    if "\t" in after_ts:
        parts = [MULTI_SPACE_RE.sub(" ", p.strip()) for p in after_ts.split("\t") if p.strip()]
        action_desc = parts[0] if len(parts) >= 1 else ""
        vo_fallback = parts[1] if len(parts) >= 2 else ""
        edit_note = parts[2] if len(parts) >= 3 else ""
    else:
        action_desc = MULTI_SPACE_RE.sub(" ", after_ts)
        vo_fallback = ""
        edit_note = ""

    return code, start, end, action_desc, vo_fallback, edit_note


def parse_recap_output(raw_text: str) -> Tuple[List[Beat], List[str]]:
    """
    Parse anime-short-recap output into (beats, hook_options).
    Supports Bagian B (VO lines), Bagian C (pipe table or plain text), and Bagian D (hooks).
    """
    cleaned = clean_text(raw_text)
    lines = cleaned.splitlines()

    vo_map: Dict[str, str] = {}
    hook_options: List[str] = []
    c_rows: List[Tuple[str, float, float, str, str, str]] = []

    for line in lines:
        if _is_separator_or_header(line):
            continue

        # Check Bagian D hooks
        m_hook = HOOK_RE.match(line)
        if m_hook:
            hook_text = MULTI_SPACE_RE.sub(" ", m_hook.group(3).strip())
            if hook_text:
                hook_options.append(hook_text)
            continue

        # Check Bagian B VO lines (B1: ...)
        m_vo = BEAT_VO_RE.match(line)
        if m_vo:
            code = normalize_beat_code(m_vo.group(1))
            vo_text = MULTI_SPACE_RE.sub(" ", m_vo.group(3).strip())
            vo_map[code] = vo_text
            continue

        # Check Bagian C rows
        if "|" in line:
            parsed = _parse_pipe_row(line)
            if parsed:
                c_rows.append(parsed)
                continue

        parsed = _parse_plain_row(line)
        if parsed:
            c_rows.append(parsed)

    beats: List[Beat] = []
    if c_rows:
        for code, start, end, action_desc, vo_fallback, edit_note in c_rows:
            vo_text = vo_map.get(code, "") or vo_fallback
            beats.append(
                Beat(
                    code=code,
                    start=round(start, 3),
                    end=round(max(end, start + 0.1), 3),
                    vo_text=vo_text,
                    action_desc=action_desc,
                    edit_note=edit_note,
                )
            )
    elif vo_map:
        # Fallback if only Bagian B was pasted
        idx = 0.0
        for code, vo_text in vo_map.items():
            beats.append(
                Beat(
                    code=code,
                    start=idx,
                    end=idx + 4.0,
                    vo_text=vo_text,
                )
            )
            idx += 4.0

    return beats, hook_options
