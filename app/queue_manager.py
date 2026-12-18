import json
import os
import shutil
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional

from pydantic import BaseModel, Field

from app.config import MIN_FREE_GB, PROJECTS_DIR, RENDER_COOLDOWN_SEC, THERMAL_PAUSE_C


QUEUE_FILE = PROJECTS_DIR / "_queue.json"


class QueueItem(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    project_id: str
    mode: str = "draft"
    status: str = "queued"  # queued, running, done, failed, paused
    progress: int = 0
    message: str = "Menunggu antrean"
    error: str = ""
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


def read_thermal_celsius() -> Optional[float]:
    """Read max thermal zone temp in Celsius if readable (non-fatal on Android/proot)."""
    base = Path("/sys/class/thermal")
    if not base.exists():
        return None
    temps: List[float] = []
    try:
        for z in base.glob("thermal_zone*/temp"):
            try:
                raw = z.read_text().strip()
                val = float(raw)
                if val > 1000:
                    val /= 1000.0
                if 10.0 <= val <= 120.0:
                    temps.append(val)
            except Exception:
                continue
    except Exception:
        return None
    return round(max(temps), 1) if temps else None


def get_free_disk_gb() -> float:
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    usage = shutil.disk_usage(PROJECTS_DIR)
    return round(usage.free / (1024 ** 3), 2)


class QueueManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._items: List[QueueItem] = []
        self._worker_running = False
        self._paused = False
        self._render_fn: Optional[Callable[[QueueItem, Callable[[int, str], None]], None]] = None
        self._load()

    def _load(self) -> None:
        if QUEUE_FILE.exists():
            try:
                data = json.loads(QUEUE_FILE.read_text(encoding="utf-8"))
                self._items = [QueueItem.model_validate(x) for x in data]
                # Auto-resume interrupted jobs
                for it in self._items:
                    if it.status == "running":
                        it.status = "queued"
                        it.message = "Melanjutkan setelah restart"
                self._save()
            except Exception:
                self._items = []

    def _save(self) -> None:
        PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
        QUEUE_FILE.write_text(
            json.dumps([x.model_dump() for x in self._items], indent=2),
            encoding="utf-8",
        )

    def set_render_handler(self, fn: Callable[[QueueItem, Callable[[int, str], None]], None]) -> None:
        self._render_fn = fn

    def enqueue(self, project_id: str, mode: str = "draft") -> QueueItem:
        with self._lock:
            item = QueueItem(project_id=project_id, mode=mode)
            self._items.append(item)
            self._save()
        self._ensure_worker()
        return item

    def list_items(self) -> List[Dict]:
        with self._lock:
            return [x.model_dump() for x in self._items]

    def pause_all(self) -> None:
        with self._lock:
            self._paused = True

    def resume_all(self) -> None:
        with self._lock:
            self._paused = False
        self._ensure_worker()

    def retry_item(self, item_id: str) -> Optional[QueueItem]:
        with self._lock:
            for it in self._items:
                if it.id == item_id and it.status in ("failed", "paused"):
                    it.status = "queued"
                    it.error = ""
                    it.progress = 0
                    it.message = "Dijadwalkan ulang"
                    self._save()
                    self._ensure_worker()
                    return it
        return None

    def cancel_item(self, item_id: str) -> bool:
        with self._lock:
            before = len(self._items)
            self._items = [x for x in self._items if not (x.id == item_id and x.status != "running")]
            self._save()
            return len(self._items) < before

    def _ensure_worker(self) -> None:
        with self._lock:
            if self._worker_running or self._paused or self._render_fn is None:
                return
            self._worker_running = True
        threading.Thread(target=self._worker_loop, daemon=True).start()

    def _worker_loop(self) -> None:
        try:
            while True:
                with self._lock:
                    if self._paused:
                        break
                    next_item = next((x for x in self._items if x.status == "queued"), None)
                    if not next_item:
                        break
                    next_item.status = "running"
                    next_item.progress = 1
                    next_item.message = "Memulai render..."
                    self._save()

                # Thermal guard
                temp = read_thermal_celsius()
                if temp is not None and temp >= THERMAL_PAUSE_C:
                    with self._lock:
                        next_item.message = f"Suhu tinggi ({temp}°C), jeda 15 dtk..."
                        self._save()
                    time.sleep(15)

                def progress_cb(pct: int, msg: str) -> None:
                    with self._lock:
                        next_item.progress = pct
                        next_item.message = msg
                        self._save()

                try:
                    if self._render_fn:
                        self._render_fn(next_item, progress_cb)
                    with self._lock:
                        next_item.status = "done"
                        next_item.progress = 100
                        next_item.message = "Selesai!"
                        self._save()
                except Exception as exc:
                    with self._lock:
                        next_item.status = "failed"
                        next_item.error = str(exc)
                        next_item.message = "Gagal"
                        self._save()

                # Cooldown between renders
                if RENDER_COOLDOWN_SEC > 0:
                    with self._lock:
                        has_more = any(x.status == "queued" for x in self._items)
                    if has_more:
                        time.sleep(min(RENDER_COOLDOWN_SEC, 5))
        finally:
            with self._lock:
                self._worker_running = False


queue_manager = QueueManager()
