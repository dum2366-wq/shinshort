import json
import time
from pathlib import Path
from typing import Dict, Optional

from app.config import GEMINI_API_KEY, GEMINI_MODEL


def is_gemini_available() -> bool:
    if not GEMINI_API_KEY:
        return False
    try:
        from google import genai  # type: ignore  # noqa: F401
        return True
    except Exception:
        return False


RECAP_PROMPT = """Kamu adalah penulis naskah anime-short-recap untuk YouTube Shorts / TikTok (Bahasa Indonesia, santai, punchy, tidak kaku).
Berdasarkan video atau transkrip subtitle berikut, buat output dengan format PERSIS seperti ini:

Bagian A: Ringkasan Utuh
(1-2 kalimat ringkasan cerita)

Bagian B: Naskah VO
B1: ...
B2: ...
(lanjutkan sampai B6-B10, setiap beat 1 kalimat pendek)

Bagian C: Timeline
Beat | Timestamp | Durasi | Aksi | Naskah | Catatan
B1 | 00:05-00:12 | ~7 dtk | Deskripsi adegan | Kalimat VO | Catatan edit

Bagian D: Hook
H1: ...
H2: ...
"""


def generate_recap_with_gemini(
    video_path: Optional[Path] = None,
    srt_text: str = "",
    model: Optional[str] = None,
    cleanup_uploaded: bool = True,
) -> str:
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY belum diset di .env / environment.")

    try:
        from google import genai  # type: ignore
    except ImportError as exc:
        raise RuntimeError("Paket google-genai belum terpasang.") from exc

    client = genai.Client(api_key=GEMINI_API_KEY)
    chosen_model = (model or GEMINI_MODEL).strip() or "gemini-4-hydrogen"

    uploaded_file = None
    try:
        contents = [RECAP_PROMPT]
        if srt_text.strip():
            contents.append(f"Transkrip Subtitle:\n{srt_text[:15000]}")

        if video_path and video_path.exists():
            uploaded_file = client.files.upload(file=str(video_path))
            # Poll until ACTIVE
            for _ in range(60):
                f_info = client.files.get(name=uploaded_file.name)
                state = getattr(f_info, "state", None)
                state_name = getattr(state, "name", str(state))
                if state_name == "ACTIVE":
                    break
                if state_name == "FAILED":
                    raise RuntimeError("Upload video ke Gemini gagal diproses.")
                time.sleep(2)
            contents.insert(0, uploaded_file)

        resp = client.models.generate_content(
            model=chosen_model,
            contents=contents,
        )
        return resp.text or ""
    except Exception as exc:
        msg = str(exc)
        if "429" in msg or "RESOURCE_EXHAUSTED" in msg:
            raise RuntimeError("Kuota Gemini API habis (HTTP 429). Coba lagi nanti atau gunakan mode Paste manual.") from exc
        raise RuntimeError(f"Gemini API error: {msg}") from exc
    finally:
        if cleanup_uploaded and uploaded_file is not None:
            try:
                client.files.delete(name=uploaded_file.name)
            except Exception:
                pass


def generate_metadata_with_gemini(
    recap_text: str,
    model: Optional[str] = None,
) -> Dict:
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY belum diset di .env / environment.")

    try:
        from google import genai  # type: ignore
    except ImportError as exc:
        raise RuntimeError("Paket google-genai belum terpasang.") from exc

    client = genai.Client(api_key=GEMINI_API_KEY)
    chosen_model = (model or GEMINI_MODEL).strip() or "gemini-4-hydrogen"

    prompt = f"""Berdasarkan naskah recap berikut, buat JSON valid dengan keys:
- "titles": array berisi 3 opsi judul menarik (maks 60 karakter)
- "caption": caption singkat untuk Shorts/TikTok
- "hashtags": string hashtag relevan (misal "#anime #animerecap #shorts")
- "thumbnail_text": 3-5 kata hook untuk thumbnail

Naskah:
{recap_text[:6000]}
"""
    try:
        resp = client.models.generate_content(
            model=chosen_model,
            contents=prompt,
        )
        raw = (resp.text or "").strip()
        if "```json" in raw:
            raw = raw.split("```json", 1)[1].split("```", 1)[0].strip()
        elif "```" in raw:
            raw = raw.split("```", 1)[1].split("```", 1)[0].strip()
        data = json.loads(raw)
        return {
            "titles": list(data.get("titles", []))[:3],
            "caption": str(data.get("caption", "")),
            "hashtags": str(data.get("hashtags", "")),
            "thumbnail_text": str(data.get("thumbnail_text", "")),
        }
    except Exception as exc:
        msg = str(exc)
        if "429" in msg or "RESOURCE_EXHAUSTED" in msg:
            raise RuntimeError("Kuota Gemini API habis (HTTP 429).") from exc
        raise RuntimeError(f"Gagal generate metadata: {msg}") from exc
