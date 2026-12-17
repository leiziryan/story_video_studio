#!/usr/bin/env python3
"""OpenCV-based, deterministic camera motion renderer for still images.

The module computes every frame from an analytic camera path (rather than
incrementally updating crop coordinates), uses sub-pixel affine transforms,
and writes raw BGR frames to FFmpeg for encoding. FFmpeg remains responsible
for all later timeline compositing, transitions, subtitles and audio.
"""
from __future__ import annotations

import math
import subprocess
from pathlib import Path
from typing import Any

try:
    import cv2
    import numpy as np
except ImportError as exc:  # pragma: no cover - exercised on misconfigured user env
    raise RuntimeError(
        "运镜引擎需要 OpenCV 和 NumPy。请执行：python -m pip install -r requirements.txt"
    ) from exc


class CameraMotionError(RuntimeError):
    """Raised when an image or camera motion configuration is invalid."""


SUPPORTED_MOTIONS = {
    "none", "zoom_in", "zoom_out", "pan_left", "pan_right",
    "pan_up", "pan_down", "zoom_pan",
}
SUPPORTED_EASING = {"linear", "smoothstep", "smootherstep"}
SUPPORTED_INTERPOLATION = {"linear", "cubic", "lanczos4"}


def _hex_to_bgr(value: str) -> tuple[int, int, int]:
    value = str(value)
    if not (value.startswith("0x") and len(value) == 8):
        raise CameraMotionError("background_color 必须使用 0xRRGGBB 格式")
    try:
        red, green, blue = (int(value[i:i + 2], 16) for i in (2, 4, 6))
    except ValueError as exc:
        raise CameraMotionError("background_color 必须使用 0xRRGGBB 格式") from exc
    return blue, green, red


def _load_image(path: Path) -> np.ndarray:
    # fromfile + imdecode handles non-ASCII paths more reliably than imread.
    try:
        encoded = np.fromfile(str(path), dtype=np.uint8)
        image = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
    except Exception as exc:  # pragma: no cover - OpenCV error varies by build
        raise CameraMotionError(f"无法读取图片：{path}（{exc}）") from exc
    if image is None or image.size == 0:
        raise CameraMotionError(f"无法解码图片：{path}")
    return image


def _resize_interpolation(src_w: int, src_h: int, dst_w: int, dst_h: int) -> int:
    if dst_w < src_w or dst_h < src_h:
        return cv2.INTER_AREA
    return cv2.INTER_CUBIC


def _prepare_canvas(
    image: np.ndarray,
    width: int,
    height: int,
    oversample: int,
    fit_mode: str,
    background_color: str,
) -> np.ndarray:
    canvas_w, canvas_h = width * oversample, height * oversample
    src_h, src_w = image.shape[:2]
    if fit_mode == "cover":
        factor = max(canvas_w / src_w, canvas_h / src_h)
    elif fit_mode == "contain":
        factor = min(canvas_w / src_w, canvas_h / src_h)
    else:
        raise CameraMotionError("fit_mode 只能是 contain 或 cover")

    resized_w = max(1, int(round(src_w * factor)))
    resized_h = max(1, int(round(src_h * factor)))
    interpolation = _resize_interpolation(src_w, src_h, resized_w, resized_h)
    resized = cv2.resize(image, (resized_w, resized_h), interpolation=interpolation)

    if fit_mode == "cover":
        left = max(0, (resized_w - canvas_w) // 2)
        top = max(0, (resized_h - canvas_h) // 2)
        canvas = resized[top:top + canvas_h, left:left + canvas_w]
        # Guard against one-pixel rounding shortfall.
        if canvas.shape[1] != canvas_w or canvas.shape[0] != canvas_h:
            canvas = cv2.copyMakeBorder(
                canvas, 0, max(0, canvas_h - canvas.shape[0]),
                0, max(0, canvas_w - canvas.shape[1]),
                cv2.BORDER_REPLICATE,
            )[:canvas_h, :canvas_w]
        return np.ascontiguousarray(canvas)

    canvas = np.empty((canvas_h, canvas_w, 3), dtype=np.uint8)
    canvas[:] = _hex_to_bgr(background_color)
    left = (canvas_w - resized_w) // 2
    top = (canvas_h - resized_h) // 2
    canvas[top:top + resized_h, left:left + resized_w] = resized
    return canvas


def _ease(progress: float, easing: str) -> float:
    t = min(1.0, max(0.0, progress))
    if easing == "linear":
        return t
    if easing == "smoothstep":
        return t * t * (3.0 - 2.0 * t)
    if easing == "smootherstep":
        return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)
    raise CameraMotionError(f"不支持的 easing：{easing}")


def camera_state(
    motion: str,
    zoom_factor: float,
    progress: float,
    canvas_width: int,
    canvas_height: int,
    easing: str = "smootherstep",
) -> tuple[float, float, float]:
    """Return (zoom, center_x, center_y) in source-canvas pixel coordinates."""
    if motion not in SUPPORTED_MOTIONS:
        raise CameraMotionError(f"不支持的镜头运动：{motion}")
    if not math.isfinite(zoom_factor) or not 1.0 <= zoom_factor <= 1.5:
        raise CameraMotionError("zoom_factor 必须在 1.0 到 1.5 之间")
    if motion in {"pan_left", "pan_right", "pan_up", "pan_down"} and zoom_factor <= 1.0:
        raise CameraMotionError(f"{motion} 需要 zoom_factor 大于 1.0 才有平移空间")

    t = _ease(progress, easing)
    cx0, cy0 = canvas_width / 2.0, canvas_height / 2.0

    if motion == "zoom_in":
        zoom = 1.0 + (zoom_factor - 1.0) * t
        return zoom, cx0, cy0
    if motion == "zoom_out":
        zoom = zoom_factor - (zoom_factor - 1.0) * t
        return zoom, cx0, cy0
    if motion == "pan_left":
        zoom = zoom_factor
        offset = (canvas_width - canvas_width / zoom) / 2.0
        return zoom, cx0 + offset * (1.0 - 2.0 * t), cy0
    if motion == "pan_right":
        zoom = zoom_factor
        offset = (canvas_width - canvas_width / zoom) / 2.0
        return zoom, cx0 + offset * (2.0 * t - 1.0), cy0
    if motion == "pan_up":
        zoom = zoom_factor
        offset = (canvas_height - canvas_height / zoom) / 2.0
        return zoom, cx0, cy0 + offset * (1.0 - 2.0 * t)
    if motion == "pan_down":
        zoom = zoom_factor
        offset = (canvas_height - canvas_height / zoom) / 2.0
        return zoom, cx0, cy0 + offset * (2.0 * t - 1.0)
    if motion == "zoom_pan":
        zoom = 1.0 + (zoom_factor - 1.0) * t
        # Begin centered, then gently pan toward the right as zoom increases.
        offset = (canvas_width - canvas_width / zoom) / 2.0
        return zoom, cx0 + offset * t, cy0
    return 1.0, cx0, cy0


def _cv_interpolation(name: str) -> int:
    mapping = {
        "linear": cv2.INTER_LINEAR,
        "cubic": cv2.INTER_CUBIC,
        "lanczos4": cv2.INTER_LANCZOS4,
    }
    try:
        return mapping[name]
    except KeyError as exc:
        raise CameraMotionError(f"不支持的 interpolation：{name}") from exc


def render_motion_clip(
    ffmpeg: str,
    image_path: Path,
    output_path: Path,
    duration: float,
    width: int,
    height: int,
    fps: int,
    fit_mode: str,
    background_color: str,
    motion: str,
    zoom_factor: float,
    settings: dict[str, Any] | None = None,
    encoder_preset: str = "ultrafast",
    encoder_crf: int = 20,
    encoder_args: list[str] | None = None,
) -> int:
    """Render a still image to a constant-FPS motion clip through OpenCV + FFmpeg.

    Every frame is calculated from its absolute normalized timestamp, never
    from a previous crop position. This prevents cumulative rounding drift.
    """
    settings = settings or {}
    if duration <= 0 or fps <= 0 or width <= 0 or height <= 0:
        raise CameraMotionError("duration、fps、width 和 height 必须大于 0")
    if width % 2 or height % 2:
        raise CameraMotionError("视频宽高必须为偶数，才能稳定输出 yuv420p")

    oversample = int(settings.get("oversample", 2))
    if oversample < 1 or oversample > 4:
        raise CameraMotionError("animation.oversample 必须在 1 到 4 之间")
    easing = str(settings.get("easing", "smootherstep")).lower()
    if easing not in SUPPORTED_EASING:
        raise CameraMotionError(f"animation.easing 可选：{', '.join(sorted(SUPPORTED_EASING))}")
    interpolation_name = str(settings.get("interpolation", "cubic")).lower()
    interpolation = _cv_interpolation(interpolation_name)
    if motion in {"pan_left", "pan_right", "pan_up", "pan_down"} and zoom_factor <= 1.0:
        raise CameraMotionError(f"{motion} 需要 zoom_factor 大于 1.0，建议 1.06 到 1.12")

    image = _load_image(image_path)
    canvas = _prepare_canvas(image, width, height, oversample, fit_mode, background_color)
    canvas_h, canvas_w = canvas.shape[:2]
    frame_count = max(1, int(round(duration * fps)))
    # Transform maps high-resolution source coordinates onto final output pixels.
    output_center_x, output_center_y = width / 2.0, height / 2.0

    output_path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "rawvideo", "-pix_fmt", "bgr24",
        "-s:v", f"{width}x{height}", "-r", str(fps), "-i", "pipe:0",
        "-an", "-frames:v", str(frame_count),
        *(encoder_args or ["-c:v", "libx264", "-preset", encoder_preset, "-crf", str(int(encoder_crf))]),
        "-pix_fmt", "yuv420p",
        "-fps_mode", "cfr", "-movflags", "+faststart", str(output_path),
    ]
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    assert process.stdin is not None
    assert process.stderr is not None

    try:
        for frame_index in range(frame_count):
            progress = 0.0 if frame_count <= 1 else frame_index / (frame_count - 1)
            zoom, center_x, center_y = camera_state(
                motion, zoom_factor, progress, canvas_w, canvas_h, easing,
            )
            scale = zoom / oversample
            matrix = np.array(
                [
                    [scale, 0.0, output_center_x - center_x * scale],
                    [0.0, scale, output_center_y - center_y * scale],
                ],
                dtype=np.float32,
            )
            frame = cv2.warpAffine(
                canvas, matrix, (width, height),
                flags=interpolation,
                borderMode=cv2.BORDER_REPLICATE,
            )
            process.stdin.write(np.ascontiguousarray(frame).tobytes())
        process.stdin.close()
        stderr = process.stderr.read().decode("utf-8", errors="replace")
        return_code = process.wait()
        if return_code != 0:
            raise CameraMotionError(f"FFmpeg 编码 OpenCV 运镜帧失败：\n{stderr[-4000:]}")
    except BrokenPipeError as exc:
        try:
            process.stdin.close()
        except Exception:
            pass
        stderr = process.stderr.read().decode("utf-8", errors="replace")
        process.wait()
        raise CameraMotionError(f"向 FFmpeg 发送视频帧失败：\n{stderr[-4000:]}") from exc
    except Exception:
        if process.poll() is None:
            process.kill()
        process.wait()
        raise

    return frame_count
