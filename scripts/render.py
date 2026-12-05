#!/usr/bin/env python3
"""Render still-image storyboards with camera motion, transitions, subtitles and audio."""
from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path
from typing import Any

from common import (
    ProjectError, find_image, find_voice, get_project_files,
    probe_duration, require_tool, run_command,
)
from camera_motion import CameraMotionError, render_motion_clip
from subtitle_builder import build_ass

ALLOWED_TRANSITIONS = {
    "fade", "fadeblack", "fadewhite", "dissolve",
    "wipeleft", "wiperight", "wipeup", "wipedown",
    "slideleft", "slideright", "slideup", "slidedown",
    "circleopen", "circleclose", "pixelize", "radial",
    "smoothleft", "smoothright", "smoothup", "smoothdown",
    "coverleft", "coverright", "coverup", "coverdown",
}
ALLOWED_MOTIONS = {
    "none", "zoom_in", "zoom_out", "pan_left", "pan_right",
    "pan_up", "pan_down", "zoom_pan",
}


def fmt(value: float) -> str:
    return f"{value:.6f}".rstrip("0").rstrip(".") or "0"


def valid_number(value: Any, name: str, minimum: float, maximum: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ProjectError(f"{name} 必须是数字") from exc
    if not math.isfinite(number) or number < minimum or number > maximum:
        raise ProjectError(f"{name} 必须在 {minimum} 到 {maximum} 之间")
    return number


def valid_volume(value: Any, name: str) -> float:
    return valid_number(value, name, 0.0, 3.0)


def get_transition_for_shot(
    shot: dict[str, Any], transitions: dict[str, Any]
) -> tuple[str, float]:
    """Return the transition that enters this shot; first shot's value is ignored."""
    transition_type = str(transitions.get("default_type", "dissolve")).lower()
    duration = valid_number(
        transitions.get("default_duration_sec", 0.55),
        "transitions.default_duration_sec", 0.05, 5.0,
    )
    by_shot = transitions.get("by_shot", {})
    if by_shot is not None and not isinstance(by_shot, dict):
        raise ProjectError("transitions.by_shot 必须是对象")
    override: Any = by_shot.get(str(shot.get("id", ""))) if isinstance(by_shot, dict) else None
    if "transition_in" in shot:
        override = shot["transition_in"]
    if isinstance(override, str):
        transition_type = override.lower()
    elif isinstance(override, dict):
        transition_type = str(override.get("type", transition_type)).lower()
        duration = valid_number(
            override.get("duration_sec", duration),
            f"shot {shot.get('id')} transition_in.duration_sec", 0.05, 5.0,
        )
    elif override is not None:
        raise ProjectError(f"分镜 {shot.get('id')} 的 transition_in 必须是字符串或对象")
    if transition_type not in ALLOWED_TRANSITIONS:
        raise ProjectError(
            f"不支持的转场类型 {transition_type!r}；可选：{', '.join(sorted(ALLOWED_TRANSITIONS))}"
        )
    return transition_type, duration


def get_motion_for_shot(
    shot: dict[str, Any], animation: dict[str, Any]
) -> tuple[str, float]:
    default_motion = str(animation.get("default_motion", "zoom_in")).lower()
    zoom_factor = valid_number(animation.get("zoom_factor", 1.10), "animation.zoom_factor", 1.0, 1.5)
    selected: Any = shot.get("camera_motion", default_motion)
    if isinstance(selected, str):
        motion = selected.lower()
    elif isinstance(selected, dict):
        motion = str(selected.get("type", default_motion)).lower()
        zoom_factor = valid_number(
            selected.get("zoom_factor", zoom_factor),
            f"shot {shot.get('id')} camera_motion.zoom_factor", 1.0, 1.5,
        )
    else:
        raise ProjectError(f"分镜 {shot.get('id')} 的 camera_motion 必须是字符串或对象")
    if motion not in ALLOWED_MOTIONS:
        raise ProjectError(f"不支持的镜头运动 {motion!r}；可选：{', '.join(sorted(ALLOWED_MOTIONS))}")
    return motion, zoom_factor


def render_one_shot_visual(
    ffmpeg: str,
    shot_id: str,
    image_path: Path,
    output_path: Path,
    duration: float,
    video: dict[str, Any],
    motion: str,
    zoom_factor: float,
    animation: dict[str, Any],
) -> None:
    width = int(video.get("width", 1080))
    height = int(video.get("height", 1920))
    fps = int(video.get("fps", 30))
    fit_mode = video.get("fit_mode", "contain")
    background_color = str(video.get("background_color", "0x111111"))
    try:
        frame_count = render_motion_clip(
            ffmpeg=ffmpeg,
            image_path=image_path,
            output_path=output_path,
            duration=duration,
            width=width,
            height=height,
            fps=fps,
            fit_mode=fit_mode,
            background_color=background_color,
            motion=motion,
            zoom_factor=zoom_factor,
            settings=animation,
            encoder_preset=str(video.get("intermediate_preset", "ultrafast")),
            encoder_crf=int(video.get("intermediate_crf", 20)),
        )
    except CameraMotionError as exc:
        raise ProjectError(f"分镜 {shot_id} 运镜渲染失败：{exc}") from exc
    except Exception as exc:
        raise ProjectError(f"分镜 {shot_id} 的 OpenCV 运镜处理异常：{exc}") from exc
    print(
        f"渲染分镜 {shot_id}：{duration:.2f}s，{frame_count} 帧，"
        f"OpenCV 镜头运动={motion}"
    )


def wrap_subtitle_text(text: str, max_chars_per_line: int) -> list[str]:
    text = re.sub(r"\s+", " ", text.strip())
    if not text:
        return []
    lines: list[str] = []
    while len(text) > max_chars_per_line:
        # Prefer a natural pause near the line limit, otherwise hard-wrap.
        split_at = max_chars_per_line
        min_break = max(4, max_chars_per_line // 2)
        for index in range(max_chars_per_line, min_break - 1, -1):
            if text[index - 1] in "，、,；;：: ":
                split_at = index
                break
        lines.append(text[:split_at].strip())
        text = text[split_at:].strip()
    if text:
        lines.append(text)
    return lines


def split_subtitle_cues(text: str, max_chars_per_line: int) -> list[str]:
    """Split narration by sentence punctuation, then keep each cue to max two lines."""
    max_chars = max_chars_per_line * 2
    sentence_parts = [part.strip() for part in re.split(r"(?<=[。！？!?；;])", text.strip()) if part.strip()]
    if not sentence_parts and text.strip():
        sentence_parts = [text.strip()]

    cues: list[str] = []
    for sentence in sentence_parts:
        if len(sentence) <= max_chars:
            cues.append(sentence)
            continue
        # Split a long sentence on commas/pauses before resorting to character wrapping.
        comma_parts = [p for p in re.split(r"(?<=[，、,])", sentence) if p]
        pending = ""
        for part in comma_parts:
            if len(part) > max_chars:
                if pending:
                    cues.append(pending)
                    pending = ""
                for start in range(0, len(part), max_chars):
                    cues.append(part[start:start + max_chars])
            elif pending and len(pending) + len(part) > max_chars:
                cues.append(pending)
                pending = part
            else:
                pending += part
        if pending:
            cues.append(pending)
    return cues or [text.strip()]


def srt_timestamp(seconds: float) -> str:
    milliseconds = max(0, int(round(seconds * 1000)))
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def build_srt(
    shots: list[dict[str, Any]],
    shot_starts: dict[str, float],
    voice_durations: dict[str, float],
    subtitle_config: dict[str, Any],
) -> str:
    max_chars = int(subtitle_config.get("max_chars_per_line", 16))
    if max_chars < 6 or max_chars > 40:
        raise ProjectError("subtitles.max_chars_per_line 必须在 6 到 40 之间")
    entries: list[str] = []
    cue_index = 1
    for shot in shots:
        shot_id = str(shot["id"])
        text = str(shot.get("subtitle_text", shot.get("narration", ""))).strip()
        duration = voice_durations[shot_id]
        if not text:
            continue
        cues = split_subtitle_cues(text, max_chars)
        # Keep subtitles readable: merge cues when the WAV is too short for all of them.
        while len(cues) > 1 and duration / len(cues) < 0.75:
            cues = ["".join(cues)]
        weights = [max(1, len(re.sub(r"\s+", "", cue))) for cue in cues]
        total_weight = sum(weights)
        elapsed = 0.0
        shot_start = shot_starts[shot_id]
        for cue, weight in zip(cues, weights):
            local_start = duration * elapsed / total_weight
            elapsed += weight
            local_end = duration * elapsed / total_weight
            lines = wrap_subtitle_text(cue, max_chars)
            # Last-resort safety: no more than two display lines per cue.
            if len(lines) > 2:
                lines = [lines[0], "".join(lines[1:])]
            rendered_lines = "\n".join(lines)
            entries.append(
                f"{cue_index}\n{srt_timestamp(shot_start + local_start)} --> "
                f"{srt_timestamp(shot_start + local_end)}\n{rendered_lines}"
            )
            cue_index += 1
    return "\n\n".join(entries) + ("\n" if entries else "")


def escape_filter_quoted(value: str) -> str:
    """Escape a value placed inside a single-quoted FFmpeg filter option."""
    return value.replace("\\", "\\\\").replace("'", "\\'").replace(":", "\\:")


def subtitle_filter(subtitle_path: Path, config: dict[str, Any]) -> str:
    if subtitle_path.suffix.lower() == ".ass":
        # ASS carries its own styles and karaoke tags; do not override them with force_style.
        path_value = escape_filter_quoted(str(subtitle_path.resolve()))
        return f"subtitles=filename='{path_value}'"
    font_name = str(config.get("font_name", "PingFang SC")).replace(",", " ")
    font_size = int(config.get("font_size", 12))
    outline = valid_number(config.get("outline", 3), "subtitles.outline", 0, 10)
    shadow = valid_number(config.get("shadow", 0.8), "subtitles.shadow", 0, 10)
    margin_v = int(config.get("margin_v", 24))
    margin_l = int(config.get("margin_l", 45))
    margin_r = int(config.get("margin_r", 45))
    alignment = int(config.get("alignment", 2))
    if font_size < 12 or font_size > 120:
        raise ProjectError("subtitles.font_size 必须在 12 到 120 之间")
    if alignment not in (1, 2, 3, 4, 5, 6, 7, 8, 9):
        raise ProjectError("subtitles.alignment 必须是 1 到 9")
    primary = str(config.get("primary_colour", "&H00FFFFFF"))
    outline_colour = str(config.get("outline_colour", "&H99000000"))
    style = (
        f"FontName={font_name},FontSize={font_size},PrimaryColour={primary},"
        f"OutlineColour={outline_colour},BorderStyle=1,Outline={fmt(outline)},"
        f"Shadow={fmt(shadow)},Alignment={alignment},MarginV={margin_v},"
        f"MarginL={margin_l},MarginR={margin_r},WrapStyle=2"
    )
    path_value = escape_filter_quoted(str(subtitle_path.resolve()))
    style_value = escape_filter_quoted(style)
    return f"subtitles=filename='{path_value}':force_style='{style_value}'"


def render_video_timeline(
    ffmpeg: str,
    clip_paths: list[Path],
    transitions: list[tuple[str, float]],
    shot_durations: list[float],
    width: int,
    height: int,
    fps: int,
    output_path: Path,
    subtitle_path: Path | None,
    subtitle_config: dict[str, Any],
    video_config: dict[str, Any],
) -> float:
    """Join video clips with xfade transitions; return final timeline duration."""
    input_args: list[str] = []
    filters: list[str] = []
    for index, path in enumerate(clip_paths):
        input_args.extend(["-i", str(path)])
        filters.append(
            f"[{index}:v]settb=AVTB,setpts=PTS-STARTPTS,fps={fps},"
            f"scale={width}:{height},format=yuv420p[v{index}]"
        )

    starts = [0.0]
    for index, (_transition_type, transition_duration) in enumerate(transitions):
        starts.append(starts[-1] + shot_durations[index] - transition_duration)
    total_duration = starts[-1] + shot_durations[-1]

    if len(clip_paths) == 1:
        video_label = "v0"
    else:
        previous_label = "v0"
        for index, (transition_type, transition_duration) in enumerate(transitions, start=1):
            output_label = f"vx{index}"
            offset = starts[index]
            filters.append(
                f"[{previous_label}][v{index}]xfade=transition={transition_type}:"
                f"duration={fmt(transition_duration)}:offset={fmt(offset)}[{output_label}]"
            )
            previous_label = output_label
        video_label = previous_label

    if subtitle_path is not None:
        filters.append(f"[{video_label}]{subtitle_filter(subtitle_path, subtitle_config)}[vout]")
        video_label = "vout"
    else:
        filters.append(f"[{video_label}]null[vout]")
        video_label = "vout"

    output_path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
        *input_args,
        "-filter_complex", ";".join(filters),
        "-map", f"[{video_label}]",
        "-t", fmt(total_duration), "-r", str(fps),
        "-c:v", "libx264", "-preset", str(video_config.get("preset", "medium")),
        "-crf", str(int(video_config.get("crf", 23))), "-pix_fmt", "yuv420p",
        "-an", "-movflags", "+faststart", str(output_path),
    ]
    run_command(command)
    return total_duration


def render_audio_mix(
    ffmpeg: str,
    voice_paths: list[Path],
    voice_durations: list[float],
    shot_ids: list[str],
    shot_starts: dict[str, float],
    project_dir: Path,
    audio: dict[str, Any],
    total_duration: float,
    timing: dict[str, Any],
    output_path: Path,
) -> None:
    input_args: list[str] = []
    filters: list[str] = []
    mix_labels: list[str] = []
    next_input = 0
    narration_volume = valid_volume(audio.get("narration_volume", 1.0), "narration_volume")
    voice_fade_in = valid_number(timing.get("voice_fade_in_sec", 0.08), "voice_fade_in_sec", 0, 10)
    voice_fade_out = valid_number(timing.get("voice_fade_out_sec", 0.25), "voice_fade_out_sec", 0, 10)

    for index, (voice_path, voice_duration, shot_id) in enumerate(zip(voice_paths, voice_durations, shot_ids)):
        input_args.extend(["-i", str(voice_path)])
        chain = f"[{next_input}:a]aformat=sample_rates=48000:channel_layouts=stereo,volume={fmt(narration_volume)}"
        fade_in = min(voice_fade_in, voice_duration / 2)
        fade_out = min(voice_fade_out, voice_duration / 2)
        if fade_in > 0.001:
            chain += f",afade=t=in:st=0:d={fmt(fade_in)}"
        if fade_out > 0.001:
            chain += f",afade=t=out:st={fmt(max(0.0, voice_duration - fade_out))}:d={fmt(fade_out)}"
        delay_ms = int(round(shot_starts[shot_id] * 1000))
        chain += f",adelay={delay_ms}:all=1,apad,atrim=duration={fmt(total_duration)}[narr{index}]"
        filters.append(chain)
        mix_labels.append(f"[narr{index}]")
        next_input += 1

    bg = audio.get("background_music")
    if bg:
        bg_path = project_dir / str(bg.get("file", ""))
        if not bg_path.is_file():
            raise ProjectError(f"背景音乐不存在：{bg_path}")
        bg_volume = valid_volume(bg.get("volume", 0.12), "background_music.volume")
        bg_fade = valid_number(bg.get("fade_out_sec", 1.5), "background_music.fade_out_sec", 0, total_duration)
        input_args.extend(["-stream_loop", "-1", "-i", str(bg_path)])
        chain = (
            f"[{next_input}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
            f"volume={fmt(bg_volume)},atrim=duration={fmt(total_duration)}"
        )
        if bg_fade > 0.001:
            chain += f",afade=t=out:st={fmt(max(0.0, total_duration - bg_fade))}:d={fmt(bg_fade)}"
        chain += "[bg]"
        filters.append(chain)
        mix_labels.append("[bg]")
        next_input += 1

    effects = audio.get("sound_effects", [])
    if not isinstance(effects, list):
        raise ProjectError("audio.sound_effects 必须是数组")
    for effect_index, effect in enumerate(effects):
        if not isinstance(effect, dict):
            raise ProjectError("每个 sound_effects 项必须是对象")
        shot_id = str(effect.get("shot_id", ""))
        if shot_id not in shot_starts:
            raise ProjectError(f"音效引用了不存在的分镜：{shot_id}")
        effect_path = project_dir / str(effect.get("file", ""))
        if not effect_path.is_file():
            raise ProjectError(f"音效文件不存在：{effect_path}")
        offset = valid_number(effect.get("offset_sec", 0.0), f"sound_effects[{effect_index}].offset_sec", 0, total_duration)
        absolute_start = min(total_duration, shot_starts[shot_id] + offset)
        delay_ms = int(round(absolute_start * 1000))
        volume = valid_volume(effect.get("volume", 0.5), f"sound_effects[{effect_index}].volume")
        input_args.extend(["-i", str(effect_path)])
        label = f"sfx{effect_index}"
        filters.append(
            f"[{next_input}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
            f"volume={fmt(volume)},adelay={delay_ms}:all=1,"
            f"apad,atrim=duration={fmt(total_duration)}[{label}]"
        )
        mix_labels.append(f"[{label}]")
        next_input += 1

    filters.append(
        "".join(mix_labels)
        + f"amix=inputs={len(mix_labels)}:duration=longest:dropout_transition=0:normalize=0,"
        + f"alimiter=limit=0.95,atrim=duration={fmt(total_duration)}[aout]"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
        *input_args,
        "-filter_complex", ";".join(filters),
        "-map", "[aout]", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-t", fmt(total_duration), str(output_path),
    ]
    run_command(command)


def mux_video_audio(ffmpeg: str, video_path: Path, audio_path: Path, output_path: Path, duration: float) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    run_command([
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(video_path), "-i", str(audio_path),
        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "copy",
        "-t", fmt(duration), "-movflags", "+faststart", str(output_path),
    ])


def main() -> int:
    parser = argparse.ArgumentParser(description="把分镜图片、旁白、字幕、转场和镜头运动合成为 MP4")
    parser.add_argument("project_dir", type=Path, help="项目目录，例如 projects/demo")
    args = parser.parse_args()

    project_dir = args.project_dir.resolve()
    try:
        story, config = get_project_files(project_dir)
        shots = story.get("shots")
        if not isinstance(shots, list) or not shots:
            raise ProjectError("story.json 中 shots 必须是非空数组")

        ffmpeg = require_tool("ffmpeg")
        ffprobe = require_tool("ffprobe")
        video = config.get("video", {})
        timing = config.get("timing", {})
        audio = config.get("audio", {})
        transitions_config = config.get("transitions", {})
        animation = config.get("animation", {})
        subtitle_config = config.get("subtitles", {})
        if not isinstance(transitions_config, dict) or not isinstance(animation, dict) or not isinstance(subtitle_config, dict):
            raise ProjectError("transitions、animation、subtitles 配置必须是 JSON 对象")

        width, height = int(video.get("width", 1080)), int(video.get("height", 1920))
        fps = int(video.get("fps", 30))
        if width <= 0 or height <= 0 or width % 2 or height % 2:
            raise ProjectError("视频宽高必须为正偶数")
        if fps < 1 or fps > 120:
            raise ProjectError("video.fps 必须在 1 到 120 之间")
        if video.get("fit_mode", "contain") not in ("contain", "cover"):
            raise ProjectError("video.fit_mode 只能是 contain 或 cover")
        tail_padding = valid_number(timing.get("tail_padding_sec", 0.8), "tail_padding_sec", 0, 30)
        if tail_padding <= 0:
            raise ProjectError("启用转场时 timing.tail_padding_sec 应大于 0")

        seen: set[str] = set()
        image_paths: list[Path] = []
        voice_paths: list[Path] = []
        voice_durations: list[float] = []
        shot_ids: list[str] = []
        for index, shot in enumerate(shots, start=1):
            if not isinstance(shot, dict):
                raise ProjectError(f"第 {index} 个分镜必须是对象")
            shot_id = str(shot.get("id", "")).strip()
            if not shot_id or shot_id in seen:
                raise ProjectError(f"分镜 ID 缺失或重复：{shot_id!r}")
            seen.add(shot_id)
            image_path, voice_path = find_image(project_dir, shot_id), find_voice(project_dir, shot_id)
            if image_path is None:
                raise ProjectError(f"缺少分镜图片：assets/images/{shot_id}.png（支持 png/jpg/jpeg/webp）")
            if voice_path is None:
                raise ProjectError(f"缺少分镜旁白：assets/voice/{shot_id}.wav（支持常见音频格式）")
            if not str(shot.get("narration", "")).strip():
                raise ProjectError(f"分镜 {shot_id} 缺少 narration")
            image_paths.append(image_path)
            voice_paths.append(voice_path)
            voice_durations.append(probe_duration(voice_path, ffprobe))
            shot_ids.append(shot_id)

        # A transition entering shot i is assigned to the preceding clip's tail.
        transitions: list[tuple[str, float]] = []
        for index in range(1, len(shots)):
            transitions.append(get_transition_for_shot(shots[index], transitions_config))

        shot_durations: list[float] = []
        for index, voice_duration in enumerate(voice_durations):
            outgoing = transitions[index][1] if index < len(transitions) else 0.0
            shot_durations.append(voice_duration + max(tail_padding, outgoing))

        shot_starts: dict[str, float] = {}
        cursor = 0.0
        for index, shot_id in enumerate(shot_ids):
            shot_starts[shot_id] = cursor
            if index < len(shots) - 1:
                cursor += shot_durations[index] - transitions[index][1]
        total_duration = cursor + shot_durations[-1]

        build_dir = project_dir / "build"
        shot_dir = build_dir / "shots"
        shot_dir.mkdir(parents=True, exist_ok=True)
        clip_paths: list[Path] = []
        for index, shot in enumerate(shots):
            motion, zoom_factor = get_motion_for_shot(shot, animation)
            clip_path = shot_dir / f"{shot_ids[index]}_video.mp4"
            render_one_shot_visual(
                ffmpeg, shot_ids[index], image_paths[index], clip_path,
                shot_durations[index], video, motion, zoom_factor, animation,
            )
            clip_paths.append(clip_path)

        subtitles_enabled = bool(subtitle_config.get("enabled", True))
        burn_in = bool(subtitle_config.get("burn_in", True))
        word_highlight = subtitle_config.get("word_highlight", {})
        if isinstance(word_highlight, bool):
            word_highlight_enabled = word_highlight
        elif isinstance(word_highlight, dict):
            word_highlight_enabled = bool(word_highlight.get("enabled", False))
        else:
            raise ProjectError("subtitles.word_highlight 必须是布尔值或对象")

        subtitle_path: Path | None = None
        srt_path: Path | None = None
        ass_path: Path | None = None
        if subtitles_enabled:
            srt_rel = str(subtitle_config.get("output_srt", "build/subtitles.srt"))
            srt_path = (project_dir / srt_rel).resolve()
            srt_path.parent.mkdir(parents=True, exist_ok=True)
            if word_highlight_enabled:
                alignment_config = config.get("alignment", {})
                if not isinstance(alignment_config, dict):
                    raise ProjectError("alignment 必须是 JSON 对象")
                ass_rel = str(subtitle_config.get("output_ass", "build/subtitles.ass"))
                ass_path = (project_dir / ass_rel).resolve()
                ass_path.parent.mkdir(parents=True, exist_ok=True)
                subtitle_render_config = dict(subtitle_config)
                subtitle_render_config.setdefault("play_res_x", width)
                subtitle_render_config.setdefault("play_res_y", height)
                ass_text, aligned_srt = build_ass(
                    shots, shot_starts, dict(zip(shot_ids, voice_durations)),
                    project_dir, subtitle_render_config, alignment_config,
                )
                ass_path.write_text(ass_text, encoding="utf-8-sig")
                srt_path.write_text(aligned_srt, encoding="utf-8-sig")
                subtitle_path = ass_path
                print(f"逐字高亮 ASS 已生成：{ass_path}")
                print(f"对齐 SRT 已生成：{srt_path}")
            else:
                srt_path.write_text(
                    build_srt(shots, shot_starts, dict(zip(shot_ids, voice_durations)), subtitle_config),
                    encoding="utf-8-sig",
                )
                subtitle_path = srt_path
                print(f"字幕文件已生成：{srt_path}")
        if not burn_in:
            subtitle_for_video = None
        else:
            if not subtitles_enabled or subtitle_path is None:
                raise ProjectError("subtitles.burn_in=true 时必须同时设置 subtitles.enabled=true")
            subtitle_for_video = subtitle_path

        video_only_path = build_dir / "video_only.mp4"
        render_video_timeline(
            ffmpeg, clip_paths, transitions, shot_durations,
            width, height, fps, video_only_path,
            subtitle_for_video, subtitle_config, video,
        )
        audio_only_path = build_dir / "audio_mix.m4a"
        render_audio_mix(
            ffmpeg, voice_paths, voice_durations, shot_ids, shot_starts,
            project_dir, audio, total_duration, timing, audio_only_path,
        )

        output_rel = str(config.get("output", "build/final.mp4"))
        output_path = (project_dir / output_rel).resolve()
        mux_video_audio(ffmpeg, video_only_path, audio_only_path, output_path, total_duration)

        print("\n视频合成完成！")
        print(f"分镜数量：{len(shots)}")
        print(f"总时长：{total_duration:.2f}s")
        print(f"字幕烧录：{'开启' if subtitle_for_video else '关闭'}")
        print(f"转场：{transitions_config.get('default_type', 'dissolve')}（可按分镜覆盖）")
        print(f"镜头运动默认值：{animation.get('default_motion', 'zoom_in')}")
        if srt_path:
            print(f"SRT：{srt_path}")
        if ass_path:
            print(f"ASS 逐字高亮：{ass_path}")
        print(f"MP4：{output_path}")
        return 0
    except (ProjectError, ValueError, TypeError, KeyError) as exc:
        print(f"错误：{exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
