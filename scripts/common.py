"""Shared helpers for the story video MVP."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any


class ProjectError(RuntimeError):
    """Raised when a project file or media asset is invalid."""


def load_json(path: Path) -> dict[str, Any]:
    try:
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError as exc:
        raise ProjectError(f"找不到文件：{path}") from exc
    except json.JSONDecodeError as exc:
        raise ProjectError(f"JSON 格式错误：{path}（第 {exc.lineno} 行：{exc.msg}）") from exc
    if not isinstance(data, dict):
        raise ProjectError(f"JSON 顶层必须是对象：{path}")
    return data


def require_tool(name: str) -> str:
    found = shutil.which(name)
    if not found:
        raise ProjectError(f"找不到 {name}。macOS 可执行：brew install ffmpeg")
    return found


def run_command(args: list[str]) -> None:
    """Run a command and include FFmpeg's useful stderr on failure."""
    result = subprocess.run(args, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode != 0:
        details = result.stderr[-5000:] if result.stderr else "（没有错误输出）"
        raise ProjectError(f"命令执行失败：{' '.join(args[:6])} ...\n{details}")


def probe_duration(media_path: Path, ffprobe: str) -> float:
    args = [
        ffprobe, "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(media_path)
    ]
    result = subprocess.run(args, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode != 0:
        raise ProjectError(f"无法读取媒体时长：{media_path}\n{result.stderr[-2000:]}")
    try:
        duration = float(result.stdout.strip())
    except (TypeError, ValueError) as exc:
        raise ProjectError(f"无法解析媒体时长：{media_path}，返回值：{result.stdout!r}") from exc
    if duration <= 0:
        raise ProjectError(f"媒体时长无效：{media_path}")
    return duration


def find_image(project_dir: Path, shot_id: str) -> Path | None:
    image_dir = project_dir / "assets" / "images"
    for suffix in (".png", ".jpg", ".jpeg", ".webp"):
        candidate = image_dir / f"{shot_id}{suffix}"
        if candidate.is_file():
            return candidate
    return None


def find_voice(project_dir: Path, shot_id: str) -> Path | None:
    voice_dir = project_dir / "assets" / "voice"
    # WAV is the recommended format; a few common alternatives are accepted.
    for suffix in (".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg"):
        candidate = voice_dir / f"{shot_id}{suffix}"
        if candidate.is_file():
            return candidate
    return None


def ffmpeg_escape_concat_path(path: Path) -> str:
    """Escape a path for FFmpeg concat demuxer file-list syntax."""
    value = str(path.resolve()).replace("\\", "\\\\").replace("'", "'\\''")
    return f"file '{value}'"


def get_project_files(project_dir: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    story_path = project_dir / "story.json"
    config_path = project_dir / "render_config.json"
    story = load_json(story_path)
    config = load_json(config_path)
    return story, config


def find_video(project_dir: Path, shot_id: str) -> Path | None:
    video_dir = project_dir / "assets" / "videos"
    candidate = video_dir / f"{shot_id}.mp4"
    return candidate if candidate.is_file() else None
