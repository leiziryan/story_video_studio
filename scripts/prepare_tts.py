#!/usr/bin/env python3
"""Export one narration TXT per storyboard shot for YOVOICE/CosyVoice."""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

from common import ProjectError, get_project_files


def main() -> int:
    parser = argparse.ArgumentParser(description="导出每个分镜的 TTS 文本和清单")
    parser.add_argument("project_dir", type=Path, help="项目目录，例如 projects/demo")
    args = parser.parse_args()

    project_dir = args.project_dir.resolve()
    try:
        story, _ = get_project_files(project_dir)
        shots = story.get("shots")
        if not isinstance(shots, list) or not shots:
            raise ProjectError("story.json 中 shots 必须是非空数组")

        output_dir = project_dir / "build" / "tts_text"
        output_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = project_dir / "build" / "tts_manifest.csv"
        combined_path = project_dir / "build" / "narration_all.txt"

        seen_ids: set[str] = set()
        rows: list[dict[str, str]] = []
        combined: list[str] = []
        for index, shot in enumerate(shots, start=1):
            if not isinstance(shot, dict):
                raise ProjectError(f"shots[{index - 1}] 必须是对象")
            shot_id = str(shot.get("id", "")).strip()
            narration = str(shot.get("narration", "")).strip()
            if not shot_id:
                raise ProjectError(f"第 {index} 个分镜缺少 id")
            if shot_id in seen_ids:
                raise ProjectError(f"分镜 ID 重复：{shot_id}")
            if not narration:
                raise ProjectError(f"分镜 {shot_id} 缺少 narration")
            seen_ids.add(shot_id)

            txt_path = output_dir / f"{shot_id}.txt"
            txt_path.write_text(narration + "\n", encoding="utf-8")
            expected_wav = project_dir / "assets" / "voice" / f"{shot_id}.wav"
            rows.append({
                "shot_id": shot_id,
                "title": str(shot.get("title", "")),
                "narration_text": narration,
                "text_file": str(txt_path.relative_to(project_dir)),
                "expected_voice_file": str(expected_wav.relative_to(project_dir)),
            })
            combined.append(f"[{shot_id}]\n{narration}")

        with manifest_path.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
        combined_path.write_text("\n\n".join(combined) + "\n", encoding="utf-8")

        print(f"已导出 {len(rows)} 条分镜旁白：{output_dir}")
        print(f"TTS 清单：{manifest_path}")
        print("请在 YOVOICE 中逐条使用 TXT 生成语音，并按 shot_id 命名 WAV。")
        return 0
    except ProjectError as exc:
        print(f"错误：{exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
