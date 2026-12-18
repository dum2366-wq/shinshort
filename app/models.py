import json
import os
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Literal, Optional

from pydantic import BaseModel, Field

from app.config import PROJECTS_DIR


FramingMode = Literal["blur_fit", "blur_zoom", "smart_track", "crop_center", "crop_track"]
SyncPolicy = Literal["auto", "trim_start", "trim_end", "slow_freeze"]


class Beat(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    code: str = "B1"
    start: float = 0.0
    end: float = 5.0
    vo_text: str = ""
    action_desc: str = ""
    edit_note: str = ""
    framing_mode: FramingMode = "blur_fit"
    offset_x: float = 0.0
    start_x: Optional[float] = None
    end_x: Optional[float] = None
    lock_manual_x: bool = False
    sync_policy: SyncPolicy = "auto"
    source_volume: int = 0  # 0 to 25 (%)
    custom_audio_path: Optional[str] = None
    tts_duration: Optional[float] = None
    word_timings: List[dict] = Field(default_factory=list)


class PolishSettings(BaseModel):
    hflip: bool = False
    color_tweak: bool = False
    zoom_pulse: bool = False


class SubtitleSettings(BaseModel):
    enabled: bool = True
    margin_v_pct: int = 22  # 15 to 30% from bottom
    font_size: int = 58
    words_per_cue: int = 3
    hook_text: str = ""
    hook_duration: float = 3.0


class TTSSettings(BaseModel):
    voice: str = "id-ID-ArdiNeural"
    rate: str = "+0%"
    pause_pad: float = 0.15


class BGMSettings(BaseModel):
    filename: Optional[str] = None
    volume: int = 12  # 0 to 40%
    fade_out: float = 1.5


class Project(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:10])
    name: str = "Untitled Short"
    source_video: Optional[str] = None
    raw_recap_text: str = ""
    hook_options: List[str] = Field(default_factory=list)
    beats: List[Beat] = Field(default_factory=list)
    tts: TTSSettings = Field(default_factory=TTSSettings)
    subtitle: SubtitleSettings = Field(default_factory=SubtitleSettings)
    polish: PolishSettings = Field(default_factory=PolishSettings)
    bgm: BGMSettings = Field(default_factory=BGMSettings)
    draft_output: Optional[str] = None
    final_output: Optional[str] = None
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


def project_dir(project_id: str) -> Path:
    return PROJECTS_DIR / project_id


def project_json_path(project_id: str) -> Path:
    return project_dir(project_id) / "project.json"


def save_project(project: Project) -> Project:
    pdir = project_dir(project.id)
    pdir.mkdir(parents=True, exist_ok=True)
    project.updated_at = datetime.now(timezone.utc).isoformat()
    target = project_json_path(project.id)
    data = project.model_dump_json(indent=2)
    fd, tmp_path = tempfile.mkstemp(dir=str(pdir), prefix=".project_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(data)
        os.replace(tmp_path, target)
    except Exception:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise
    return project


def load_project(project_id: str) -> Optional[Project]:
    path = project_json_path(project_id)
    if not path.exists():
        return None
    raw = path.read_text(encoding="utf-8")
    return Project.model_validate_json(raw)


def list_projects() -> List[Project]:
    if not PROJECTS_DIR.exists():
        return []
    items: List[Project] = []
    for d in PROJECTS_DIR.iterdir():
        if d.is_dir():
            p = load_project(d.name)
            if p is not None:
                items.append(p)
    items.sort(key=lambda x: x.updated_at, reverse=True)
    return items


def delete_project(project_id: str) -> bool:
    import shutil
    pdir = project_dir(project_id)
    if pdir.exists() and pdir.is_dir():
        shutil.rmtree(pdir)
        return True
    return False
