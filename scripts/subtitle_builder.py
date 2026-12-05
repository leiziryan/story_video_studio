#!/usr/bin/env python3
"""Build aligned SRT and ASS karaoke subtitles from YoVoice JSON output."""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any

from common import ProjectError, find_voice, get_project_files, probe_duration, require_tool

PUNCTUATION = set("，。！？、；：,.!?;:…—-（）()[]【】《》“”\"'‘’·「」『』")


def ass_time(seconds: float) -> str:
    value = max(0, int(round(seconds * 100)))  # ASS centiseconds
    hours, rem = divmod(value, 360000)
    minutes, rem = divmod(rem, 6000)
    secs, centis = divmod(rem, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{centis:02d}"


def srt_time(seconds: float) -> str:
    value = max(0, int(round(seconds * 1000)))
    hours, rem = divmod(value, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, millis = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def is_punctuation(char: str) -> bool:
    return char in PUNCTUATION or unicodedata.category(char).startswith("P")


def normalize_text(text: str) -> str:
    return "".join(c for c in text if not c.isspace() and not is_punctuation(c))


def load_alignment(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ProjectError(f"无法读取对齐文件 {path}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("words"), list) or not data["words"]:
        raise ProjectError(f"对齐文件缺少非空 words 数组：{path}")
    return data


def flatten_word_timings(words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    units: list[dict[str, Any]] = []
    last_start = -1.0
    for index, item in enumerate(words):
        if not isinstance(item, dict):
            raise ProjectError(f"words[{index}] 必须是对象")
        token = str(item.get("word", item.get("text", "")))
        if not token:
            continue
        try:
            start, end = float(item["start"]), float(item["end"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ProjectError(f"words[{index}] 缺少有效 start/end") from exc
        if start < 0 or end <= start or start + 0.02 < last_start:
            raise ProjectError(f"words[{index}] 时间戳无效或非单调：{start} - {end}")
        last_start = start
        # YoVoice/Qwen often returns one Chinese character per unit. If a model
        # returns a multi-character token, distribute its interval evenly.
        chars = list(token)
        unit_duration = (end - start) / len(chars)
        for offset, char in enumerate(chars):
            if char.isspace() or is_punctuation(char):
                continue
            char_start = start + offset * unit_duration
            char_end = start + (offset + 1) * unit_duration
            units.append({"text": char, "start": char_start, "end": char_end})
    if not units:
        raise ProjectError("对齐文件 words 中没有可用文字")
    return units


def attach_source_punctuation(
    units: list[dict[str, Any]], source_text: str, recognized_text: str
) -> tuple[list[dict[str, Any]], bool]:
    """Use exact source punctuation only when its non-punctuation text matches timings."""
    timed_text = "".join(str(unit["text"]) for unit in units)
    source_matches = normalize_text(source_text) == normalize_text(timed_text)
    text = source_text if source_matches else recognized_text
    if normalize_text(text) != normalize_text(timed_text):
        text = timed_text
        source_matches = False

    output: list[dict[str, Any]] = []
    cursor = 0
    for char in text:
        if char.isspace():
            continue
        if is_punctuation(char):
            if output:
                output[-1]["text"] += char
            else:
                # Leading punctuation is rare; assign it to the first unit.
                if units:
                    unit = dict(units[0])
                    unit["text"] = char + unit["text"]
                    output.append(unit)
                    cursor = 1
            continue
        if cursor < len(units):
            unit = dict(units[cursor])
            unit["text"] = char
            output.append(unit)
            cursor += 1
    # If recognized text normalization differs, fallback is raw timed tokens.
    if not output:
        output = [dict(unit) for unit in units]
    return output, source_matches


def chunk_caption_units(
    units: list[dict[str, Any]], captions: list[dict[str, Any]],
    fallback_duration: float,
) -> list[tuple[float, float, list[dict[str, Any]]]]:
    groups: list[tuple[float, float, list[dict[str, Any]]]] = []
    if isinstance(captions, list) and captions:
        used: set[int] = set()
        for caption in captions:
            if not isinstance(caption, dict):
                continue
            try:
                start, end = float(caption["start"]), float(caption["end"])
            except (KeyError, TypeError, ValueError):
                continue
            if end <= start:
                continue
            selected_indices = [
                i for i, unit in enumerate(units)
                if i not in used and unit["start"] < end + 0.015 and unit["end"] > start - 0.015
            ]
            if not selected_indices:
                continue
            # Captions should form contiguous spans. Preserve the provider's order.
            first, last = min(selected_indices), max(selected_indices)
            selected = units[first:last + 1]
            used.update(range(first, last + 1))
            groups.append((max(0.0, start), max(end, selected[-1]["end"]), selected))
        if groups:
            return groups
    return [(max(0.0, units[0]["start"]), min(fallback_duration, max(units[-1]["end"], 0.1)), units)]


def ass_escape(text: str) -> str:
    return text.replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}").replace("\n", r"\N")


def build_ass(
    shots: list[dict[str, Any]], shot_starts: dict[str, float],
    voice_durations: dict[str, float], project_dir: Path,
    subtitle_config: dict[str, Any], alignment_config: dict[str, Any],
) -> tuple[str, str]:
    font_name = str(subtitle_config.get("font_name", "PingFang SC")).replace(",", " ")
    font_size = int(subtitle_config.get("font_size", 64))
    outline = float(subtitle_config.get("outline", 3.0))
    shadow = float(subtitle_config.get("shadow", 0.8))
    alignment = int(subtitle_config.get("alignment", 2))
    margin_v = int(subtitle_config.get("margin_v", 120))
    margin_l = int(subtitle_config.get("margin_l", 60))
    margin_r = int(subtitle_config.get("margin_r", 60))
    max_chars = int(subtitle_config.get("max_chars_per_line", 16))
    if not 12 <= font_size <= 160 or not 1 <= alignment <= 9 or not 4 <= max_chars <= 40:
        raise ProjectError("ASS 字幕字号、对齐方式或每行字数配置超出范围")
    base_colour = str(subtitle_config.get("text_colour", "&H00FFFFFF"))
    highlight_colour = str(subtitle_config.get("highlight_colour", "&H0000D7FF"))
    outline_colour = str(subtitle_config.get("outline_colour", "&H99000000"))

    header = f"""[Script Info]
ScriptType: v4.00+
WrapStyle: 2
ScaledBorderAndShadow: yes
PlayResX: {int(subtitle_config.get('play_res_x', 1080))}
PlayResY: {int(subtitle_config.get('play_res_y', 1920))}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font_name},{font_size},{highlight_colour},{base_colour},{outline_colour},&H64000000,0,0,0,0,100,100,0,0,1,{outline:.2f},{shadow:.2f},{alignment},{margin_l},{margin_r},{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events: list[str] = []
    srt_events: list[tuple[float, float, str]] = []
    alignment_dir = project_dir / str(alignment_config.get("output_dir", "build/alignment"))

    for shot in shots:
        shot_id = str(shot["id"])
        alignment_path = alignment_dir / f"{shot_id}.json"
        if not alignment_path.is_file():
            raise ProjectError(
                f"分镜 {shot_id} 缺少逐字时间戳 JSON：{alignment_path}。"
                f"请先运行 python scripts/align_narration.py PROJECT --all"
            )
        data = load_alignment(alignment_path)
        raw_units = flatten_word_timings(data["words"])
        recognized_text = str(data.get("text", ""))
        source_text = str(shot.get("subtitle_text", shot.get("narration", ""))).strip()
        units, source_matches = attach_source_punctuation(raw_units, source_text, recognized_text)
        if not source_matches:
            print(f"[WARN] {shot_id}: 原始旁白和对齐文本不一致，逐字字幕以 YoVoice 识别文本/对齐单元为准")
        groups = chunk_caption_units(units, data.get("captions", []), voice_durations[shot_id])
        global_start = shot_starts[shot_id]

        for group_start, group_end, group_units in groups:
            if not group_units:
                continue
            # Compose karaoke tags. A character remains highlighted until the next
            # character's actual acoustic start, so pauses are represented naturally.
            karaoke: list[str] = []
            for index, unit in enumerate(group_units):
                next_start = group_units[index + 1]["start"] if index + 1 < len(group_units) else group_end
                duration_cs = max(1, int(round(max(0.01, next_start - unit["start"]) * 100)))
                if index > 0 and index % max_chars == 0:
                    karaoke.append(r"\N")
                # \kf progressively fills this character with the primary (highlight) colour.
                karaoke.append(f"{{\\kf{duration_cs}}}{ass_escape(str(unit['text']))}")
            event_start = global_start + group_start
            event_end = global_start + max(group_end, group_units[-1]["end"])
            events.append(
                f"Dialogue: 0,{ass_time(event_start)},{ass_time(event_end)},Default,,0,0,0,,{''.join(karaoke)}"
            )

            display = "".join(str(unit["text"]) for unit in group_units)
            # ASS supports line breaks; they do not change the per-character timing.
            lines = [display[i:i + max_chars] for i in range(0, len(display), max_chars)]
            # Never leave Chinese/Western punctuation alone at the start of a subtitle line.
            for line_index in range(1, len(lines)):
                if lines[line_index] and is_punctuation(lines[line_index][0]):
                    lines[line_index - 1] += lines[line_index][0]
                    lines[line_index] = lines[line_index][1:]
            lines = [line for line in lines if line]
            srt_events.append((event_start, event_end, "\n".join(lines)))

    ass_text = header + "\n".join(events) + ("\n" if events else "")
    srt_events.sort(key=lambda item: (item[0], item[1]))
    srt_text = "\n\n".join(
        f"{index}\n{srt_time(start)} --> {srt_time(end)}\n{text}"
        for index, (start, end, text) in enumerate(srt_events, 1)
    ) + ("\n" if srt_events else "")
    return ass_text, srt_text


def main() -> int:
    parser = argparse.ArgumentParser(description="把 YoVoice JSON 时间戳转换为 ASS 逐字高亮字幕和 SRT")
    parser.add_argument("project_dir", type=Path)
    args = parser.parse_args()
    try:
        # Import lazily: render imports build_ass above.
        from render import get_transition_for_shot, valid_number
        project_dir = args.project_dir.resolve()
        story, config = get_project_files(project_dir)
        shots = story.get("shots")
        if not isinstance(shots, list) or not shots:
            raise ProjectError("story.json 中 shots 必须是非空数组")
        subtitle_cfg = config.get("subtitles", {})
        align_cfg = config.get("alignment", {})
        if not isinstance(subtitle_cfg, dict) or not isinstance(align_cfg, dict):
            raise ProjectError("subtitles 和 alignment 必须是 JSON 对象")
        ffprobe = require_tool("ffprobe")
        voice_durations: dict[str, float] = {}
        shot_ids: list[str] = []
        transitions = [get_transition_for_shot(shots[i], config.get("transitions", {})) for i in range(1, len(shots))]
        timing_cfg = config.get("timing", {})
        tail = valid_number(timing_cfg.get("tail_padding_sec", 0.8), "timing.tail_padding_sec", 0, 30)
        shot_durations: list[float] = []
        for index, shot in enumerate(shots):
            shot_id = str(shot["id"])
            voice_path = find_voice(project_dir, shot_id)
            if voice_path is None:
                raise ProjectError(f"缺少旁白 WAV：assets/voice/{shot_id}.wav")
            duration = probe_duration(voice_path, ffprobe)
            voice_durations[shot_id] = duration
            shot_ids.append(shot_id)
            outgoing = transitions[index][1] if index < len(transitions) else 0.0
            shot_durations.append(duration + max(tail, outgoing))
        shot_starts: dict[str, float] = {}
        cursor = 0.0
        for index, shot_id in enumerate(shot_ids):
            shot_starts[shot_id] = cursor
            if index < len(shots) - 1:
                cursor += shot_durations[index] - transitions[index][1]

        subtitle_render_cfg = dict(subtitle_cfg)
        video_cfg = config.get("video", {})
        subtitle_render_cfg.setdefault("play_res_x", int(video_cfg.get("width", 1080)))
        subtitle_render_cfg.setdefault("play_res_y", int(video_cfg.get("height", 1920)))
        ass_text, srt_text = build_ass(shots, shot_starts, voice_durations, project_dir, subtitle_render_cfg, align_cfg)
        ass_path = project_dir / str(subtitle_cfg.get("output_ass", "build/subtitles.ass"))
        srt_path = project_dir / str(subtitle_cfg.get("output_srt", "build/subtitles.srt"))
        ass_path.parent.mkdir(parents=True, exist_ok=True)
        srt_path.parent.mkdir(parents=True, exist_ok=True)
        ass_path.write_text(ass_text, encoding="utf-8-sig")
        srt_path.write_text(srt_text, encoding="utf-8-sig")
        print(f"ASS 逐字高亮字幕：{ass_path}")
        print(f"SRT 字幕：{srt_path}")
        return 0
    except (ProjectError, ValueError, TypeError, KeyError, OSError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
