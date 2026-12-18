import json
import subprocess
import tempfile
import zipfile
from pathlib import Path

from app.config import SFX_DIR
from app.framing import compute_track_profile
from app.models import Beat, PolishSettings, Project, SFXEvent, SubtitleSettings, project_dir, save_project
from app.notifier import build_export_pack
from app.renderer import render_project
from app.thumbnail import extract_thumbnail_candidates, render_thumbnail


def main() -> None:
    SFX_DIR.mkdir(parents=True, exist_ok=True)
    sfx_file = SFX_DIR / "_smoke_whoosh.mp3"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=880:duration=0.3", "-c:a", "libmp3lame", str(sfx_file)],
        capture_output=True,
        check=True,
    )

    try:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src_video = tmp_path / "test_4x3.mp4"

            subprocess.run(
                [
                    "ffmpeg", "-y",
                    "-f", "lavfi", "-i", "testsrc2=size=640x480:rate=30:duration=15",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=15",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", str(src_video),
                ],
                capture_output=True,
                check=True,
            )

            prof = compute_track_profile(src_video, 0.0, 5.0)
            proj = Project(
                id="smoke_test_proj",
                name="Smoke Test v2",
                source_video=str(src_video),
                beats=[
                    Beat(
                        code="B1", start=0.0, end=4.0, vo_text="Ini tes pertama v2",
                        framing_mode="blur_fit", zoom=1.1,
                        sfx_events=[SFXEvent(file="_smoke_whoosh.mp3", offset_sec=0.2, volume=50)],
                    ),
                    Beat(
                        code="B2", start=4.0, end=8.0, vo_text="Ini tes kedua v2",
                        framing_mode="smart_track", offset_x=prof["offset_x"],
                    ),
                ],
                subtitle=SubtitleSettings(enabled=True, style_preset="karaoke_yellow", hook_text="TES HOOK V2"),
                polish=PolishSettings(progress_bar=True, watermark_text="@shinshort"),
            )
            save_project(proj)

            out_mp4 = render_project(proj, src_video, mode="draft", use_mock_tts=True)
            assert out_mp4.exists(), "Output MP4 tidak ditemukan"

            pdir = project_dir(proj.id)
            assert (pdir / "caption.srt").exists(), "caption.srt tidak ditemukan"

            cands = extract_thumbnail_candidates(proj, src_video)
            assert len(cands) > 0, "Kandidat thumbnail kosong"
            thumb_p = render_thumbnail(
                pdir / "cache" / "thumb_candidates" / cands[0]["filename"],
                pdir / "thumbnail.jpg",
                headline_text="TES THUMB",
            )
            assert thumb_p.exists(), "thumbnail.jpg tidak ditemukan"

            pack_zip = build_export_pack(proj)
            assert pack_zip.exists()
            with zipfile.ZipFile(pack_zip, "r") as zf:
                names = zf.namelist()
                assert "draft_540x960.mp4" in names
                assert "thumbnail.jpg" in names
                assert "caption.srt" in names

            res = subprocess.run(
                [
                    "ffprobe", "-v", "error",
                    "-show_entries", "format=duration:stream=codec_type,codec_name,width,height,pix_fmt",
                    "-of", "json", str(out_mp4),
                ],
                capture_output=True, text=True, check=True,
            )
            info = json.loads(res.stdout)
            dur = float(info["format"]["duration"])
            v_stream = next(s for s in info["streams"] if s["codec_type"] == "video")
            a_stream = next(s for s in info["streams"] if s["codec_type"] == "audio")

            assert dur > 0
            assert v_stream["width"] == 540 and v_stream["height"] == 960
            assert v_stream["codec_name"] == "h264"
            assert v_stream["pix_fmt"] == "yuv420p"
            assert a_stream["codec_name"] == "aac"

            print(f"SMOKE TEST V2 PASSED: {out_mp4} ({v_stream['width']}x{v_stream['height']}, {dur:.2f}s)")
    finally:
        if sfx_file.exists():
            sfx_file.unlink()


if __name__ == "__main__":
    main()
