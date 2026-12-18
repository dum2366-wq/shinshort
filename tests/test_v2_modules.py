import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.ai_recap import generate_recap_with_gemini
from app.models import Project
from app.notifier import MAX_TG_BYTES, send_to_telegram
from app.presets import ChannelPreset, delete_preset, load_preset, save_preset
from app.queue_manager import QueueManager
from app.subtitle import export_srt, generate_ass_subtitle


class TestV2Modules(unittest.TestCase):
    def test_backward_compat_v1_project_json(self):
        v1_json = json.dumps({
            "id": "v1_legacy",
            "name": "Legacy Short",
            "source_video": "ep01.mp4",
            "beats": [{"id": "b1", "code": "B1", "start": 10.0, "end": 15.0, "vo_text": "Halo"}],
        })
        proj = Project.model_validate_json(v1_json)
        self.assertEqual(proj.id, "v1_legacy")
        self.assertEqual(proj.audio_track_index, 0)
        self.assertEqual(proj.beats[0].zoom, 1.0)
        self.assertEqual(proj.subtitle.style_preset, "karaoke_yellow")

    def test_export_srt_and_4_ass_presets(self):
        words = [
            {"word": "Halo", "start": 0.0, "end": 0.4},
            {"word": "dunia", "start": 0.4, "end": 0.9},
            {"word": "anime", "start": 0.9, "end": 1.4},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            srt_p = Path(tmp) / "caption.srt"
            export_srt(srt_p, words, words_per_cue=2)
            self.assertTrue(srt_p.exists())
            self.assertIn("Halo dunia", srt_p.read_text(encoding="utf-8"))

            for preset in ("karaoke_yellow", "bold_white_pop", "neon_box", "minimal"):
                ass_p = Path(tmp) / f"{preset}.ass"
                generate_ass_subtitle(ass_p, words, style_preset=preset, pop_anim=True, cta_text="Follow!", total_duration=5.0)
                self.assertTrue(ass_p.exists())
                self.assertIn("Dialogue:", ass_p.read_text(encoding="utf-8"))

    def test_presets_crud(self):
        p = ChannelPreset(slug="test-ch", name="Test Channel")
        save_preset(p)
        loaded = load_preset("test-ch")
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded.name, "Test Channel")
        self.assertTrue(delete_preset("test-ch"))

    def test_queue_persist_and_reload(self):
        with tempfile.TemporaryDirectory() as tmp:
            qfile = Path(tmp) / "_queue.json"
            with patch("app.queue_manager.QUEUE_FILE", qfile):
                qm = QueueManager()
                qm._items = []
                it = qm.enqueue("proj1", mode="draft")
                self.assertEqual(it.status, "queued")
                qm2 = QueueManager()
                self.assertTrue(any(x["project_id"] == "proj1" for x in qm2.list_items()))

    def test_notifier_missing_token_and_limit(self):
        self.assertEqual(MAX_TG_BYTES, 48 * 1024 * 1024)
        proj = Project(id="p1", name="Test")
        with patch("app.notifier.TELEGRAM_BOT_TOKEN", ""), patch("app.notifier.TELEGRAM_CHAT_ID", ""):
            with self.assertRaises(RuntimeError):
                send_to_telegram(proj)

    def test_ai_recap_missing_key(self):
        with patch("app.ai_recap.GEMINI_API_KEY", ""):
            with self.assertRaises(RuntimeError):
                generate_recap_with_gemini(srt_text="test")


if __name__ == "__main__":
    unittest.main()
