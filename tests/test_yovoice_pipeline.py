import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class YoVoiceTtsPipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.project = self.root / "project"
        (self.project / "build" / "tts_text").mkdir(parents=True)
        (self.project / "assets" / "voice").mkdir(parents=True)
        (self.project / "assets" / "reference").mkdir(parents=True)
        (self.project / "assets" / "reference" / "voice.wav").write_bytes(b"reference")
        (self.project / "build" / "tts_text" / "voice_001_001.txt").write_text(
            "你好。\n", encoding="utf-8"
        )
        story = {
            "voice_cast": [{"id": "voice_narrator", "type": "narrator", "name": "旁白"}],
            "shots": [{"id": "shot_001", "voice_events": [{
                "id": "voice_001_001", "type": "narration", "speaker_id": "voice_narrator",
                "text": "你好。", "emotion_text": "自然、平静，亲切地欢迎来访的朋友",
            }]}],
        }
        (self.project / "story.json").write_text(
            json.dumps(story, ensure_ascii=False), encoding="utf-8"
        )
        self.call_log = self.root / "calls.txt"
        self.fake_cli = self.root / "fake_yovoice"
        script = f"""#!/usr/bin/env python3
import sys, wave
from pathlib import Path
args = sys.argv[1:]
Path({str(self.call_log)!r}).open("a").write(args[0] + chr(10))
if args[0] != "generate":
    sys.exit(19)
output = Path(args[args.index("--output") + 1])
output.parent.mkdir(parents=True, exist_ok=True)
with wave.open(str(output), "wb") as wav:
    wav.setnchannels(1)
    wav.setsampwidth(2)
    wav.setframerate(16000)
    wav.writeframes(bytes(3200))
print('{{"duration": 0.1}}')
"""
        self.fake_cli.write_text(script, encoding="utf-8")
        self.fake_cli.chmod(
            self.fake_cli.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
        )

        self.fake_bin = self.root / "fake-bin"
        self.fake_bin.mkdir()
        fake_ffmpeg = self.fake_bin / "ffmpeg"
        fake_ffmpeg.write_text(
            "#!/usr/bin/env python3\n"
            "import sys, wave\n"
            "with wave.open(sys.argv[-1], 'wb') as out:\n"
            " out.setnchannels(2); out.setsampwidth(2); out.setframerate(48000)\n"
            " out.writeframes(bytes(19200))\n",
            encoding="utf-8",
        )
        fake_ffprobe = self.fake_bin / "ffprobe"
        fake_ffprobe.write_text("#!/usr/bin/env python3\nprint('0.1')\n", encoding="utf-8")
        fake_ffmpeg.chmod(0o755)
        fake_ffprobe.chmod(0o755)

        config = {
            "tts": {
                "cli_path": str(self.fake_cli),
                "model": "index-2.5-q8",
                "voices": {
                    "voice_narrator": {
                        "reference": "assets/reference/voice.wav"
                    }
                },
                "text_dir": "build/tts_text",
                "output_dir": "assets/voice",
            }
        }
        (self.project / "render_config.json").write_text(
            json.dumps(config, ensure_ascii=False), encoding="utf-8"
        )

    def tearDown(self):
        self.temp.cleanup()

    def run_tts(self, *args):
        return subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "generate_tts.py"), str(self.project), *args],
            env={
                **os.environ,
                "PATH": str(self.fake_bin) + os.pathsep + os.environ.get("PATH", ""),
            },
            text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
        )

    def test_tts_generation_requires_no_asr_configuration_or_command(self):
        generated = self.run_tts("--shot", "shot_001")
        self.assertEqual(generated.returncode, 0, generated.stderr + generated.stdout)
        self.assertTrue((self.project / "assets" / "voice" / "shot_001.wav").is_file())
        self.assertEqual(self.call_log.read_text(encoding="utf-8").splitlines(), ["generate"])
        self.assertFalse((self.project / "build" / "alignment").exists())

    def test_existing_output_skips_and_force_replaces_safely(self):
        first = self.run_tts("--shot", "shot_001")
        self.assertEqual(first.returncode, 0, first.stderr + first.stdout)
        second = self.run_tts("--shot", "shot_001")
        self.assertEqual(second.returncode, 0, second.stderr + second.stdout)
        self.assertIn("跳过", second.stdout)
        forced = self.run_tts("--shot", "shot_001", "--force")
        self.assertEqual(forced.returncode, 0, forced.stderr + forced.stdout)
        self.assertEqual(
            self.call_log.read_text(encoding="utf-8").splitlines(),
            ["generate", "generate"],
        )


if __name__ == "__main__":
    unittest.main()
