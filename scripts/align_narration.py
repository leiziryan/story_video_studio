#!/usr/bin/env python3
"""Generate per-character/word timing JSON with YoVoice transcribe."""
from __future__ import annotations

import argparse
import difflib
import json
import sys
from pathlib import Path
from typing import Any

from common import ProjectError, find_voice, get_project_files
from subtitle_builder import is_punctuation, normalize_text
from yovoice_utils import (
    build_common_data_args, commit_output, resolve_cli, run_yovoice,
    select_shots, temp_output_path, validate_shots,
)


def reference_text(project_dir: Path, tts_cfg: dict[str, Any], shot: dict[str, Any]) -> str:
    """The TTS input TXT is the ground truth for what the audio says; narration is the fallback."""
    text_dir = "build/tts_text"
    if isinstance(tts_cfg, dict) and tts_cfg.get("text_dir"):
        text_dir = str(tts_cfg["text_dir"])
    path = project_dir / text_dir / f"{shot['id']}.txt"
    if path.is_file():
        return path.read_text(encoding="utf-8-sig").strip()
    return str(shot.get("narration", "")).strip()


def correct_alignment_payload(words: list[Any], source_text: str) -> tuple[str, int]:
    """Force-align ASR character timings against the TTS input text, in place.

    Returns (status, fix_count):
    - "match": characters already agree (punctuation differences are ignored);
    - "corrected": only same-length substitutions were needed (homophones); tokens
      rewritten to the source characters, timestamps untouched;
    - "drift": ASR dropped or inserted characters, so the character-to-timing
      mapping is untrustworthy and nothing is rewritten.
    """
    ref = normalize_text(source_text)
    if not ref:
        return "match", 0
    slots: list[tuple[int, int]] = []
    timed_chars: list[str] = []
    for index, item in enumerate(words):
        if not isinstance(item, dict):
            return "drift", 0
        token = str(item.get("word", item.get("text", "")))
        for offset, char in enumerate(token):
            if char.isspace() or is_punctuation(char):
                continue
            slots.append((index, offset))
            timed_chars.append(char)
    timed = "".join(timed_chars)
    if not timed:
        return "drift", 0
    if timed == ref:
        return "match", 0

    replacements: dict[tuple[int, int], str] = {}
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=ref, b=timed, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        if tag != "replace" or (i2 - i1) != (j2 - j1):
            return "drift", 0
        for step in range(i2 - i1):
            if timed_chars[j1 + step] != ref[i1 + step]:
                replacements[slots[j1 + step]] = ref[i1 + step]

    per_word: dict[int, dict[int, str]] = {}
    for (index, offset), char in replacements.items():
        per_word.setdefault(index, {})[offset] = char
    for index, edits in per_word.items():
        key = "word" if "word" in words[index] else "text"
        chars = list(str(words[index][key]))
        for offset, char in edits.items():
            chars[offset] = char
        words[index][key] = "".join(chars)
    return "corrected", len(replacements)


def main() -> int:
    parser = argparse.ArgumentParser(description="使用 YoVoice transcribe 为单个或全部分镜生成逐字时间戳 JSON")
    parser.add_argument("project_dir", type=Path)
    selector = parser.add_mutually_exclusive_group(required=True)
    selector.add_argument("--shot", help="只处理一个分镜，例如 shot_001")
    selector.add_argument("--all", action="store_true", help="处理全部分镜")
    parser.add_argument("--force", action="store_true", help="重新对齐；成功后才替换已有 JSON")
    parser.add_argument("--fail-fast", action="store_true", help="批量遇到错误时立即停止")
    parser.add_argument("--dry-run", action="store_true", help="只打印命令，不实际调用 YoVoice")
    args = parser.parse_args()

    project_dir = args.project_dir.resolve()
    try:
        story, config = get_project_files(project_dir)
        shots = validate_shots(story)
        selected = select_shots(shots, args.shot, args.all)
        align_cfg = config.get("alignment", {})
        if not isinstance(align_cfg, dict):
            raise ProjectError("render_config.json 的 alignment 必须是对象")
        tts_cfg = config.get("tts", {})
        fallback_cli = tts_cfg.get("cli_path", "yovoice") if isinstance(tts_cfg, dict) else "yovoice"
        cli_value = str(align_cfg.get("cli_path", fallback_cli))
        cli = None  # resolved on first actual transcribe so pure JSON repair works without the CLI
        output_dir = project_dir / str(align_cfg.get("output_dir", "build/alignment"))
        timeout_sec = float(align_cfg.get("timeout_sec", 1800))
        retries = int(align_cfg.get("retries", 0))
        logs_dir = project_dir / "build" / "logs" / "alignment"
        extra_args = align_cfg.get("extra_args", [])
        if not isinstance(extra_args, list) or not all(isinstance(x, (str, int, float)) for x in extra_args):
            raise ProjectError("alignment.extra_args 必须是字符串/数字数组")
        success = skipped = failed = 0
        expected_model = str(align_cfg.get("expected_default_model", "")).strip()
        if expected_model:
            print(f"[INFO] 请确认 YoVoice Settings > Models > Defaults 使用：{expected_model}。transcribe CLI 按 YoVoice 默认识别模型执行。")

        for shot in selected:
            shot_id = str(shot["id"])
            source_text = reference_text(project_dir, tts_cfg, shot)
            voice_path = find_voice(project_dir, shot_id)
            if voice_path is None:
                print(f"[FAIL] {shot_id}: 找不到 assets/voice/{shot_id}.wav")
                failed += 1
                if args.fail_fast:
                    break
                continue
            final_json = output_dir / f"{shot_id}.json"
            if final_json.exists() and not args.force:
                try:
                    existing = json.loads(final_json.read_text(encoding="utf-8-sig"))
                    valid_existing = isinstance(existing, dict) and isinstance(existing.get("words"), list) and bool(existing["words"])
                except (OSError, ValueError, TypeError):
                    valid_existing = False
                if valid_existing:
                    status, fixed = correct_alignment_payload(existing["words"], source_text)
                    if status == "corrected":
                        existing["text"] = source_text
                        repair_temp = temp_output_path(final_json)
                        repair_temp.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
                        commit_output(repair_temp, final_json)
                        print(f"[FIX] {shot_id}: 已有 JSON 中 {fixed} 个字与 TTS 文本不符，已按 tts_text 修正（时间戳不变）")
                    elif status == "drift":
                        print(f"[WARN] {shot_id}: 已有 JSON 与 TTS 文本无法逐字对齐（疑似漏字/多字），字幕将回退识别文本，请人工检查", file=sys.stderr)
                    print(f"[SKIP] {shot_id}: 对齐 JSON 已存在，跳过（需要重做时使用 --force）")
                    skipped += 1
                else:
                    print(f"[FAIL] {shot_id}: 已有 JSON 缺少有效 words[]；确认后使用 --force 重新对齐", file=sys.stderr)
                    failed += 1
                continue
            if cli is None and not args.dry_run:
                try:
                    cli = resolve_cli(cli_value)
                except ProjectError as exc:
                    print(f"[FAIL] {shot_id}: {exc}", file=sys.stderr)
                    failed += 1
                    if args.fail_fast:
                        break
                    continue
            temp_json = temp_output_path(final_json)
            temp_json.unlink(missing_ok=True)
            command = [cli or cli_value, "transcribe", str(voice_path.resolve()), "--output", str(temp_json.resolve())]
            command.extend(str(x) for x in extra_args)
            command.extend(build_common_data_args(align_cfg.get("data_dir")))
            if args.dry_run:
                print("[DRY-RUN] " + " ".join(repr(x) for x in command))
                success += 1
                continue
            try:
                result = run_yovoice(
                    command, timeout_sec=timeout_sec, retries=retries,
                    log_path=logs_dir / f"{shot_id}.log", expected_output=temp_json,
                    output_is_json=True,
                )
                payload: dict[str, Any]
                payload = json.loads(temp_json.read_text(encoding="utf-8-sig"))
                status, fixed = correct_alignment_payload(payload.get("words", []), source_text)
                if status == "corrected":
                    payload["text"] = source_text
                    temp_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
                    print(f"[FIX] {shot_id}: ASR 识别文字与 TTS 文本有 {fixed} 处差异，已按 tts_text 逐字对齐修正（时间戳不变）")
                elif status == "drift":
                    print(
                        f"[WARN] {shot_id}: ASR 与 TTS 文本字数不符（疑似漏念/多识别），无法逐字修正；"
                        f"JSON 保留识别文本，字幕将回退识别文字，请人工检查",
                        file=sys.stderr,
                    )
                commit_output(temp_json, final_json)
                print(f"[OK] {shot_id}: {final_json}（{result['elapsed_sec']:.1f}s，{len(payload['words'])} 个对齐单元）")
                success += 1
            except (ProjectError, OSError, ValueError) as exc:
                temp_json.unlink(missing_ok=True)
                print(f"[FAIL] {shot_id}: {exc}", file=sys.stderr)
                failed += 1
                if args.fail_fast:
                    break

        print(f"\n时间戳生成完成：成功/待执行 {success}，跳过 {skipped}，失败 {failed}")
        print(f"JSON 目录：{output_dir}")
        print(f"日志目录：{logs_dir}")
        return 1 if failed else 0
    except (ProjectError, ValueError, TypeError, KeyError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
