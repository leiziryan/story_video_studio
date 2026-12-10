import json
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
        (self.project / "build" / "tts_text" / "shot_001.txt").write_text(
            "你好。\n", encoding="utf-8"
        )
        story = {"shots": [{"id": "shot_001", "narration": "你好。"}]}
        (self.project / "story.json").write_text(
            json.dumps(story, ensure_ascii=False), encoding="utf-8"
        )
        self.call_log = self.root / "calls.txt"
        self.fake_cli = self.root / "fake_yovoice"
        script = (
            "#!/usr/bin/env python3\n"
            "import sys, wave\n"
            "from pathlib import Path\n"
            "args=sys.argv[1:]\n"
            f"Path({str(self.call_log)!r}).open('a').write(args[0]+'\\n')\n"
            "if args[0] != 'generate': sys.exit(19)\n"
            "p=Path(args[args.index('--output')+1]); p.parent.mkdir(parents=True, exist_ok=True)\n"
            "with wave.open(str(p),'wb') as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(b'\\x00\\x00'*1600)\n"
            "print('{\"duration\":0.1}')\n"
        )
        self.fake_cli.write_text(script, encoding="utf-8")
        self.fake_cli.chmod(
            self.fake_cli.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
        )

        self.fake_bin = self.root / "fake-bin"
        self.fake_bin.mkdir()
        fake_ffmpeg = self.fake_bin / "ffmpeg"
        fake_ffmpeg.write_text(
            "#!/usr/bin/env python3\\n"
            "import sys, wave\\n"
            "with wave.open(sys.argv[-1], 'wb') as out:\\n"
            " out.setnchannels(2); out.setsampwidth(2); out.setframerate(48000)\\n"
            " out.writeframes(b'\\\\x00\\\\x00\\\\x00\\\\x00' * 4800)\\n",
            encoding="utf-8",
        )
        fake_ffprobe = self.fake_bin / "ffprobe"
        fake_ffprobe.write_text("#!/usr/bin/env python3\\nprint('0.1')\\n", encoding="utf-8")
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
                **__import__("os").environ,
                "PATH": str(self.fake_bin) + __import__("os").pathsep + __import__("os").environ.get("PATH", ""),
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
