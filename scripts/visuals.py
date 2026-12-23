"""Manual, serial production of Python picture-book shots."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import wave
from datetime import datetime
from pathlib import Path

import render
import threejs_backend
from common import ProjectError, get_project_files, load_json, require_tool
from subtitle_builder import build_srt
from validate import validate_story_continuity
from visual_tasks import (
    build_task,
    check_media,
    check_story,
    check_timing,
    timing_record,
)
from voice_events import flatten_voice_events
from voice_timeline import read_voice_timeline


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", dir=path.parent, delete=False, encoding="utf8"
    ) as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    Path(f.name).replace(path)


def snapshot(root, sid):
    dest = root / "history" / sid / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    three = load_json(root / "story.json").get("visual_plan", {}).get("video_backend") == "threejs"
    extra = threejs_backend.references(root, sid) if three else []
    for rel in (
        *extra,
        "animation/shared",
        f"animation/shots/{sid}",
        "animation/requirements.txt",
        f"assets/images/{sid}.png",
        f"assets/videos/{sid}.mp4",
        f"assets/voice/{sid}.wav",
        f"build/previews/{sid}.mp4",
        f"build/visual_tasks/{sid}.json",
        "story.json",
        "animation/sfx",
    ):
        src = root / rel
        if src.exists():
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            if src.is_dir():
                shutil.copytree(
                    src, target, ignore=shutil.ignore_patterns("__pycache__")
                )
            else:
                shutil.copy2(src, target)
    cfg = load_json(root / "render_config.json")
    save(
        dest / "sound_effects.json",
        [
            e
            for e in cfg.get("audio", {}).get("sound_effects", [])
            if e["shot_id"] == sid
        ],
    )
    print("已备份", dest)


def merge_effects(root, config, task, manifest):
    sid = task["shot"]["id"]
    audio = config.setdefault("audio", {})
    effects = [
        e
        for e in audio.get("sound_effects", [])
        if not (e.get("shot_id") == sid and e.get("source") == "codex")
    ]
    for item in manifest["sound_effects"]:
        path = (root / item["file"]).resolve()
        if (
            not path.is_relative_to(root / "assets/sfx")
            or path.suffix.lower() != ".wav"
        ):
            raise ProjectError("自动音效必须位于 assets/sfx/ 下")
        with wave.open(str(path)) as wav:
            if not wav.getnframes():
                raise ProjectError(f"空音效 {path}")
        offset = float(item["offset_sec"])
        if not 0 <= offset < task["duration_sec"]:
            raise ProjectError(f"{sid} 音效越界")
        volume = render.valid_volume(item.get("volume", 0.3), "volume")
        effects.append(
            {
                "shot_id": sid,
                "source": "codex",
                "file": str(path.relative_to(root)),
                "volume": volume,
                "offset_sec": offset,
            }
        )
    audio["sound_effects"] = effects


def produce(root, task, task_path, tmp, config):
    sid = task["shot"]["id"]
    three = task.get("video_backend") == "threejs"
    entry = root / "animation/shots" / sid / ("shot.json" if three else "render.py")
    if not entry.is_file():
        raise ProjectError(f"请先由 Codex 编写 {entry}")
    dest = root / task["output"]
    if dest.exists():
        snapshot(root, sid)
    staged = tmp / dest.name
    if three:
        threejs_backend.render_shot(root, task, entry, staged, save)
    else:
        env = os.environ.copy()
        env["PYTHONPATH"] = os.pathsep.join(
            [str(Path(__file__).resolve().parent), str(root / "animation")]
        )
        subprocess.run(
            [sys.executable, str(entry), "--task", str(task_path), "--output", str(staged)],
            check=True,
            env=env,
            cwd=root,
        )
    check_media(staged, task)
    manifest = tmp / "effects.json"
    if manifest.exists():
        import copy

        original = copy.deepcopy(config)
        merge_effects(root, config, task, load_json(manifest))
        if load_json(root / "render_config.json") != original:
            raise ProjectError("渲染期间配置已修改，已保留人工修改，请重试")
        if original != config:
            if not dest.exists():
                snapshot(root, sid)
            save(root / "render_config.json", config)
    dest.parent.mkdir(parents=True, exist_ok=True)
    staged.replace(dest)
    save(entry.parent / "rendered_timing.json", timing_record(task))
    print("已生成", dest)


def preview(root, task, config, timeline, tmp):
    shot = task["shot"]
    sid = shot["id"]
    visual = root / task["output"]
    check_timing(root, task)
    check_media(visual, task)
    ff = require_tool("ffmpeg")
    video = render.select_encoder(ff, config["video"])
    w, h, fps = task["width"], task["height"], task["fps"]
    duration = task["duration_sec"]
    if shot["visual_mode"] == "image":
        animation = config.get("animation", {})
        motion, zoom = render.get_motion_for_shot(shot, animation)
        clip = tmp / "motion.mp4"
        render.render_one_shot_visual(
            ff, sid, visual, clip, duration, video, motion, zoom, animation
        )
        visual = clip
    starts = {sid: 0.0}
    style = dict(config.get("subtitles", {}), play_res_x=w, play_res_y=h)
    text = build_srt([shot], starts, style, timeline)
    sub = tmp / "sub.srt"
    sub.write_text(text, encoding="utf-8-sig")
    render.render_video_timeline(
        ff,
        [visual],
        [],
        [duration],
        w,
        h,
        fps,
        tmp / "video.mp4",
        sub if text.strip() else None,
        style,
        video,
    )
    audio = dict(config.get("audio", {}), background_music=None)
    audio["sound_effects"] = [
        s for s in audio.get("sound_effects", []) if s["shot_id"] == sid
    ]
    render.render_audio_mix(
        ff,
        [Path(task["voice"])],
        [task["voice_duration_sec"]],
        [sid],
        starts,
        root,
        audio,
        duration,
        config.get("timing", {}),
        tmp / "mix.m4a",
    )
    render.mux_video_audio(
        ff, tmp / "video.mp4", tmp / "mix.m4a", tmp / "preview.mp4", duration
    )
    dest = root / "build/previews" / f"{sid}.mp4"
    dest.parent.mkdir(parents=True, exist_ok=True)
    (tmp / "preview.mp4").replace(dest)
    print("预览", dest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("action", choices=["prepare", "backup", "render", "preview"])
    select = parser.add_mutually_exclusive_group(required=True)
    select.add_argument("--shot")
    select.add_argument("--all", action="store_true")
    args = parser.parse_args()
    root = args.project.resolve()
    story, config = get_project_files(root)
    check_story(story)
    shots = story["shots"]
    indices = [i for i, s in enumerate(shots) if args.all or s["id"] == args.shot]
    if not indices:
        raise ProjectError("找不到指定分镜")
    if args.action == "backup":
        for i in indices:
            snapshot(root, shots[i]["id"])
        return
    flatten_voice_events(story)
    validate_story_continuity(story, shots)
    timeline = read_voice_timeline(root / "build/voice_timeline.json")
    tasks = [build_task(root, story, config, i, timeline) for i in indices]
    for task in tasks:
        sid = task["shot"]["id"]
        path = root / "build/visual_tasks" / f"{sid}.json"
        if args.action == "prepare":
            save(path, task)
            print(path, task["frames"], "帧")
            continue
        with tempfile.TemporaryDirectory(dir=root / "build") as folder:
            tmp = Path(folder)
            if args.action == "render":
                if args.all and (root / task["output"]).exists():
                    check_timing(root, task)
                    check_media(root / task["output"], task)
                    print("已有素材，跳过", sid)
                    continue
                save(tmp / "task.json", task)
                produce(root, task, tmp / "task.json", tmp, config)
                save(path, task)
            else:
                preview(root, task, config, timeline, tmp)


if __name__ == "__main__":
    try:
        main()
    except (
        subprocess.CalledProcessError,
        ProjectError,
        OSError,
        ValueError,
        TypeError,
        KeyError,
        wave.Error,
        EOFError,
    ) as exc:
        sys.exit(f"错误：{exc}")
