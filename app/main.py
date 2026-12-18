import shutil
import threading
from pathlib import Path
from typing import Dict, Optional

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from app.config import (
    AUDIO_EXTENSIONS,
    BASE_DIR,
    BGM_DIR,
    DEFAULT_INPUT_DIR,
    INPUT_DIR,
    VIDEO_EXTENSIONS,
    ensure_dirs,
)
from app.framing import compute_track_profile
from app.models import (
    Project,
    delete_project,
    list_projects,
    load_project,
    project_dir,
    save_project,
)
from app.parser import parse_recap_output
from app.renderer import (
    clear_project_cache,
    extract_preview_frame,
    probe_media,
    render_project,
)

ensure_dirs()

app = FastAPI(title="shinshort", version="1.0.0")

STATIC_DIR = BASE_DIR / "static"
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR.mkdir(parents=True, exist_ok=True)
TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

# Single active render job lock (protects phone CPU/RAM)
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


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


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
                items.append(
                    {
                        "name": f.name,
                        "size_mb": round(f.stat().st_size / (1024 * 1024), 1),
                        "duration": round(info.get("duration", 0.0), 1),
                        "width": info.get("width", 0),
                        "height": info.get("height", 0),
                    }
                )
    return {"input_dir": str(INPUT_DIR), "videos": items}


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
    items = [
        f.name
        for f in sorted(BGM_DIR.iterdir())
        if f.is_file() and f.suffix.lower() in AUDIO_EXTENSIONS
    ]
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
        beat.start_x = prof["start_x"]
        beat.end_x = prof["end_x"]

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
    ext = Path(file.filename or "audio.mp3").suffix.lower() or ".mp3"
    dest = audio_dir / f"{beat_id}{ext}"
    with open(dest, "wb") as out:
        shutil.copyfileobj(file.file, out)
    beat.custom_audio_path = str(dest)
    save_project(proj)
    return proj.model_dump()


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
        raise HTTPException(409, "Sedang ada proses render lain yang berjalan. Tunggu hingga selesai.")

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


@app.post("/api/projects/{project_id}/clear-cache")
async def api_clear_cache(project_id: str, keep_outputs: bool = True):
    clear_project_cache(project_id, keep_outputs=keep_outputs)
    return {"ok": True}
