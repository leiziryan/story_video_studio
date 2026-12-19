"""Single-user loopback workbench. Run with python -m web.backend.main."""

import asyncio
import hashlib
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
from common import ProjectError, find_image, find_voice
from visual_tasks import check_story
from review_shots import validate_options
from voice_timeline import read_voice_timeline, voice_signature
from validate import validate_story_continuity
from generate_tts import resolve_event_tts_config
from voice_events import flatten_voice_events
import tts_lab
import voice_balance
from yovoice_auth import client_token, TOKEN_ENV
from yovoice_serve_client import YoVoiceServeClient, YoVoiceHTTPError

ACTIONS = {
    "tts-lab": ["tts_lab"],
    "balance": ["voice_balance"],
    "prepare": ["prepare_tts"],
    "tts-plan": ["generate_tts", "--all", "--dry-run"],
    "tts": ["generate_tts", "--all"],
    "visual-prepare": ["visuals", "prepare", "--all"],
    "visual-render": ["visuals", "render", "--all"],
    "preview": ["visuals", "preview", "--all"],
    "review": ["review_shots", "--all"],
    "backup": ["visuals", "backup", "--all"],
    "subtitles": ["subtitle_builder"],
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
    if not re.fullmatch(r"[\w-][\w .-]{0,99}", name) or PROJECTS.is_symlink() or path.is_symlink():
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
            for state in ("start_state", "end_state", "frame_state"):
                for actor in (
                    shot.get("continuity", {}).get(state, {}).get("characters", [])
                ):
                    if actor.get("character_id") not in chars:
                        result.append(f"{shot['id']} 引用了未知角色")
        check_story(s)
        sub = c.get("subtitles", {})
        if sub.get("burn_in") and not sub.get("enabled", True):
            result.append("烧录前请先启用字幕")
        check_paths(c)
    except (ProjectError, ValueError, TypeError, AttributeError, KeyError) as exc:
        result.append(str(exc))
    return result


def check_paths(c):
    t = c["tts"]
    if t.get("cli_path", "yovoice") != "yovoice":
        raise ValueError("本地工作台仅从 PATH 调用 yovoice")
    if t.get("serve", {}).get("token_env", "YOVOICE_API_TOKEN") != "YOVOICE_API_TOKEN":
        raise ValueError("工作台仅支持默认凭据环境变量")
    if not re.fullmatch(
        r"http://(localhost|127\.0\.0\.1):\d+",
        t.get("serve", {}).get("base_url", "http://127.0.0.1:8080"),
    ):
        raise ValueError("工作台仅支持本机 YoVoice")
    for value, suffix in [
        (c.get("output", "build/final.mp4"), ".mp4"),
        (c.get("subtitles", {}).get("output_srt", "build/subtitles.srt"), ".srt"),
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


def review_summary(path, sid):
    manifest = path / "build/review" / sid / "review_manifest.json"
    video = path / "assets/videos" / f"{sid}.mp4"
    if not manifest.is_file() or not manifest.resolve().is_relative_to(path.resolve()):
        return None
    try:
        data = json.loads(manifest.read_text(encoding="utf8"))
        if not video.is_file() or data["mtime_ns"] != str(video.stat().st_mtime_ns):
            return None
        for page in data["pages"]:
            if not re.fullmatch(
                r"build/review/" + re.escape(sid) + r"/[a-f0-9]{20}/contact_\d+\.jpg",
                page,
            ):
                return None
        return {
            "mode": data["mode"],
            "pages": data["pages"],
            "count": len(data["samples"]),
            "options": data["options"],
            "duration": data["duration_sec"],
        }
    except (KeyError, TypeError, ValueError, OSError):
        return None


def shot_inventory(path, story):
    try:
        timeline = read_voice_timeline(path / "build/voice_timeline.json")
    except ProjectError:
        timeline = {}
    info = {}
    for shot in story["shots"]:
        sid = shot["id"]
        if not re.fullmatch(r"[\w-]+", sid):
            continue
        entry = timeline.get(sid, {})
        folder = path / "history" / sid
        previous = {}
        if folder.is_dir() and folder.resolve().is_relative_to(path.resolve()):
            for item in sorted(folder.iterdir(), reverse=True):
                if (
                    item.is_dir()
                    and not item.is_symlink()
                    and re.fullmatch(r"[0-9-]+", item.name)
                ):
                    previous[item.name] = (
                        item / "build/previews" / f"{sid}.mp4"
                    ).is_file()
        try:
            current = entry.get("voice_signature") == voice_signature(shot)
        except (ValueError, TypeError, KeyError, AttributeError):
            current = False
        info[sid] = {
            "voice_current": current,
            "seconds": entry.get("duration_sec") if current else None,
            "backups": previous,
            "review": review_summary(path, sid)
            if shot.get("visual_mode") == "video"
            else None,
        }
    return info


@app.get("/api/history-preview/{name}/{sid}/{stamp}")
def previous_preview(name: str, sid: str, stamp: str):
    path = project(name)
    if not re.fullmatch(r"[\w-]+", sid) or not re.fullmatch(r"[0-9-]+", stamp):
        raise HTTPException(404)
    clip = path / "history" / sid / stamp / "build/previews" / f"{sid}.mp4"
    if clip.resolve() != path.resolve() / clip.relative_to(path) or not clip.is_file():
        raise HTTPException(404)
    return FileResponse(clip)


def balance_report(path):
    folder = path / "build/voice_balance"
    report = folder / "report.json"
    if any(p.is_symlink() for p in (folder.parent, folder, report)) or not report.is_file():
        return None
    try:
        return {k: v for k, v in read(report).items() if k != "applied"}
    except (HTTPException, AttributeError):
        return None


@app.get("/api/project/{name}")
def open_project(name: str):
    path = project(name)
    data = load(path)
    return {
        "data": data,
        "revision": revision(data),
        "files": inventory(path),
        "sources": [
            p.parent.name
            for p in (path / "animation/shots").glob("*/render.py")
            if p.is_file()
        ],
        "tasks": [
            p.stem for p in (path / "build/visual_tasks").glob("*.json") if p.is_file()
        ],
        "shot_info": shot_inventory(path, data["story"]),
        "balance": balance_report(path),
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
    folders = [
        "assets/backgrounds",
        "assets/sfx",
        "animation/shots",
        "animation/shared",
        "animation/sfx",
        "assets/images",
        "assets/videos",
        "assets/reference",
        "assets/voice",
        "assets/voice_events",
        "build",
    ]
    # project() already checks the project directory and both JSON files.
    directories = [path / folder for folder in folders]
    targets = {PROJECTS, *directories, *(directory.parent for directory in directories)}
    if any(item.is_symlink() for item in targets):
        raise HTTPException(400, "项目写入路径不能包含符号链接")
    old = None
    if path.exists():
        if not payload.get("revision"):
            raise HTTPException(409, "同名项目已存在")
        old = load(path)
        if revision(old) != payload["revision"]:
            raise HTTPException(409, "磁盘文件已变化，请刷新项目，避免覆盖")
        backup = HISTORY / name
        snapshot = backup / f"{time.time_ns()}.json"
        if any(item.is_symlink() for item in (HISTORY, backup, snapshot)):
            raise HTTPException(400, "版本备份路径不能包含符号链接")
        backup.mkdir(parents=True, exist_ok=True)
        write(snapshot, old)
    for directory in directories:
        directory.mkdir(parents=True, exist_ok=True)
    try:
        for key, file in FILES.items():
            write(path / file, data[key])
    except OSError:
        if old:
            for key, file in FILES.items():
                write(path / file, old[key])
        raise
    return open_project(name)


@app.get("/api/media/{name}/{file:path}")
def media(name: str, file: str):
    path = project(name)
    if file not in inventory(path) or Path(file).suffix.lower() not in MEDIA:
        raise HTTPException(404)
    return FileResponse(inside(path, file))


@app.get("/api/yovoice/status")
def yovoice_status(name: str = ""):
    """Only probe the saved local endpoint and return sanitized status."""
    cfg = read(project(name) / FILES["config"]) if name else {}
    serve = cfg.get("tts", {}).get("serve", {})
    url = serve.get("base_url", "http://127.0.0.1:8080")
    if not isinstance(url, str) or not re.fullmatch(r"http://(?:localhost|127\.0\.0\.1):[0-9]{1,5}", url):
        return {"state": "config"}
    if not 1 <= int(url.rsplit(":", 1)[1]) <= 65535 or serve.get("token_env", TOKEN_ENV) != TOKEN_ENV:
        return {"state": "config"}
    try:
        client = YoVoiceServeClient(url, client_token(url, TOKEN_ENV), request_timeout_sec=3)
    except ProjectError:
        return {"state": "token", "url": url}
    try:
        status = client.get_status()
    except YoVoiceHTTPError as exc:
        state = "unauthorized" if exc.status in (401, 403) else "unexpected"
    except ProjectError as exc:
        state = "offline" if isinstance(exc.__cause__, OSError) else "unexpected"
    else:
        if "ready" in status or ("engine" in status and "activity" in status):
            state = "starting" if status.get("ready") is False else "ok"
        else:
            state = "unexpected"
    return {"state": state, "url": url}


@app.get("/api/tts-lab/{name}")
def lab_history(name: str):
    path = project(name)
    try:
        return {"references": tts_lab.references(path), "samples": tts_lab.samples(path)}
    except ProjectError as exc:
        raise HTTPException(422, str(exc)) from exc


async def execute(job, path, action):
    proc = None
    try:
        script, *args = ACTIONS[action]
        if job["shot"]:
            args[args.index("--all") :] = ["--shot", job["shot"]]
        args.extend(job["extra"])
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-u",
            str(ROOT / "scripts" / (script + ".py")),
            str(path),
            *args,
            cwd=ROOT,
            stdin=asyncio.subprocess.PIPE if job["request"] is not None else None,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            start_new_session=True,
            limit=2**20,
        )
        if job["request"] is not None:
            proc.stdin.write(json.dumps(job["request"]).encode())
            await proc.stdin.drain()
            proc.stdin.close()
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


def check_task_paths(path, data, action, selected):
    """Check only task inputs, outputs and directories traversed by the task."""
    def check(relative, *, tree=False):
        relative = Path(relative)
        if relative.is_absolute() or ".." in relative.parts:
            raise HTTPException(400, "任务路径必须位于项目内")
        current = path
        for part in relative.parts:
            current /= part
            if current.is_symlink():
                raise HTTPException(400, f"任务路径包含符号链接：{current.relative_to(path)}")
        if tree:
            for item in current.rglob("*"):
                if item.is_symlink():
                    raise HTTPException(400, f"任务目录包含符号链接：{item.relative_to(path)}")

    story, config = data["story"], data["config"]
    shots = [s for s in story["shots"] if not selected or s["id"] == selected]
    if action == "balance":
        check("build/voice_balance", tree=True)
        check("build/voice_timeline.json")
        for event in flatten_voice_events(story):
            check(f"assets/voice_events/{event['id']}.wav")
            check(f"assets/voice/{event['shot_id']}.wav")
        return
    if action == "prepare":
        for name in ("tts_manifest.csv", "tts_manifest.json", "narration_all.txt"):
            check(f"build/{name}")
    if action in ("tts", "tts-plan"):
        check("build/tts_event_state.json")
        if config["tts"].get("backend") == "serve":
            check("build/yovoice_serve_state.json")
            if action == "tts":
                check("build/yovoice_serve_state.json.tmp")
        if action == "tts":
            for name in ("tts_event_state", "voice_timeline"):
                check(f"build/{name}.json.tmp")
            for shot in shots:
                check(f"assets/voice/{shot['id']}.wav")
    if action in ("prepare", "tts", "tts-plan", "validate"):
        for event in flatten_voice_events(story, {s["id"] for s in shots}):
            eid = event["id"]
            if action != "validate":
                check(f"build/tts_text/{eid}.txt")
            if action != "prepare":
                check(f"assets/voice_events/{eid}.wav")
                ref = config["tts"]["voices"][event["speaker_id"]].get("reference")
                if ref:
                    check(ref)
            if action == "tts" and config["tts"].get("backend") != "serve":
                check(f"build/logs/tts/{eid}.log")
    if action in ("prepare", "tts-plan"):
        return
    if action != "backup":
        check("build/voice_timeline.json")
    if action == "tts":
        return

    if action in ("subtitles", "render"):
        check(config.get("subtitles", {}).get("output_srt", "build/subtitles.srt"))
    if action == "render":
        check(config.get("output", "build/final.mp4"))
        check("build/video_only.mp4")
        check("build/audio_mix.m4a")
    audio = config.get("audio", {})
    if action in ("render", "validate") and audio.get("background_music"):
        music = audio["background_music"]
        check(music["file"] if isinstance(music, dict) else music)
    if action in ("render", "validate", "preview"):
        for effect in audio.get("sound_effects", []):
            if not selected or effect["shot_id"] == selected:
                check(effect["file"])

    if action in ("backup", "visual-render"):
        check("animation/shared", tree=True)
        check("animation/sfx", tree=True)
        check("animation/requirements.txt")
    if action == "visual-render":
        # Trusted Python shot scripts can choose their own background and SFX names.
        check("assets/backgrounds", tree=True)
        check("assets/sfx", tree=True)

    for shot in shots:
        sid = shot["id"]
        video = shot["visual_mode"] == "video"
        source = f"animation/shots/{sid}"
        if action == "review":
            if video:
                check(f"assets/videos/{sid}.mp4")
                check(f"{source}/rendered_timing.json")
                check(f"{source}/keyframes.json")
                check(f"build/review/{sid}", tree=True)
            continue
        if action in ("backup", "visual-render", "visual-prepare"):
            check(f"build/visual_tasks/{sid}.json")
        if action in ("backup", "visual-render"):
            check(f"history/{sid}")
            check(source, tree=True)
            check(f"assets/images/{sid}.png")
            check(f"assets/videos/{sid}.mp4")
            check(f"assets/voice/{sid}.wav")
            check(f"build/previews/{sid}.mp4")
            if action == "backup":
                continue
        check("assets/voice")
        voice = find_voice(path, sid)
        if voice:
            check(voice.relative_to(path))
        if action in ("visual-prepare", "visual-render", "subtitles"):
            continue
        if action == "preview":
            check(f"build/previews/{sid}.mp4")
        if action == "render":
            check(f"build/shots/{sid}_video.mp4")
        if action in ("render", "validate"):
            check("assets/images")
            image = find_image(path, sid)
            if image:
                check(image.relative_to(path))
            check(f"assets/videos/{sid}.mp4")
        if video:
            check(f"assets/videos/{sid}.mp4")
            check(f"{source}/rendered_timing.json")
        else:
            check(f"assets/images/{sid}.png")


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
    sid = payload.get("shot")
    if sid is not None and (
        "--all" not in ACTIONS[action]
        or not isinstance(sid, str)
        or not re.fullmatch(r"[\w-]+", sid)
        or sid not in {s["id"] for s in data["story"]["shots"]}
    ):
        raise HTTPException(422, "任务或分镜 ID 无效")
    extra = []
    if action == "review":
        if sid and not any(
            s["id"] == sid and s.get("visual_mode") == "video"
            for s in data["story"]["shots"]
        ):
            raise HTTPException(422, "仅支持动画分镜")
        detail = payload.get("detail", False)
        if not isinstance(detail, bool):
            raise HTTPException(422, "detail 必须为布尔值")
        options = {k: payload.get(k) for k in ("start", "end", "fps")}
        try:
            validate_options(sid, detail, **options)
        except (ProjectError, OverflowError) as exc:
            raise HTTPException(422, str(exc)) from exc
        if detail:
            extra.append("--detail")
        for k, v in options.items():
            if v is not None:
                extra.extend(["--" + k, str(v)])
    if action == "visual-render" and payload.get("trusted") is not True:
        raise HTTPException(400, "仅运行可信项目中的 Python 分镜源码")
    request = None
    if action == "tts-lab":
        try:
            check_paths(data["config"])
            trial = tts_lab.validate_trial(path, payload.get("trial"))
            tts_lab.lab_dir(path, serve=trial["backend"] == "serve")
        except (ValueError, ProjectError) as exc:
            raise HTTPException(422, str(exc)) from exc
        # Never forward production voice IDs, output paths or arbitrary client options.
        serve = data["config"]["tts"].get("serve", {})
        request = {"trial": trial, "serve": {
            "base_url": serve.get("base_url", "http://127.0.0.1:8080"),
            "reference_voice_name": "tts-lab",
        }}
    else:
        problems = errors(data)
        if problems:
            raise HTTPException(422, "；".join(problems[:4]))
        check_task_paths(path, data, action, sid)
        if action == "balance":
            request = payload.get("balance")
            try:
                voice_balance.settings(request, {e["speaker_id"] for e in flatten_voice_events(data["story"])})
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
    key = str(time.time_ns())
    if len(jobs) >= 10:
        jobs.pop(next(iter(jobs)))
    jobs[key] = {
        "name": name,
        "shot": sid,
        "extra": extra,
        "request": request,
        "log": [action + " " + (sid or "")],
        "code": None,
    }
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
