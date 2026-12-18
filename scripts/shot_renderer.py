"""Small project-side Python entry point for deterministic RGB frame renderers."""

import argparse
import json
import subprocess
from pathlib import Path

import cv2
import numpy as np


def run(draw, effects=None, keyframes=None):
    """draw(task, frame_index, seconds) returns H x W x 3 uint8 RGB."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    task = json.loads(args.task.read_text(encoding="utf8"))
    w, h, fps = task["width"], task["height"], task["fps"]

    def frame(i):
        rgb = np.asarray(draw(task, i, i / fps))
        if rgb.shape != (h, w, 3) or rgb.dtype != np.uint8:
            raise ValueError(f"需要 {w}x{h} uint8 RGB")
        return rgb

    if task["shot"]["visual_mode"] == "image":
        if not cv2.imwrite(str(args.output), frame(0)[:, :, ::-1]):
            raise OSError("PNG 写入失败")
    else:
        cmd = [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{w}x{h}",
            "-r",
            str(fps),
            "-i",
            "-",
            "-an",
            "-c:v",
            "libx264",
            "-threads",
            "3",
            "-preset",
            "veryfast",
            "-crf",
            "16",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(args.output),
        ]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE) as p:
            for i in range(task["frames"]):
                p.stdin.write(frame(i).tobytes())
        if p.returncode:
            raise RuntimeError("FFmpeg 编码失败")
    if keyframes is not None and task["shot"]["visual_mode"] == "video":
        args.output.with_name("keyframes.json").write_text(
            json.dumps({"keyframes": keyframes(task)}, ensure_ascii=False),
            encoding="utf8",
        )
    if effects is not None:
        args.output.with_name("effects.json").write_text(
            json.dumps({"sound_effects": effects(task)}, ensure_ascii=False),
            encoding="utf8",
        )
