#!/usr/bin/env python3
"""Generate selected Wan 2.6 I2V Flash shots from local keyframe images."""
from __future__ import annotations

import argparse
import base64
import hashlib
import math
import json
import mimetypes
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from common import ProjectError, find_image, find_video, get_project_files, probe_duration, require_tool
from wan_video_client import DashScopeWanClient, WanApiError


def load_state(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ProjectError(f"Wan 任务状态文件损坏：{path}") from exc
    return value if isinstance(value, dict) else {}


def save_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, path)


def image_data_uri(path: Path) -> str:
    supported = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".bmp": "image/bmp"}
    mime = supported.get(path.suffix.lower())
    if mime is None:
        raise ProjectError(f"Wan 首帧仅支持 JPG/JPEG/PNG/WEBP/BMP：{path}")
    data = path.read_bytes()
    try:
        import cv2
        import numpy as np
        decoded = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
    except ImportError as exc:
        raise ProjectError("Wan 首帧预处理需要 OpenCV/NumPy，请执行 pip install -r requirements.txt") from exc
    if decoded is None:
        raise ProjectError(f"无法解码 Wan 首帧图片：{path}")
    height, width = decoded.shape[:2]
    if not (240 <= width <= 8000 and 240 <= height <= 8000):
        raise ProjectError(f"Wan 首帧宽高必须在 240-8000 像素范围内：{width}x{height}")
    if decoded.ndim == 3 and decoded.shape[2] == 4:
        # Wan I2V accepts PNG without alpha; flatten transparent artwork onto white.
        bgr = decoded[:, :, :3].astype(np.float32)
        alpha = decoded[:, :, 3:4].astype(np.float32) / 255.0
        flattened = (bgr * alpha + 255.0 * (1.0 - alpha)).clip(0, 255).astype(np.uint8)
        ok, encoded = cv2.imencode(".jpg", flattened, [cv2.IMWRITE_JPEG_QUALITY, 94])
        if not ok:
            raise ProjectError(f"无法将透明首帧转换为 JPEG：{path}")
        data, mime = encoded.tobytes(), "image/jpeg"
    if len(data) > 20 * 1024 * 1024:
        raise ProjectError(f"Wan 2.6 图片不能超过 20 MB：{path}（当前 {len(data) / 1024 / 1024:.1f} MB）")
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


def resolve_base_url(config: dict[str, Any], workspace_id: str) -> str:
    explicit = str(config.get("base_url", "")).strip()
    if explicit:
        return explicit.format(workspace_id=workspace_id)
    region = str(config.get("region", "cn-beijing"))
    if region == "cn-beijing":
        if not workspace_id:
            raise ProjectError("北京地域需要配置 DASHSCOPE_WORKSPACE_ID，或直接配置 video_generation.base_url")
        host = f"https://{workspace_id}.cn-beijing.maas.aliyuncs.com/api/v1"
    elif region == "ap-southeast-1":
        if not workspace_id:
            raise ProjectError("新加坡地域需要配置 DASHSCOPE_WORKSPACE_ID，或直接配置 video_generation.base_url")
        host = f"https://{workspace_id}.ap-southeast-1.maas.aliyuncs.com/api/v1"
    elif region == "us-east-1":
        host = "https://dashscope-us.aliyuncs.com/api/v1"
    else:
        raise ProjectError(f"暂不支持自动拼接 Wan endpoint 区域：{region}，请配置 video_generation.base_url")
    return host


def extract_last_frame(video_path: Path, destination: Path, ffmpeg: str) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-sseof", "-0.10", "-i", str(video_path),
            "-frames:v", "1", "-q:v", "2", str(destination),
        ],
        text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
    )
    if result.returncode != 0 or not destination.is_file() or destination.stat().st_size == 0:
        detail = (result.stderr or "")[-1500:]
        raise ProjectError(f"无法提取上一段视频的最后一帧：{video_path}\n{detail}")


def build_prompt(shot: dict[str, Any]) -> str:
    prompt = str(shot.get("video_prompt", "")).strip()
    if not prompt:
        raise ProjectError(f"视频分镜 {shot.get('id')} 缺少 video_prompt")

    continuity = shot.get("continuity", {})
    if not isinstance(continuity, dict):
        raise ProjectError(f"分镜 {shot.get('id')} 的 continuity 必须是对象")

    # start_state/end_state remain in story.json for continuity validation and
    # downstream workflows. video_prompt already describes this shot's action
    # from its opening state to its ending state, so serializing the full state
    # objects here would duplicate large amounts of text in the Wan prompt.
    prompt += (
        "。以提供的输入图像作为第一帧；保持角色身份、脸部、发型、服装、体型比例、"
        "道具数量和状态、场景地标、光线方向与美术风格不变。"
        "只生成一个连续镜头，不切换场景，不增加或删除角色，不生成字幕、文字、水印、Logo 或任何声音。"
    )
    if len(prompt) > 1500:
        raise ProjectError(
            f"分镜 {shot.get('id')} 的最终 Wan prompt 为 {len(prompt)} 字符，"
            "超过 1500 字符上限；请精简 video_prompt"
        )
    return prompt


def task_fingerprint(image_path: Path, prompt: str, params: dict[str, Any]) -> str:
    digest = hashlib.sha256()
    digest.update(image_path.read_bytes())
    digest.update(prompt.encode("utf-8"))
    digest.update(json.dumps(params, ensure_ascii=False, sort_keys=True).encode("utf-8"))
    return digest.hexdigest()


def build_task_fingerprint_options(
    model: str, parameters: dict[str, Any], negative_prompt: str
) -> dict[str, Any]:
    # negative_prompt belongs to input, not parameters. Keep it separate so
    # a saved task fingerprint matches the same request on a later resume.
    normalized_parameters = dict(parameters)
    normalized_parameters.pop("negative_prompt", None)
    return {
        "model": model,
        "parameters": normalized_parameters,
        "negative_prompt": negative_prompt.strip(),
    }






def build_video_parameters(
    shot: dict[str, Any], config: dict[str, Any],
    resolution: str, default_duration: int
) -> dict[str, Any]:
    duration = int(shot.get("video_duration_sec", default_duration))
    if not 2 <= duration <= 15:
        raise ProjectError(f"{shot.get('id')}.video_duration_sec 必须是 2-15 的整数")
    params: dict[str, Any] = {
        "resolution": resolution,
        "duration": duration,
        "audio": False,
        "prompt_extend": bool(config.get("prompt_extend", False)),
        "watermark": bool(config.get("watermark", False)),
    }
    if params["prompt_extend"]:
        params["shot_type"] = "single"
    seed = shot.get("video_seed")
    if seed is not None:
        seed_num = int(seed)
        if not 0 <= seed_num <= 2147483647:
            raise ProjectError(f"{shot.get('id')}.video_seed 超出范围")
        params["seed"] = seed_num
    return params




def build_wan_request_payload(
    shot: dict[str, Any],
    image_uri: str,
    config: dict[str, Any],
    resolution: str,
    default_duration: int,
) -> dict[str, Any]:
    prompt = build_prompt(shot)
    negative_prompt = str(
        shot.get("video_negative_prompt", config.get("negative_prompt", ""))
    ).strip()
    if len(negative_prompt) > 500:
        raise ProjectError(f"{shot.get('id')} 的 video_negative_prompt 超过 500 字符")
    input_payload: dict[str, Any] = {
        "prompt": prompt,
        "img_url": image_uri,
    }
    if negative_prompt:
        # DashScope defines negative_prompt under input, not parameters.
        input_payload["negative_prompt"] = negative_prompt
    return {
        "model": str(config.get("model", "wan2.6-i2v-flash")),
        "input": input_payload,
        "parameters": build_video_parameters(shot, config, resolution, default_duration),
    }


def validate_video_shot_budget(
    shots: list[dict[str, Any]], config: dict[str, Any], story_plan: dict[str, Any]
) -> None:
    video_shots = [shot for shot in shots if shot.get("visual_mode", "image") == "video"]
    max_count = int(story_plan.get("max_video_shots", config.get("max_video_shots", 3)))
    ratio = float(story_plan.get("max_video_ratio", config.get("max_video_ratio", 0.3)))
    if max_count < 1 or not 0 < ratio <= 1:
        raise ProjectError("视频预算 max_video_shots 必须至少为 1，max_video_ratio 必须在 (0,1] 内")
    ratio_limit = max(1, math.floor(len(shots) * ratio))
    allowed = min(max_count, ratio_limit)
    if len(video_shots) > allowed:
        raise ProjectError(
            f"story.json 选择了 {len(video_shots)} 个视频分镜，超过当前预算上限 {allowed} 个 "
            f"（总分镜 {len(shots)}、max_video_shots={max_count}、max_video_ratio={ratio}）。"
            "请把部分镜头改为 visual_mode=image。"
        )



def previous_video_source_id(shot: dict[str, Any], shots: list[dict[str, Any]]) -> str | None:
    continuity = shot.get("continuity", {})
    if not isinstance(continuity, dict):
        raise ProjectError(f"分镜 {shot.get('id')} 的 continuity 必须是对象")
    source = str(continuity.get("wan_start_frame_source", "shot_keyframe"))
    if source == "shot_keyframe":
        return None
    if source != "previous_video_last_frame":
        raise ProjectError(f"{shot.get('id')} 的 wan_start_frame_source 不受支持：{source}")
    if continuity.get("relation") != "continuous_action":
        raise ProjectError(f"{shot.get('id')} 只有 continuous_action 才能使用上一视频尾帧")
    current_id = str(shot.get("id", ""))
    current_index = next((i for i, item in enumerate(shots) if str(item.get("id")) == current_id), -1)
    if current_index <= 0:
        raise ProjectError(f"{current_id} 没有可供接续的上一分镜")
    previous_id = str(continuity.get("from_shot_id", "")).strip()
    expected_previous_id = str(shots[current_index - 1].get("id", ""))
    if previous_id != expected_previous_id:
        raise ProjectError(
            f"{current_id} 的连续性来源必须是紧邻上一镜 {expected_previous_id}，当前却是 {previous_id}"
        )
    previous = shots[current_index - 1]
    if previous.get("visual_mode", "image") != "video":
        raise ProjectError(f"{current_id} 的上一镜 {previous_id} 必须也是 video 才能使用其视频尾帧")
    return previous_id


def main() -> int:
    parser = argparse.ArgumentParser(description="按 story.json 中 visual_mode=video 的分镜调用 Wan 图生视频")
    parser.add_argument("project_dir", type=Path)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--all", action="store_true", help="生成所有 video 分镜")
    selection.add_argument("--shot", help="只生成指定 video 分镜")
    parser.add_argument("--force", action="store_true", help="忽略已有视频和任务记录，重新生成")
    parser.add_argument("--dry-run", action="store_true", help="只预览任务、提示词和估算费用")
    args = parser.parse_args()

    project_dir = args.project_dir.resolve()
    try:
        story, project_config = get_project_files(project_dir)
        if story.get("visual_plan", {}).get("video_backend", "python") in ("python", "threejs"):
            raise ProjectError("本地动画项目不调用 Wan")
        if story.get("visual_plan", {}).get("video_backend") == "spritekit":
            raise ProjectError("当前为 SpriteKit 手动导入模式，未调用 Wan")
        shots = story.get("shots")
        if not isinstance(shots, list) or not shots:
            raise ProjectError("story.json 中 shots 必须是非空数组")
        config = project_config.get("video_generation", {})
        if not isinstance(config, dict):
            raise ProjectError("video_generation 必须是 JSON 对象")
        if not bool(config.get("enabled", True)):
            raise ProjectError("video_generation.enabled=false，当前项目未启用视频生成")
        if str(config.get("model", "wan2.6-i2v-flash")) != "wan2.6-i2v-flash":
            raise ProjectError("当前第一版只接入 wan2.6-i2v-flash")
        if config.get("audio", False) is not False:
            raise ProjectError("为控制成本，wan2.6-i2v-flash 必须设置 video_generation.audio=false")
        resolution = str(config.get("resolution", "720P")).upper()
        if resolution not in {"720P", "1080P"}:
            raise ProjectError("wan2.6-i2v-flash 的 resolution 仅支持 720P 或 1080P")
        default_duration = int(config.get("default_duration_sec", 5))
        if not 2 <= default_duration <= 15:
            raise ProjectError("video_generation.default_duration_sec 必须在 2 到 15 之间")
        poll_interval = float(config.get("poll_interval_sec", 10))
        timeout_sec = float(config.get("timeout_sec", 1800))
        if poll_interval < 1 or timeout_sec < 30:
            raise ProjectError("Wan 轮询间隔至少 1 秒，超时至少 30 秒")

        visual_plan = story.get("visual_plan", {})
        if not isinstance(visual_plan, dict):
            raise ProjectError("story.json 中 visual_plan 必须是 JSON 对象")
        validate_video_shot_budget(shots, config, visual_plan)
        video_shots = [shot for shot in shots if shot.get("visual_mode", "image") == "video"]
        if args.shot:
            selected = [shot for shot in shots if str(shot.get("id")) == args.shot]
            if not selected:
                raise ProjectError(f"story.json 中不存在分镜：{args.shot}")
            if selected[0].get("visual_mode", "image") != "video":
                raise ProjectError(f"{args.shot} 的 visual_mode 不是 video")
            targets = selected
        else:
            targets = video_shots
        if not targets:
            print("没有 visual_mode=video 的分镜，无需调用 Wan。")
            return 0

        ffmpeg = require_tool("ffmpeg")
        region = str(config.get("region", "cn-beijing"))
        default_prices = {
            "cn-beijing": {"720P": 0.15, "1080P": 0.25},
            "ap-southeast-1": {"720P": 0.183481, "1080P": 0.275221},
        }
        configured_price = config.get("estimated_cost_per_second_rmb")
        if configured_price is None:
            try:
                unit_price = default_prices[region][resolution]
            except KeyError as exc:
                raise ProjectError(
                    f"区域 {region} 没有内置 {resolution} 价格，请设置 estimated_cost_per_second_rmb"
                ) from exc
        else:
            unit_price = float(configured_price)
        if unit_price < 0:
            raise ProjectError("estimated_cost_per_second_rmb 不能小于 0")
        max_budget = float(config.get("max_project_cost_rmb", 20.0))
        state_path = project_dir / str(config.get("state_file", "build/wan_video_jobs.json"))
        state = load_state(state_path)
        outputs: list[tuple[dict[str, Any], Path, Path, str, int, dict[str, Any]]] = []
        total_cost = 0.0

        for shot in targets:
            shot_id = str(shot.get("id", "")).strip()
            if not shot_id:
                raise ProjectError("视频分镜缺少 id")
            current_image = find_image(project_dir, shot_id)
            if current_image is None:
                raise ProjectError(f"缺少视频首帧图片：assets/images/{shot_id}.png")
            previous_id = previous_video_source_id(shot, shots)
            video_path = project_dir / "assets" / "videos" / f"{shot_id}.mp4"
            if previous_id:
                previous_video = find_video(project_dir, previous_id)
                if previous_video is None:
                    previous_index = next(i for i, item in enumerate(shots) if str(item.get("id")) == previous_id)
                    current_index = next(i for i, item in enumerate(shots) if str(item.get("id")) == shot_id)
                    planned_ids = {str(item.get("id")) for item in targets}
                    predecessor_will_be_generated_first = previous_id in planned_ids and previous_index < current_index
                    current_already_exists = video_path.is_file() and not args.force
                    if not predecessor_will_be_generated_first and not current_already_exists:
                        raise ProjectError(
                            f"{shot_id} 需要上一镜 {previous_id} 的视频尾帧。"
                            "请先生成上一镜，或使用 --all 按顺序生成连续视频镜头。"
                        )

            prompt = build_prompt(shot)
            negative = str(shot.get("video_negative_prompt", config.get("negative_prompt", ""))).strip()
            if len(negative) > 500:
                raise ProjectError(f"{shot_id} 的 video_negative_prompt 超过 500 字符")
            params = build_video_parameters(shot, config, resolution, default_duration)
            duration = int(params["duration"])

            video_path = project_dir / "assets" / "videos" / f"{shot_id}.mp4"
            if video_path.is_file() and video_path.stat().st_size > 1024 and not args.force:
                print(f"[跳过] {shot_id}: 视频已存在：{video_path.name}")
                continue

            total_cost += duration * unit_price
            outputs.append((shot, current_image, video_path, prompt, duration, params))

        if not outputs:
            print("所有目标视频都已存在，无需生成。")
            return 0
        if total_cost > max_budget:
            raise ProjectError(
                f"本次预计成本 {total_cost:.2f} 元，超过 max_project_cost_rmb={max_budget:.2f} 元；"
                "请减少视频分镜、缩短时长或调整预算配置。"
            )
        print(
            f"Wan 计划：{len(outputs)} 段，{resolution}，无音频，"
            f"预计费用 {total_cost:.2f} 元（估算单价 {unit_price:.2f} 元/秒）"
        )
        for shot, image_path, video_path, prompt, duration, params in outputs:
            print(f"  {shot['id']}: {duration}s -> {video_path}")
            print(f"    首帧：{image_path.name}")
            print(f"    Prompt：{prompt[:180]}{'…' if len(prompt) > 180 else ''}")
        if args.dry_run:
            return 0

        api_key_env = str(config.get("api_key_env", "DASHSCOPE_API_KEY"))
        workspace_env = str(config.get("workspace_id_env", "DASHSCOPE_WORKSPACE_ID"))
        api_key = os.getenv(api_key_env, "")
        workspace_id = os.getenv(workspace_env, "")
        base_url = resolve_base_url(config, workspace_id)
        client = DashScopeWanClient(
            api_key=api_key,
            base_url=base_url,
            request_timeout_sec=float(config.get("request_timeout_sec", 60)),
            download_timeout_sec=float(config.get("download_timeout_sec", 180)),
        )

        for shot, keyframe_path, video_path, prompt, duration, params in outputs:
            shot_id = str(shot["id"])
            previous_id = previous_video_source_id(shot, shots)
            actual_keyframe = keyframe_path
            temp_context = tempfile.TemporaryDirectory(prefix=f"wan_{shot_id}_")
            try:
                if previous_id:
                    previous_video = find_video(project_dir, previous_id)
                    if previous_video is None:
                        raise ProjectError(
                            f"上一镜视频不存在：{previous_id}。请按镜头顺序先生成前一镜。"
                        )
                    actual_keyframe = Path(temp_context.name) / f"{previous_id}_last_frame.jpg"
                    extract_last_frame(previous_video, actual_keyframe, ffmpeg)
                prompt_text = build_prompt(shot)
                fingerprint_options = build_task_fingerprint_options(
                    str(config.get("model", "wan2.6-i2v-flash")),
                    params,
                    str(shot.get("video_negative_prompt", config.get("negative_prompt", ""))),
                )
                fingerprint = task_fingerprint(actual_keyframe, prompt_text, fingerprint_options)
                record = state.get(shot_id, {})
                task_id = None
                if not args.force and isinstance(record, dict) and record.get("fingerprint") == fingerprint:
                    task_id = record.get("task_id")
                    if not task_id and record.get("status") != "SUCCEEDED":
                        raise ProjectError(f"{shot_id} 存在无法恢复的 Wan 任务状态，请使用 --force 重试")

                if args.force:
                    state.pop(shot_id, None)
                    task_id = None
                if not task_id:
                    payload = build_wan_request_payload(
                        shot, image_data_uri(actual_keyframe), config, resolution, default_duration
                    )
                    prompt_text = payload["input"]["prompt"]
                    fingerprint_options = build_task_fingerprint_options(
                        payload["model"],
                        payload["parameters"],
                        payload["input"].get("negative_prompt", ""),
                    )
                    fingerprint = task_fingerprint(actual_keyframe, prompt_text, fingerprint_options)
                    created = client.create_task(payload)
                    output = created["output"]
                    task_id = str(output["task_id"])
                    state[shot_id] = {
                        "task_id": task_id,
                        "fingerprint": fingerprint,
                        "status": str(output.get("task_status", "PENDING")),
                        "model": str(config.get("model", "wan2.6-i2v-flash")),
                        "duration": duration,
                        "resolution": resolution,
                    }
                    save_state(state_path, state)
                    print(f"[提交] {shot_id}: task_id={task_id}")
                else:
                    print(f"[恢复] {shot_id}: task_id={task_id}")

                deadline = time.monotonic() + timeout_sec
                while True:
                    result = client.get_task(str(task_id))
                    output = result.get("output", {})
                    status = str(output.get("task_status", "UNKNOWN")).upper()
                    state[shot_id]["status"] = status
                    save_state(state_path, state)
                    print(f"[{status}] {shot_id}")
                    if status == "SUCCEEDED":
                        video_url = output.get("video_url")
                        if not video_url:
                            raise ProjectError(f"{shot_id} Wan 任务成功但没有返回 video_url")
                        temp_video = video_path.with_suffix(".tmp.mp4")
                        try:
                            client.download_video(str(video_url), temp_video)
                            require_tool("ffprobe")
                            probe_duration(temp_video, require_tool("ffprobe"))
                            video_path.parent.mkdir(parents=True, exist_ok=True)
                            os.replace(temp_video, video_path)
                        finally:
                            if temp_video.exists():
                                temp_video.unlink()
                        state[shot_id]["status"] = "SUCCEEDED"
                        state[shot_id]["video_path"] = str(video_path.relative_to(project_dir))
                        save_state(state_path, state)
                        print(f"[完成] {shot_id}: {video_path}")
                        break
                    if status in {"FAILED", "CANCELED", "UNKNOWN"}:
                        message = output.get("message", result.get("message", "任务状态未知"))
                        code = output.get("code", result.get("code", ""))
                        raise ProjectError(f"{shot_id} Wan 任务 {status}：{code} {message}；需要重新提交时使用 --force")
                    if time.monotonic() >= deadline:
                        raise ProjectError(
                            f"{shot_id} Wan 任务等待超时。任务 ID 已保存，可再次运行脚本恢复轮询；"
                            "不要直接重复提交，除非确定需要重新生成并使用 --force。"
                        )
                    time.sleep(poll_interval)
            finally:
                temp_context.cleanup()
        return 0
    except (ProjectError, WanApiError, OSError, ValueError, TypeError, KeyError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
