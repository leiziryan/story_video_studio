#!/usr/bin/env python3
"""Shared, defensive wrappers for the YoVoice CLI."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from common import ProjectError

SHOT_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def validate_shots(story: dict[str, Any]) -> list[dict[str, Any]]:
    shots = story.get("shots")
    if not isinstance(shots, list) or not shots:
        raise ProjectError("story.json 中 shots 必须是非空数组")
    seen: set[str] = set()
    for index, shot in enumerate(shots, 1):
        if not isinstance(shot, dict):
            raise ProjectError(f"shots[{index - 1}] 必须是对象")
        shot_id = str(shot.get("id", "")).strip()
        if not SHOT_ID_RE.fullmatch(shot_id):
            raise ProjectError(f"第 {index} 个分镜 ID 不合法：{shot_id!r}，只允许字母、数字、下划线和连字符")
        if shot_id in seen:
            raise ProjectError(f"分镜 ID 重复：{shot_id}")
        if not str(shot.get("narration", "")).strip():
            raise ProjectError(f"分镜 {shot_id} 缺少 narration")
        seen.add(shot_id)
    return shots


def select_shots(shots: list[dict[str, Any]], shot_id: str | None, all_shots: bool) -> list[dict[str, Any]]:
    if bool(shot_id) == bool(all_shots):
        raise ProjectError("必须且只能指定 --shot SHOT_ID 或 --all")
    if all_shots:
        return shots
    for shot in shots:
        if shot["id"] == shot_id:
            return [shot]
    raise ProjectError(f"story.json 中不存在分镜：{shot_id}")


def resolve_cli(cli_value: str) -> str:
    found = shutil.which(cli_value)
    if found:
        return found
    candidate = Path(cli_value).expanduser()
    if candidate.is_file():
        return str(candidate.resolve())
    raise ProjectError(f"找不到 YoVoice CLI：{cli_value!r}。请在配置中填写 cli_path，或确认 yovoice 已加入 PATH")


def resolve_project_path(project_dir: Path, value: str | None, *, required: bool = False) -> Path | None:
    if not value:
        if required:
            raise ProjectError("配置缺少必需的文件路径")
        return None
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = project_dir / path
    path = path.resolve()
    if required and not path.is_file():
        raise ProjectError(f"配置文件不存在：{path}")
    return path


def cli_option_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return str(value)


def build_common_data_args(data_dir: str | None) -> list[str]:
    return ["--data-dir", str(Path(data_dir).expanduser().resolve())] if data_dir else []


def run_yovoice(
    command: list[str],
    *,
    timeout_sec: float,
    retries: int,
    log_path: Path,
    expected_output: Path,
    output_is_json: bool,
) -> dict[str, Any]:
    """Run CLI; persist stdout/stderr; validate generated output before returning."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    expected_output.parent.mkdir(parents=True, exist_ok=True)
    attempts = max(0, int(retries)) + 1
    last_error = ""
    for attempt in range(1, attempts + 1):
        # A previous failed/timed-out attempt may leave a partial file behind.
        expected_output.unlink(missing_ok=True)
        started = time.time()
        try:
            result = subprocess.run(
                command,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=max(1.0, float(timeout_sec)),
                check=False,
            )
            stdout = result.stdout or ""
            stderr = result.stderr or ""
            elapsed = time.time() - started
            log_path.write_text(
                "COMMAND: " + " ".join(repr(x) for x in command)
                + f"\nATTEMPT: {attempt}/{attempts}\nEXIT_CODE: {result.returncode}"
                + f"\nELAPSED_SEC: {elapsed:.2f}\n\n--- STDOUT ---\n{stdout}"
                + f"\n--- STDERR ---\n{stderr}",
                encoding="utf-8",
            )
            if result.returncode != 0:
                last_error = (stderr.strip() or stdout.strip() or f"exit code {result.returncode}")
                if attempt < attempts:
                    continue
                break
            if not expected_output.is_file() or expected_output.stat().st_size == 0:
                last_error = f"YoVoice 返回成功，但没有生成输出文件：{expected_output}\n{stdout[-2000:]}\n{stderr[-2000:]}"
                if attempt < attempts:
                    continue
                break
            if output_is_json:
                try:
                    payload = json.loads(expected_output.read_text(encoding="utf-8-sig"))
                    words = payload.get("words") if isinstance(payload, dict) else None
                    if not isinstance(words, list) or not words:
                        raise ValueError("JSON 中 words 不是非空数组")
                except (OSError, json.JSONDecodeError, ValueError) as exc:
                    last_error = f"YoVoice 输出 JSON 不符合预期：{exc}"
                    if attempt < attempts:
                        continue
                    break
            else:
                # WAVE outputs should have a RIFF/WAVE signature, not just a non-empty file.
                with expected_output.open("rb") as stream:
                    header = stream.read(12)
                if len(header) < 12 or header[:4] != b"RIFF" or header[8:12] != b"WAVE":
                    last_error = f"生成文件不是有效 WAV：{expected_output}"
                    if attempt < attempts:
                        continue
                    break
            return {"elapsed_sec": elapsed, "stdout": stdout, "stderr": stderr}
        except subprocess.TimeoutExpired as exc:
            last_error = f"YoVoice 调用超时（>{timeout_sec}s）"
            log_path.write_text(
                f"COMMAND: {' '.join(repr(x) for x in command)}\nATTEMPT: {attempt}/{attempts}\n{last_error}\n"
                f"STDOUT: {exc.stdout or ''}\nSTDERR: {exc.stderr or ''}", encoding="utf-8"
            )
            if attempt < attempts:
                continue
        except OSError as exc:
            last_error = f"无法启动 YoVoice CLI：{exc}"
            break
    raise ProjectError(f"YoVoice 执行失败：{last_error}\n日志：{log_path}")


def temp_output_path(final_path: Path) -> Path:
    # Keep the real extension because YoVoice selects its writer from the suffix.
    return final_path.with_name(f".{final_path.stem}.tmp-{os.getpid()}{final_path.suffix}")


def commit_output(temp_path: Path, final_path: Path) -> None:
    if not temp_path.is_file() or temp_path.stat().st_size == 0:
        raise ProjectError(f"临时输出不存在或为空：{temp_path}")
    final_path.parent.mkdir(parents=True, exist_ok=True)
    os.replace(temp_path, final_path)
