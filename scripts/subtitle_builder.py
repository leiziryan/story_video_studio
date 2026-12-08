#!/usr/bin/env python3
"""Build plain SRT subtitles from semantic narration segments."""
from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any

from common import ProjectError, find_voice, get_project_files, probe_duration, require_tool
from voice_timeline import read_voice_timeline

SEGMENT_BREAKS = set("，、,；;。！？!?：:")
PAUSE_SECONDS = {
    "，": 0.18, ",": 0.18, "、": 0.12,
    "；": 0.26, ";": 0.26, "。": 0.34, "！": 0.34,
    "？": 0.34, "!": 0.34, "?": 0.34, "：": 0.16, ":": 0.16,
}
MIN_SEGMENT_SECONDS = 0.55


def is_punctuation(char: str) -> bool:
    """Return whether a character belongs to a Unicode punctuation category."""
    return unicodedata.category(char).startswith("P")


def clean_subtitle_text(text: str) -> str:
    """Remove every Unicode punctuation character from the displayed subtitle."""
    cleaned = "".join(char for char in text if not is_punctuation(char))
    return re.sub(r"\s+", " ", cleaned).strip()


def srt_timestamp(seconds: float) -> str:
    milliseconds = max(0, int(round(seconds * 1000)))
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def segment_weight(text: str, pause_seconds: float) -> float:
    text_weight = sum(1 for char in text if not char.isspace())
    return max(1.0, float(text_weight)) + max(0.0, pause_seconds) * 4.5


def _split_long_segment(text: str, max_chars: int) -> list[str]:
    parts: list[str] = []
    remaining = text.strip()
    while len(remaining) > max_chars:
        split_at = max_chars
        # Prefer a word boundary for languages that use spaces.
        whitespace = remaining.rfind(" ", max(1, max_chars // 2), max_chars + 1)
        if whitespace > 0:
            split_at = whitespace
        parts.append(remaining[:split_at].strip())
        remaining = remaining[split_at:].strip()
    if remaining:
        parts.append(remaining)
    return parts


def _extract_semantic_segments(text: str, max_chars_per_line: int) -> list[tuple[str, float]]:
    if not 6 <= max_chars_per_line <= 40:
        raise ProjectError("subtitles.max_chars_per_line 必须在 6 到 40 之间")

    normalized = re.sub(r"\s+", " ", str(text).strip())
    if not normalized:
        return []

    raw: list[tuple[str, float]] = []
    buffer: list[str] = []
    for char in normalized:
        if char in SEGMENT_BREAKS:
            segment = clean_subtitle_text("".join(buffer))
            pause = PAUSE_SECONDS.get(char, 0.06)
            if segment:
                raw.append((segment, pause))
                buffer = []
            elif raw:
                previous_text, previous_pause = raw[-1]
                raw[-1] = (previous_text, max(previous_pause, pause))
        else:
            buffer.append(char)

    tail = clean_subtitle_text("".join(buffer))
    if tail:
        raw.append((tail, 0.06))

    max_segment_chars = max_chars_per_line * 2
    output: list[tuple[str, float]] = []
    for segment, pause in raw:
        chunks = _split_long_segment(segment, max_segment_chars)
        for index, chunk in enumerate(chunks):
            if chunk:
                output.append((chunk, pause if index == len(chunks) - 1 else 0.0))
    return output


def split_semantic_segments(text: str, max_chars_per_line: int = 16) -> list[str]:
    """Split at clause/sentence punctuation, but return punctuation-free display text."""
    return [
        text for text, _pause in _extract_semantic_segments(text, max_chars_per_line)
    ]


def _merge_too_short_segments(
    segments: list[tuple[str, float]], duration: float, max_segment_chars: int
) -> list[tuple[str, float]]:
    """Merge adjacent short cues where possible to avoid subtitle flashes."""
    if len(segments) < 2 or duration <= 0:
        return segments

    total_weight = sum(segment_weight(text, pause) for text, pause in segments)
    merged: list[tuple[str, float]] = []
    pending_text = ""
    pending_pause = 0.0

    for text, pause in segments:
        pending_text = f"{pending_text} {text}".strip() if pending_text else text
        pending_pause += pause
        estimated = duration * segment_weight(pending_text, pending_pause) / max(total_weight, 1.0)
        if estimated >= MIN_SEGMENT_SECONDS or len(pending_text) >= max_segment_chars:
            merged.append((pending_text, pending_pause))
            pending_text = ""
            pending_pause = 0.0

    if pending_text:
        if merged and len(merged[-1][0]) + 1 + len(pending_text) <= max_segment_chars:
            previous_text, previous_pause = merged[-1]
            merged[-1] = (f"{previous_text} {pending_text}".strip(), previous_pause + pending_pause)
        else:
            merged.append((pending_text, pending_pause))
    return merged


def _wrap_segment(text: str, max_chars_per_line: int) -> list[str]:
    lines: list[str] = []
    remaining = text.strip()
    while len(remaining) > max_chars_per_line:
        split_at = max_chars_per_line
        whitespace = remaining.rfind(" ", max(1, max_chars_per_line // 2), max_chars_per_line + 1)
        if whitespace > 0:
            split_at = whitespace
        lines.append(remaining[:split_at].strip())
        remaining = remaining[split_at:].strip()
    if remaining:
        lines.append(remaining)
    return lines


def build_srt(
    shots: list[dict[str, Any]],
    shot_starts: dict[str, float],
    voice_durations: dict[str, float],
    subtitle_config: dict[str, Any],
    voice_timeline: dict[str, dict[str, Any]] | None = None,
) -> str:
    """Create plain SRT cues with punctuation-aware proportional timing estimates."""
    configured_max_chars = int(subtitle_config.get("max_chars_per_line", 12))
    if not 6 <= configured_max_chars <= 40:
        raise ProjectError("subtitles.max_chars_per_line 必须在 6 到 40 之间")
    # Safety cap for 9:16 videos, including projects with older config values.
    max_chars = min(configured_max_chars, 12)

    entries: list[str] = []
    cue_index = 1
    for shot in shots:
        shot_id = str(shot["id"])
        shot_start = float(shot_starts[shot_id])
        event_shot = (voice_timeline or {}).get(shot_id, {})
        timed_events = event_shot.get("events", []) if isinstance(event_shot, dict) else []

        # New schema: align subtitles to each generated voice event's measured WAV duration.
        if isinstance(timed_events, list) and timed_events:
            for event in timed_events:
                source_text = str(event.get("subtitle_text") or event.get("text", "")).strip()
                event_duration = float(event.get("duration_sec", 0))
                if not source_text or event_duration <= 0:
                    continue
                if bool(subtitle_config.get("show_speaker_name", False)) and event.get("type") == "dialogue":
                    source_text = f"{event.get('speaker_name', '')} {source_text}".strip()
                segments = _extract_semantic_segments(source_text, max_chars)
                segments = _merge_too_short_segments(segments, event_duration, max_chars * 2)
                if not segments:
                    continue
                weights = [segment_weight(text, pause) for text, pause in segments]
                total_weight = sum(weights)
                elapsed_weight = 0.0
                event_start = shot_start + float(event.get("start_sec", 0))
                for (segment, _pause), weight in zip(segments, weights):
                    local_start = event_duration * elapsed_weight / total_weight
                    elapsed_weight += weight
                    local_end = event_duration * elapsed_weight / total_weight
                    display_text = clean_subtitle_text(segment)
                    if not display_text:
                        continue
                    lines = _wrap_segment(display_text, max_chars)
                    if len(lines) > 2:
                        lines = [lines[0], "".join(lines[1:])]
                    rendered_lines = "\n".join(lines)
                    entries.append(
                        f"{cue_index}\n{srt_timestamp(event_start + local_start)} --> "
                        f"{srt_timestamp(event_start + local_end)}\n{rendered_lines}"
                    )
                    cue_index += 1
            continue

        # Legacy schema: retain the old narration-to-shot-duration approximation.
        source_text = str(shot.get("subtitle_text", shot.get("narration", ""))).strip()
        duration = float(voice_durations[shot_id])
        if duration <= 0:
            raise ProjectError(f"分镜 {shot_id} 的语音时长必须大于 0")
        segments = _extract_semantic_segments(source_text, max_chars)
        segments = _merge_too_short_segments(segments, duration, max_chars * 2)
        if not segments:
            continue
        weights = [segment_weight(text, pause) for text, pause in segments]
        total_weight = sum(weights)
        elapsed_weight = 0.0
        for (segment, _pause), weight in zip(segments, weights):
            local_start = duration * elapsed_weight / total_weight
            elapsed_weight += weight
            local_end = duration * elapsed_weight / total_weight
            display_text = clean_subtitle_text(segment)
            if not display_text:
                continue
            lines = _wrap_segment(display_text, max_chars)
            if len(lines) > 2:
                lines = [lines[0], "".join(lines[1:])]
            rendered_lines = "\n".join(lines)
            entries.append(
                f"{cue_index}\n{srt_timestamp(shot_start + local_start)} --> "
                f"{srt_timestamp(shot_start + local_end)}\n{rendered_lines}"
            )
            cue_index += 1

    return "\n\n".join(entries) + ("\n" if entries else "")


def main() -> int:
    parser = argparse.ArgumentParser(description="按语义片段生成无标点普通 SRT 字幕，不调用 ASR")
    parser.add_argument("project_dir", type=Path)
    args = parser.parse_args()
    try:
        from render import get_transition_for_shot, valid_number

        project_dir = args.project_dir.resolve()
        story, config = get_project_files(project_dir)
        shots = story.get("shots")
        if not isinstance(shots, list) or not shots:
            raise ProjectError("story.json 中 shots 必须是非空数组")
        subtitle_cfg = config.get("subtitles", {})
        if not isinstance(subtitle_cfg, dict):
            raise ProjectError("subtitles 必须是 JSON 对象")

        ffprobe = require_tool("ffprobe")
        voice_durations: dict[str, float] = {}
        shot_ids: list[str] = []
        voice_timeline_data = read_voice_timeline(project_dir / "build" / "voice_timeline.json")
        transitions = [
            get_transition_for_shot(shots[index], config.get("transitions", {}))
            for index in range(1, len(shots))
        ]
        timing_cfg = config.get("timing", {})
        tail = valid_number(
            timing_cfg.get("tail_padding_sec", 0.8),
            "timing.tail_padding_sec", 0, 30,
        )
        shot_durations: list[float] = []
        for index, shot in enumerate(shots):
            shot_id = str(shot["id"])
            voice_path = find_voice(project_dir, shot_id)
            if voice_path is None:
                raise ProjectError(f"缺少分镜语音轨道 WAV：assets/voice/{shot_id}.wav")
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

        srt_text = build_srt(shots, shot_starts, voice_durations, subtitle_cfg, voice_timeline_data)
        srt_path = project_dir / str(subtitle_cfg.get("output_srt", "build/subtitles.srt"))
        srt_path.parent.mkdir(parents=True, exist_ok=True)
        srt_path.write_text(srt_text, encoding="utf-8-sig")
        print(f"无标点语义片段 SRT 字幕已生成：{srt_path}")
        return 0
    except (ProjectError, ValueError, TypeError, KeyError, OSError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
