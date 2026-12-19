"""Offline, non-destructive role loudness analysis and shot reassembly."""
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import tempfile

from common import ProjectError, get_project_files, require_tool
from voice_events import flatten_voice_events
from voice_timeline import assemble_shot_audio, matched_events, read_voice_timeline, voice_signature


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def store(path, data):
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf8") as f:
        json.dump(data, f, ensure_ascii=False, allow_nan=False, indent=2)
    os.replace(f.name, path)


def settings(request, speakers):
    if not isinstance(request, dict) or request.get("mode") not in ("analyze", "audition", "apply"):
        raise ValueError("请选择分析、试听或应用")
    def number(value, low, high):
        if type(value) not in (float, int) or not low <= value <= high:
            raise ValueError(f"响度参数必须在 {low} 至 {high} 之间")
        return float(value)
    auto = request.get("auto", True)
    trims = request.get("trims", {})
    if not isinstance(auto, bool) or not isinstance(trims, dict):
        raise ValueError("响度设置无效")
    return dict(auto=auto, target=number(request.get("target", -18), -30, -12),
                peak=number(request.get("peak", -1.5), -6, -0.5),
                trims={k: number(trims.get(k, 0), -12, 12) for k in speakers})


def measure(path):
    # Measure the same stereo signal as the assembly filter. Pad very short cues
    # to cover the 400 ms EBU R128 gate. Only loudnorm's input metrics are used.
    chain = ("aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
             "apad=whole_dur=0.4,loudnorm=print_format=json")
    result = subprocess.run([require_tool("ffmpeg"), "-nostdin", "-hide_banner", "-nostats",
                             "-i", str(path), "-af", chain, "-f", "null", "-"],
                            capture_output=True, text=True)
    log = result.stderr
    if result.returncode or "input_i" not in log:
        raise ProjectError(f"{path.name} 响度分析失败：{log[-400:]}")
    row = json.loads(log[log.rindex("{"):log.rindex("}") + 1])
    values = [float(row[k]) for k in ("input_i", "input_tp")]
    return [v if math.isfinite(v) else None for v in values]


def process(root, request):
    story, _ = get_project_files(root)
    events = flatten_voice_events(story)
    opts = settings(request, {e["speaker_id"] for e in events})
    mode = request["mode"]
    folder = root / "build/voice_balance"
    folder.mkdir(parents=True, exist_ok=True)
    timeline = read_voice_timeline(root / "build/voice_timeline.json")
    report_path = folder / "report.json"
    previous = json.loads(report_path.read_text()) if report_path.exists() else {}
    cache_path = folder / "measurements.json"
    cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}
    applied = previous.get("applied", {})
    ready, skipped, roles, metrics, hashes = {}, {}, {}, {}, {}
    cache_dirty = False
    groups = {}
    for e in events:
        groups.setdefault(e["shot_id"], []).append(e)
    for shot in story["shots"]:
        sid = shot["id"]
        if sid not in groups:
            continue
        cues = groups[sid]
        paths = {e["id"]: root / "assets/voice_events" / (e["id"] + ".wav") for e in cues}
        if not all(p.is_file() for p in paths.values()):
            skipped[sid] = "缺少逐句 WAV"
            continue
        if timeline.get(sid, {}).get("voice_signature") != voice_signature(shot):
            skipped[sid] = "时间线缺失或与当前台词不匹配"
            continue
        try:
            matched_events(shot, timeline)
        except ProjectError:
            skipped[sid] = "逐句时间线不匹配"
            continue
        ready[sid] = (cues, paths)
        for e in cues:
            eid, speaker = e["id"], e["speaker_id"]
            key = hashes[eid] = digest(paths[eid])
            if key not in cache:
                print("分析", eid, flush=True)
                cache[key] = measure(paths[eid])
                cache_dirty = True
                if len(cache) % 10 == 0:
                    store(cache_path, cache)
                    cache_dirty = False
            loudness, _ = metrics[eid] = cache[key]
            role = roles.setdefault(speaker, {"name": e["speaker_name"], "values": []})
            if loudness is not None:
                role["values"].append(loudness)
    if cache_dirty:
        store(cache_path, cache)
    for speaker, role in roles.items():
        values = role.pop("values")
        typical = statistics.median(values) if values else None
        auto = min(12, opts["target"] - typical) if opts["auto"] and values else 0
        role.update(lufs=typical, count=len(values), auto=round(auto, 2), limited=0)
    gains = {}
    for eid, speaker in ((e["id"], e["speaker_id"]) for e in events if e["id"] in metrics):
        role = roles[speaker]
        wanted = role["auto"] + opts["trims"][speaker]
        peak = metrics[eid][1]
        gain = min(wanted, opts["peak"] - peak - 0.02) if peak is not None else 0
        role["limited"] += int(gain < wanted and peak is not None)
        gains[eid] = round(gain, 3)

    report = dict(settings=opts, roles=roles, ready=list(ready), skipped=skipped,
                  applied=applied, mode=mode, changed=[])
    if mode == "audition" and request.get("sid") not in ready:
        raise ProjectError("当前分镜缺少匹配的逐句配音或时间线")
    if mode != "analyze":
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            staged = {}
            for sid, (cues, paths) in ready.items():
                if mode == "audition" and request["sid"] != sid:
                    continue
                dest = root / "assets/voice" / f"{sid}.wav"
                original = digest(dest) if dest.exists() else None
                key = [timeline[sid]["voice_signature"], [[hashes[k], gains[k]] for k in paths]]
                if mode == "apply" and original and applied.get(sid) == [key, original]:
                    continue
                print("拼接", sid, flush=True)
                out = Path(tmp) / dest.name
                built = assemble_shot_audio(shot_id=sid, events=cues, event_paths=paths,
                                            output_path=out, gains_db=gains)
                old = timeline[sid]
                if (abs(built["duration_sec"] - old["duration_sec"]) > 0.00003 or
                    any(abs(a[k] - b[k]) > 0.00003 for a, b in zip(built["events"], old["events"])
                        for k in ("start_sec", "end_sec"))):
                    raise ProjectError(f"{sid} 音频时长与时间线不符，已停止，未更改分镜")
                if mode == "audition":
                    out.replace(folder / "audition.wav")
                    report["audition"] = sid
                else:
                    staged[sid] = (out, dest, original, key)
            # Finish all backups before replacing any existing shot audio.
            for sid, (_, dest, original, _) in staged.items():
                if (digest(dest) if dest.exists() else None) != original:
                    raise ProjectError(f"{sid} 配音在处理期间已变化")
                if original:
                    backup = folder / f"{sid}-{original}.wav"
                    if not backup.exists():
                        copied = Path(tmp) / backup.name
                        shutil.copyfile(dest, copied)
                        copied.replace(backup)
                    if digest(backup) != original:
                        raise ProjectError(f"{sid} 备份校验失败")
            for sid, (out, dest, original, key) in staged.items():
                dest.parent.mkdir(exist_ok=True, parents=True)
                applied[sid] = [key, digest(out)]
                out.replace(dest)
                report["changed"].append(sid)
    store(report_path, report)
    print(f"可处理 {len(ready)} 镜，跳过 {len(skipped)} 镜，更新 {len(report['changed'])} 镜")
    return report


if __name__ == "__main__":
    try:
        process(Path(sys.argv[1]), json.load(sys.stdin))
    except (OSError, ProjectError, ValueError, KeyError, TypeError) as exc:
        sys.exit(str(exc))
