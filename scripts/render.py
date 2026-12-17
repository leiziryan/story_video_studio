#!/usr/bin/env python3
"""Render still-image storyboards with camera motion, transitions, subtitles and audio."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

from common import (
    ProjectError, find_image, find_video, find_voice, get_project_files,
    probe_duration, require_tool, run_command,
)
from camera_motion import CameraMotionError, render_motion_clip
from subtitle_builder import build_srt
from voice_events import flatten_voice_events
from voice_timeline import read_voice_timeline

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


def get_subtitle_margin_v(config: dict[str, Any]) -> int:
    value = valid_number(config.get("margin_v", 100), "subtitles.margin_v", 0, 600)
    if not value.is_integer():
        raise ProjectError("subtitles.margin_v 必须是整数")
    return int(value)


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


def encoder_args(video: dict, intermediate: bool = True) -> list[str]:
    prefix = "intermediate_" if intermediate else ""
    encoder = video.get("encoder", "libx264")
    if encoder == "h264_videotoolbox":
        rate = video.get(prefix + "bitrate_mbps", 16 if intermediate else 8)
        if type(rate) is not int or not 1 <= rate <= 500:
            raise ProjectError(f"{prefix}bitrate_mbps 必须是 1–500 的整数")
        return ["-c:v", encoder, "-allow_sw", "0", "-b:v", f"{rate}M"]
    if encoder != "libx264":
        raise ProjectError(f"不支持的视频编码器 {encoder}")
    return ["-c:v", encoder, "-preset", str(video.get(prefix + "preset", "ultrafast" if intermediate else "medium")),
            "-crf", str(int(video.get(prefix + "crf", 20 if intermediate else 23)))]


def select_encoder(ffmpeg: str, video: dict) -> dict:
    args = encoder_args(video)
    if video.get("encoder") == "h264_videotoolbox":
        final_args = encoder_args(video, False)
        size = f"{video.get('width', 1024)}x{video.get('height', 1344)}"
        try:
            for options in (args, final_args):
                run_command([ffmpeg, "-v", "error", "-f", "lavfi", "-i",
                             f"color=s={size}:r={video.get('fps', 24)}", "-frames:v", "1",
                             "-pix_fmt", "yuv420p", *options, "-f", "null", "-"])
        except ProjectError as exc:
            if not video.get("hardware_fallback", True):
                raise
            print(f"[WARN] VideoToolbox 预检失败，本次使用 libx264：{exc}")
            video = {**video, "encoder": "libx264"}
    print("视频编码器", video.get("encoder", "libx264"))
    return video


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
    width = int(video.get("width", 1024))
    height = int(video.get("height", 1344))
    fps = int(video.get("fps", 24))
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
            encoder_args=encoder_args(video),
        )
    except CameraMotionError as exc:
        raise ProjectError(f"分镜 {shot_id} 运镜渲染失败：{exc}") from exc
    except Exception as exc:
        raise ProjectError(f"分镜 {shot_id} 的 OpenCV 运镜处理异常：{exc}") from exc
    print(
        f"渲染分镜 {shot_id}：{duration:.2f}s，{frame_count} 帧，"
        f"OpenCV 镜头运动={motion}"
    )


def escape_filter_quoted(value: str) -> str:
    """Escape a value placed inside a single-quoted FFmpeg filter option."""
    return value.replace("\\", "\\\\").replace("'", "\\'").replace(":", "\\:")


def subtitle_filter(subtitle_path: Path, config: dict[str, Any]) -> str:
    font_name = str(config.get("font_name", "PingFang SC")).replace(",", " ")
    requested_font_size = int(config.get("font_size", 36))
    if requested_font_size < 12 or requested_font_size > 160:
        raise ProjectError("subtitles.font_size 必须在 12 到 160 之间")
    # Respect the project's font_size setting. The PlayResX/PlayResY
    # values below keep this size in the output video's coordinate system.
    font_size = requested_font_size
    outline = valid_number(config.get("outline", 2), "subtitles.outline", 0, 10)
    shadow = valid_number(config.get("shadow", 0.5), "subtitles.shadow", 0, 10)
    # MarginV is measured from the bottom anchor; larger values move
    # bottom-aligned subtitles farther upward. Do not silently clamp it.
    margin_v = get_subtitle_margin_v(config)
    margin_l = max(30, int(config.get("margin_l", 45)))
    margin_r = max(30, int(config.get("margin_r", 45)))
    # This project renders story subtitles at bottom-center, regardless of
    # stale per-project alignment settings.
    alignment = 2
    primary = str(config.get("primary_colour", "&H00FFFFFF"))
    outline_colour = str(config.get("outline_colour", "&H99000000"))
    play_res_x = int(config.get("play_res_x", 1024))
    play_res_y = int(config.get("play_res_y", 1344))
    if play_res_x <= 0 or play_res_y <= 0:
        raise ProjectError("字幕画布分辨率 play_res_x / play_res_y 必须为正数")
    style = (
        f"FontName={font_name},FontSize={font_size},PrimaryColour={primary},"
        f"OutlineColour={outline_colour},BorderStyle=1,Outline={fmt(outline)},"
        f"Shadow={fmt(shadow)},Alignment={alignment},MarginV={margin_v},"
        f"MarginL={margin_l},MarginR={margin_r},WrapStyle=2,"
        f"PlayResX={play_res_x},PlayResY={play_res_y}"
    )
    path_value = escape_filter_quoted(str(subtitle_path.resolve()))
    style_value = escape_filter_quoted(style)
    return f"subtitles=filename='{path_value}':force_style='{style_value}'"




def render_video_source_clip(
    ffmpeg: str,
    ffprobe: str,
    shot_id: str,
    source_path: Path,
    output_path: Path,
    duration: float,
    video: dict[str, Any],
) -> None:
    """Normalize a generated Wan clip to the voice-track-driven shot duration."""
    width = int(video.get("width", 1024))
    height = int(video.get("height", 1344))
    fps = int(video.get("fps", 24))
    fit_mode = str(video.get("fit_mode", "contain"))
    background_color = str(video.get("background_color", "0x111111"))
    source_duration = probe_duration(source_path, ffprobe)
    filters = ["setpts=PTS-STARTPTS", f"fps={fps}"]
    if source_duration + 0.02 < duration:
        filters.append(
            f"tpad=stop_mode=clone:stop_duration={fmt(duration - source_duration + 0.1)}"
        )
    filters.append(f"trim=duration={fmt(duration)}")
    if fit_mode == "contain":
        filters.extend([
            f"scale={width}:{height}:force_original_aspect_ratio=decrease",
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color={background_color}",
        ])
    elif fit_mode == "cover":
        filters.extend([
            f"scale={width}:{height}:force_original_aspect_ratio=increase",
            f"crop={width}:{height}",
        ])
    else:
        raise ProjectError("video.fit_mode 只能是 contain 或 cover")
    filters.extend(["setsar=1", "format=yuv420p"])

    output_path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(source_path),
        "-vf", ",".join(filters),
        "-an", "-t", fmt(duration), "-r", str(fps),
        *encoder_args(video),
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(output_path),
    ]
    run_command(command)
    print(
        f"渲染视频分镜 {shot_id}：素材 {source_duration:.2f}s，"
        f"时间轴 {duration:.2f}s（短片段尾帧定格补齐）"
    )


def resolve_visual_mode(
    shot: dict[str, Any],
    image_path: Path | None,
    video_path: Path | None,
    fallback_to_image: bool,
) -> str:
    requested = str(shot.get("visual_mode", "image")).lower()
    shot_id = str(shot.get("id", "unknown"))
    if requested not in {"image", "video"}:
        raise ProjectError(f"分镜 {shot_id}.visual_mode 只能是 image 或 video")
    if requested == "video":
        if video_path is not None:
            return "video"
        if fallback_to_image and image_path is not None:
            print(f"[WARN] {shot_id} 的视频不存在，按配置回退到静态图")
            return "image"
        raise ProjectError(
            f"分镜 {shot_id} 标记为 video，但缺少 assets/videos/{shot_id}.mp4。"
            f"请先导入 {shot_id}.mp4，"
            "或设置 video_generation.fallback_to_image=true 允许静态图回退。"
        )
    if image_path is None:
        raise ProjectError(f"缺少静态图：assets/images/{shot_id}.png（支持 png/jpg/jpeg/webp）")
    return "image"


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
        *encoder_args(video_config, False), "-pix_fmt", "yuv420p",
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
    parser = argparse.ArgumentParser(description="把静态图片/AI视频、旁白、字幕、转场和镜头运动合成为 MP4")
    parser.add_argument("project_dir", type=Path, help="项目目录，例如 projects/demo")
    args = parser.parse_args()

    project_dir = args.project_dir.resolve()
    try:
        story, config = get_project_files(project_dir)
        flatten_voice_events(story)
        shots = story["shots"]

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

        width, height = int(video.get("width", 1024)), int(video.get("height", 1344))
        fps = int(video.get("fps", 24))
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
        image_paths: list[Path | None] = []
        video = select_encoder(ffmpeg, video)
        video_paths: list[Path | None] = []
        visual_modes: list[str] = []
        voice_paths: list[Path] = []
        voice_durations: list[float] = []
        shot_ids: list[str] = []
        video_generation_config = config.get("video_generation", {})
        if not isinstance(video_generation_config, dict):
            raise ProjectError("video_generation 必须是 JSON 对象")
        fallback_to_image = bool(video_generation_config.get("fallback_to_image", False))
        for index, shot in enumerate(shots, start=1):
            if not isinstance(shot, dict):
                raise ProjectError(f"第 {index} 个分镜必须是对象")
            shot_id = str(shot.get("id", "")).strip()
            if not shot_id or shot_id in seen:
                raise ProjectError(f"分镜 ID 缺失或重复：{shot_id!r}")
            seen.add(shot_id)
            image_path = find_image(project_dir, shot_id)
            video_path = find_video(project_dir, shot_id)
            visual_mode = resolve_visual_mode(shot, image_path, video_path, fallback_to_image)
            voice_path = find_voice(project_dir, shot_id)
            if voice_path is None:
                raise ProjectError(f"缺少分镜语音轨道：assets/voice/{shot_id}.wav（支持常见音频格式）")
            image_paths.append(image_path)
            video_paths.append(video_path)
            visual_modes.append(visual_mode)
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
            clip_path = shot_dir / f"{shot_ids[index]}_video.mp4"
            if visual_modes[index] == "video":
                source_video = video_paths[index]
                if source_video is None:
                    raise ProjectError(f"视频分镜 {shot_ids[index]} 缺少 Wan MP4")
                render_video_source_clip(
                    ffmpeg, ffprobe, shot_ids[index], source_video,
                    clip_path, shot_durations[index], video,
                )
            else:
                image_path = image_paths[index]
                if image_path is None:
                    raise ProjectError(f"静态分镜 {shot_ids[index]} 缺少图片")
                motion, zoom_factor = get_motion_for_shot(shot, animation)
                render_one_shot_visual(
                    ffmpeg, shot_ids[index], image_path, clip_path,
                    shot_durations[index], video, motion, zoom_factor, animation,
                )
            clip_paths.append(clip_path)

        subtitles_enabled = bool(subtitle_config.get("enabled", True))
        burn_in = bool(subtitle_config.get("burn_in", True))
        subtitle_path: Path | None = None
        srt_path: Path | None = None
        if subtitles_enabled:
            srt_rel = str(subtitle_config.get("output_srt", "build/subtitles.srt"))
            srt_path = (project_dir / srt_rel).resolve()
            srt_path.parent.mkdir(parents=True, exist_ok=True)
            voice_timeline_data = read_voice_timeline(build_dir / "voice_timeline.json")
            srt_text = build_srt(
                shots, shot_starts,
                subtitle_config, voice_timeline_data,
            )
            srt_path.write_text(srt_text, encoding="utf-8-sig")
            subtitle_path = srt_path
            print(f"无标点语义片段字幕已生成：{srt_path}")
        if not burn_in:
            subtitle_for_video = None
        else:
            if not subtitles_enabled or subtitle_path is None:
                raise ProjectError("subtitles.burn_in=true 时必须同时设置 subtitles.enabled=true")
            subtitle_for_video = subtitle_path

        video_only_path = build_dir / "video_only.mp4"
        subtitle_render_config = dict(subtitle_config)
        # SRT has no PlayRes canvas. Supply the actual output resolution as ASS
        # script-info overrides so libass does not use its 384x288 fallback.
        subtitle_render_config["play_res_x"] = width
        subtitle_render_config["play_res_y"] = height
        if subtitle_for_video is not None:
            effective_margin_v = get_subtitle_margin_v(subtitle_render_config)
            print(
                "字幕样式：Alignment=2（底部居中），"
                f"MarginV={effective_margin_v}px"
            )
        render_video_timeline(
            ffmpeg, clip_paths, transitions, shot_durations,
            width, height, fps, video_only_path,
            subtitle_for_video, subtitle_render_config, video,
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
        print(f"画面模式：静态图 {visual_modes.count('image')} 镜，AI 视频 {visual_modes.count('video')} 镜")
        print(f"镜头运动默认值：{animation.get('default_motion', 'zoom_in')}")
        if srt_path:
            print(f"SRT：{srt_path}")
        print(f"MP4：{output_path}")
        return 0
    except (ProjectError, ValueError, TypeError, KeyError) as exc:
        print(f"错误：{exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
