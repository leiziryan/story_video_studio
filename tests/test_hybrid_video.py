import base64
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from common import ProjectError  # noqa: E402
from generate_video import (  # noqa: E402
    build_prompt,
    build_task_fingerprint_options,
    build_video_parameters,
    build_wan_request_payload,
    image_data_uri,
    resolve_base_url,
    validate_video_shot_budget,
    previous_video_source_id,
)
from render import resolve_visual_mode, render_video_source_clip  # noqa: E402


class HybridVideoTests(unittest.TestCase):
    def test_wan_payload_parameters_are_silent_and_single_shot(self):
        params = build_video_parameters(
            {"id": "shot_001", "video_duration_sec": 7},
            {"prompt_extend": True, "watermark": False},
            "720P",
            5,
        )
        self.assertEqual(params["duration"], 7)
        self.assertIs(params["audio"], False)
        self.assertEqual(params["resolution"], "720P")
        self.assertEqual(params["shot_type"], "single")

    def test_negative_prompt_is_sent_in_input_and_audio_is_disabled(self):
        shot = {
            "id": "shot_001",
            "video_prompt": "小男孩向前跑",
            "video_negative_prompt": "不要改变人物服装",
            "video_duration_sec": 5,
        }
        config = {"model": "wan2.6-i2v-flash", "audio": False}
        params = build_video_parameters(shot, config, "720P", 5)
        payload = build_wan_request_payload(
            shot,
            "data:image/jpeg;base64,AAAA",
            config,
            "720P",
            5,
        )
        self.assertEqual(payload["input"]["negative_prompt"], "不要改变人物服装")
        self.assertNotIn("negative_prompt", payload["parameters"])
        self.assertIs(payload["parameters"]["audio"], False)
        self.assertEqual(params, payload["parameters"])

        # The preflight fingerprint and the post-submit fingerprint must be
        # identical so a task can resume instead of being submitted twice.
        preflight_options = build_task_fingerprint_options(
            config["model"], params, shot["video_negative_prompt"]
        )
        submitted_options = build_task_fingerprint_options(
            payload["model"],
            payload["parameters"],
            payload["input"]["negative_prompt"],
        )
        self.assertEqual(preflight_options, submitted_options)

    def test_wan_duration_is_limited_to_two_through_fifteen_seconds(self):
        with self.assertRaises(ProjectError):
            build_video_parameters(
                {"id": "shot_001", "video_duration_sec": 16}, {}, "720P", 5
            )

    def test_video_shot_budget_is_enforced(self):
        shots = [{"id": f"shot_{i:03d}", "visual_mode": "image"} for i in range(10)]
        shots[1]["visual_mode"] = "video"
        shots[4]["visual_mode"] = "video"
        shots[7]["visual_mode"] = "video"
        validate_video_shot_budget(shots, {}, {"max_video_shots": 3, "max_video_ratio": 0.3})
        shots[8]["visual_mode"] = "video"
        with self.assertRaises(ProjectError):
            validate_video_shot_budget(shots, {}, {"max_video_shots": 4, "max_video_ratio": 0.3})

    def test_prompt_does_not_serialize_large_continuity_states(self):
        shot = {
            "id": "shot_002",
            "video_prompt": "哥哥转身扶住弟弟",
            "continuity": {
                "start_state": {
                    "characters": [{"character_id": "brother", "screen_position": "left"}],
                    "props": ["开场状态描述" * 200],
                },
                "end_state": {
                    "characters": [{"character_id": "brother", "screen_position": "center"}],
                    "props": ["结束状态描述" * 200],
                },
            },
        }
        prompt = build_prompt(shot)
        self.assertIn("哥哥转身扶住弟弟", prompt)
        self.assertNotIn("screen_position", prompt)
        self.assertIn("不生成字幕", prompt)
        self.assertLessEqual(len(prompt), 1500)

    def test_prompt_rejects_final_prompt_over_1500_characters(self):
        shot = {
            "id": "shot_003",
            "video_prompt": "动作描述" * 400,
            "continuity": {},
        }
        with self.assertRaisesRegex(ProjectError, "超过 1500 字符上限"):
            build_prompt(shot)

    def test_transparent_png_is_flattened_before_wan_upload(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "transparent.png"
            rgba = np.zeros((256, 256, 4), dtype=np.uint8)
            rgba[:, :, 0] = 30
            rgba[:, :, 1] = 120
            rgba[:, :, 2] = 220
            rgba[:, :, 3] = 128
            ok, encoded = cv2.imencode(".png", rgba)
            self.assertTrue(ok)
            path.write_bytes(encoded.tobytes())
            uri = image_data_uri(path)
            self.assertTrue(uri.startswith("data:image/jpeg;base64,"))
            decoded = base64.b64decode(uri.split(",", 1)[1])
            image = cv2.imdecode(np.frombuffer(decoded, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
            self.assertEqual(image.shape[2], 3)

    def test_beijing_endpoint_uses_workspace_id(self):
        self.assertEqual(
            resolve_base_url({"region": "cn-beijing"}, "workspace123"),
            "https://workspace123.cn-beijing.maas.aliyuncs.com/api/v1",
        )

    def test_video_mode_requires_video_unless_fallback_is_enabled(self):
        shot = {"id": "shot_001", "visual_mode": "video"}
        image = Path("shot_001.png")
        with self.assertRaises(ProjectError):
            resolve_visual_mode(shot, image, None, False)
        self.assertEqual(resolve_visual_mode(shot, image, None, True), "image")
        self.assertEqual(resolve_visual_mode(shot, image, Path("shot_001.mp4"), False), "video")

    def test_video_continuation_must_reference_immediately_previous_video(self):
        shots = [
            {"id": "shot_001", "visual_mode": "video"},
            {
                "id": "shot_002",
                "visual_mode": "video",
                "continuity": {
                    "from_shot_id": "shot_001",
                    "relation": "continuous_action",
                    "wan_start_frame_source": "previous_video_last_frame",
                },
            },
        ]
        self.assertEqual(previous_video_source_id(shots[1], shots), "shot_001")
        shots[1]["continuity"]["from_shot_id"] = "shot_000"
        with self.assertRaises(ProjectError):
            previous_video_source_id(shots[1], shots)
        shots[1]["continuity"]["from_shot_id"] = "shot_001"
        shots[0]["visual_mode"] = "image"
        with self.assertRaises(ProjectError):
            previous_video_source_id(shots[1], shots)

    def test_wan_clip_is_tpad_padded_and_audio_is_removed(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source = Path(temp_dir) / "source.mp4"
            destination = Path(temp_dir) / "normalized.mp4"
            with patch("render.probe_duration", return_value=5.0), patch("render.run_command") as run:
                render_video_source_clip(
                    "ffmpeg", "ffprobe", "shot_001", source, destination, 8.0,
                    {"width": 1080, "height": 1920, "fps": 30, "fit_mode": "contain"},
                )
            command = run.call_args.args[0]
            self.assertIn("-an", command)
            self.assertIn("-vf", command)
            filters = command[command.index("-vf") + 1]
            self.assertIn("tpad=stop_mode=clone", filters)
            self.assertIn("trim=duration=8", filters)


if __name__ == "__main__":
    unittest.main()
