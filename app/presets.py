import json
import re
from pathlib import Path
from typing import Dict, List, Optional

from pydantic import BaseModel, Field

from app.config import PRESETS_DIR
from app.models import BGMSettings, PolishSettings, SubtitleSettings, TTSSettings


class ChannelPreset(BaseModel):
    slug: str
    name: str
    default_framing_mode: str = "blur_fit"
    default_source_volume: int = 0
    tts: TTSSettings = Field(default_factory=TTSSettings)
    subtitle: SubtitleSettings = Field(default_factory=SubtitleSettings)
    polish: PolishSettings = Field(default_factory=PolishSettings)
    bgm: BGMSettings = Field(default_factory=BGMSettings)


def _slugify(name: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "-", name.strip().lower()).strip("-")
    return s or "default-preset"


def list_presets() -> List[ChannelPreset]:
    PRESETS_DIR.mkdir(parents=True, exist_ok=True)
    items: List[ChannelPreset] = []
    for f in sorted(PRESETS_DIR.glob("*.json")):
        try:
            items.append(ChannelPreset.model_validate_json(f.read_text(encoding="utf-8")))
        except Exception:
            continue
    return items


def save_preset(preset: ChannelPreset) -> ChannelPreset:
    PRESETS_DIR.mkdir(parents=True, exist_ok=True)
    preset.slug = _slugify(preset.slug or preset.name)
    target = PRESETS_DIR / f"{preset.slug}.json"
    target.write_text(preset.model_dump_json(indent=2), encoding="utf-8")
    return preset


def load_preset(slug: str) -> Optional[ChannelPreset]:
    target = PRESETS_DIR / f"{_slugify(slug)}.json"
    if not target.exists():
        return None
    return ChannelPreset.model_validate_json(target.read_text(encoding="utf-8"))


def delete_preset(slug: str) -> bool:
    target = PRESETS_DIR / f"{_slugify(slug)}.json"
    if target.exists():
        target.unlink()
        return True
    return False
