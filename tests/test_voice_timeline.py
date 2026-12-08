from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import voice_timeline  # noqa: E402


class VoiceTimelineTests(unittest.TestCase):
    def test_concatenates_event_audio_and_pause_in_order(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            first = root / "first.wav"
            second = root / "second.wav"
            first.write_bytes(b"source")
            second.write_bytes(b"source")
            output = root / "shot_001.wav"
            durations = {str(first): 1.2, str(second): 0.8}

            def fake_run(command):
                Path(command[-1]).write_bytes(b"RIFF" + b"0" * 40)

            def fake_probe(path, _ffprobe):
                if Path(path) == first:
                    return 1.2
                if Path(path) == second:
                    return 0.8
                return 2.2

            with patch.object(voice_timeline, "run_command", side_effect=fake_run) as run, \
                 patch.object(voice_timeline, "probe_duration", side_effect=fake_probe):
                result = voice_timeline.assemble_shot_audio(
                    shot_id="shot_001",
                    events=[
                        {"id": "voice_001", "speaker_id": "voice_a", "text": "你好", "pause_after_sec": 0.2},
                        {"id": "voice_002", "speaker_id": "voice_b", "text": "你好", "pause_after_sec": 0},
                    ],
                    event_paths={"voice_001": first, "voice_002": second},
                    output_path=output,
                    ffmpeg="ffmpeg",
                    ffprobe="ffprobe",
                )

            self.assertTrue(output.is_file())
            self.assertAlmostEqual(result["events"][0]["start_sec"], 0.0)
            self.assertAlmostEqual(result["events"][1]["start_sec"], 1.4)
            self.assertAlmostEqual(result["duration_sec"], 2.2)
            command = run.call_args.args[0]
            self.assertIn("concat=n=3:v=0:a=1", command[command.index("-filter_complex") + 1])

    def test_silent_shot_gets_duration_from_estimated_seconds(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "silent.wav"

            def fake_run(command):
                Path(command[-1]).write_bytes(b"RIFF" + b"0" * 40)

            with patch.object(voice_timeline, "run_command", side_effect=fake_run), \
                 patch.object(voice_timeline, "probe_duration", return_value=3.5):
                result = voice_timeline.assemble_shot_audio(
                    shot_id="shot_silent", events=[], event_paths={},
                    output_path=output, ffmpeg="ffmpeg", ffprobe="ffprobe",
                    silent_duration_sec=3.5,
                )
            self.assertTrue(result["silent"])
            self.assertEqual(result["events"], [])
            self.assertEqual(result["duration_sec"], 3.5)


if __name__ == "__main__":
    unittest.main()
