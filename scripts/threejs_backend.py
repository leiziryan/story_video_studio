"""Bridge the local visual task to the offline Three.js engine."""
import re
import shutil
import subprocess
from pathlib import Path

from common import ProjectError, load_json, require_tool

ENGINE = Path(__file__).resolve().parents[1] / "animation_engine/engine/render.mjs"


def job_for(task, shot, options):
    story_shot = task["shot"]
    sid = story_shot["id"]
    if (shot["id"], shot["scene"]["id"], shot["mode"]) != (
        sid, story_shot["scene_id"], "video"
    ):
        raise ProjectError(f"{sid} 分镜配置与故事不匹配")
    allowed = {"moves", "cameraMove", "lookAt", "follow", "bindings", "tracks",
               "warmup", "hold", "freeze", "actions"}
    if not isinstance(options, dict) or set(options) - allowed:
        raise ProjectError(f"{sid} motion.json 字段无效")
    return {
        **options, "width": task["width"], "height": task["height"], "shot": shot,
        "task": {
            "id": sid, "scene_id": story_shot["scene_id"], "mode": "video",
            "fps": task["fps"], "frames": task["frames"],
            "events": [{k: e[k] for k in ("id", "start_sec", "end_sec")}
                       for e in task["voice_timeline"]],
        },
    }


def render_shot(root, task, entry, staged, save):
    folder = entry.parent
    motion = folder / "motion.json"
    job = job_for(task, load_json(entry), load_json(motion) if motion.exists() else {})
    path = staged.parent / "job.json"
    save(path, job)
    command = [require_tool("node"), str(ENGINE), str(root), str(path), str(staged)]
    hook = folder / "hook.ts"
    if hook.is_file():
        command.append(str(hook))
    subprocess.run(command, cwd=root, check=True)
    effects = folder / "effects.json"
    if effects.is_file():
        shutil.copyfile(effects, staged.parent / "effects.json")


def references(root, sid):
    """Only copy versions used by this shot, including external layer PNGs."""
    entry = root / "animation/shots" / sid / "shot.json"
    if not entry.is_file():
        return []
    shot = load_json(entry)
    paths = set()
    for kind, ref in [("scenes", shot["scene"])] + [
        ("characters", a["character"]) for a in shot["actors"]
    ]:
        if not re.fullmatch(r"[\w-]+", ref["id"]) or type(ref["version"]) is not int or ref["version"] < 1:
            raise ProjectError(f"{sid} 资产引用无效")
        key = f"{kind}/{ref['id']}/{ref['version']}"
        paths.update(["animation/" + key, "assets/" + key])
        scene = root / "animation" / key / "scene.json"
        if kind == "scenes" and scene.is_file():
            for layer in load_json(scene)["layers"]:
                file = (root / layer["file"]).resolve()
                if file.suffix.lower() != ".png" or not file.is_relative_to(root):
                    raise ProjectError(f"{sid} 场景贴图路径无效")
                rel = file.relative_to(root).as_posix()
                if not any(rel.startswith(p + "/") for p in paths):
                    paths.add(rel)
    return sorted(paths)
