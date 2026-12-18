import shutil
import threading
from pathlib import Path
from typing import Dict, Optional

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from app.ai_recap import (
    generate_metadata_with_gemini,
    generate_recap_with_gemini,
    is_gemini_available,
)
from app.audio_fx import convert_mic_recording, list_sfx_files
from app.config import (
    AUDIO_EXTENSIONS,
    BASE_DIR,
    BGM_DIR,
    DEFAULT_INPUT_DIR,
    GEMINI_MODEL,
    INPUT_DIR,
    SFX_DIR,
    VIDEO_EXTENSIONS,
    ensure_dirs,
)
from app.framing import HAS_OPENCV, compute_track_profile, has_animeface_cascade
from app.media_tools import (
    create_ai_proxy,
    detect_segments,
    extract_subtitle_track,
    inspect_media_streams,
    split_video_segment,
)
from app.models import (
    Project,
    delete_project,
    list_projects,
    load_project,
    project_dir,
    save_project,
)
from app.notifier import build_export_pack, is_telegram_configured, send_to_telegram
from app.parser import parse_recap_output
from app.presets import ChannelPreset, delete_preset, list_presets, load_preset, save_preset
from app.queue_manager import (
    QueueItem,
    get_free_disk_gb,
    queue_manager,
    read_thermal_celsius,
)
from app.renderer import (
    clear_project_cache,
    extract_preview_frame,
    probe_media,
    render_project,
)
from app.thumbnail import extract_thumbnail_candidates, render_thumbnail

ensure_dirs()

app = FastAPI(title="shinshort", version="2.0.0")

STATIC_DIR = BASE_DIR / "static"
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR.mkdir(parents=True, exist_ok=True)
TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

_render_lock = threading.Lock()
_render_status: Dict[str, Dict] = {}


def _set_status(project_id: str, state: str, progress: int, message: str, error: str = "") -> None:
    _render_status[project_id] = {
        "state": state,
        "progress": progress,
        "message": message,
        "error": error,
    }


def _resolve_video_path(filename: Optional[str]) -> Optional[Path]:
    if not filename:
        return None
    for base in (INPUT_DIR, DEFAULT_INPUT_DIR):
        cand = base / filename
        if cand.exists() and cand.is_file():
            return cand
    p = Path(filename)
    if p.exists() and p.is_file():
        return p
    return None


def _queue_render_handler(item: QueueItem, progress_cb) -> None:
    proj = load_project(item.project_id)
    if not proj:
        raise RuntimeError("Proyek tidak ditemukan")
    video_path = _resolve_video_path(proj.source_video)
    if not video_path:
        raise RuntimeError("Video sumber tidak ditemukan")
    out_path = render_project(proj, video_path, mode=item.mode, progress_cb=progress_cb)
    if item.mode == "draft":
        proj.draft_output = out_path.name
    else:
        proj.final_output = out_path.name
    save_project(proj)


queue_manager.set_render_handler(_queue_render_handler)


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


@app.get("/api/system/health")
async def system_health():
    return {
        "disk_free_gb": get_free_disk_gb(),
        "thermal_c": read_thermal_celsius(),
        "opencv": HAS_OPENCV,
        "animeface_cascade": has_animeface_cascade(),
        "gemini_available": is_gemini_available(),
        "gemini_model": GEMINI_MODEL,
        "telegram_configured": is_telegram_configured(),
    }


@app.get("/api/media/videos")
async def list_videos():
    seen = set()
    items = []
    for base in (INPUT_DIR, DEFAULT_INPUT_DIR):
        if not base.exists():
            continue
        for f in sorted(base.iterdir()):
            if f.is_file() and f.suffix.lower() in VIDEO_EXTENSIONS and f.name not in seen:
                seen.add(f.name)
                info = probe_media(f)
                items.append({
                    "name": f.name,
                    "size_mb": round(f.stat().st_size / (1024 * 1024), 1),
                    "duration": round(info.get("duration", 0.0), 1),
                    "width": info.get("width", 0),
                    "height": info.get("height", 0),
                })
    return {"input_dir": str(INPUT_DIR), "videos": items}


@app.get("/api/media/inspect/{filename}")
async def api_inspect_media(filename: str):
    vp = _resolve_video_path(filename)
    if not vp:
        raise HTTPException(404, "Video tidak ditemukan")
    return inspect_media_streams(vp)


@app.post("/api/media/extract-sub")
async def api_extract_sub(filename: str = Form(...), sub_index: int = Form(0)):
    vp = _resolve_video_path(filename)
    if not vp:
        raise HTTPException(404, "Video tidak ditemukan")
    out_srt = DEFAULT_INPUT_DIR / f"{vp.stem}_track{sub_index}.srt"
    extract_subtitle_track(vp, sub_index, out_srt)
    return {"srt_file": out_srt.name, "text": out_srt.read_text(encoding="utf-8", errors="ignore")[:8000]}


@app.post("/api/media/detect-segments")
async def api_detect_segments(filename: str = Form(...)):
    vp = _resolve_video_path(filename)
    if not vp:
        raise HTTPException(404, "Video tidak ditemukan")
    return {"segments": detect_segments(vp)}


@app.post("/api/media/split-segment")
async def api_split_segment(
    filename: str = Form(...),
    start: float = Form(...),
    end: float = Form(...),
    label: str = Form("segmen"),
):
    vp = _resolve_video_path(filename)
    if not vp:
        raise HTTPException(404, "Video tidak ditemukan")
    safe_lbl = "".join(c for c in label if c.isalnum() or c in "-_") or "seg"
    out_mp4 = DEFAULT_INPUT_DIR / f"{vp.stem}_{safe_lbl}.mp4"
    split_video_segment(vp, start, end, out_mp4)
    return {"filename": out_mp4.name}


@app.post("/api/media/proxy")
async def api_create_proxy(filename: str = Form(...)):
    vp = _resolve_video_path(filename)
    if not vp:
        raise HTTPException(404, "Video tidak ditemukan")
    out_mp4 = DEFAULT_INPUT_DIR / f"{vp.stem}_proxy480p.mp4"
    create_ai_proxy(vp, out_mp4)
    return {"filename": out_mp4.name}


@app.post("/api/media/upload-video")
async def upload_video(file: UploadFile = File(...)):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in VIDEO_EXTENSIONS:
        raise HTTPException(400, f"Format video tidak didukung: {ext}")
    DEFAULT_INPUT_DIR.mkdir(parents=True, exist_ok=True)
    dest = DEFAULT_INPUT_DIR / Path(file.filename).name
    with open(dest, "wb") as out:
        while True:
            chunk = await file.read(1024 * 1024)
            if not chunk:
                break
            out.write(chunk)
    return {"filename": dest.name}


@app.get("/api/media/bgm")
async def list_bgm():
    BGM_DIR.mkdir(parents=True, exist_ok=True)
    items = [f.name for f in sorted(BGM_DIR.iterdir()) if f.is_file() and f.suffix.lower() in AUDIO_EXTENSIONS]
    return {"bgm": items}


@app.post("/api/media/upload-bgm")
async def upload_bgm(file: UploadFile = File(...)):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in AUDIO_EXTENSIONS:
        raise HTTPException(400, f"Format audio tidak didukung: {ext}")
    BGM_DIR.mkdir(parents=True, exist_ok=True)
    dest = BGM_DIR / Path(file.filename).name
    with open(dest, "wb") as out:
        while True:
            chunk = await file.read(512 * 1024)
            if not chunk:
                break
            out.write(chunk)
    return {"filename": dest.name}


@app.get("/api/media/sfx")
async def api_list_sfx():
    return {"sfx": list_sfx_files()}


@app.post("/api/media/upload-sfx")
async def api_upload_sfx(file: UploadFile = File(...)):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in AUDIO_EXTENSIONS:
        raise HTTPException(400, f"Format audio tidak didukung: {ext}")
    SFX_DIR.mkdir(parents=True, exist_ok=True)
    dest = SFX_DIR / Path(file.filename).name
    with open(dest, "wb") as out:
        shutil.copyfileobj(file.file, out)
    return {"filename": dest.name}


@app.delete("/api/media/sfx/{filename}")
async def api_delete_sfx(filename: str):
    target = SFX_DIR / Path(filename).name
    if target.exists():
        target.unlink()
        return {"ok": True}
    raise HTTPException(404, "SFX tidak ditemukan")


@app.get("/api/projects")
async def api_list_projects():
    return {"projects": [p.model_dump() for p in list_projects()]}


@app.post("/api/projects")
async def api_create_project(payload: Dict):
    name = (payload.get("name") or "Untitled Short").strip()
    proj = Project(name=name)
    save_project(proj)
    return proj.model_dump()


@app.get("/api/projects/{project_id}")
async def api_get_project(project_id: str):
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "Proyek tidak ditemukan")
    return proj.model_dump()


@app.put("/api/projects/{project_id}")
async def api_update_project(project_id: str, project: Project):
    if project.id != project_id:
        project.id = project_id
    save_project(project)
    return project.model_dump()


@app.delete("/api/projects/{project_id}")
async def api_delete_project(project_id: str):
    if not delete_project(project_id):
        raise HTTPException(404, "Proyek tidak ditemukan")
    return {"ok": True}


class ParseRequest(BaseModel):
    raw_text: str


@app.post("/api/projects/{project_id}/parse")
async def api_parse_recap(project_id: str, req: ParseRequest):
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "Proyek tidak ditemukan")
    beats, hooks = parse_recap_output(req.raw_text)
    proj.raw_recap_text = req.raw_text
    proj.beats = beats
    proj.hook_options = hooks
    if hooks and not proj.subtitle.hook_text:
        proj.subtitle.hook_text = hooks[0]
    save_project(proj)
    return proj.model_dump()


@app.post("/api/projects/{project_id}/ai-recap")
async def api_ai_recap(
    project_id: str,
    model: str = Form(""),
    srt_text: str = Form(""),
    use_video: bool = Form(True),
):
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "Proyek tidak ditemukan")
    vp = _resolve_video_path(proj.source_video) if use_video else None
    raw = generate_recap_with_gemini(video_path=vp, srt_text=srt_text, model=model or None)
    beats, hooks = parse_recap_output(raw)
    proj.raw_recap_text = raw
    proj.beats = beats
    proj.hook_options = hooks
    if hooks and not proj.subtitle.hook_text:
        proj.subtitle.hook_text = hooks[0]
    save_project(proj)
    return proj.model_dump()


@app.post("/api/projects/{project_id}/ai-metadata")
async def api_ai_metadata(project_id: str, model: str = Form("")):
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "Proyek tidak ditemukan")
    meta = generate_metadata_with_gemini(proj.raw_recap_text, model=model or None)
    proj.metadata.titles = meta["titles"]
    proj.metadata.caption = meta["caption"]
    proj.metadata.hashtags = meta["hashtags"]
    proj.metadata.thumbnail_text = meta["thumbnail_text"]
    save_project(proj)
    return proj.model_dump()


@app.get("/api/projects/{project_id}/preview/{beat_id}/{pos}")
async def api_preview_frame(project_id: str, beat_id: str, pos: str = "mid"):
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "Proyek tidak ditemukan")
    video_path = _resolve_video_path(proj.source_video)
    if not video_path:
        raise HTTPException(400, "Video sumber belum dipilih atau tidak ditemukan")
    beat = next((b for b in proj.beats if b.id == beat_id), None)
    if not beat:
        raise HTTPException(404, "Beat tidak ditemukan")

    if pos == "start":
        ts = beat.start
    elif pos == "end":
        ts = max(beat.start, beat.end - 0.1)
    else:
        ts = (beat.start + beat.end) / 2.0

    jpg_path = project_dir(project_id) / "cache" / "previews" / f"{beat_id}_{pos}_{int(ts*10)}.jpg"
    if not jpg_path.exists():
        extract_preview_frame(video_path, ts, jpg_path)
    return FileResponse(jpg_path, media_type="image/jpeg")


@app.post("/api/projects/{project_id}/track")
async def api_auto_track(project_id: str, beat_id: Optional[str] = None):
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "Proyek tidak ditemukan")
    video_path = _resolve_video_path(proj.source_video)
    if not video_path:
        raise HTTPException(400, "Video sumber belum dipilih")

    for beat in proj.beats:
        if beat_id and beat.id != beat_id:
            continue
        if beat.lock_manual_x:
            continue
        prof = compute_track_profile(video_path, beat.start, beat.end)
        beat.offset_x = prof["offset_x"]
        beat.offset_y = prof.get("offset_y", 0.0)
        beat.start_x = prof["start_x"]
        beat.end_x = prof["end_x"]
        beat.track_source = prof["method"] if prof["method"] in ("anime_face", "motion") else "manual"

    save_project(proj)
    return proj.model_dump()


@app.post("/api/projects/{project_id}/beats/{beat_id}/audio")
async def api_upload_beat_audio(project_id: str, beat_id: str, file: UploadFile = File(...)):
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "Proyek tidak ditemukan")
    beat = next((b for b in proj.beats if b.id == beat_id), None)
    if not beat:
        raise HTTPException(404, "Beat tidak ditemukan")

    audio_dir = project_dir(project_id) / "custom_audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    ext = Path(file.filename or "audio.webm").suffix.lower() or ".webm"
    raw_dest = audio_dir / f"{beat_id}_raw{ext}"
    with open(raw_dest, "wb") as out:
        shutil.copyfileobj(file.file, out)

    final_mp3 = audio_dir / f"{beat_id}.mp3"
    convert_mic_recording(raw_dest, final_mp3)
    beat.custom_audio_path = str(final_mp3)
    save_project(proj)
    return proj.model_dump()


@app.post("/api/projects/{project_id}/thumbnail/candidates")
async def api_thumb_candidates(project_id: str):
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "Proyek tidak ditemukan")
    vp = _resolve_video_path(proj.source_video)
    if not vp:
        raise HTTPException(400, "Video sumber belum dipilih")
    return {"candidates": extract_thumbnail_candidates(proj, vp)}


@app.post("/api/projects/{project_id}/thumbnail/render")
async def api_thumb_render(
    project_id: str,
    candidate_filename: str = Form(...),
    headline_text: str = Form(""),
):
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "Proyek tidak ditemukan")
    cand_path = project_dir(project_id) / "cache" / "thumb_candidates" / Path(candidate_filename).name
    if not cand_path.exists():
        raise HTTPException(404, "Kandidat frame tidak ditemukan")
    out_jpg = project_dir(project_id) / "thumbnail.jpg"
    render_thumbnail(cand_path, out_jpg, headline_text=headline_text or proj.metadata.thumbnail_text)
    return {"ok": True, "url": f"/api/projects/{project_id}/thumbnail.jpg"}


@app.get("/api/projects/{project_id}/thumbnail.jpg")
async def api_get_thumbnail(project_id: str):
    t = project_dir(project_id) / "thumbnail.jpg"
    if not t.exists():
        raise HTTPException(404, "Thumbnail belum dibuat")
    return FileResponse(t, media_type="image/jpeg")


@app.get("/api/presets")
async def api_list_presets():
    return {"presets": [p.model_dump() for p in list_presets()]}


@app.post("/api/presets")
async def api_save_preset(preset: ChannelPreset):
    return save_preset(preset).model_dump()


@app.delete("/api/presets/{slug}")
async def api_delete_preset(slug: str):
    if not delete_preset(slug):
        raise HTTPException(404, "Preset tidak ditemukan")
    return {"ok": True}


@app.post("/api/projects/{project_id}/render")
async def api_start_render(project_id: str, mode: str = Form("draft")):
    if mode not in ("draft", "final"):
        raise HTTPException(400, "Mode harus 'draft' atau 'final'")
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "Proyek tidak ditemukan")
    video_path = _resolve_video_path(proj.source_video)
    if not video_path:
        raise HTTPException(400, "Video sumber belum dipilih atau tidak ditemukan")
    if not proj.beats:
        raise HTTPException(400, "Belum ada beat untuk dirender")

    if not _render_lock.acquire(blocking=False):
        raise HTTPException(409, "Sedang ada proses render lain yang berjalan.")

    _set_status(project_id, "running", 1, f"Memulai render {mode}...")

    def worker():
        try:
            out_path = render_project(
                proj,
                video_path,
                mode=mode,
                progress_cb=lambda pct, msg: _set_status(project_id, "running", pct, msg),
            )
            if mode == "draft":
                proj.draft_output = out_path.name
            else:
                proj.final_output = out_path.name
            save_project(proj)
            _set_status(project_id, "done", 100, f"Render {mode} selesai!")
        except Exception as exc:
            _set_status(project_id, "error", 0, "Render gagal", str(exc))
        finally:
            _render_lock.release()

    threading.Thread(target=worker, daemon=True).start()
    return {"ok": True, "mode": mode}


@app.get("/api/projects/{project_id}/status")
async def api_render_status(project_id: str):
    return _render_status.get(
        project_id,
        {"state": "idle", "progress": 0, "message": "Siap", "error": ""},
    )


@app.get("/api/projects/{project_id}/download/{mode}")
async def api_download_output(project_id: str, mode: str):
    if mode not in ("draft", "final"):
        raise HTTPException(400, "Mode tidak valid")
    out_file = project_dir(project_id) / f"output_{mode}.mp4"
    if not out_file.exists():
        raise HTTPException(404, "File hasil render belum tersedia")
    return FileResponse(out_file, media_type="video/mp4", filename=f"shinshort_{project_id}_{mode}.mp4")


@app.get("/api/projects/{project_id}/caption.srt")
async def api_download_srt(project_id: str):
    srt = project_dir(project_id) / "caption.srt"
    if not srt.exists():
        raise HTTPException(404, "caption.srt belum tersedia")
    return FileResponse(srt, media_type="text/plain", filename=f"shinshort_{project_id}.srt")


@app.get("/api/projects/{project_id}/export-pack")
async def api_export_pack(project_id: str):
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "Proyek tidak ditemukan")
    zip_path = build_export_pack(proj)
    return FileResponse(zip_path, media_type="application/zip", filename=f"shinshort_{project_id}_pack.zip")


@app.post("/api/projects/{project_id}/telegram")
async def api_send_telegram(project_id: str, mode: str = Form("final")):
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "Proyek tidak ditemukan")
    pdir = project_dir(project_id)
    vid = pdir / f"output_{mode}.mp4"
    if not vid.exists():
        vid = pdir / "output_draft.mp4"
    thumb = pdir / "thumbnail.jpg"
    return send_to_telegram(proj, video_path=vid if vid.exists() else None, thumb_path=thumb if thumb.exists() else None)


@app.post("/api/projects/{project_id}/clear-cache")
async def api_clear_cache(project_id: str, keep_outputs: bool = True):
    clear_project_cache(project_id, keep_outputs=keep_outputs)
    return {"ok": True}


# Queue endpoints
@app.get("/api/queue")
async def api_queue_list():
    return {"items": queue_manager.list_items()}


@app.post("/api/queue/enqueue")
async def api_queue_enqueue(project_id: str = Form(...), mode: str = Form("draft")):
    return queue_manager.enqueue(project_id, mode=mode).model_dump()


@app.post("/api/queue/pause")
async def api_queue_pause():
    queue_manager.pause_all()
    return {"ok": True}


@app.post("/api/queue/resume")
async def api_queue_resume():
    queue_manager.resume_all()
    return {"ok": True}


@app.post("/api/queue/{item_id}/retry")
async def api_queue_retry(item_id: str):
    it = queue_manager.retry_item(item_id)
    if not it:
        raise HTTPException(404, "Item tidak ditemukan atau tidak bisa di-retry")
    return it.model_dump()


@app.delete("/api/queue/{item_id}")
async def api_queue_cancel(item_id: str):
    return {"ok": queue_manager.cancel_item(item_id)}
