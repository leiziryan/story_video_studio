#!/usr/bin/env python3
"""Generate per-event speech with YoVoice CLI or persistent serve backend."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

from common import ProjectError, get_project_files, require_tool
from voice_events import flatten_voice_events
from voice_timeline import assemble_shot_audio, read_voice_timeline, write_voice_timeline
from yovoice_serve_client import generate_with_serve
from yovoice_utils import (
    build_common_data_args, cli_option_value, commit_output, resolve_cli,
    resolve_project_path, run_yovoice, temp_output_path,
)


def resolve_event_tts_config(
    tts_cfg: dict[str, Any], event: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Merge global defaults, legacy shot overrides, voice profile and event override."""
    speaker_id = str(event["speaker_id"])
    shot_id = str(event["shot_id"])
    event_id = str(event["id"])
    reserved = {"voices", "by_shot", "by_event", "serve", "backend", "text_dir", "output_dir"}
    merged = {key: value for key, value in tts_cfg.items() if key not in reserved}

    by_shot = tts_cfg.get("by_shot", {})
    shot_cfg = by_shot.get(shot_id, {}) if isinstance(by_shot, dict) else {}
    if not isinstance(shot_cfg, dict):
        raise ProjectError(f"tts.by_shot.{shot_id} 必须是对象")

    voices = tts_cfg.get("voices", {})
    if voices is not None and not isinstance(voices, dict):
        raise ProjectError("tts.voices 必须是按 speaker_id 索引的对象")
    voice_cfg = voices.get(speaker_id, {}) if isinstance(voices, dict) else {}
    if not isinstance(voice_cfg, dict):
        raise ProjectError(f"tts.voices.{speaker_id} 必须是对象")

    by_event = tts_cfg.get("by_event", {})
    event_cfg = by_event.get(event_id, {}) if isinstance(by_event, dict) else {}
    if not isinstance(event_cfg, dict):
        raise ProjectError(f"tts.by_event.{event_id} 必须是对象")

    global_options = tts_cfg.get("options", {})
    if not isinstance(global_options, dict):
        raise ProjectError("tts.options 必须是对象")
    merged.update(shot_cfg)
    merged.update({key: value for key, value in voice_cfg.items() if key not in {"serve", "options"}})
    merged.update({key: value for key, value in event_cfg.items() if key not in {"serve", "options"}})

    options: dict[str, Any] = dict(global_options)
    for config in (shot_cfg, voice_cfg, event_cfg):
        overrides = config.get("options", {})
        if overrides and not isinstance(overrides, dict):
            raise ProjectError("TTS options 覆盖值必须是 JSON 对象")
        if isinstance(overrides, dict):
            options.update(overrides)
    merged["options"] = options

    serve_cfg = dict(tts_cfg.get("serve", {}) or {})
    if not isinstance(tts_cfg.get("serve", {}), dict):
        raise ProjectError("tts.serve 必须是对象")
    for config in (shot_cfg, voice_cfg, event_cfg):
        override = config.get("serve", {})
        if override:
            if not isinstance(override, dict):
                raise ProjectError("TTS serve 覆盖配置必须是 JSON 对象")
            serve_cfg.update(override)
    for config in (shot_cfg, voice_cfg, event_cfg):
        if config.get("voice_id") is not None:
            serve_cfg["voice_id"] = config["voice_id"]
    serve_cfg["reference_voice_name"] = f"{speaker_id}"
    merged["serve"] = serve_cfg
    return merged, serve_cfg


def build_command(
    cli: str, project_dir: Path, text_path: Path, temp_wav: Path,
    cfg: dict[str, Any],
) -> list[str]:
    model = str(cfg.get("model", "")).strip()
    if not model:
        raise ProjectError("tts.model 未配置，例如 cosyvoice3-0.5b-q8")
    command = [cli, "generate", "--model", model, "--text-file", str(text_path.resolve())]
    reference = resolve_project_path(project_dir, cfg.get("reference"), required=False)
    if reference:
        if not reference.is_file():
            raise ProjectError(f"TTS 参考音频不存在：{reference}")
        command.extend(["--reference", str(reference)])
    elif model.startswith("cosyvoice3"):
        raise ProjectError(f"CosyVoice3 要求为声音角色 {cfg.get('_speaker_id', '')} 配置 tts.voices.<speaker_id>.reference")
    reference_text = str(cfg.get("reference_text", "")).strip()
    if reference_text:
        command.extend(["--reference-text", reference_text])
    for key in ("voice", "voice_description", "language"):
        value = str(cfg.get(key, "")).strip()
        if key == "voice_description" and model.lower().startswith("cosyvoice3") and reference_text:
            # Reference-clone mode wins over instruction-mode voice descriptions.
            continue
        if value:
            flag = "--" + key.replace("_", "-")
            command.extend([flag, value])
    options = cfg.get("options", {})
    if not isinstance(options, dict):
        raise ProjectError("TTS options 必须是 JSON 对象")
    for key, value in options.items():
        command.extend(["--option", f"{key}={cli_option_value(value)}"])
    extra_args = cfg.get("extra_args", [])
    if not isinstance(extra_args, list) or not all(isinstance(x, (str, int, float)) for x in extra_args):
        raise ProjectError("tts.extra_args 必须是字符串/数字数组")
    command.extend(str(value) for value in extra_args)
    command.extend(["--output", str(temp_wav.resolve())])
    command.extend(build_common_data_args(cfg.get("data_dir")))
    return command


def event_fingerprint(
    event: dict[str, Any],
    backend: str,
    cfg: dict[str, Any],
    serve_cfg: dict[str, Any],
    project_dir: Path,
) -> str:
    """Fingerprint every input that can change the generated event audio."""
    reference = resolve_project_path(project_dir, cfg.get("reference"), required=False)
    reference_digest = None
    reference_path = str(reference) if reference else str(cfg.get("reference") or "")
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
        "backend": backend,
        "model": cfg.get("model"),
        "reference_path": reference_path,
        "reference_sha256": reference_digest,
        "reference_text": cfg.get("reference_text"),
        "voice": cfg.get("voice"),
        "voice_description": cfg.get("voice_description"),
        "language": cfg.get("language"),
        "options": cfg.get("options", {}),
        "extra_args": cfg.get("extra_args", []),
        "data_dir": cfg.get("data_dir"),
        "serve_voice_id": serve_cfg.get("voice_id"),
    }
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
    selector.add_argument("--all", action="store_true", help="处理全部分镜")
    parser.add_argument("--force", action="store_true", help="重新生成选中分镜的所有语音事件")
    parser.add_argument("--fail-fast", action="store_true", help="遇到错误立即停止")
    parser.add_argument("--dry-run", action="store_true", help="只打印生成计划")
    args = parser.parse_args()

    project_dir = args.project_dir.resolve()
    try:
        story, config = get_project_files(project_dir)
        shots = story.get("shots")
        if not isinstance(shots, list) or not shots:
            raise ProjectError("story.json 中 shots 必须是非空数组")
        all_events = flatten_voice_events(story)
        if args.shot:
            shot_ids = {str(shot["id"]) for shot in shots if str(shot.get("id")) == args.shot}
            if not shot_ids:
                raise ProjectError(f"story.json 中不存在分镜：{args.shot}")
        else:
            shot_ids = {str(shot["id"]) for shot in shots}
        selected_events = [event for event in all_events if event["shot_id"] in shot_ids]

        tts_cfg = config.get("tts", {})
        if not isinstance(tts_cfg, dict):
            raise ProjectError("render_config.json 的 tts 必须是对象")
        backend = str(tts_cfg.get("backend", "cli")).strip().lower()
        if backend not in {"cli", "serve"}:
            raise ProjectError("tts.backend 仅支持 cli 或 serve")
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
                dynamic_delivery = "，".join(
                    part for part in (
                        str(event.get("emotion", "")).strip(),
                        str(event.get("delivery", "")).strip(),
                    ) if part
                )
                profile_description = str(
                    event.get("voice_description") or event_cfg.get("voice_description") or ""
                ).strip()
                model_name = str(event_cfg.get("model", "")).strip().lower()
                reference_text = str(event_cfg.get("reference_text", "")).strip()

                # CosyVoice3 treats reference-text cloning and voice-description
                # instruction as mutually exclusive synthesis modes. When a
                # reference transcript is configured, preserve the per-speaker
                # reference voice and do not send the event delivery hints.
                use_reference_clone = model_name.startswith("cosyvoice3") and bool(reference_text)
                if use_reference_clone:
                    event_cfg.pop("voice_description", None)
                elif dynamic_delivery or profile_description:
                    event_cfg["voice_description"] = "；".join(
                        part for part in (profile_description, dynamic_delivery) if part
                    )
                fingerprint = event_fingerprint(event, backend, event_cfg, serve_cfg, project_dir)
                cached_fingerprint = event_fingerprints.get(event_id)
                if valid_wav(final_wav) and not args.force and cached_fingerprint == fingerprint:
                    print(f"[SKIP] {event_id} ({event['speaker_name']}): 文本和音色参数未变化")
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
                        command = build_command(cli, project_dir, text_path, final_wav, event_cfg)
                        print("[DRY-RUN] " + " ".join(repr(part) for part in command))
                    else:
                        print(
                            f"[DRY-RUN] serve event={event_id} speaker={event['speaker_id']} "
                            f"model={event_cfg.get('model')} reference={event_cfg.get('reference') or serve_cfg.get('voice_id')}"
                        )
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
                        force=args.force,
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
            print(f"\nTTS 计划：{success} 条，跳过 {skipped}，失败 {failed}；后端={backend}")
            return 1 if failed else 0

        if failed:
            print(f"\nTTS 事件生成失败：成功 {success}，跳过 {skipped}，失败 {failed}。未覆盖对应旧分镜 WAV。")
            return 1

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
