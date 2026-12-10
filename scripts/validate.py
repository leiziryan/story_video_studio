#!/usr/bin/env python3
"""Validate story JSON, media assets and required FFmpeg filters."""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

try:
    import cv2  # noqa: F401
    import numpy  # noqa: F401
except ImportError as exc:
    raise SystemExit(
        "缺少 OpenCV/NumPy 运镜依赖。请在当前虚拟环境执行：python -m pip install -r requirements.txt"
    ) from exc

from common import (
    ProjectError, find_image, find_video, find_voice, get_project_files,
    probe_duration, require_tool,
)
from voice_events import flatten_voice_events
from generate_tts import resolve_event_tts_config

TRANSITIONS = {
    "fade", "fadeblack", "fadewhite", "dissolve",
    "wipeleft", "wiperight", "wipeup", "wipedown",
    "slideleft", "slideright", "slideup", "slidedown",
    "circleopen", "circleclose", "pixelize", "radial",
    "smoothleft", "smoothright", "smoothup", "smoothdown",
    "coverleft", "coverright", "coverup", "coverdown",
}
MOTIONS = {"none", "zoom_in", "zoom_out", "pan_left", "pan_right", "pan_up", "pan_down", "zoom_pan"}

CONTINUITY_RELATIONS = {
    "establishing", "continuous_action", "match_cut",
    "reaction_cut", "time_jump", "location_change",
}


def validate_story_continuity(story: dict, shots: list[dict]) -> None:
    """Validate story schema 3.1's text-state contract; keep 3.0 compatible."""
    if str(story.get("schema_version", "")) != "3.1":
        return

    scenes = story.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        raise ProjectError("schema 3.1 的 scenes 必须是非空数组")
    scene_ids: set[str] = set()
    for index, scene in enumerate(scenes, start=1):
        if not isinstance(scene, dict):
            raise ProjectError(f"第 {index} 个 scene 必须是 JSON 对象")
        scene_id = str(scene.get("id", "")).strip()
        if not scene_id:
            raise ProjectError(f"第 {index} 个 scene 缺少 id")
        if scene_id in scene_ids:
            raise ProjectError(f"Scene ID 重复：{scene_id}")
        scene_ids.add(scene_id)

    if any(not isinstance(shot, dict) for shot in shots):
        raise ProjectError("schema 3.1 的每个 shot 都必须是 JSON 对象")
    shot_ids = [str(shot.get("id", "")).strip() for shot in shots]
    if any(not shot_id for shot_id in shot_ids):
        raise ProjectError("schema 3.1 的每个 shot 都必须有非空 id")
    if len(set(shot_ids)) != len(shot_ids):
        raise ProjectError("schema 3.1 的 shot ID 不得重复")

    def validate_state(state: object, label: str, shot_id: str) -> None:
        if not isinstance(state, dict):
            raise ProjectError(f"分镜 {shot_id} 的 continuity.{label} 必须是对象")
        if not isinstance(state.get("characters"), list):
            raise ProjectError(f"分镜 {shot_id} 的 continuity.{label}.characters 必须是数组")
        if not isinstance(state.get("props"), list):
            raise ProjectError(f"分镜 {shot_id} 的 continuity.{label}.props 必须是数组")
        if not isinstance(state.get("environment"), str) or not state["environment"].strip():
            raise ProjectError(f"分镜 {shot_id} 的 continuity.{label}.environment 必须是非空字符串")

    for index, shot in enumerate(shots):
        shot_id = shot_ids[index]
        scene_id = str(shot.get("scene_id", "")).strip()
        if scene_id not in scene_ids:
            raise ProjectError(f"分镜 {shot_id} 引用了不存在的 scene_id：{scene_id}")

        continuity = shot.get("continuity")
        if not isinstance(continuity, dict):
            raise ProjectError(f"schema 3.1 的分镜 {shot_id} 必须包含 continuity 对象")
        expected_previous = None if index == 0 else shot_ids[index - 1]
        if continuity.get("from_shot_id") != expected_previous:
            raise ProjectError(
                f"分镜 {shot_id}.continuity.from_shot_id 必须为紧邻上一镜 {expected_previous!r}"
            )

        relation = str(continuity.get("relation", ""))
        if relation not in CONTINUITY_RELATIONS:
            raise ProjectError(f"分镜 {shot_id}.continuity.relation 不支持：{relation}")
        if index == 0 and relation != "establishing":
            raise ProjectError("第一镜 continuity.relation 必须为 establishing")

        if index > 0:
            previous_scene_id = str(shots[index - 1].get("scene_id", "")).strip()
            scene_changed = scene_id != previous_scene_id
            if relation == "continuous_action" and scene_changed:
                raise ProjectError(f"分镜 {shot_id} 为 continuous_action，但 scene_id 与上一镜不同")
            if relation == "location_change" and not scene_changed:
                raise ProjectError(f"分镜 {shot_id} 为 location_change，但 scene_id 没有变化")
            if scene_changed and relation not in {"location_change", "time_jump", "match_cut"}:
                raise ProjectError(
                    f"分镜 {shot_id} 切换了 scene_id，relation 应明确标注 location_change、time_jump 或 match_cut"
                )

        context_ids = continuity.get("context_shot_ids", [])
        if not isinstance(context_ids, list):
            raise ProjectError(f"分镜 {shot_id}.continuity.context_shot_ids 必须是数组")
        prior_ids = set(shot_ids[:index])
        for context_id in context_ids:
            if not isinstance(context_id, str) or context_id not in prior_ids:
                raise ProjectError(
                    f"分镜 {shot_id}.context_shot_ids 只能引用前序镜头，非法引用：{context_id}"
                )

        must_match = continuity.get("must_match")
        if not isinstance(must_match, list) or any(not isinstance(item, str) or not item.strip() for item in must_match):
            raise ProjectError(f"分镜 {shot_id}.continuity.must_match 必须是字符串数组")
        if not str(continuity.get("camera_axis", "")).strip():
            raise ProjectError(f"分镜 {shot_id}.continuity.camera_axis 不能为空")
        if not isinstance(continuity.get("screen_direction"), str):
            raise ProjectError(f"分镜 {shot_id}.continuity.screen_direction 必须是字符串")
        if "image_reference_strategy" in continuity or "reference_shot_ids" in continuity:
            raise ProjectError(
                f"分镜 {shot_id} 使用了已移除的图片引用字段；3.1 使用文本状态，不读取历史图片"
            )
        priority = shot.get("video_priority", "optional")
        if priority not in {"must", "should", "optional", "none"}:
            raise ProjectError(f"分镜 {shot_id}.video_priority 不支持：{priority}")
        if not str(shot.get("image_prompt", "")).strip():
            raise ProjectError(f"分镜 {shot_id} 缺少 image_prompt")

        visual_mode = str(shot.get("visual_mode", "image")).lower()
        if visual_mode == "image":
            validate_state(continuity.get("frame_state"), "frame_state", shot_id)
            forbidden = {"start_state", "end_state", "wan_start_frame_source"}
            present = forbidden.intersection(continuity)
            if present:
                raise ProjectError(
                    f"静态分镜 {shot_id} 不得包含视频状态字段：{', '.join(sorted(present))}"
                )
            video_fields = {"video_prompt", "video_negative_prompt", "video_duration_sec"}
            present_video = video_fields.intersection(shot)
            if present_video:
                raise ProjectError(
                    f"静态分镜 {shot_id} 不得包含视频提示词/时长字段：{', '.join(sorted(present_video))}"
                )
        elif visual_mode == "video":
            validate_state(continuity.get("start_state"), "start_state", shot_id)
            validate_state(continuity.get("end_state"), "end_state", shot_id)
            if "frame_state" in continuity:
                raise ProjectError(f"视频分镜 {shot_id} 不得同时包含 frame_state")
            for field in ("video_prompt", "video_negative_prompt"):
                if not str(shot.get(field, "")).strip():
                    raise ProjectError(f"视频分镜 {shot_id} 缺少非空 {field}")
            duration = shot.get("video_duration_sec")
            if isinstance(duration, bool) or not isinstance(duration, int) or not 2 <= duration <= 15:
                raise ProjectError(f"视频分镜 {shot_id}.video_duration_sec 必须是 2-15 的整数")
            if shot.get("camera_motion") != "none":
                raise ProjectError(f"视频分镜 {shot_id}.camera_motion 必须为 none")
            source = continuity.get("wan_start_frame_source")
            if source not in {"shot_keyframe", "previous_video_last_frame"}:
                raise ProjectError(f"视频分镜 {shot_id}.wan_start_frame_source 不支持：{source}")
            if source == "previous_video_last_frame":
                if index == 0 or relation != "continuous_action":
                    raise ProjectError(f"视频分镜 {shot_id} 只有连续动作才可使用上一视频尾帧")
                previous = shots[index - 1]
                if str(previous.get("visual_mode", "image")).lower() != "video":
                    raise ProjectError(f"视频分镜 {shot_id} 的上一镜必须也是 video")
        else:
            raise ProjectError(f"分镜 {shot_id}.visual_mode 只能是 image 或 video")




def main() -> int:
    parser = argparse.ArgumentParser(description="检查故事项目结构、媒体素材和 FFmpeg 功能")
    parser.add_argument("project_dir", type=Path, help="项目目录，例如 projects/demo")
    parser.add_argument("--skip-tools", action="store_true", help="只检查 JSON 和文件，不检查 FFmpeg")
    args = parser.parse_args()

    project_dir = args.project_dir.resolve()
    try:
        story, config = get_project_files(project_dir)
        shots = story.get("shots")
        if not isinstance(shots, list) or not shots:
            raise ProjectError("story.json 中 shots 必须是非空数组")

        validate_story_continuity(story, shots)

        seen: set[str] = set()
        scene_ids = {
            str(scene.get("id", "")) for scene in story.get("scenes", [])
            if isinstance(scene, dict)
        }
        missing: list[str] = []
        ready = 0
        video_ready = 0
        events = flatten_voice_events(story)
        events_by_shot: dict[str, list[dict[str, object]]] = {}
        for event in events:
            events_by_shot.setdefault(str(event["shot_id"]), []).append(event)

        tts_config = config.get("tts", {})
        if not isinstance(tts_config, dict):
            raise ProjectError("tts 必须是 JSON 对象")
        tts_backend = str(tts_config.get("backend", "cli")).strip().lower()
        if tts_backend not in {"cli", "serve"}:
            raise ProjectError("tts.backend 仅支持 cli 或 serve")
        event_output_dir = project_dir / str(tts_config.get("event_output_dir", "assets/voice_events"))

        for event in events:
            event_tts, event_serve = resolve_event_tts_config(tts_config, event)
            event_model = str(event_tts.get("model", "")).strip()
            if event_model != "index-2.5-q8":
                raise ProjectError(
                    f"当前项目仅支持 IndexTTS 2.5 Q8，语音事件 {event['id']} 的模型配置为：{event_model or '(未配置)'}"
                )
            reference_value = event_tts.get("reference")
            voice_id = event_serve.get("voice_id") or event_tts.get("voice_id")

            if tts_backend == "cli" and not reference_value:
                missing.append(
                    f"CLI 模式下声音角色 {event['speaker_id']} 必须配置固定参考音频 reference"
                )
            if tts_backend == "serve" and not reference_value and not voice_id:
                missing.append(
                    f"serve 模式下声音角色 {event['speaker_id']} 必须配置 reference 或预先登记的 voice_id"
                )

            if reference_value and (tts_backend == "cli" or not voice_id):
                reference_path = Path(str(reference_value)).expanduser()
                if not reference_path.is_absolute():
                    reference_path = project_dir / reference_path
                if not reference_path.is_file():
                    missing.append(
                        f"语音事件 {event['id']} 的参考音频不存在：{reference_path}"
                    )

        shot_definitions = {
            str(shot.get("id", "")): shot
            for shot in shots if isinstance(shot, dict)
        }
        for event in events:
            # Legacy narration projects only need their final per-shot WAV to remain renderable.
            if "voice_events" not in shot_definitions.get(str(event["shot_id"]), {}):
                continue
            event_wav = event_output_dir / f"{event['id']}.wav"
            if not event_wav.is_file():
                relative = event_wav.relative_to(project_dir) if event_wav.is_relative_to(project_dir) else event_wav
                missing.append(f"缺少语音事件原始 WAV：{relative}")
        ffprobe = None if args.skip_tools else require_tool("ffprobe")
        video_generation = config.get("video_generation", {})
        if not isinstance(video_generation, dict):
            raise ProjectError("video_generation 必须是 JSON 对象")
        fallback_to_image = bool(video_generation.get("fallback_to_image", False))

        animation = config.get("animation", {})
        if not isinstance(animation, dict):
            raise ProjectError("animation 必须是 JSON 对象")
        engine = str(animation.get("engine", "opencv")).lower()
        if engine != "opencv":
            raise ProjectError("当前版本只支持 animation.engine=opencv")
        default_motion = str(animation.get("default_motion", "zoom_in")).lower()
        if default_motion not in MOTIONS:
            raise ProjectError(f"animation.default_motion 不支持：{default_motion}")
        zoom_factor = float(animation.get("zoom_factor", 1.1))
        if not 1.0 <= zoom_factor <= 1.5:
            raise ProjectError("animation.zoom_factor 必须在 1.0 到 1.5 之间")
        easing = str(animation.get("easing", "smootherstep")).lower()
        if easing not in {"linear", "smoothstep", "smootherstep"}:
            raise ProjectError("animation.easing 可选：linear、smoothstep、smootherstep")
        oversample = int(animation.get("oversample", 2))
        if not 1 <= oversample <= 4:
            raise ProjectError("animation.oversample 必须在 1 到 4 之间")
        interpolation = str(animation.get("interpolation", "cubic")).lower()
        if interpolation not in {"linear", "cubic", "lanczos4"}:
            raise ProjectError("animation.interpolation 可选：linear、cubic、lanczos4")

        for index, shot in enumerate(shots, start=1):
            if not isinstance(shot, dict):
                raise ProjectError(f"第 {index} 个分镜必须是 JSON 对象")
            shot_id = str(shot.get("id", "")).strip()
            if not shot_id:
                raise ProjectError(f"第 {index} 个分镜缺少 id")
            if shot_id in seen:
                raise ProjectError(f"分镜 ID 重复：{shot_id}")
            seen.add(shot_id)
            if "voice_events" not in shot and not str(shot.get("narration", "")).strip():
                raise ProjectError(f"分镜 {shot_id} 缺少 voice_events 或兼容旧版 narration")
            scene_id = str(shot.get("scene_id", "")).strip()
            if scene_ids and scene_id not in scene_ids:
                raise ProjectError(f"分镜 {shot_id} 引用了不存在的 scene_id：{scene_id}")

            motion = shot.get("camera_motion", default_motion)
            if isinstance(motion, dict):
                motion_type = str(motion.get("type", default_motion)).lower()
                shot_zoom = float(motion.get("zoom_factor", zoom_factor))
                if not 1.0 <= shot_zoom <= 1.5:
                    raise ProjectError(f"分镜 {shot_id} 的 camera_motion.zoom_factor 必须在 1.0 到 1.5 之间")
            else:
                motion_type = str(motion).lower()
            if motion_type not in MOTIONS:
                raise ProjectError(f"分镜 {shot_id} 的 camera_motion 不支持：{motion_type}")
            effective_zoom = shot_zoom if isinstance(motion, dict) else zoom_factor
            if motion_type in {"pan_left", "pan_right", "pan_up", "pan_down"} and effective_zoom <= 1.0:
                raise ProjectError(f"分镜 {shot_id} 使用平移运镜时，zoom_factor 必须大于 1.0")

            transition = shot.get("transition_in")
            if isinstance(transition, dict):
                transition_type = str(transition.get("type", "dissolve")).lower()
                transition_duration = float(transition.get("duration_sec", 0.55))
                if not 0.05 <= transition_duration <= 5.0:
                    raise ProjectError(f"分镜 {shot_id} 的 transition_in.duration_sec 必须在 0.05 到 5 秒之间")
            elif isinstance(transition, str):
                transition_type = transition.lower()
            elif transition is None:
                transition_type = None
            else:
                raise ProjectError(f"分镜 {shot_id} 的 transition_in 必须是字符串或对象")
            if transition_type and transition_type not in TRANSITIONS:
                raise ProjectError(f"分镜 {shot_id} 的 transition_in 不支持：{transition_type}")

            visual_mode = str(shot.get("visual_mode", "image")).lower()
            if visual_mode not in {"image", "video"}:
                raise ProjectError(f"分镜 {shot_id}.visual_mode 只能是 image 或 video")
            image = find_image(project_dir, shot_id)
            video_path = find_video(project_dir, shot_id)
            voice = find_voice(project_dir, shot_id)
            visual_ready = False
            visual_label = ""
            if visual_mode == "video":
                if video_path is not None:
                    visual_ready = True
                    visual_label = video_path.name
                    video_ready += 1
                elif fallback_to_image and image is not None:
                    visual_ready = True
                    visual_label = f"{image.name}（视频缺失，允许静态图回退）"
                else:
                    missing.append(
                        f"分镜 {shot_id} 标记为 video，但缺少 assets/videos/{shot_id}.mp4"
                    )
                    if image is None:
                        missing.append(f"视频首帧图片也缺失：assets/images/{shot_id}.png")
            else:
                if image is None:
                    missing.append(f"缺少图片：assets/images/{shot_id}.png（也支持 jpg/jpeg/webp）")
                else:
                    visual_ready = True
                    visual_label = image.name
            if voice is None:
                missing.append(f"缺少分镜语音轨道：assets/voice/{shot_id}.wav（包含旁白/对白；也支持 mp3/m4a/aac/flac/ogg）")
            event_count = len(events_by_shot.get(shot_id, []))
            if visual_ready and voice:
                duration = probe_duration(voice, ffprobe) if ffprobe else None
                ready += 1
                suffix = f"，语音 {duration:.2f}s" if duration is not None else ""
                print(f"[OK] {shot_id}: {visual_label} + {voice.name}（{event_count} 个语音事件）{suffix}")

        video = config.get("video", {})
        width, height = int(video.get("width", 1080)), int(video.get("height", 1920))
        if width <= 0 or height <= 0 or width % 2 or height % 2:
            raise ProjectError("video.width 和 video.height 必须为正偶数")
        if video.get("fit_mode", "contain") not in ("contain", "cover"):
            raise ProjectError("video.fit_mode 只能是 contain 或 cover")

        transitions = config.get("transitions", {})
        if not isinstance(transitions, dict):
            raise ProjectError("transitions 必须是 JSON 对象")
        default_transition = str(transitions.get("default_type", "dissolve")).lower()
        if default_transition not in TRANSITIONS:
            raise ProjectError(f"transitions.default_type 不支持：{default_transition}")
        default_transition_duration = float(transitions.get("default_duration_sec", 0.55))
        if not 0.05 <= default_transition_duration <= 5.0:
            raise ProjectError("transitions.default_duration_sec 必须在 0.05 到 5 秒之间")
        by_shot = transitions.get("by_shot", {})
        if not isinstance(by_shot, dict):
            raise ProjectError("transitions.by_shot 必须是对象")
        for shot_id, setting in by_shot.items():
            if shot_id not in seen:
                raise ProjectError(f"transitions.by_shot 引用了不存在的分镜：{shot_id}")
            if isinstance(setting, dict):
                transition_type = str(setting.get("type", default_transition)).lower()
                duration = float(setting.get("duration_sec", default_transition_duration))
                if not 0.05 <= duration <= 5.0:
                    raise ProjectError(f"分镜 {shot_id} 的转场时长必须在 0.05 到 5 秒之间")
            else:
                transition_type = str(setting).lower()
            if transition_type not in TRANSITIONS:
                raise ProjectError(f"分镜 {shot_id} 的转场类型不支持：{transition_type}")

        subtitles = config.get("subtitles", {})
        if not isinstance(subtitles, dict):
            raise ProjectError("subtitles 必须是 JSON 对象")
        subtitles_enabled = bool(subtitles.get("enabled", True))
        burn_in = bool(subtitles.get("burn_in", True))
        if burn_in and not subtitles_enabled:
            raise ProjectError("subtitles.burn_in=true 时，subtitles.enabled 也必须为 true")
        max_chars = int(subtitles.get("max_chars_per_line", 16))
        if not 6 <= max_chars <= 40:
            raise ProjectError("subtitles.max_chars_per_line 必须在 6 到 40 之间")

        audio = config.get("audio", {})
        bg = audio.get("background_music")
        if bg:
            bg_path = project_dir / str(bg.get("file", ""))
            if not bg_path.is_file():
                missing.append(f"背景音乐文件不存在：{bg_path}")
        effects = audio.get("sound_effects", [])
        if not isinstance(effects, list):
            raise ProjectError("audio.sound_effects 必须是数组")
        for effect in effects:
            if not isinstance(effect, dict):
                raise ProjectError("每个 sound_effects 项必须是对象")
            if effect.get("shot_id") not in seen:
                raise ProjectError(f"音效引用了不存在的 shot_id：{effect.get('shot_id')}")
            effect_path = project_dir / str(effect.get("file", ""))
            if not effect_path.is_file():
                missing.append(f"音效文件不存在：{effect_path}")

        if missing:
            print("\n尚未准备好的素材：")
            for item in missing:
                print(f"- {item}")
            print(f"\n已具备完整素材的分镜：{ready}/{len(shots)}")
            return 1

        if not args.skip_tools:
            ffmpeg = require_tool("ffmpeg")
            result = subprocess.run(
                [ffmpeg, "-hide_banner", "-filters"],
                text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            )
            filter_text = result.stdout or ""
            required_filters = ["xfade"]
            if burn_in:
                required_filters.append("subtitles")
            available_filters = {
                parts[1] for line in filter_text.splitlines()
                if len(parts := line.split()) >= 3
            }
            absent = [name for name in required_filters if name not in available_filters]
            if absent:
                raise ProjectError(
                    f"当前 FFmpeg 缺少滤镜：{', '.join(absent)}。请安装包含 libass 的 FFmpeg，"
                    "并检查 xfade/subtitles 滤镜。OpenCV 运镜不再依赖 zoompan。"
                )
        print(f"\n检查通过：{len(shots)} 个分镜，视频画布 {width}x{height}。")
        print(f"转场默认值：{default_transition}，镜头运动默认值：{default_motion}，字幕烧录：{burn_in}")
        print(f"AI 视频素材：{video_ready} 个，视频模型无音频；旁白/对白由本地 YoVoice TTS 生成")
        return 0
    except (ProjectError, ValueError, TypeError, KeyError) as exc:
        print(f"错误：{exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
