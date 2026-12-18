import json
import subprocess
import tempfile
from pathlib import Path

from app.framing import compute_track_profile
from app.models import Beat, Project, SubtitleSettings, save_project
from app.renderer import render_project


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        src_video = tmp_path / "test_4x3.mp4"

        # 1. Generate 15s 4:3 synthetic video (testsrc2 + sine)
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=640x480:rate=30:duration=15",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:duration=15",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                str(src_video),
            ],
            capture_output=True,
            check=True,
        )

        # 2. Test auto-tracking
        prof = compute_track_profile(src_video, 0.0, 5.0)
        assert -1.0 <= prof["offset_x"] <= 1.0

        # 3. Create project and render draft
        proj = Project(
            id="smoke_test_proj",
            name="Smoke Test",
            source_video=str(src_video),
            beats=[
                Beat(code="B1", start=0.0, end=4.0, vo_text="Ini tes pertama", framing_mode="blur_fit"),
                Beat(code="B2", start=4.0, end=8.0, vo_text="Ini tes kedua", framing_mode="smart_track", offset_x=prof["offset_x"]),
            ],
            subtitle=SubtitleSettings(enabled=True, hook_text="TES HOOK 3 DETIK"),
        )
        save_project(proj)

        out_mp4 = render_project(proj, src_video, mode="draft", use_mock_tts=True)
        assert out_mp4.exists(), "Output MP4 tidak ditemukan"

        # 4. Verify with ffprobe
        res = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration:stream=codec_type,codec_name,width,height,pix_fmt",
                "-of",
                "json",
                str(out_mp4),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        info = json.loads(res.stdout)
        dur = float(info["format"]["duration"])
        streams = info["streams"]
        v_stream = next(s for s in streams if s["codec_type"] == "video")
        a_stream = next(s for s in streams if s["codec_type"] == "audio")

        assert dur > 0, f"Durasi tidak valid: {dur}"
        assert v_stream["width"] == 540 and v_stream["height"] == 960, f"Resolusi salah: {v_stream}"
        assert v_stream["codec_name"] == "h264", f"Codec video salah: {v_stream}"
        assert v_stream["pix_fmt"] == "yuv420p", f"Pixel format salah: {v_stream}"
        assert a_stream["codec_name"] == "aac", f"Codec audio salah: {a_stream}"

        print(f"SMOKE TEST PASSED: {out_mp4} ({v_stream['width']}x{v_stream['height']}, {dur:.2f}s)")


if __name__ == "__main__":
    main()
