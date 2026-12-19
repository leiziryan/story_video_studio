#!/usr/bin/env python3
"""Generate per-event speech with YoVoice CLI or persistent serve backend."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shlex
import sys
from pathlib import Path
from typing import Any

from common import ProjectError, get_project_files, require_tool
from voice_events import flatten_voice_events, resolve_event_tts_controls, validate_tts_control_value
from voice_timeline import assemble_shot_audio, read_voice_timeline, write_voice_timeline, voice_signature
from yovoice_serve_client import generate_with_serve
from yovoice_utils import (
    build_common_data_args, commit_output, resolve_cli,
    resolve_project_path, run_yovoice, temp_output_path,
)


def resolve_event_tts_config(
    tts_cfg: dict[str, Any], event: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Resolve one speaker's fixed IndexTTS reference and event emotion."""
    model = str(tts_cfg.get("model", "")).strip()
    if model != "index-2.5-q8":
        raise ProjectError(
            f"当前项目仅支持 IndexTTS 2.5 Q8（index-2.5-q8），实际配置：{model or '(未配置)'}"
        )

    speaker_id = str(event["speaker_id"])
    voices = tts_cfg.get("voices", {})
    if not isinstance(voices, dict):
        raise ProjectError("tts.voices 必须是按 speaker_id 索引的对象")
    voice_cfg = voices.get(speaker_id)
    if not isinstance(voice_cfg, dict):
        raise ProjectError(f"tts.voices 缺少声音角色配置：{speaker_id}")

    reference = voice_cfg.get("reference")
    voice_id = voice_cfg.get("voice_id")
    voice_serve_cfg = voice_cfg.get("serve", {})
    if voice_serve_cfg is not None and not isinstance(voice_serve_cfg, dict):
        raise ProjectError(f"tts.voices.{speaker_id}.serve 必须是对象")
    if not voice_id and isinstance(voice_serve_cfg, dict):
        voice_id = voice_serve_cfg.get("voice_id")

    serve_cfg = tts_cfg.get("serve", {})
    if serve_cfg is None:
        serve_cfg = {}
    if not isinstance(serve_cfg, dict):
        raise ProjectError("tts.serve 必须是对象")
    serve_cfg = dict(serve_cfg)
    # A registered voice ID belongs to one speaker profile; a global ID would
    # silently make every character use the same voice identity.
    serve_cfg.pop("voice_id", None)
    if voice_id:
        serve_cfg["voice_id"] = str(voice_id).strip()
    serve_cfg["reference_voice_name"] = speaker_id

    emotion_text = str(event.get("emotion_text", "")).strip()
    if not emotion_text:
        emotion_text = "自然、平静，吐字清晰，语气亲切。"

    controls = resolve_event_tts_controls(tts_cfg, event)
    resolved = {
        "model": model,
        "reference": reference,
        "emotion_text": emotion_text,
        **controls,
        "voice_id": str(voice_id).strip() if voice_id else "",
        "data_dir": tts_cfg.get("data_dir"),
    }
    return resolved, serve_cfg


def build_command(
    cli: str, project_dir: Path, text_path: Path, temp_wav: Path,
    cfg: dict[str, Any],
) -> list[str]:
    """Build the minimal IndexTTS 2.5 CLI command; model defaults stay in YoVoice."""
    model = str(cfg.get("model", "")).strip()
    if model != "index-2.5-q8":
        raise ProjectError("TTS 模型必须是 index-2.5-q8")

    reference = resolve_project_path(project_dir, cfg.get("reference"), required=False)
    if reference is None:
        raise ProjectError("CLI 后端必须为每个 speaker 配置固定参考音频 reference")
    if not reference.is_file():
        raise ProjectError(f"TTS 参考音频不存在：{reference}")

    emotion_text = str(cfg.get("emotion_text", "")).strip()
    mode = validate_tts_control_value(cfg.get("mode", "text"), "mode")
    seed = validate_tts_control_value(cfg.get("seed", -1), "seed")
    if mode == "text" and not emotion_text:
        raise ProjectError("语音事件缺少 emotion_text")

    emotion_weight = validate_tts_control_value(
        cfg.get("emotion_weight", 0.6), "emotion_weight", "emotion_weight"
    )
    speed = validate_tts_control_value(
        cfg.get("speed", 1.0), "speed", "speed"
    )
    command = [
        cli, "generate",
        "--model", model,
        "--text-file", str(text_path.resolve()),
        "--reference", str(reference),
        "--emotion-mode", mode,
        *(["--emotion-text", emotion_text] if mode == "text" else []),
        "--emotion-strength", str(emotion_weight),
        "--speed", str(speed),
        "--output", str(temp_wav.resolve()),
    ]
    if seed != -1:
        command.extend(["--seed", str(seed)])
    command.extend(build_common_data_args(cfg.get("data_dir")))
    return command


def format_cli_command(command: list[str], project_dir: Path) -> str:
    prefix = str(project_dir) + "/"
    parts = [shlex.join(command[:2])]
    for flag, arg in zip(command[2::2], command[3::2], strict=True):
        if flag in {"--emotion-strength", "--speed"}:
            parts.append(f"{flag}={shlex.quote(arg)}")
            continue
        parts.append(flag)
        if flag == "--emotion-text":
            for char in '\\"$`':
                arg = arg.replace(char, "\\" + char)
            parts.append('"' + arg + '"')
        elif flag in {"--text-file", "--reference", "--output", "--data-dir"} and arg.startswith(prefix):
            parts.append('"$PROJECT_DIR"/' + shlex.quote(arg[len(prefix):]))
        else:
            parts.append(shlex.quote(arg))
    return " ".join(parts)


def event_fingerprint(
    event: dict[str, Any],
    backend: str,
    cfg: dict[str, Any],
    serve_cfg: dict[str, Any],
    project_dir: Path,
) -> str:
    """Fingerprint only inputs that can change this IndexTTS event audio."""
    reference = resolve_project_path(project_dir, cfg.get("reference"), required=False)
    reference_digest = None
    reference_path = str(reference) if reference else ""
    if reference and reference.is_file():
        digest = hashlib.sha256()
        with reference.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
        reference_digest = digest.hexdigest()

    payload = {
        "event_id": event["id"],
        "speaker_id": event["speaker_id"],
        "text": event["text"],
        "emotion_text": cfg.get("emotion_text", event.get("emotion_text")),
        "emotion_weight": cfg.get("emotion_weight", event.get("emotion_weight", 0.6)),
        "speed": cfg.get("speed", event.get("speed", 1.0)),
        "backend": backend,
        "model": cfg.get("model"),
        "reference_path": reference_path,
        "reference_sha256": reference_digest,
        "serve_voice_id": serve_cfg.get("voice_id"),
    }
    # Preserve existing fingerprints for legacy text events with automatic seeds.
    if cfg.get("mode", "text") == "speaker":
        payload.pop("emotion_text")
        payload["mode"] = "speaker"
    if cfg.get("seed", -1) != -1:
        payload["seed"] = cfg["seed"]
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def load_event_state(path: Path) -> dict[str, str]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    events = payload.get("events", {}) if isinstance(payload, dict) else {}
    return events if isinstance(events, dict) else {}


def save_event_state(path: Path, events: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(
        json.dumps({"schema_version": "1.0", "events": events}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(temp, path)


def valid_wav(path: Path) -> bool:
    try:
        if path.stat().st_size <= 44:
            return False
        with path.open("rb") as stream:
            header = stream.read(12)
        return header[:4] == b"RIFF" and header[8:12] == b"WAVE"
    except OSError:
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description="使用 YoVoice CLI/serve 为每条旁白和对白事件生成 WAV")
    parser.add_argument("project_dir", type=Path)
    selector = parser.add_mutually_exclusive_group(required=True)
    selector.add_argument("--shot", help="只处理一个分镜，例如 shot_001")
    selector.add_argument("--serve-event", help="仅通过 serve 生成指定语音事件，不合成分镜")
    selector.add_argument("--all", action="store_true", help="处理全部分镜")
    parser.add_argument("--force", action="store_true", help="重新生成选中分镜的所有语音事件")
    parser.add_argument("--fail-fast", action="store_true", help="遇到错误立即停止")
    parser.add_argument("--dry-run", action="store_true", help="只打印生成计划")
    parser.add_argument("--verbose", action="store_true", help="实际提交时打印 serve 请求详情（--dry-run 默认显示）")
    args = parser.parse_args()

    project_dir = args.project_dir.resolve()
    try:
        story, config = get_project_files(project_dir)
        shots = story.get("shots")
        if not isinstance(shots, list) or not shots:
            raise ProjectError("story.json 中 shots 必须是非空数组")
        all_events = flatten_voice_events(story)
        if args.serve_event is not None:
            selected_events = [event for event in all_events if str(event["id"]) == args.serve_event]
            if len(selected_events) != 1:
                raise ProjectError(f"无法唯一定位语音事件：{args.serve_event}")
        elif args.shot:
            shot_ids = {str(shot["id"]) for shot in shots if str(shot.get("id")) == args.shot}
            if not shot_ids:
                raise ProjectError(f"story.json 中不存在分镜：{args.shot}")
            selected_events = [event for event in all_events if event["shot_id"] in shot_ids]
        else:
            shot_ids = {str(shot["id"]) for shot in shots}
            selected_events = all_events

        tts_cfg = config.get("tts", {})
        if not isinstance(tts_cfg, dict):
            raise ProjectError("render_config.json 的 tts 必须是对象")
        if str(tts_cfg.get("model", "")).strip() != "index-2.5-q8":
            raise ProjectError("render_config.json 的 tts.model 必须设置为 index-2.5-q8")
        backend = str(tts_cfg.get("backend", "cli")).strip().lower()
        if backend not in {"cli", "serve"}:
            raise ProjectError("tts.backend 仅支持 cli 或 serve")
        if args.serve_event is not None and backend != "serve":
            raise ProjectError("--serve-event 需要配置 tts.backend 为 serve")
        cli = resolve_cli(str(tts_cfg.get("cli_path", "yovoice"))) if backend == "cli" else ""
        text_dir = resolve_project_path(project_dir, str(tts_cfg.get("text_dir", "build/tts_text")))
        event_dir = resolve_project_path(project_dir, str(tts_cfg.get("event_output_dir", "assets/voice_events")))
        shot_output_dir = resolve_project_path(project_dir, str(tts_cfg.get("output_dir", "assets/voice")))
        assert text_dir and event_dir and shot_output_dir
        logs_dir = project_dir / "build" / "logs" / "tts"
        timeout_sec = float(tts_cfg.get("timeout_sec", 1800))
        retries = int(tts_cfg.get("retries", 0))
        success = skipped = failed = 0
        event_paths: dict[str, Path] = {}
        event_state_path = project_dir / "build" / "tts_event_state.json"
        event_fingerprints = load_event_state(event_state_path)

        if args.dry_run and backend == "cli":
            print(f"PROJECT_DIR={shlex.quote(os.path.relpath(project_dir))}")

        for event in selected_events:
            event_id = str(event["id"])
            text_path = text_dir / f"{event_id}.txt"
            text_path.parent.mkdir(parents=True, exist_ok=True)
            # story.json is authoritative: refresh the build artifact before cache checks
            # so edits to text never regenerate from a stale TXT file.
            current_text = str(event["text"]).strip() + "\n"
            try:
                existing_text = text_path.read_text(encoding="utf-8-sig")
            except OSError:
                existing_text = ""
            if existing_text != current_text:
                text_path.write_text(current_text, encoding="utf-8")
            final_wav = event_dir / f"{event_id}.wav"
            event_paths[event_id] = final_wav
            try:
                event_cfg, serve_cfg = resolve_event_tts_config(tts_cfg, event)
                event_cfg["_speaker_id"] = event["speaker_id"]
                event_cfg["emotion_text"] = str(event.get("emotion_text", "")).strip()
                if not event_cfg["emotion_text"]:
                    event_cfg["emotion_text"] = "自然、平静，吐字清晰，语气亲切。"
                if backend == "serve" and args.dry_run:
                    sys.stdout.flush()
                    generate_with_serve(
                        project_dir=project_dir, shot={"id": event_id}, text_path=text_path,
                        final_wav=final_wav, tts_cfg=event_cfg, serve_cfg=serve_cfg,
                        dry_run=True, verbose=True,
                    )
                fingerprint = event_fingerprint(event, backend, event_cfg, serve_cfg, project_dir)
                cached_fingerprint = event_fingerprints.get(event_id)
                if valid_wav(final_wav) and not args.force and cached_fingerprint == fingerprint:
                    message = f"[SKIP] {event_id} ({event['speaker_name']}): 文本和合成参数未变化"
                    print(f": {shlex.quote(message)}" if args.dry_run else message)
                    skipped += 1
                    continue
                if final_wav.exists() and not valid_wav(final_wav) and not args.force:
                    print(f"[FAIL] {event_id}: 已有 WAV 无效，确认后使用 --force", file=sys.stderr)
                    failed += 1
                    if args.fail_fast:
                        break
                    continue
                if args.dry_run:
                    if backend == "cli":
                        command = build_command("yovoice", project_dir, text_path, final_wav, event_cfg)
                        print(format_cli_command(command, project_dir))
                    else:
                        command = [
                            "python", "scripts/generate_tts.py", os.path.relpath(project_dir),
                            "--serve-event", event_id,
                        ]
                        if args.force:
                            command.append("--force")
                        print(shlex.join(command))
                    success += 1
                    continue

                if backend == "serve":
                    request_id, elapsed = generate_with_serve(
                        project_dir=project_dir,
                        shot={"id": event_id},
                        text_path=text_path,
                        final_wav=final_wav,
                        tts_cfg=event_cfg,
                        serve_cfg=serve_cfg,
                        force=args.force, verbose=args.verbose,
                    )
                else:
                    temp_wav = temp_output_path(final_wav)
                    temp_wav.unlink(missing_ok=True)
                    command = build_command(cli, project_dir, text_path, temp_wav, event_cfg)
                    result = run_yovoice(
                        command, timeout_sec=timeout_sec, retries=retries,
                        log_path=logs_dir / f"{event_id}.log",
                        expected_output=temp_wav, output_is_json=False,
                    )
                    commit_output(temp_wav, final_wav)
                    elapsed = float(result["elapsed_sec"])
                    request_id = ""
                if not valid_wav(final_wav):
                    raise ProjectError(f"语音事件生成结果不是有效 WAV：{final_wav}")
                event_fingerprints[event_id] = fingerprint
                save_event_state(event_state_path, event_fingerprints)
                print(f"[OK] {event_id} ({event['speaker_name']}): {final_wav}（{elapsed:.1f}s）")
                success += 1
            except ProjectError as exc:
                print(f"[FAIL] {event_id}: {exc}", file=sys.stderr)
                failed += 1
                if args.fail_fast:
                    break

        if args.dry_run:
            message = f"TTS 计划：{success} 条，跳过 {skipped}，失败 {failed}；后端={backend}"
            print(f"\n: {shlex.quote(message)}")
            return 1 if failed else 0

        if failed:
            print(f"\nTTS 事件生成失败：成功 {success}，跳过 {skipped}，失败 {failed}。未覆盖对应旧分镜 WAV。")
            return 1

        if args.serve_event is not None:
            return 0

        # Rebuild only selected shots after every event for that shot is available.
        timeline_path = project_dir / "build" / "voice_timeline.json"
        timeline_shots = read_voice_timeline(timeline_path)
        ffmpeg = require_tool("ffmpeg")
        ffprobe = require_tool("ffprobe")
        events_by_shot: dict[str, list[dict[str, Any]]] = {shot_id: [] for shot_id in shot_ids}
        for event in selected_events:
            events_by_shot.setdefault(str(event["shot_id"]), []).append(event)
        shot_by_id = {str(shot["id"]): shot for shot in shots}
        for shot_id, events in events_by_shot.items():
            paths = {
                str(event["id"]): event_dir / f"{event['id']}.wav"
                for event in events
            }
            if not all(valid_wav(path) for path in paths.values()):
                raise ProjectError(f"分镜 {shot_id} 的部分语音事件尚未生成，无法组装")
            shot_wav = shot_output_dir / f"{shot_id}.wav"
            assembled = assemble_shot_audio(
                shot_id=shot_id, events=events, event_paths=paths,
                output_path=shot_wav, ffmpeg=ffmpeg, ffprobe=ffprobe,
                silent_duration_sec=float(shot_by_id[shot_id].get("estimated_seconds", 3.0)),
            )
            assembled["voice_signature"] = voice_signature(shot_by_id[shot_id])
            timeline_shots[shot_id] = assembled
            print(f"[ASSEMBLED] {shot_id}: {shot_wav}（{assembled['duration_sec']:.2f}s）")

        write_voice_timeline(timeline_path, timeline_shots)
        print(f"\nTTS 完成：成功 {success}，跳过 {skipped}，失败 {failed}")
        print(f"音频时间轴：{timeline_path}")
        return 0
    except (ProjectError, ValueError, TypeError, KeyError, OSError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
