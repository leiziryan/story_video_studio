"""Local Python shot contracts. No calls to generators or external services."""

import json
import math
import re
import subprocess
from fractions import Fraction

from common import ProjectError, find_voice, load_json, probe_duration, require_tool
from render import get_transition_for_shot, shot_duration, valid_number
from voice_timeline import matched_events, read_voice_timeline, voice_signature


def check_story(story):
    plan = story.get("visual_plan", {})
    if (story.get("schema_version") != "3.1" or plan.get("video_backend") != "threejs"
            or plan.get("strategy") != "full_animation" or "max_video_shots" in plan):
        raise ProjectError("需要 3.1 全动画故事，使用 threejs + full_animation，省略动画配额")
    shots = story["shots"]
    ids = [s["id"] for s in shots]
    if (
        not ids
        or len(set(ids)) != len(ids)
        or not all(re.fullmatch(r"[\w-]+", i) for i in ids)
    ):
        raise ProjectError("分镜 ID 无效或重复")
    for s in shots:
        state = s.get("continuity", {})
        if (s.get("visual_mode") != "video" or "frame_state" in state
                or not all(isinstance(state.get(k), dict) for k in ("start_state", "end_state"))
                or s.get("animation", {}).get("motion_level") not in
                ("ambient", "subtle", "action", "performance", "custom")):
            raise ProjectError(f"{s['id']} 全动画需要 video、运动等级及起止状态")
        a = s.get("animation", {})
        if not a.get("action", "").strip() or s.get("camera_motion") != "none":
            raise ProjectError(
                f"{s['id']} 需要 animation.action 和 camera_motion=none"
            )
        events = {e["id"] for e in s["voice_events"]}
        for beat in a.get("beats", []):
            if (
                beat.get("event_id") not in events
                or not beat.get("action", "").strip()
            ):
                raise ProjectError(f"{s['id']} 动作引用了无效台词或缺少动作")


def build_task(root, story, config, index, timeline):
    shots = story["shots"]
    shot = shots[index]
    sid = shot["id"]
    voice = find_voice(root, sid)
    entry = timeline.get(sid, {})
    stale = ProjectError(
        f"{sid} 配音或时间线缺失、过期，请重新运行 generate_tts.py --shot {sid}"
    )
    if not voice or not entry or entry.get("voice_signature") != voice_signature(shot):
        raise stale
    cues = matched_events(shot, timeline)
    seconds = probe_duration(voice, require_tool("ffprobe"))
    if abs(seconds - entry["duration_sec"]) > 0.002 or len(cues) != len(
        entry["events"]
    ):
        raise stale
    last = 0
    for cue in cues:
        if not last <= cue["start_sec"] < cue["end_sec"] <= seconds + 0.002:
            raise stale
        last = cue["end_sec"]
    following = shots[index + 1] if index + 1 < len(shots) else None
    outgoing = (
        get_transition_for_shot(following, config.get("transitions", {}))[1]
        if following
        else 0
    )
    tail = valid_number(
        config.get("timing", {}).get("tail_padding_sec", 0.8),
        "tail_padding_sec",
        0.001,
        30,
    )
    duration = shot_duration(seconds, tail, outgoing)
    video = config.get("video", {})
    w, h, fps = (
        video.get(k, d) for k, d in (("width", 1024), ("height", 1344), ("fps", 24))
    )
    if w % 2 or h % 2 or min(w, h) <= 0 or not 1 <= fps <= 120:
        raise ProjectError("画幅或帧率无效")
    output = f"assets/videos/{sid}.mp4"
    return {
        "video_backend": "threejs",
        "project": str(root),
        "shot": shot,
        "characters": story.get("characters", []),
        "scene": next(
            (s for s in story.get("scenes", []) if s["id"] == shot.get("scene_id")),
            None,
        ),
        "style": story.get("style_guide"),
        "continuity_bible": story.get("continuity_bible"),
        "previous_end": shots[index - 1].get("continuity") if index else None,
        "next_intent": following.get("visual_description") if following else None,
        "voice": str(voice),
        "voice_timeline": cues,
        "voice_duration_sec": seconds,
        "duration_sec": duration,
        "outgoing_sec": outgoing,
        "frames": math.ceil(duration * fps - 1e-8),
        "width": w,
        "height": h,
        "fps": fps,
        "lip_sync": "off",
        "output": output,
    }


def timing_record(task):
    return {
        "video_backend": "threejs",
        "events": [
            [e["id"], e["start_sec"], e["end_sec"]] for e in task["voice_timeline"]
        ],
        "signature": voice_signature(task["shot"]),
        "duration": task["duration_sec"],
    }


def check_timing(root, task):
    sid = task["shot"]["id"]
    record = root / "animation/shots" / sid / "rendered_timing.json"
    if (
        not record.exists() or load_json(record) != timing_record(task)
    ):
        raise ProjectError(
            f"{sid} 动画与当前配音节奏不匹配，请使用 render --shot {sid}"
        )


def check_media(path, task):
    result = subprocess.run(
        [
            require_tool("ffprobe"),
            "-v",
            "error",
            "-show_streams",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        check=False,
        text=True,
    )
    if result.returncode:
        raise ProjectError(f"不可读取素材 {path}")
    streams = json.loads(result.stdout)["streams"]
    if len(streams) != 1 or streams[0]["codec_type"] != "video":
        raise ProjectError(f"{path} 必须为单视频流且无声")
    v = streams[0]
    if (v["width"], v["height"]) != (task["width"], task["height"]):
        raise ProjectError(f"{path} 尺寸不匹配")
    if (
        v["codec_name"] != "h264"
        or v.get("nb_frames") != str(task["frames"])
        or Fraction(v["avg_frame_rate"]) != task["fps"]
        or abs(float(v["duration"]) - task["frames"] / task["fps"]) > 0.002
    ):
        raise ProjectError(
            f"{path} 需要 H.264，{task['fps']} fps，{task['frames']} 帧，请重渲染"
        )


def preflight(root, story, config):
    check_story(story)
    timeline = read_voice_timeline(root / "build/voice_timeline.json")
    for i in range(len(story["shots"])):
        task = build_task(root, story, config, i, timeline)
        check_timing(root, task)
        check_media(root / task["output"], task)
