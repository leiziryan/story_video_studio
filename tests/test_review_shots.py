import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from common import ProjectError
from review_shots import keyframes, review, sample_plan, validate_options


class ReviewTests(unittest.TestCase):
    def test_normal_and_detail(self):
        for duration, expected in [
            (2, 6),
            (5, 9),
            (6, 12),
            (12, 18),
            (16, 27),
            (24, 36),
            (30, 45),
        ]:
            for detail in (False, True):
                _, samples = sample_plan(24 * duration, 24, duration, detail=detail)
                self.assertEqual(len(samples), 4 * duration if detail else expected)
                self.assertEqual(samples[0]["frame"], 0)
                self.assertLess(samples[-1]["frame"], 24 * duration)
        self.assertEqual(len(sample_plan(2, 24, 2 / 24)[1]), 2)

    def test_local_and_labels(self):
        _, samples = sample_plan(
            240,
            24,
            10,
            start=2.5,
            end=4.5,
            fps=10,
            marks=[
                {"time": 2.5, "action": "起跳"},
                {"time": 2.5, "action": "挥手"},
                {"time": 4.5, "action": "跳过"},
            ],
            events=[{"id": "e1", "start_sec": 2.5, "end_sec": 5}],
        )
        self.assertEqual(len(samples), 20)
        self.assertEqual(samples[0]["labels"], ["起跳", "挥手", "e1 起"])
        self.assertTrue(all(60 <= s["frame"] < 108 for s in samples))
        for args in [
            (None, False, 0, 1, 10),
            ("x", True, 0, 1, 10),
            ("x", False, 0, 1, 13),
            ("x", False, 1, 0, 10),
            ("x", False, 0, float("nan"), 9),
            ("x", False, None, None, 9),
        ]:
            with self.assertRaises(ProjectError):
                validate_options(*args)
        with self.assertRaises(ProjectError):
            keyframes({"keyframes": [{"time": 11, "action": "过期"}]}, 10)

    def test_seek_cache_safety(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            clip = root / "assets/videos/b.mp4"
            clip.parent.mkdir(parents=True)
            # Lossless uniform test frames carry their own integer frame numbers.
            subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-f",
                    "rawvideo",
                    "-pix_fmt",
                    "rgb24",
                    "-s",
                    "96x126",
                    "-r",
                    "24",
                    "-i",
                    "-",
                    "-c:v",
                    "libx264rgb",
                    "-crf",
                    "0",
                    str(clip),
                ],
                input=b"".join(bytes([i]) * (96 * 126 * 3) for i in range(144)),
                check=True,
            )
            with self.assertRaises(ProjectError):
                review(root, {"output": "assets/videos/b.mp4"}, "b")
            with self.assertRaises(ProjectError):
                review(root, {}, "../final")
            opts = {"start": 2.5, "end": 4.5, "fps": 10}
            info = review(root, {}, "b", **opts)
            self.assertEqual(len(info["pages"]), 3)
            for j, page in enumerate(info["pages"]):
                with Image.open(root / page) as im:
                    for k, sample in enumerate(info["samples"][j * 9 : j * 9 + 9]):
                        self.assertAlmostEqual(
                            im.getpixel((k % 3 * 512 + 256, k // 3 * 512 + 220))[0],
                            sample["frame"],
                            delta=1,
                        )
            with patch("review_shots.sheet", side_effect=AssertionError("cache miss")):
                self.assertEqual(review(root, {}, "b", **opts), info)
            markers = root / "animation/shots/b/keyframes.json"
            markers.parent.mkdir(parents=True)
            markers.write_text(
                json.dumps({"keyframes": [{"time": 3.04, "action": "接触"}]})
            )
            other = review(root, {}, "b", **opts)
            self.assertNotEqual(info["cache_id"], other["cache_id"])
            self.assertIn(["接触"], [m["labels"] for m in other["samples"]])
