from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from common import ProjectError
from subtitle_builder import build_srt


class VoiceEventSubtitleTests(unittest.TestCase):
    def test_subtitles_use_exact_event_offsets_and_speaker_names_when_enabled(self):
        timeline = {
            "shot_001": {
                "events": [
                    {
                        "id": "voice_001", "type": "dialogue",
                        "speaker_name": "哥哥", "text": "前面有条河！",
                        "start_sec": 0.0, "duration_sec": 1.5,
                    },
                    {
                        "id": "voice_002", "type": "dialogue",
                        "speaker_name": "弟弟", "text": "我们怎么过去呀？",
                        "start_sec": 1.8, "duration_sec": 1.0,
                    },
                ]
            }
        }
        srt = build_srt(
            [{"id": "shot_001", "voice_events": timeline["shot_001"]["events"]}], {"shot_001": 5.0},
            {"max_chars_per_line": 12, "show_speaker_name": True},
            timeline,
        )
        self.assertIn("00:00:05,000 -->", srt)
        self.assertIn("00:00:06,800 -->", srt)
        self.assertIn("哥哥 前面有条河", srt)
        self.assertIn("弟弟 我们怎么过去呀", srt)

    def test_missing_or_stale_timeline_is_rejected(self):
        shots = [{"id": "shot_001", "voice_events": [{"id": "voice_001", "text": "你好"}]}]
        for timeline in [{}, {"shot_001": {"events": [{"id": "other", "duration_sec": 2}]}}]:
            with self.subTest(timeline=timeline), self.assertRaisesRegex(ProjectError, "时间轴"):
                build_srt(shots, {"shot_001": 0.0}, {}, timeline)

    def test_silent_voice_timeline_creates_no_subtitles(self):
        srt = build_srt(
            [{"id": "shot_001", "voice_events": []}],
            {"shot_001": 0.0},
            {"max_chars_per_line": 12},
            {"shot_001": {"events": []}},
        )
        self.assertEqual(srt, "")


if __name__ == "__main__":
    unittest.main()
