#!/usr/bin/env python3
"""Generate per-shot WAV files with YoVoice CLI."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from common import ProjectError, get_project_files
from yovoice_serve_client import generate_with_serve
from yovoice_utils import (
    build_common_data_args, cli_option_value, commit_output, resolve_cli,
    resolve_project_path, run_yovoice, select_shots, temp_output_path, validate_shots,
)


def build_command(
    cli: str, project_dir: Path, text_path: Path, temp_wav: Path,
    cfg: dict[str, Any], shot_cfg: dict[str, Any],
) -> list[str]:
    merged = dict(cfg)
    merged.update(shot_cfg)
    # Per-shot option keys override matching global options without dropping the rest.
    global_options = cfg.get("options", {}) if isinstance(cfg.get("options", {}), dict) else {}
    shot_options = shot_cfg.get("options", {}) if isinstance(shot_cfg.get("options", {}), dict) else {}
    merged["options"] = {**global_options, **shot_options}
    model = str(merged.get("model", "")).strip()
    if not model:
        raise ProjectError("tts.model 未配置，例如 cosyvoice3-0.5b-q8")
    command = [cli, "generate", "--model", model, "--text-file", str(text_path.resolve())]
    reference = resolve_project_path(project_dir, merged.get("reference"), required=False)
    if reference:
        if not reference.is_file():
            raise ProjectError(f"TTS 参考音频不存在：{reference}")
        command.extend(["--reference", str(reference)])
    elif model.startswith("cosyvoice3"):
        raise ProjectError(f"CosyVoice3 要求配置 tts.reference：分镜 {shot_cfg.get('id', '')}")
    reference_text = str(merged.get("reference_text", "")).strip()
    if reference_text:
        command.extend(["--reference-text", reference_text])
    voice = str(merged.get("voice", "")).strip()
    if voice:
        command.extend(["--voice", voice])
    voice_description = str(merged.get("voice_description", "")).strip()
    if voice_description:
        command.extend(["--voice-description", voice_description])
    language = str(merged.get("language", "")).strip()
    if language:
        command.extend(["--language", language])
    options = merged.get("options", {})
    if not isinstance(options, dict):
        raise ProjectError("tts.options 必须是 JSON 对象，例如 {\"speed\": 1.0}")
    for key, value in options.items():
        command.extend(["--option", f"{key}={cli_option_value(value)}"])
    extra_args = merged.get("extra_args", [])
    if not isinstance(extra_args, list) or not all(isinstance(x, (str, int, float)) for x in extra_args):
        raise ProjectError("tts.extra_args 必须是字符串/数字数组")
    command.extend(str(x) for x in extra_args)
    command.extend(["--output", str(temp_wav.resolve())])
    command.extend(build_common_data_args(merged.get("data_dir")))
    return command


def main() -> int:
    parser = argparse.ArgumentParser(description="使用 YoVoice CLI 为单个或全部分镜生成 WAV")
    parser.add_argument("project_dir", type=Path)
    selector = parser.add_mutually_exclusive_group(required=True)
    selector.add_argument("--shot", help="只处理一个分镜，例如 shot_001")
    selector.add_argument("--all", action="store_true", help="处理全部分镜")
    parser.add_argument("--force", action="store_true", help="重新生成；成功后才替换已有 WAV")
    parser.add_argument("--fail-fast", action="store_true", help="批量遇到错误时立即停止")
    parser.add_argument("--dry-run", action="store_true", help="只打印命令，不实际调用 YoVoice")
    args = parser.parse_args()

    project_dir = args.project_dir.resolve()
    try:
        story, config = get_project_files(project_dir)
        shots = validate_shots(story)
        selected = select_shots(shots, args.shot, args.all)
        tts_cfg = config.get("tts", {})
        if not isinstance(tts_cfg, dict):
            raise ProjectError("render_config.json 的 tts 必须是对象")
        backend = str(tts_cfg.get("backend", "cli")).strip().lower()
        if backend not in {"cli", "serve"}:
            raise ProjectError("tts.backend 仅支持 cli 或 serve")
        cli = resolve_cli(str(tts_cfg.get("cli_path", "yovoice"))) if backend == "cli" else ""
        serve_cfg = tts_cfg.get("serve", {})
        if backend == "serve" and not isinstance(serve_cfg, dict):
            raise ProjectError("tts.serve 必须是 JSON 对象")
        text_dir_value = str(tts_cfg.get("text_dir", "build/tts_text"))
        output_dir_value = str(tts_cfg.get("output_dir", "assets/voice"))
        text_dir = resolve_project_path(project_dir, text_dir_value)
        output_dir = resolve_project_path(project_dir, output_dir_value)
        assert text_dir is not None and output_dir is not None
        timeout_sec = float(tts_cfg.get("timeout_sec", 1800))
        retries = int(tts_cfg.get("retries", 0))
        logs_dir = project_dir / "build" / "logs" / "tts"
        success = skipped = failed = 0

        for shot in selected:
            shot_id = str(shot["id"])
            text_path = text_dir / f"{shot_id}.txt"
            final_wav = output_dir / f"{shot_id}.wav"
            if not text_path.is_file():
                print(f"[FAIL] {shot_id}: 找不到旁白 TXT：{text_path}")
                failed += 1
                if args.fail_fast:
                    break
                continue
            if final_wav.exists() and not args.force:
                try:
                    with final_wav.open("rb") as stream:
                        header = stream.read(12)
                    valid_existing = final_wav.stat().st_size > 44 and header[:4] == b"RIFF" and header[8:12] == b"WAVE"
                except OSError:
                    valid_existing = False
                if valid_existing:
                    print(f"[SKIP] {shot_id}: WAV 已存在，跳过（需要重做时使用 --force）")
                    skipped += 1
                else:
                    print(f"[FAIL] {shot_id}: 已有 WAV 文件无效；确认后使用 --force 重新生成", file=sys.stderr)
                    failed += 1
                continue
            shot_cfg = tts_cfg.get("by_shot", {}).get(shot_id, {}) if isinstance(tts_cfg.get("by_shot", {}), dict) else {}
            if not isinstance(shot_cfg, dict):
                raise ProjectError(f"tts.by_shot.{shot_id} 必须是对象")
            if backend == "serve":
                try:
                    request_id, elapsed = generate_with_serve(
                        project_dir=project_dir, shot=shot, text_path=text_path,
                        final_wav=final_wav, tts_cfg=tts_cfg,
                        serve_cfg=serve_cfg, force=args.force, dry_run=args.dry_run,
                    )
                    if args.dry_run:
                        print(f"[DRY-RUN] {shot_id}: {request_id}")
                    else:
                        print(f"[OK] {shot_id}: {final_wav}（serve requestId={request_id}，{elapsed:.1f}s）")
                    success += 1
                except ProjectError as exc:
                    print(f"[FAIL] {shot_id}: {exc}", file=sys.stderr)
                    failed += 1
                    if args.fail_fast:
                        break
                continue

            temp_wav = temp_output_path(final_wav)
            temp_wav.unlink(missing_ok=True)
            command = build_command(cli, project_dir, text_path, temp_wav, tts_cfg, shot_cfg)
            if args.dry_run:
                print("[DRY-RUN] " + " ".join(repr(x) for x in command))
                success += 1
                continue
            try:
                result = run_yovoice(
                    command, timeout_sec=timeout_sec, retries=retries,
                    log_path=logs_dir / f"{shot_id}.log", expected_output=temp_wav,
                    output_is_json=False,
                )
                commit_output(temp_wav, final_wav)
                print(f"[OK] {shot_id}: {final_wav}（{result['elapsed_sec']:.1f}s）")
                success += 1
            except ProjectError as exc:
                temp_wav.unlink(missing_ok=True)
                print(f"[FAIL] {shot_id}: {exc}", file=sys.stderr)
                failed += 1
                if args.fail_fast:
                    break

        print(f"\nTTS 完成：成功/待执行 {success}，跳过 {skipped}，失败 {failed}")
        print(f"日志目录：{logs_dir}")
        return 1 if failed else 0
    except (ProjectError, ValueError, TypeError, KeyError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
