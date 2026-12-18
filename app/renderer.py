import json
import shutil
import subprocess
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional

from app.config import BGM_DIR, FFMPEG_THREADS, SFX_DIR
from app.framing import build_framing_filter
from app.models import Beat, Project, project_dir
from app.queue_manager import read_thermal_celsius
from app.subtitle import export_srt, generate_ass_subtitle
from app.tts_engine import generate_tts, probe_audio_duration, proportional_word_timings


def probe_media(path: Path) -> Dict:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration,size:stream=codec_type,width,height",
        "-of",
        "json",
        str(path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        return {"duration": 0.0, "has_audio": False, "width": 0, "height": 0}
    try:
        data = json.loads(res.stdout)
        fmt = data.get("format", {})
        streams = data.get("streams", [])
        has_audio = any(s.get("codec_type") == "audio" for s in streams)
        v_stream = next((s for s in streams if s.get("codec_type") == "video"), {})
        return {
            "duration": float(fmt.get("duration", 0.0) or 0.0),
            "has_audio": has_audio,
            "width": int(v_stream.get("width", 0) or 0),
            "height": int(v_stream.get("height", 0) or 0),
        }
    except Exception:
        return {"duration": 0.0, "has_audio": False, "width": 0, "height": 0}


def extract_preview_frame(
    video_path: Path,
    timestamp: float,
    output_jpg: Path,
) -> Path:
    output_jpg.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-ss",
        f"{max(0.0, timestamp):.3f}",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-vf",
        "scale=480:-2",
        "-q:v",
        "5",
        str(output_jpg),
    ]
    subprocess.run(cmd, capture_output=True, check=True)
    return output_jpg


def _run_ffmpeg(cmd: List[str], cwd: Optional[Path] = None) -> None:
    res = subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg failed ({res.returncode}):\n{res.stderr[-2000:]}")


def _render_beat_segment(
    beat: Beat,
    video_path: Path,
    audio_path: Path,
    target_dur: float,
    seg_path: Path,
    out_w: int,
    out_h: int,
    has_source_audio: bool,
    audio_track_index: int,
    hflip: bool,
    color_tweak: bool,
    zoom_pulse: bool,
    vignette: bool,
    grain: bool,
) -> None:
    clip_start = max(0.0, beat.start)
    clip_dur = max(0.1, beat.end - beat.start)

    trim_start_offset = 0.0
    read_dur = clip_dur
    speed_factor = 1.0
    pad_dur = 0.0

    if clip_dur > target_dur:
        if beat.sync_policy == "trim_start":
            trim_start_offset = clip_dur - target_dur
            read_dur = target_dur
        else:
            read_dur = target_dur
    elif clip_dur < target_dur:
        ratio = target_dur / clip_dur
        if ratio <= 1.25:
            speed_factor = 1.0 / ratio
        else:
            speed_factor = 0.8
            stretched_dur = clip_dur / 0.8
            pad_dur = max(0.0, target_dur - stretched_dur)

    actual_ss = clip_start + trim_start_offset
    framing_fg = build_framing_filter(
        mode=beat.framing_mode,
        out_w=out_w,
        out_h=out_h,
        offset_x=beat.offset_x,
        offset_y=beat.offset_y,
        zoom=beat.zoom,
        hflip=hflip,
        color_tweak=color_tweak,
        zoom_pulse=zoom_pulse,
        vignette=vignette,
        grain=grain,
    )

    v_post = []
    if abs(speed_factor - 1.0) > 1e-3:
        v_post.append(f"setpts={1.0 / speed_factor:.4f}*PTS")
    if pad_dur > 0.01:
        v_post.append(f"tpad=stop_mode=clone:stop_duration={pad_dur:.3f}")
    v_post.append("fps=30")
    v_post.append("format=yuv420p")
    filter_complex = f"{framing_fg};[vframed]{','.join(v_post)}[vout]"

    use_src_audio = has_source_audio and beat.source_volume > 0
    if use_src_audio:
        src_vol = max(0.0, min(0.25, beat.source_volume / 100.0))
        filter_complex += (
            f";[0:a:{audio_track_index}]atrim=0:{read_dur:.3f},asetpts=PTS-STARTPTS,"
            f"aresample=44100,aformat=channel_layouts=stereo,volume={src_vol:.2f}[asrc];"
            f"[1:a]aresample=44100,aformat=channel_layouts=stereo,apad=whole_dur={target_dur:.3f}[atts];"
            f"[asrc][atts]amix=inputs=2:duration=longest:normalize=0[aout]"
        )
    else:
        filter_complex += (
            f";[1:a]aresample=44100,aformat=channel_layouts=stereo,"
            f"apad=whole_dur={target_dur:.3f}[aout]"
        )

    cmd = [
        "ffmpeg",
        "-y",
        "-threads",
        str(FFMPEG_THREADS),
        "-ss",
        f"{actual_ss:.3f}",
        "-t",
        f"{read_dur:.3f}",
        "-i",
        str(video_path),
        "-i",
        str(audio_path),
        "-filter_complex",
        filter_complex,
        "-map",
        "[vout]",
        "-map",
        "[aout]",
        "-t",
        f"{target_dur:.3f}",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-crf",
        "23",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        "-ar",
        "44100",
        "-ac",
        "2",
        str(seg_path),
    ]
    _run_ffmpeg(cmd)


def render_project(
    project: Project,
    video_path: Path,
    mode: str = "draft",
    progress_cb: Optional[Callable[[int, str], None]] = None,
    use_mock_tts: bool = False,
) -> Path:
    t_start = time.time()

    def report(pct: int, msg: str) -> None:
        if progress_cb:
            progress_cb(pct, msg)

    pdir = project_dir(project.id)
    cache_dir = pdir / "cache"
    seg_dir = cache_dir / f"segments_{mode}"
    tts_dir = cache_dir / "tts"
    seg_dir.mkdir(parents=True, exist_ok=True)
    tts_dir.mkdir(parents=True, exist_ok=True)

    is_final = mode == "final"
    out_w, out_h = (1080, 1920) if is_final else (540, 960)
    preset = "veryfast" if is_final else "ultrafast"
    crf = "22" if is_final else "28"
    abitrate = "128k" if is_final else "96k"

    media_info = probe_media(video_path)
    has_src_audio = media_info.get("has_audio", False)

    beats = project.beats
    if not beats:
        raise ValueError("Tidak ada beat untuk dirender.")

    all_word_events: List[Dict] = []
    sfx_timeline: List[Dict] = []
    segment_paths: List[Path] = []
    timeline_cursor = 0.0
    total_beats = len(beats)
    eff_hflip = project.polish.hflip or project.polish.mirror_h

    for idx, beat in enumerate(beats):
        pct = int(5 + (idx / total_beats) * 65)
        report(pct, f"Memproses {beat.code} ({idx + 1}/{total_beats})...")

        if beat.custom_audio_path and Path(beat.custom_audio_path).exists():
            audio_path = Path(beat.custom_audio_path)
            audio_dur = probe_audio_duration(audio_path)
            word_timings = proportional_word_timings(beat.vo_text, audio_dur)
        elif use_mock_tts:
            audio_path = tts_dir / f"{beat.id}.mp3"
            dur = max(1.0, min(3.0, beat.end - beat.start))
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    f"sine=frequency=440:duration={dur:.2f}",
                    "-c:a",
                    "libmp3lame",
                    str(audio_path),
                ],
                capture_output=True,
                check=True,
            )
            audio_dur = probe_audio_duration(audio_path)
            word_timings = proportional_word_timings(beat.vo_text or "Test subtitle", audio_dur)
        else:
            audio_path = tts_dir / f"{beat.id}.mp3"
            audio_dur, word_timings = generate_tts(
                beat.vo_text,
                audio_path,
                voice=project.tts.voice,
                rate=project.tts.rate,
            )

        beat.tts_duration = round(audio_dur, 3)
        beat.word_timings = word_timings
        target_dur = max(0.5, audio_dur + project.tts.pause_pad)

        for w in word_timings:
            all_word_events.append(
                {
                    "word": w["word"],
                    "start": round(timeline_cursor + w["start"], 3),
                    "end": round(timeline_cursor + w["end"], 3),
                }
            )

        for sfx in beat.sfx_events:
            sfx_p = SFX_DIR / sfx.file
            if sfx_p.exists():
                sfx_timeline.append({
                    "path": sfx_p,
                    "delay_ms": int((timeline_cursor + max(0.0, sfx.offset_sec)) * 1000),
                    "volume": max(0.0, min(1.0, sfx.volume / 100.0)),
                })

        timeline_cursor += target_dur

        seg_path = seg_dir / f"seg_{idx:03d}_{beat.id}.mp4"
        _render_beat_segment(
            beat=beat,
            video_path=video_path,
            audio_path=audio_path,
            target_dur=target_dur,
            seg_path=seg_path,
            out_w=out_w,
            out_h=out_h,
            has_source_audio=has_src_audio,
            audio_track_index=project.audio_track_index,
            hflip=eff_hflip,
            color_tweak=project.polish.color_tweak,
            zoom_pulse=project.polish.zoom_pulse,
            vignette=project.polish.vignette,
            grain=project.polish.grain,
        )
        segment_paths.append(seg_path)

    report(75, "Menggabungkan semua segmen...")
    concat_list = pdir / f"concat_{mode}.txt"
    concat_list.write_text(
        "\n".join(f"file '{p.resolve()}'" for p in segment_paths) + "\n",
        encoding="utf-8",
    )
    merged_path = cache_dir / f"merged_{mode}.mp4"
    _run_ffmpeg(
        [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_list),
            "-c",
            "copy",
            str(merged_path),
        ]
    )

    report(85, "Menambahkan subtitle, polish & audio akhir...")
    ass_name = f"sub_{mode}.ass"
    ass_path = pdir / ass_name
    if project.subtitle.enabled or project.subtitle.hook_text.strip() or project.subtitle.cta_text.strip():
        generate_ass_subtitle(
            output_path=ass_path,
            word_events=all_word_events if project.subtitle.enabled else [],
            out_w=out_w,
            out_h=out_h,
            margin_v_pct=project.subtitle.margin_v_pct,
            font_size=project.subtitle.font_size,
            words_per_cue=project.subtitle.words_per_cue,
            hook_text=project.subtitle.hook_text,
            hook_duration=project.subtitle.hook_duration,
            style_preset=project.subtitle.style_preset,
            pop_anim=project.subtitle.pop_anim,
            cta_text=project.subtitle.cta_text,
            cta_duration=project.subtitle.cta_duration,
            total_duration=timeline_cursor,
        )
    if all_word_events:
        export_srt(pdir / "caption.srt", all_word_events, words_per_cue=max(3, project.subtitle.words_per_cue))

    out_filename = f"output_{mode}.mp4"
    final_path = pdir / out_filename

    bgm_path: Optional[Path] = None
    if project.bgm.filename:
        cand = BGM_DIR / project.bgm.filename
        if cand.exists():
            bgm_path = cand

    cmd = ["ffmpeg", "-y", "-threads", str(FFMPEG_THREADS), "-i", str(merged_path)]
    input_idx = 1

    bgm_idx = None
    if bgm_path:
        cmd.extend(["-stream_loop", "-1", "-i", str(bgm_path)])
        bgm_idx = input_idx
        input_idx += 1

    sfx_indices = []
    for sfx_item in sfx_timeline:
        cmd.extend(["-i", str(sfx_item["path"])])
        sfx_indices.append((input_idx, sfx_item))
        input_idx += 1

    vf_parts = []
    if ass_path.exists():
        vf_parts.append(f"ass={ass_name}")
    if project.polish.progress_bar and timeline_cursor > 0:
        bar_h = max(4, int(out_h * 0.005))
        col = project.polish.progress_bar_color.lstrip("#")
        vf_parts.append(f"drawbox=x=0:y=0:w=iw*t/{timeline_cursor:.2f}:h={bar_h}:color=0x{col}@0.9:t=fill")
    if project.polish.watermark_text.strip():
        wm = project.polish.watermark_text.strip().replace(":", "\\:").replace("'", "")
        fsize = max(18, int(26 * (out_w / 1080.0)))
        op = max(0.1, min(1.0, project.polish.watermark_opacity))
        vf_parts.append(f"drawtext=text='{wm}':x=24:y=36:fontsize={fsize}:fontcolor=white@{op:.2f}")

    # Audio graph
    audio_chains = []
    mix_labels = ["[0:a]"]
    if bgm_idx is not None:
        bgm_vol = max(0.0, min(0.5, project.bgm.volume / 100.0))
        fade_start = max(0.0, timeline_cursor - project.bgm.fade_out)
        audio_chains.append(
            f"[{bgm_idx}:a]aresample=44100,aformat=channel_layouts=stereo,"
            f"volume={bgm_vol:.2f},afade=t=out:st={fade_start:.2f}:d={project.bgm.fade_out:.2f}[bgm]"
        )
        mix_labels.append("[bgm]")

    for s_idx, s_info in sfx_indices:
        lbl = f"[sfx{s_idx}]"
        audio_chains.append(
            f"[{s_idx}:a]aresample=44100,aformat=channel_layouts=stereo,"
            f"volume={s_info['volume']:.2f},adelay={s_info['delay_ms']}|{s_info['delay_ms']}{lbl}"
        )
        mix_labels.append(lbl)

    if len(mix_labels) > 1:
        audio_chains.append(f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:normalize=0[aout]")
        af_str = ";".join(audio_chains)
        if vf_parts:
            cmd.extend(["-filter_complex", f"[0:v]{','.join(vf_parts)}[vout];{af_str}", "-map", "[vout]", "-map", "[aout]"])
        else:
            cmd.extend(["-filter_complex", af_str, "-map", "0:v", "-map", "[aout]"])
    else:
        if vf_parts:
            cmd.extend(["-vf", ",".join(vf_parts)])

    cmd.extend([
        "-c:v", "libx264", "-preset", preset, "-crf", crf, "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", abitrate, "-ar", "44100", "-ac", "2",
    ])
    if is_final:
        cmd.extend(["-movflags", "+faststart"])
    cmd.append(str(final_path))

    _run_ffmpeg(cmd, cwd=pdir)

    project.render_stats = {
        "mode": mode,
        "duration_sec": round(time.time() - t_start, 2),
        "file_size_mb": round(final_path.stat().st_size / (1024 * 1024), 2),
        "temp_c": read_thermal_celsius(),
    }

    report(100, "Selesai!")
    return final_path


def clear_project_cache(project_id: str, keep_outputs: bool = True) -> None:
    pdir = project_dir(project_id)
    cache_dir = pdir / "cache"
    if cache_dir.exists():
        shutil.rmtree(cache_dir)
    if not keep_outputs:
        for name in ("output_draft.mp4", "output_final.mp4"):
            f = pdir / name
            if f.exists():
                f.unlink()
