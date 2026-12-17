"""Single-user loopback workbench. Run with python -m web.backend.main."""

import asyncio
import hashlib
import math
import subprocess
import json
import os
import re
import signal
import sys
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from jsonschema import Draft7Validator
from starlette.middleware.trustedhost import TrustedHostMiddleware

ROOT = Path(__file__).resolve().parents[2]
PROJECTS = ROOT / "projects"
HISTORY = ROOT / ".workbench"
sys.path.insert(0, str(ROOT / "scripts"))
from common import ProjectError, find_image, find_voice, probe_duration, require_tool
from render import get_transition_for_shot
from voice_timeline import read_voice_timeline, matched_events
from validate import validate_story_continuity
from generate_video import build_prompt, validate_video_shot_budget
from generate_tts import resolve_event_tts_config
from voice_events import flatten_voice_events

ACTIONS = {
    "prepare": ["prepare_tts"],
    "tts-plan": ["generate_tts", "--all", "--dry-run"],
    "tts": ["generate_tts", "--all"],
    "video-plan": ["generate_video", "--all", "--dry-run"],
    "video": ["generate_video", "--all"],
    "validate": ["validate"],
    "render": ["render"],
}
FILES = {"story": "story.json", "config": "render_config.json"}
MEDIA = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".mp4",
    ".wav",
    ".mp3",
    ".aac",
    ".ogg",
    ".m4a",
    ".flac",
    ".srt",
    ".ass",
}
active = None
jobs = {}


@asynccontextmanager
async def lifespan(app):
    yield
    if active and not active.done():
        active.cancel()
        await asyncio.gather(active, return_exceptions=True)


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


@app.middleware("http")
async def local_only(request: Request, call_next):
    origin = request.headers.get("origin")
    if (origin and origin != str(request.base_url).rstrip("/")) or (
        request.method not in ("GET", "HEAD")
        and request.headers.get("x-studio") != "local"
    ):
        return JSONResponse({"detail": "仅允许本机工作台请求"}, 403)
    response = await call_next(request)
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "no-store"
    return response


def read(path):
    try:
        return json.loads(path.read_text("utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise HTTPException(422, f"{path.name}: {exc}") from exc


def project(name):
    path = PROJECTS / name
    if not re.fullmatch(r"[\w-][\w .-]{0,99}", name) or path.is_symlink():
        raise HTTPException(400, "项目名只能含文字、数字、空格、点、下划线或连字符")
    if any((path / file).is_symlink() for file in FILES.values()):
        raise HTTPException(400, "不能通过符号链接修改项目")
    return path


def inside(root, value):
    if not isinstance(value, str) or not value or Path(value).is_absolute():
        raise ValueError("请使用项目内相对路径")
    full = (root / value).resolve()
    if not full.is_relative_to(root.resolve()) or full == root.resolve():
        raise ValueError(f"路径超出目录：{value}")
    return full


def revision(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def load(path):
    return {key: read(path / filename) for key, filename in FILES.items()}


def schemas():
    story = read(ROOT / "schemas/story.schema.json")
    config = read(ROOT / "schemas/render_config.schema.json")
    controls = story["properties"]["shots"]["items"]["properties"]["voice_events"][
        "items"
    ]["properties"]
    config["properties"]["tts"]["properties"]["defaults"]["properties"].update(
        {k: controls[k] for k in ("emotion_weight", "speed")}
    )
    return {
        "story": story,
        "config": config,
        "ui": read(ROOT / "schemas/ui.schema.json"),
    }


@app.get("/api/meta")
def meta():
    return {
        "projects": sorted(
            p.name
            for p in PROJECTS.iterdir()
            if p.is_dir()
            and not p.is_symlink()
            and all((p / f).is_file() for f in FILES.values())
        ),
        "schemas": schemas(),
        "template": {
            "story": read(ROOT / "configs/story.template.json"),
            "config": read(ROOT / "configs/render_config.default.json"),
        },
        "prompt": (ROOT / "prompts/story_generation_prompt.md").read_text(),
    }


def errors(data):
    result = []
    definitions = schemas()
    for key in FILES:
        schema = definitions[key]
        for e in Draft7Validator(schema).iter_errors(data.get(key)):
            result.append(f"{key}{e.json_path[1:]} · {e.message[:180]}")
    if result:
        return result
    s, c = data["story"], data["config"]
    try:
        shots = s["shots"]
        validate_story_continuity(s, shots)
        events = flatten_voice_events(s)
        for event in events:
            voice, serve = resolve_event_tts_config(c["tts"], event)
            if not voice.get("reference") and not (
                c["tts"].get("backend") == "serve" and serve.get("voice_id")
            ):
                raise ValueError(f"{event['speaker_id']} 缺少参考音频或服务音色 ID")
        chars = {x["id"] for x in s.get("characters", [])}
        if len(chars) != len(s.get("characters", [])):
            result.append("角色 ID 重复")
        for v in s.get("voice_cast", []):
            if v["type"] == "character" and v.get("character_id") not in chars:
                result.append(f"{v['id']} 未关联有效角色")
        for shot in shots:
            if shot.get("visual_mode") == "video" and s.get("visual_plan", {}).get("video_backend") != "spritekit":
                build_prompt(shot)
            for state in ("start_state", "end_state", "frame_state"):
                for actor in (
                    shot.get("continuity", {}).get(state, {}).get("characters", [])
                ):
                    if actor.get("character_id") not in chars:
                        result.append(f"{shot['id']} 引用了未知角色")
        videos = [x for x in shots if x.get("visual_mode") == "video"]
        plan = s.get("visual_plan", {})
        video_cfg = c.get("video_generation", {})
        if videos and plan.get("video_backend") != "spritekit":
            if not video_cfg.get("enabled", True):
                result.append("请先启用图生视频")
            if len(videos) > int(
                len(shots)
                * plan.get("max_video_ratio", video_cfg.get("max_video_ratio", 0.3))
            ):
                result.append("视频镜头超过项目比例限制（向下取整）")
            validate_video_shot_budget(
                shots, c.get("video_generation", {}), s.get("visual_plan", {})
            )
        sub = c.get("subtitles", {})
        if sub.get("burn_in") and not sub.get("enabled", True):
            result.append("烧录前请先启用字幕")
        check_paths(c)
    except (ProjectError, ValueError, TypeError, AttributeError, KeyError) as exc:
        result.append(str(exc))
    return result


def check_paths(c):
    t = c["tts"]
    v = c.get("video_generation", {})
    if t.get("cli_path", "yovoice") != "yovoice":
        raise ValueError("本地工作台仅从 PATH 调用 yovoice")
    if (
        v.get("api_key_env", "DASHSCOPE_API_KEY") != "DASHSCOPE_API_KEY"
        or v.get("workspace_id_env", "DASHSCOPE_WORKSPACE_ID")
        != "DASHSCOPE_WORKSPACE_ID"
        or t.get("serve", {}).get("token_env", "YOVOICE_API_TOKEN")
        != "YOVOICE_API_TOKEN"
    ):
        raise ValueError("工作台仅支持默认凭据环境变量")
    if v.get("base_url") or not re.fullmatch(
        r"http://(localhost|127\.0\.0\.1):\d+",
        t.get("serve", {}).get("base_url", "http://127.0.0.1:8080"),
    ):
        raise ValueError("工作台仅支持本机 YoVoice 和默认 Wan 服务地址")
    for value, suffix in [
        (c.get("output", "build/final.mp4"), ".mp4"),
        (c.get("subtitles", {}).get("output_srt", "build/subtitles.srt"), ".srt"),
        (v.get("state_file", "build/wan_video_jobs.json"), ".json"),
    ]:
        if (
            not isinstance(value, str)
            or not value.startswith("build/")
            or ".." in Path(value).parts
            or not value.endswith(suffix)
        ):
            raise ValueError(f"输出应位于 build/ 并以 {suffix} 结尾")
    for key, default in [
        ("output_dir", "assets/voice"),
        ("event_output_dir", "assets/voice_events"),
        ("text_dir", "build/tts_text"),
    ]:
        if t.get(key, default) != default:
            raise ValueError(f"工作台要求 {key} 为 {default}")
    for voice in t.get("voices", {}).values():
        ref = voice.get("reference")
        if ref and (not ref.startswith("assets/") or ".." in Path(ref).parts):
            raise ValueError("参考音频请放在项目的 assets 下")


@app.post("/api/check")
def check(data: dict):
    return errors(data)


def inventory(path):
    return sorted(
        p.relative_to(path).as_posix()
        for folder in ("assets", "build")
        for p in (path / folder).rglob("*")
        if p.is_file()
        and p.resolve().is_relative_to(path.resolve())
        and p.stat().st_size
        and (
            p.suffix.lower() in MEDIA
            or p.name in {"tts_manifest.json", "voice_timeline.json"}
        )
    )


@app.get("/api/project/{name}")
def open_project(name: str):
    path = project(name)
    data = load(path)
    return {
        "data": data,
        "revision": revision(data),
        "files": inventory(path),
        "versions": sorted(
            (p.stem for p in (HISTORY / name).glob("*.json")), reverse=True
        ),
        "running": next(
            (k for k, v in jobs.items() if v["name"] == name and v["code"] is None),
            None,
        ),
    }


@app.get("/api/version/{name}/{stamp}")
def version(name: str, stamp: int):
    project(name)
    return read(HISTORY / name / f"{stamp}.json")


def write(path, obj):
    with tempfile.NamedTemporaryFile(
        "w", dir=path.parent, delete=False, encoding="utf8"
    ) as tmp:
        json.dump(obj, tmp, indent=2, ensure_ascii=False, allow_nan=False)
        tmp.write("\n")
    os.replace(tmp.name, path)


def idle():
    if active and not active.done():
        raise HTTPException(409, "正在运行任务，请完成后重试")


@app.put("/api/project/{name}")
async def save(name: str, payload: dict):
    idle()
    path = project(name)
    data = payload.get("data", {})
    if not isinstance(data, dict) or set(data) != set(FILES):
        raise HTTPException(422, "请同时提供 story 和 config")
    problems = errors(data)
    if problems:
        raise HTTPException(422, "；".join(problems[:5]))
    old = None
    if path.exists():
        if any(p.is_symlink() for p in path.rglob("*")):
            raise HTTPException(400, "工作台不写入含符号链接的项目")
        if not payload.get("revision"):
            raise HTTPException(409, "同名项目已存在")
        old = load(path)
        if revision(old) != payload["revision"]:
            raise HTTPException(409, "磁盘文件已变化，请刷新项目，避免覆盖")
        backup = HISTORY / name
        backup.mkdir(parents=True, exist_ok=True)
        write(backup / f"{time.time_ns()}.json", old)
    for folder in [
        "assets/images",
        "assets/videos",
        "assets/reference",
        "assets/voice",
        "assets/voice_events",
        "build",
    ]:
        (path / folder).mkdir(parents=True, exist_ok=True)
    try:
        for key, file in FILES.items():
            write(path / file, data[key])
    except OSError:
        if old:
            for key, file in FILES.items():
                write(path / file, old[key])
        raise
    return open_project(name)


def video_context(name, shot_id, rev):
    idle()
    path = project(name)
    data = load(path)
    if revision(data) != rev:
        raise HTTPException(409, "请重新加载项目")
    if not re.fullmatch(r"[\w-]+", shot_id) or any(p.is_symlink() for p in path.rglob("*")):
        raise HTTPException(400, "镜头 ID 无效或项目包含符号链接")
    for index, shot in enumerate(data["story"]["shots"]):
        if shot["id"] == shot_id and shot.get("visual_mode") == "video":
            return path, data, index
    raise HTTPException(404, "未找到视频分镜")


@app.get("/api/animation/{name}/{shot_id}")
def animation_task(name: str, shot_id: str, rev: str):
    path, data, i = video_context(name, shot_id, rev)
    story, config = data["story"], data["config"]
    shots = story["shots"]
    shot = shots[i]
    video = config["video"]
    voice, image = find_voice(path, shot_id), find_image(path, shot_id)
    try:
        outgoing = (get_transition_for_shot(shots[i + 1], config.get("transitions", {}))[1]
                    if i + 1 < len(shots) else 0)
        tail = float(config.get("timing", {}).get("tail_padding_sec", 0.8))
        duration = (probe_duration(voice, require_tool("ffprobe")) + max(tail, outgoing)
                    if voice else shot["video_duration_sec"])
        timeline = read_voice_timeline(path / "build/voice_timeline.json") if voice else {}
        cues = matched_events(shot, timeline) if shot_id in timeline else []
    except (ProjectError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc
    return {
        "project": str(path), "shot": shot,
        "scene": next((x for x in story.get("scenes", []) if x["id"] == shot.get("scene_id")), None),
        "characters": story.get("characters", []), "style": story.get("style_guide"),
        "continuity_bible": story.get("continuity_bible"),
        "previous_end": shots[i-1].get("continuity") if i else None,
        "next_intent": shots[i+1].get("visual_description") if i+1 < len(shots) else None,
        "keyframe": str(image) if image else None, "voice": str(voice) if voice else None,
        "voice_timeline": cues, "duration_sec": round(duration, 6),
        "duration_source": "配音与留白" if voice else "预计时长，未生成配音",
        "width": video["width"], "height": video["height"], "fps": video["fps"],
        "frames": math.ceil(duration * video["fps"] - 1e-8),
        "output": f"build/animation/{shot_id}/{shot_id}.mp4",
    }


def inspect_clip(file):
    try:
        result = subprocess.run([
            require_tool("ffprobe"), "-v", "error", "-protocol_whitelist", "file",
            "-f", "mov", "-select_streams", "V:0", "-show_entries",
            "stream=codec_name,duration,width,height:format_tags=major_brand",
            "-of", "json", str(file),
        ], capture_output=True, timeout=15, check=True)
        info = json.loads(result.stdout)
        stream = info["streams"][0]
        duration = float(stream["duration"])
        if (not info["format"]["tags"]["major_brand"].strip().startswith(("iso", "mp4", "avc", "M4V"))
                or not stream.get("codec_name") or not math.isfinite(duration)
                or duration <= 0 or min(stream["width"], stream["height"]) <= 0):
            raise ValueError
        return stream
    except (subprocess.SubprocessError, ValueError, KeyError, IndexError, ProjectError) as exc:
        raise HTTPException(422, "无法识别有效的 MP4 视频轨，请检查文件及 ffprobe") from exc


@app.put("/api/animation/{name}/{shot_id}")
async def import_clip(name: str, shot_id: str, rev: str, request: Request, replace: bool = False):
    path, _, _ = video_context(name, shot_id, rev)
    folder = path / "assets/videos"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{shot_id}.mp4"
    original = target.stat() if target.exists() else None
    if original and not replace:
        raise HTTPException(409, "已存在视频，请刷新并确认替换")
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as tmp:
        temp = Path(tmp.name)
    try:
        with temp.open("wb") as out:
            async for chunk in request.stream():
                if out.tell() + len(chunk) > 512 * 1024**2:
                    raise HTTPException(413, "单镜文件超过 512 MiB")
                out.write(chunk)
        info = await asyncio.to_thread(inspect_clip, temp)
        video_context(name, shot_id, rev)
        if original != (target.stat() if target.exists() else None):
            raise HTTPException(409, "视频已变化，请刷新后重试")
        if original:
            backup = HISTORY / name / "videos"
            backup.mkdir(parents=True, exist_ok=True)
            os.link(target, backup / f"{shot_id}-{time.time_ns()}.mp4")
        os.replace(temp, target)
        return info
    finally:
        temp.unlink(missing_ok=True)


@app.get("/api/media/{name}/{file:path}")
def media(name: str, file: str):
    path = project(name)
    if file not in inventory(path) or Path(file).suffix.lower() not in MEDIA:
        raise HTTPException(404)
    return FileResponse(inside(path, file))


async def execute(job, path, action):
    proc = None
    try:
        script, *args = ACTIONS[action]
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-u",
            str(ROOT / "scripts" / (script + ".py")),
            str(path),
            *args,
            cwd=ROOT,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            start_new_session=True,
            limit=2**20,
        )
        async for line in proc.stdout:
            job["log"].append(line.decode(errors="replace").rstrip()[:3000])
        job["code"] = await proc.wait()
    except (Exception, asyncio.CancelledError) as exc:
        if proc and proc.returncode is None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            await proc.wait()
        job["log"].append(str(exc) or "任务已停止")
        job["code"] = -1


@app.post("/api/run/{name}/{action}")
async def start(name: str, action: str, payload: dict):
    global active
    idle()
    if action not in ACTIONS:
        raise HTTPException(404)
    path = project(name)
    data = load(path)
    if revision(data) != payload.get("revision"):
        raise HTTPException(409, "请先重新加载已保存的项目")
    if action == "video" and payload.get("confirm") is not True:
        raise HTTPException(400, "请确认付费视频生成")
    if action in ("video", "video-plan") and data["story"].get("visual_plan", {}).get("video_backend") == "spritekit":
        raise HTTPException(409, "SpriteKit 模式请手动导入分镜视频")
    if any(p.is_symlink() for p in path.rglob("*")):
        raise HTTPException(400, "任务项目中不支持符号链接")
    problems = errors(data)
    if problems:
        raise HTTPException(422, "；".join(problems[:4]))
    key = str(time.time_ns())
    if len(jobs) >= 10:
        jobs.pop(next(iter(jobs)))
    jobs[key] = {"name": name, "log": [action], "code": None}
    active = asyncio.create_task(execute(jobs[key], path, action))
    return key


@app.get("/api/log/{key}")
async def logs(key: str):
    if key not in jobs:
        raise HTTPException(404)
    job = jobs[key]

    async def stream():
        cursor = 0
        while True:
            lines = job["log"][cursor:]
            cursor += len(lines)
            code = job["code"]
            if lines or code is not None:
                yield "data: " + json.dumps(dict(lines=lines, code=code)) + "\n\n"
            if code is not None:
                break
            await asyncio.sleep(0.2)

    return StreamingResponse(stream(), media_type="text/event-stream")


app.mount(
    "/", StaticFiles(directory=ROOT / "web/frontend/dist", html=True, check_dir=False)
)
if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
