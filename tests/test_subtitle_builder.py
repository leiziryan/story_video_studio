import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from subtitle_builder import build_ass  # noqa: E402


class KaraokeSubtitleTests(unittest.TestCase):
    def test_builds_character_karaoke_and_global_timeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            alignment_dir = project / "build" / "alignment"
            alignment_dir.mkdir(parents=True)
            payload = {
                "text": "清晨，小老鼠米米。",
                "words": [
                    {"word": "清", "start": 0.56, "end": 0.88},
                    {"word": "晨", "start": 0.88, "end": 1.28},
                    {"word": "小", "start": 1.60, "end": 1.76},
                    {"word": "老", "start": 1.76, "end": 1.84},
                    {"word": "鼠", "start": 1.84, "end": 2.00},
                    {"word": "米", "start": 2.00, "end": 2.24},
                    {"word": "米", "start": 2.24, "end": 2.40},
                ],
                "captions": [{"start": 0.56, "end": 2.40, "text": "清晨，小老鼠米米。"}],
            }
            (alignment_dir / "shot_001.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            shots = [{"id": "shot_001", "narration": "清晨，小老鼠米米。"}]
            ass, srt = build_ass(
                shots,
                {"shot_001": 2.5},
                {"shot_001": 3.0},
                project,
                {"font_name": "PingFang SC", "font_size": 64, "max_chars_per_line": 8},
                {"output_dir": "build/alignment"},
            )
            self.assertIn(r"{\kf32}清", ass)
            self.assertIn(r"{\kf72}晨，", ass)
            self.assertIn("0:00:03.06", ass)  # 2.50s global + 0.56s local
            self.assertIn("清晨，小老鼠米米。", srt)
            self.assertIn("00:00:03,060", srt)

    def test_uses_recognized_text_if_source_differs_from_timing_tokens(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            alignment_dir = project / "build" / "alignment"
            alignment_dir.mkdir(parents=True)
            payload = {
                "text": "你好。",
                "words": [
                    {"word": "你", "start": 0.1, "end": 0.2},
                    {"word": "好", "start": 0.2, "end": 0.3},
                ],
                "captions": [{"start": 0.1, "end": 0.3, "text": "你好。"}],
            }
            (alignment_dir / "shot_001.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            ass, _ = build_ass(
                [{"id": "shot_001", "narration": "你好吗？"}],
                {"shot_001": 0.0}, {"shot_001": 1.0}, project,
                {}, {"output_dir": "build/alignment"},
            )
            self.assertIn("你", ass)
            self.assertIn("好。", ass)
            self.assertNotIn("吗", ass)


if __name__ == "__main__":
    unittest.main()
