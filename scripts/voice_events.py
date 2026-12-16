"""Normalize modern voice-event stories and legacy per-shot narration.

The story schema deliberately contains speaker identities and dialogue text only.
Local TTS assets and model settings live in render_config.json.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from common import ProjectError

ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")
VOICE_TYPES = {"narrator", "character"}
EVENT_TYPES = {"narration", "dialogue"}

def _control_ranges() -> dict[str, tuple[float, float, float]]:
    """Share the event bounds with the workbench without requiring web dependencies."""
    root = Path(__file__).resolve().parents[1]
    schema = json.loads((root / "schemas/story.schema.json").read_text("utf-8"))
    controls = schema["properties"]["shots"]["items"]["properties"]["voice_events"]["items"]["properties"]
    defaults = json.loads((root / "configs/render_config.default.json").read_text("utf-8"))["tts"]["defaults"]
    return {
        k: (float(controls[k]["minimum"]), float(controls[k]["maximum"]), float(defaults[k]))
        for k in ("emotion_weight", "speed")
    }


TTS_CONTROL_RANGES = _control_ranges()


def validate_tts_control_value(value: Any, field: str, label: str | None = None) -> float:
    """Validate and normalize one numeric IndexTTS control."""
    if field not in TTS_CONTROL_RANGES:
        raise ProjectError(f"未知的 TTS 事件控制参数：{field}")
    minimum, maximum, _default = TTS_CONTROL_RANGES[field]
    where = label or field
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ProjectError(f"{where} 必须是数字")
    number = float(value)
    if not minimum <= number <= maximum:
        raise ProjectError(f"{where} 必须在 {minimum:g} 到 {maximum:g} 之间")
    return number


def resolve_event_tts_controls(
    tts_cfg: dict[str, Any], event: dict[str, Any]
) -> dict[str, float]:
    """Resolve event-level controls first, then render_config defaults."""
    defaults = tts_cfg.get("defaults", {})
    if defaults is None:
        defaults = {}
    if not isinstance(defaults, dict):
        raise ProjectError("render_config.json 的 tts.defaults 必须是对象")

    controls: dict[str, float] = {}
    for field, (_minimum, _maximum, fallback) in TTS_CONTROL_RANGES.items():
        event_value = event.get(field)
        if event_value is not None:
            value = event_value
            label = f"语音事件 {event.get('id', '(unknown)')}.{field}"
        else:
            value = defaults.get(field, fallback)
            label = f"render_config.json 的 tts.defaults.{field}"
        controls[field] = validate_tts_control_value(value, field, label)
    return controls


def get_voice_cast(story: dict[str, Any]) -> dict[str, dict[str, Any]]:
    raw_cast = story.get("voice_cast", [])
    if raw_cast is None:
        raw_cast = []
    if not isinstance(raw_cast, list):
        raise ProjectError("voice_cast 必须是数组")

    cast: dict[str, dict[str, Any]] = {}
    for index, item in enumerate(raw_cast, start=1):
        if not isinstance(item, dict):
            raise ProjectError(f"voice_cast[{index - 1}] 必须是对象")
        speaker_id = str(item.get("id", "")).strip()
        if not ID_RE.fullmatch(speaker_id):
            raise ProjectError(f"voice_cast[{index - 1}].id 不合法：{speaker_id!r}")
        if speaker_id in cast:
            raise ProjectError(f"voice_cast ID 重复：{speaker_id}")
        speaker_type = str(item.get("type", "")).strip().lower()
        if speaker_type not in VOICE_TYPES:
            raise ProjectError(f"voice_cast.{speaker_id}.type 只能是 narrator 或 character")
        if not str(item.get("name", "")).strip():
            raise ProjectError(f"voice_cast.{speaker_id} 缺少 name")
        if speaker_type == "character" and not str(item.get("character_id", "")).strip():
            raise ProjectError(f"角色声音 {speaker_id} 必须提供 character_id")
        cast[speaker_id] = dict(item)

    # Legacy stories have no voice_cast. They are treated as one narrator.
    if not cast:
        cast["voice_narrator"] = {
            "id": "voice_narrator",
            "type": "narrator",
            "name": "旁白",
            "voice_description": "",
        }
    if not any(item.get("type") == "narrator" for item in cast.values()):
        raise ProjectError("voice_cast 必须至少包含一个 type=narrator 的声音角色")
    return cast


def flatten_voice_events(
    story: dict[str, Any],
    selected_shot_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Return validated events in shot/event order; adapt legacy narration."""
    shots = story.get("shots")
    if not isinstance(shots, list) or not shots:
        raise ProjectError("story.json 中 shots 必须是非空数组")

    cast = get_voice_cast(story)
    characters = {
        str(item.get("id", "")): item
        for item in story.get("characters", [])
        if isinstance(item, dict) and item.get("id")
    }
    seen_shots: set[str] = set()
    seen_events: set[str] = set()
    flattened: list[dict[str, Any]] = []

    for shot_index, shot in enumerate(shots, start=1):
        if not isinstance(shot, dict):
            raise ProjectError(f"shots[{shot_index - 1}] 必须是对象")
        shot_id = str(shot.get("id", "")).strip()
        if not ID_RE.fullmatch(shot_id):
            raise ProjectError(f"第 {shot_index} 个分镜 ID 不合法：{shot_id!r}")
        if shot_id in seen_shots:
            raise ProjectError(f"分镜 ID 重复：{shot_id}")
        seen_shots.add(shot_id)
        if selected_shot_ids is not None and shot_id not in selected_shot_ids:
            continue

        raw_events = shot.get("voice_events")
        if raw_events is None:
            narration = str(shot.get("narration", "")).strip()
            if not narration:
                raise ProjectError(f"分镜 {shot_id} 缺少 voice_events 或旧版 narration")
            narrator_ids = [key for key, value in cast.items() if value.get("type") == "narrator"]
            if not narrator_ids:
                raise ProjectError("旧版 narration 需要 voice_cast 中至少一个 narrator")
            raw_events = [{
                "id": f"{shot_id}_narration",
                "type": "narration",
                "speaker_id": narrator_ids[0],
                "text": narration,
                "emotion_text": "自然、平静，吐字清晰，语气亲切。",
                "pause_after_sec": 0,
            }]
        if not isinstance(raw_events, list):
            raise ProjectError(f"分镜 {shot_id}.voice_events 必须是数组")

        for event_index, raw_event in enumerate(raw_events, start=1):
            if not isinstance(raw_event, dict):
                raise ProjectError(f"分镜 {shot_id} 的 voice_events[{event_index - 1}] 必须是对象")
            event_id = str(raw_event.get("id", "")).strip()
            if not ID_RE.fullmatch(event_id):
                raise ProjectError(f"分镜 {shot_id} 的语音事件 ID 不合法：{event_id!r}")
            if event_id in seen_events:
                raise ProjectError(f"语音事件 ID 重复：{event_id}")
            seen_events.add(event_id)

            event_type = str(raw_event.get("type", "")).strip().lower()
            if event_type not in EVENT_TYPES:
                raise ProjectError(f"语音事件 {event_id}.type 只能是 narration 或 dialogue")
            speaker_id = str(raw_event.get("speaker_id", "")).strip()
            if speaker_id not in cast:
                raise ProjectError(f"语音事件 {event_id} 引用了未知 speaker_id：{speaker_id}")
            speaker = cast[speaker_id]
            expected_type = "narrator" if event_type == "narration" else "character"
            if speaker.get("type") != expected_type:
                raise ProjectError(
                    f"语音事件 {event_id} 的 type={event_type} 与声音角色 {speaker_id} 类型不匹配"
                )
            if event_type == "dialogue":
                character_id = str(speaker.get("character_id", "")).strip()
                if character_id not in characters:
                    raise ProjectError(
                        f"语音事件 {event_id} 的声音角色 {speaker_id} 关联了不存在的 character_id：{character_id}"
                    )
            text = str(raw_event.get("text", "")).strip()
            if not text:
                raise ProjectError(f"语音事件 {event_id} 的 text 不能为空")
            try:
                pause = float(raw_event.get("pause_after_sec", 0))
            except (TypeError, ValueError) as exc:
                raise ProjectError(f"语音事件 {event_id}.pause_after_sec 必须是数字") from exc
            if not 0 <= pause <= 3:
                raise ProjectError(f"语音事件 {event_id}.pause_after_sec 必须在 0 到 3 秒之间")

            emotion_text = raw_event.get("emotion_text")
            if not isinstance(emotion_text, str) or not emotion_text.strip():
                # Transitional support for stories generated with the previous
                # emotion + delivery pair. New stories should only use emotion_text.
                legacy_parts = [
                    str(raw_event.get("emotion", "")).strip(),
                    str(raw_event.get("delivery", "")).strip(),
                ]
                emotion_text = "，".join(part for part in legacy_parts if part)
            if not isinstance(emotion_text, str) or not emotion_text.strip():
                emotion_text = "自然、平静，吐字清晰，语气亲切。"
            emotion_text = emotion_text.strip()
            if len(emotion_text) > 500:
                raise ProjectError(f"语音事件 {event_id}.emotion_text 不能超过 500 字符")

            control_values = {
                field: validate_tts_control_value(
                    raw_event[field], field, f"语音事件 {event_id}.{field}"
                )
                for field in TTS_CONTROL_RANGES
                if raw_event.get(field) is not None
            }

            normalized_event = dict(raw_event)
            normalized_event.pop("emotion", None)
            normalized_event.pop("delivery", None)
            for field in TTS_CONTROL_RANGES:
                if field in control_values:
                    normalized_event[field] = control_values[field]
                else:
                    normalized_event.pop(field, None)
            flattened.append({
                **normalized_event,
                "id": event_id,
                "type": event_type,
                "speaker_id": speaker_id,
                "speaker_name": str(speaker.get("name", speaker_id)),
                "voice_description": str(speaker.get("voice_description", "")).strip(),
                "text": text,
                "emotion_text": emotion_text,
                "pause_after_sec": pause,
                "shot_id": shot_id,
                "shot_title": str(shot.get("title", "")),
                "shot_no": int(shot.get("shot_no", shot_index)),
                "sequence_in_shot": event_index,
            })
    return flattened
