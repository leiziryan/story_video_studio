#!/usr/bin/env python3
"""Export one TXT per voice event for the configured YoVoice backend."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from common import ProjectError, get_project_files
from voice_events import flatten_voice_events, resolve_event_tts_controls


def main() -> int:
    parser = argparse.ArgumentParser(description="导出每个旁白/对白事件的 TTS 文本和清单")
    parser.add_argument("project_dir", type=Path, help="项目目录，例如 projects/demo")
    args = parser.parse_args()
    project_dir = args.project_dir.resolve()

    try:
        story, config = get_project_files(project_dir)
        events = flatten_voice_events(story)
        tts_config = config.get("tts", {})
        if not isinstance(tts_config, dict):
            raise ProjectError("render_config.json 的 tts 必须是对象")
        text_dir_value = str(tts_config.get("text_dir", "build/tts_text"))
        event_dir_value = str(tts_config.get("event_output_dir", "assets/voice_events"))
        shot_dir_value = str(tts_config.get("output_dir", "assets/voice"))
        output_dir = project_dir / text_dir_value
        output_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = project_dir / "build" / "tts_manifest.csv"
        manifest_json_path = project_dir / "build" / "tts_manifest.json"

        rows: list[dict[str, str]] = []
        manifest_events: list[dict[str, object]] = []
        combined: list[str] = []
        for event in events:
            controls = resolve_event_tts_controls(tts_config, event)
            event_id = str(event["id"])
            txt_path = output_dir / f"{event_id}.txt"
            txt_path.write_text(str(event["text"]).strip() + "\n", encoding="utf-8")
            event_voice = project_dir / event_dir_value / f"{event_id}.wav"
            shot_voice = project_dir / shot_dir_value / f"{event['shot_id']}.wav"
            row = {
                "shot_id": str(event["shot_id"]),
                "shot_no": str(event["shot_no"]),
                "event_id": event_id,
                "sequence_in_shot": str(event["sequence_in_shot"]),
                "event_type": str(event["type"]),
                "speaker_id": str(event["speaker_id"]),
                "speaker_name": str(event["speaker_name"]),
                "text": str(event["text"]),
                "emotion_text": str(event["emotion_text"]),
                "mode": controls["mode"],
                "seed": str(controls["seed"]),
                "emotion_weight": str(controls["emotion_weight"]),
                "speed": str(controls["speed"]),
                "text_file": str(txt_path.relative_to(project_dir)),
                "expected_event_wav": str(event_voice.relative_to(project_dir)),
                "expected_shot_wav": str(shot_voice.relative_to(project_dir)),
                "pause_after_sec": str(event["pause_after_sec"]),
            }
            rows.append(row)
            manifest_events.append({**event, **controls, **{
                "text_file": row["text_file"],
                "expected_event_wav": row["expected_event_wav"],
                "expected_shot_wav": row["expected_shot_wav"],
            }})
            combined.append(f"[{event['shot_id']} / {event_id} / {event['speaker_name']}]\n{event['text']}")

        fieldnames = ["shot_id", "shot_no", "event_id", "sequence_in_shot", "event_type", "speaker_id", "speaker_name", "text", "emotion_text", "mode", "emotion_weight", "speed", "seed", "text_file", "expected_event_wav", "expected_shot_wav", "pause_after_sec"]
        with manifest_path.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
        manifest_json_path.write_text(
            json.dumps({"schema_version": "1.0", "events": manifest_events}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        (project_dir / "build" / "narration_all.txt").write_text(
            "\n\n".join(combined) + "\n", encoding="utf-8"
        )

        print(f"已导出 {len(events)} 条语音事件：{output_dir}")
        print(f"TTS 清单：{manifest_path}")
        print(f"JSON 清单：{manifest_json_path}")
        return 0
    except (ProjectError, ValueError, TypeError, KeyError, OSError) as exc:
        print(f"错误：{exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
