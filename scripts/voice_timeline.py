"""Assemble generated voice events into per-shot WAVs and persist precise timing."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from common import ProjectError, probe_duration, require_tool, run_command


def assemble_shot_audio(
    *,
    shot_id: str,
    events: list[dict[str, Any]],
    event_paths: dict[str, Path],
    output_path: Path,
    ffmpeg: str | None = None,
    ffprobe: str | None = None,
    silent_duration_sec: float = 0.0,
    gains_db: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Concatenate a shot's event WAVs and configured pauses in event order."""
    ffmpeg = ffmpeg or require_tool("ffmpeg")
    ffprobe = ffprobe or require_tool("ffprobe")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = output_path.with_name(f".{output_path.stem}.assemble-{os.getpid()}.wav")
    temp_path.unlink(missing_ok=True)

    if not events:
        try:
            duration = float(silent_duration_sec)
        except (TypeError, ValueError) as exc:
            raise ProjectError(f"静默分镜 {shot_id} 的 estimated_seconds 必须是数字") from exc
        if not 0.1 <= duration <= 120:
            raise ProjectError(f"静默分镜 {shot_id} 的 estimated_seconds 必须在 0.1 到 120 秒之间")
        command = [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={duration:.6f}",
            "-t", f"{duration:.6f}", "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2",
            str(temp_path),
        ]
        try:
            run_command(command)
            assembled_duration = probe_duration(temp_path, ffprobe)
            os.replace(temp_path, output_path)
        except Exception:
            temp_path.unlink(missing_ok=True)
            raise
        return {
            "shot_id": shot_id, "wav": str(output_path),
            "duration_sec": round(assembled_duration, 6),
            "silent": True, "events": [],
        }

    input_args: list[str] = []
    filters: list[str] = []
    concat_labels: list[str] = []
    timeline_events: list[dict[str, Any]] = []
    cursor = 0.0
    for index, event in enumerate(events):
        event_id = str(event["id"])
        path = event_paths.get(event_id)
        if path is None or not path.is_file():
            raise ProjectError(f"分镜 {shot_id} 缺少语音事件 WAV：{event_id}")
        duration = probe_duration(path, ffprobe)
        input_args.extend(["-i", str(path)])
        label = f"voice{index}"
        gain = (gains_db or {}).get(event_id, 0.0)
        volume = f"volume={gain:.4f}dB," if gain else ""
        filters.append(
            f"[{index}:a]aresample=48000,"
            f"aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"{volume}asetpts=PTS-STARTPTS[{label}]"
        )
        concat_labels.append(f"[{label}]")
        start = cursor
        end = start + duration
        pause = float(event.get("pause_after_sec", 0.0))
        if not 0 <= pause <= 3:
            raise ProjectError(f"语音事件 {event_id}.pause_after_sec 必须在 0 到 3 秒之间")
        timeline_events.append({
            "id": event_id,
            "type": str(event.get("type", "narration")),
            "speaker_id": str(event.get("speaker_id", "voice_narrator")),
            "speaker_name": str(event.get("speaker_name", "旁白")),
            "text": str(event.get("text", "")),
            "subtitle_text": str(event.get("subtitle_text", "")).strip(),
            "wav": str(path),
            "start_sec": round(start, 6),
            "end_sec": round(end, 6),
            "duration_sec": round(duration, 6),
            "pause_after_sec": round(pause, 6),
        })
        cursor = end
        if index < len(events) - 1 and pause > 0:
            silence_label = f"pause{index}"
            filters.append(
                f"anullsrc=r=48000:cl=stereo,atrim=duration={pause:.6f},"
                f"asetpts=PTS-STARTPTS[{silence_label}]"
            )
            concat_labels.append(f"[{silence_label}]")
            cursor += pause

    filters.append(
        "".join(concat_labels)
        + f"concat=n={len(concat_labels)}:v=0:a=1,"
        + "aresample=48000,aformat=sample_fmts=s16:channel_layouts=stereo[outa]"
    )
    command = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
        *input_args, "-filter_complex", ";".join(filters),
        "-map", "[outa]", "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2",
        str(temp_path),
    ]
    try:
        run_command(command)
        assembled_duration = probe_duration(temp_path, ffprobe)
        if assembled_duration <= 0:
            raise ProjectError(f"分镜 {shot_id} 合成语音轨道时长无效")
        os.replace(temp_path, output_path)
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise
    return {
        "shot_id": shot_id, "wav": str(output_path),
        "duration_sec": round(assembled_duration, 6),
        "silent": False, "events": timeline_events,
    }


def write_voice_timeline(path: Path, shots: dict[str, dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"schema_version": "1.0", "shots": shots}
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, path)


def read_voice_timeline(path: Path) -> dict[str, dict[str, Any]]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except json.JSONDecodeError as exc:
        raise ProjectError(f"语音时间轴 JSON 格式错误：{path}（第 {exc.lineno} 行：{exc.msg}）") from exc
    shots = payload.get("shots", {}) if isinstance(payload, dict) else {}
    if not isinstance(shots, dict):
        raise ProjectError(f"语音时间轴中的 shots 必须是对象：{path}")
    return shots


def matched_events(shot: dict[str, Any], timeline: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Return measured events in script order. Silent shots never inherit stale cues."""
    shot_id = shot["id"]
    events = shot.get("voice_events")
    if not isinstance(events, list):
        raise ProjectError(f"分镜 {shot_id}.voice_events 必须是数组")
    if not events:
        return []
    entry = timeline.get(shot_id)
    timed = entry.get("events") if isinstance(entry, dict) else None
    if not isinstance(timed, list) or len(timed) != len(events):
        raise ProjectError(f"分镜 {shot_id} 缺少匹配的语音时间轴，请重新运行 generate_tts.py")
    for source, event in zip(events, timed):
        if (not isinstance(source, dict) or not isinstance(event, dict)
                or not source.get("id") or event.get("id") != source["id"]
                or float(event.get("duration_sec", 0)) <= 0):
            raise ProjectError(f"分镜 {shot_id} 语音时间轴不匹配，请重新运行 generate_tts.py")
    return timed


def voice_signature(shot):
    """Keep visual edits and subtitle-only corrections independent of speech."""
    import hashlib
    events = [{k: v for k, v in e.items() if k != "subtitle_text"}
              for e in shot["voice_events"]]
    data = events or float(shot.get("estimated_seconds", 3))
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
