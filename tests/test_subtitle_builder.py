import re
import sys
import unicodedata
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from subtitle_builder import build_srt, split_semantic_segments  # noqa: E402


class SemanticSubtitleTests(unittest.TestCase):
    def test_splits_at_punctuation_but_displays_no_punctuation(self):
        text = "清晨，小老鼠醒来了。它背上小包，准备去探险！"
        segments = split_semantic_segments(text, 16)
        self.assertEqual(
            segments,
            ["清晨", "小老鼠醒来了", "它背上小包", "准备去探险"],
        )
        for segment in segments:
            self.assertFalse(any(unicodedata.category(char).startswith("P") for char in segment))

    def test_old_line_width_config_is_capped_for_portrait_video(self):
        srt = build_srt(
            [{"id": "shot_001", "narration": "一二三四五六七八九十一二三四五六七八"}],
            {"shot_001": 0.0},
            {"shot_001": 8.0},
            {"max_chars_per_line": 16},
        )
        cue_text = srt.split("\n", 2)[2].strip()
        self.assertTrue(all(len(line) <= 12 for line in cue_text.splitlines()))

    def test_generates_plain_srt_on_global_timeline_without_alignment_files(self):
        shots = [{
            "id": "shot_001",
            "narration": "清晨，小老鼠醒来了。它背上小包，准备去探险！",
        }]
        srt = build_srt(
            shots,
            {"shot_001": 3.0},
            {"shot_001": 8.0},
            {"max_chars_per_line": 16},
        )
        blocks = [block for block in srt.strip().split("\n\n") if block]
        self.assertEqual(len(blocks), 4)
        self.assertTrue(blocks[0].endswith("清晨"))
        self.assertTrue(blocks[1].endswith("小老鼠醒来了"))
        self.assertTrue(blocks[-1].endswith("准备去探险"))
        self.assertTrue(blocks[0].startswith("1\n00:00:03,000 --> "))
        self.assertIn("00:00:11,000", blocks[-1])
        self.assertNotIn("{\\kf", srt)
        self.assertNotIn("\\N", srt)
        # Validate displayed cue text only; SRT timestamps necessarily contain punctuation.
        for block in blocks:
            cue_text = block.split("\n", 2)[2]
            for char in cue_text:
                self.assertFalse(unicodedata.category(char).startswith("P"), repr(char))

        intervals = []
        for block in blocks:
            match = re.search(r"(\d\d:\d\d:\d\d,\d{3}) --> (\d\d:\d\d:\d\d,\d{3})", block)
            self.assertIsNotNone(match)
            intervals.append(match.groups())
        self.assertEqual(intervals[0][0], "00:00:03,000")
        self.assertEqual(intervals[-1][1], "00:00:11,000")
        for previous, current in zip(intervals, intervals[1:]):
            self.assertEqual(previous[1], current[0])

    def test_removes_quotes_brackets_colons_and_ellipsis(self):
        segments = split_semantic_segments("他说：“出发！”（现在……）", 16)
        self.assertEqual(segments, ["他说", "出发", "现在"])
        joined = "".join(segments)
        self.assertEqual(joined, "他说出发现在")

    def test_long_segment_is_split_without_losing_text(self):
        text = "小老鼠沿着弯弯曲曲的山路一直向前走没有停下来"
        segments = split_semantic_segments(text, 6)
        self.assertTrue(all(len(segment) <= 12 for segment in segments))
        self.assertEqual("".join(segments), text)


if __name__ == "__main__":
    unittest.main()
