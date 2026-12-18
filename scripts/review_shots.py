"""Create local contact sheets on demand. Never send media to an AI service."""

import argparse
import hashlib
import json
import math
import re
import subprocess
import sys
import tempfile
from fractions import Fraction
from pathlib import Path

from common import ProjectError, get_project_files, load_json, require_tool


def validate_options(sid, detail=False, start=None, end=None, fps=None):
    if start is None and end is None and fps is None:
        return
    if not sid or detail or start is None or end is None:
        raise ProjectError("局部抽样需要单镜、开始和结束秒数，不与 --detail 混用")
    for value in (start, end, fps if fps is not None else 10):
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ProjectError("时间和采样率必须为有限数字")
    if not 0 <= start < end or (fps is not None and not 8 <= fps <= 12):
        raise ProjectError("请检查时间范围，局部采样率为 8–12 fps")


def keyframes(data, duration):
    marks = data.get("keyframes", [])
    if not isinstance(marks, list):
        raise ProjectError("keyframes 必须为数组")
    for m in marks:
        if (
            not isinstance(m, dict)
            or type(m.get("time")) not in (int, float)
            or not 0 <= m["time"] <= duration
            or not isinstance(m.get("action"), str)
            or not m["action"].strip()
        ):
            raise ProjectError("动作关键点需要镜头内的 time 秒数与非空 action")
    return marks


def sample_plan(
    count,
    rate,
    duration,
    *,
    detail=False,
    start=None,
    end=None,
    fps=None,
    marks=(),
    events=(),
):
    """Only include frames whose presentation time lies in [start, end)."""
    mode = "local" if start is not None else "detail" if detail else "normal"
    lo, hi = 0, count
    if mode == "local":
        if end > duration + 1e-6:
            raise ProjectError(f"结束时间超出分镜时长 {duration:.4f} 秒")
        lo = max(0, math.ceil(start * rate - 1e-8))
        hi = min(count, math.ceil(end * rate - 1e-8))
        if hi <= lo:
            raise ProjectError("指定区间内没有视频帧")
        step = rate / (fps or 10)
        indices = {lo + round(i * step) for i in range(math.ceil((hi - lo) / step))}
    elif detail:
        indices = {round(i * rate / 4) for i in range(math.ceil(duration * 4))}
    else:
        n = next(
            (
                n
                for limit, n in [(3, 6), (5, 9), (8, 12), (12, 18), (18, 27), (24, 36)]
                if duration <= limit
            ),
            math.ceil(duration * 1.5),
        )
        indices = {round(i * (count - 1) / (n - 1)) for i in range(n)}
    samples = {i: [] for i in indices if lo <= i < hi}

    def add(t, label):
        if mode == "local" and not start <= t < end:
            return
        i = min(hi - 1, max(lo, round(t * rate)))
        labels = samples.setdefault(i, [])
        if label not in labels:
            labels.append(label)

    for mark in marks:
        add(mark["time"], mark["action"])
    for event in events:
        add(event["start_sec"], event["id"] + " 起")
        if "end_sec" in event:
            add(event["end_sec"], event["id"] + " 止")
    return mode, [
        {"frame": i, "time": round(i / rate, 6), "labels": samples[i]}
        for i in sorted(samples)
    ]


def probe(path):
    result = subprocess.run(
        [
            require_tool("ffprobe"),
            "-v",
            "error",
            "-f",
            "mov",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=avg_frame_rate,nb_frames,duration",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        check=True,
        text=True,
    )
    stream = json.loads(result.stdout)["streams"][0]
    count = int(stream["nb_frames"])
    rate = float(Fraction(stream["avg_frame_rate"]))
    duration = float(stream["duration"])
    if (
        count < 1
        or not 0 < rate <= 120
        or not math.isfinite(duration)
        or abs(count / rate - duration) > 0.002
    ):
        raise ProjectError("需要正式渲染的恒定帧率分镜")
    return count, rate, duration


def font_for(size):
    from PIL import ImageFont

    for font in (
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "msyh.ttc",
    ):
        try:
            return ImageFont.truetype(font, size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


def sheet(path, sid, group, rate, size, target):
    from PIL import Image, ImageDraw

    # One bounded FFmpeg pipe per sheet. Seek to a whole second before the group.
    origin = int(group[0]["frame"] / rate) if rate.is_integer() else 0
    select = "+".join(f"eq(n\\,{int(m['frame'] - origin * rate)})" for m in group)
    h = size - 54
    vf = (
        f"select={select},scale={size}:{h}:force_original_aspect_ratio=decrease,"
        f"pad={size}:{h}:(ow-iw)/2:(oh-ih)/2:color=0x151c28,setsar=1"
    )
    cmd = [
        require_tool("ffmpeg"),
        "-nostdin",
        "-v",
        "error",
        "-threads",
        "2",
        "-ss",
        str(origin),
        "-f",
        "mov",
        "-i",
        str(path),
        "-an",
        "-sn",
        "-vf",
        vf,
        "-fps_mode",
        "passthrough",
        "-frames:v",
        str(len(group)),
        "-pix_fmt",
        "rgb24",
        "-f",
        "rawvideo",
        "pipe:1",
    ]
    canvas = Image.new("RGB", (size * 3, size * math.ceil(len(group) / 3)), "#151c28")
    draw = ImageDraw.Draw(canvas)
    font = font_for(17 if size == 384 else 20)
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc:
        for j, m in enumerate(group):
            buf = proc.stdout.read(size * h * 3)
            if len(buf) != size * h * 3:
                raise ProjectError(f"{sid} 第 {m['frame']} 帧读取失败，未更新拼图")
            x, y = (j % 3) * size, (j // 3) * size
            canvas.paste(Image.frombytes("RGB", (size, h), buf), (x, y))
            for line, text in enumerate(
                [f"{sid}   {m['time']:.3f}s   #{m['frame']}", " · ".join(m["labels"])]
            ):
                text = " ".join(text.split())[:100]
                while draw.textlength(text, font=font) > size - 20:
                    text = text[:-2] + "…"
                draw.text(
                    (x + 9, y + h + line * 24),
                    text,
                    fill="#ffd68b" if line else "white",
                    font=font,
                )
    if proc.returncode:
        raise ProjectError(f"{sid} 抽样失败")
    canvas.save(target, quality=91)


def review(root, config, sid, **options):
    if not re.fullmatch(r"[\w-]+", sid):
        raise ProjectError("分镜 ID 无效")
    path = root / "assets/videos" / f"{sid}.mp4"
    final = root / config.get("output", "build/final.mp4")
    folder = root / "build/review" / sid
    if (
        path.resolve() != path
        or folder.resolve() != folder
        or not path.is_file()
        or (final.exists() and final.samefile(path))
    ):
        raise ProjectError(f"{sid} 仅支持独立分镜 assets/videos/{sid}.mp4")
    count, rate, duration = probe(path)
    stat = path.stat()
    with path.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    timing = root / "animation/shots" / sid / "rendered_timing.json"
    record = load_json(timing) if timing.exists() else {}
    marker_path = timing.with_name("keyframes.json")
    marks = (
        keyframes(load_json(marker_path), duration + 1e-6)
        if marker_path.exists()
        else []
    )
    events = [
        {"id": i, "start_sec": s, "end_sec": e} for i, s, e in record.get("events", [])
    ]
    if not events:
        timeline = root / "build/voice_timeline.json"
        if timeline.is_file() and not record:
            events = load_json(timeline).get("shots", {}).get(sid, {}).get("events", [])
    mode, samples = sample_plan(
        count, rate, duration, marks=marks, events=events, **options
    )
    size = 384 if mode == "normal" else 512
    info = {
        "version": 1,
        "shot_id": sid,
        "sha256": digest,
        "mode": mode,
        "options": options,
        "duration_sec": duration,
        "source_fps": rate,
        "cell_size": size,
        "samples": samples,
    }
    key = hashlib.sha256(json.dumps(info, sort_keys=True).encode()).hexdigest()[:20]
    dest = folder / key
    if dest.resolve() != dest:
        raise ProjectError("不允许通过链接写入缓存")
    folder.mkdir(parents=True, exist_ok=True)
    pages = []
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        for start in range(0, len(samples), 9):
            page = dest / f"contact_{start // 9 + 1:03}.jpg"
            if not page.is_file() or not page.stat().st_size:
                output = Path(tmp) / page.name
                sheet(path, sid, samples[start : start + 9], rate, size, output)
                dest.mkdir(exist_ok=True)
                output.replace(page)
            pages.append(page.relative_to(root).as_posix())
        if path.stat().st_mtime_ns != stat.st_mtime_ns:
            raise ProjectError("视频在检查期间已变化")
        info.update(pages=pages, mtime_ns=str(stat.st_mtime_ns), cache_id=key)
        manifest = Path(tmp) / "review_manifest.json"
        manifest.write_text(
            json.dumps(info, ensure_ascii=False, indent=2), encoding="utf8"
        )
        manifest.replace(folder / manifest.name)
    print(f"{sid} · {mode} · {len(samples)} 帧 · {len(pages)} 张拼图 · {folder}")
    return info


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("project", type=Path)
    select = p.add_mutually_exclusive_group(required=True)
    select.add_argument("--all", action="store_true")
    select.add_argument("--shot")
    p.add_argument("--detail", action="store_true")
    for key in ("start", "end", "fps"):
        p.add_argument("--" + key, type=float)
    args = p.parse_args()
    options = {k: getattr(args, k) for k in ("detail", "start", "end", "fps")}
    validate_options(args.shot, **options)
    root = args.project.resolve()
    story, config = get_project_files(root)
    ids = [
        s["id"]
        for s in story["shots"]
        if s.get("visual_mode") == "video" and (args.all or s["id"] == args.shot)
    ]
    if not ids:
        raise ProjectError("未找到指定的动画分镜")
    failed = []
    for sid in ids:
        try:
            review(root, config, sid, **options)
        except (
            OSError,
            ValueError,
            ProjectError,
            subprocess.CalledProcessError,
            IndexError,
            KeyError,
            ZeroDivisionError,
        ) as exc:
            failed.append(f"{sid} 未检查：{exc}")
    if failed:
        raise ProjectError("\n".join(failed))


if __name__ == "__main__":
    try:
        main()
    except (ProjectError, ValueError, OSError) as exc:
        sys.exit(str(exc))
