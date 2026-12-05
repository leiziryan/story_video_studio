import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class YoVoiceScriptIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.project = self.root / "project"
        (self.project / "build" / "tts_text").mkdir(parents=True)
        (self.project / "assets" / "voice").mkdir(parents=True)
        (self.project / "assets" / "reference").mkdir(parents=True)
        (self.project / "assets" / "reference" / "voice.wav").write_bytes(b"reference")
        (self.project / "build" / "tts_text" / "shot_001.txt").write_text("你好。\n", encoding="utf-8")
        story = {"shots": [{"id": "shot_001", "narration": "你好。"}]}
        (self.project / "story.json").write_text(json.dumps(story, ensure_ascii=False), encoding="utf-8")
        self.fake_cli = self.root / "fake_yovoice"
        self.fake_cli.write_text(
            "#!/usr/bin/env python3\n"
            "import json, sys, wave\n"
            "from pathlib import Path\n"
            "args=sys.argv[1:]\n"
            "def value(flag): return args[args.index(flag)+1]\n"
            "if args[0]=='generate':\n"
            " p=Path(value('--output')); p.parent.mkdir(parents=True, exist_ok=True)\n"
            " with wave.open(str(p),'wb') as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(b'\\x00\\x00'*1600)\n"
            " print(json.dumps({'path':str(p),'duration':0.1}))\n"
            "elif args[0]=='transcribe':\n"
            " p=Path(value('--output')); p.parent.mkdir(parents=True, exist_ok=True)\n"
            " p.write_text(json.dumps({'text':'你好。','words':[{'word':'你','start':0.01,'end':0.05},{'word':'好','start':0.05,'end':0.09}],'captions':[{'start':0.01,'end':0.09,'text':'你好。'}]},ensure_ascii=False),encoding='utf-8')\n"
            "else: sys.exit(2)\n",
            encoding="utf-8",
        )
        self.fake_cli.chmod(self.fake_cli.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        config = {
            "tts": {
                "cli_path": str(self.fake_cli), "model": "cosyvoice3-0.5b-q8",
                "reference": "assets/reference/voice.wav", "reference_text": "参考文本",
                "options": {"speed": 1.0}, "text_dir": "build/tts_text", "output_dir": "assets/voice",
            },
            "alignment": {"cli_path": str(self.fake_cli), "output_dir": "build/alignment"},
        }
        (self.project / "render_config.json").write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def run_script(self, script, *args):
        return subprocess.run(
            [sys.executable, str(ROOT / "scripts" / script), str(self.project), *args],
            text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
        )

    def test_single_shot_tts_then_alignment(self):
        generated = self.run_script("generate_tts.py", "--shot", "shot_001")
        self.assertEqual(generated.returncode, 0, generated.stderr + generated.stdout)
        wav_path = self.project / "assets" / "voice" / "shot_001.wav"
        self.assertTrue(wav_path.is_file())

        aligned = self.run_script("align_narration.py", "--shot", "shot_001")
        self.assertEqual(aligned.returncode, 0, aligned.stderr + aligned.stdout)
        json_path = self.project / "build" / "alignment" / "shot_001.json"
        self.assertTrue(json_path.is_file())
        self.assertEqual(len(json.loads(json_path.read_text(encoding="utf-8"))["words"]), 2)

    def test_existing_output_skips_and_force_replaces_safely(self):
        first = self.run_script("generate_tts.py", "--shot", "shot_001")
        self.assertEqual(first.returncode, 0, first.stderr)
        second = self.run_script("generate_tts.py", "--shot", "shot_001")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn("跳过", second.stdout)
        forced = self.run_script("generate_tts.py", "--shot", "shot_001", "--force")
        self.assertEqual(forced.returncode, 0, forced.stderr + forced.stdout)


class AlignmentTextCorrectionTests(unittest.TestCase):
    SOURCE = "家允和家诺，正在古堡探险。"

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.project = self.root / "project"
        (self.project / "build" / "tts_text").mkdir(parents=True)
        (self.project / "assets" / "voice").mkdir(parents=True)
        (self.project / "build" / "tts_text" / "shot_001.txt").write_text(self.SOURCE + "\n", encoding="utf-8")
        story = {"shots": [{"id": "shot_001", "narration": self.SOURCE}]}
        (self.project / "story.json").write_text(json.dumps(story, ensure_ascii=False), encoding="utf-8")
        with wave.open(str(self.project / "assets" / "voice" / "shot_001.wav"), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(b"\x00\x00")
        self.payload_file = self.root / "payload.json"
        self.fake_cli = self.root / "fake_yovoice"
        self.fake_cli.write_text(
            "#!/usr/bin/env python3\n"
            "import sys\n"
            "from pathlib import Path\n"
            "args = sys.argv[1:]\n"
            "if args[0] != 'transcribe': sys.exit(2)\n"
            "out = Path(args[args.index('--output') + 1]); out.parent.mkdir(parents=True, exist_ok=True)\n"
            "out.write_text(Path(args[-1]).read_text(encoding='utf-8'), encoding='utf-8')\n",
            encoding="utf-8",
        )
        self.fake_cli.chmod(self.fake_cli.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        config = {"alignment": {
            "cli_path": str(self.fake_cli), "output_dir": "build/alignment",
            "extra_args": [str(self.payload_file)],
        }}
        (self.project / "render_config.json").write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def run_align(self, *args):
        return subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "align_narration.py"), str(self.project), *args],
            text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
        )

    def write_payload(self, words, text):
        self.payload_file.write_text(json.dumps(
            {"text": text, "words": words, "captions": []}, ensure_ascii=False), encoding="utf-8")

    @staticmethod
    def payload_chars(path):
        import unicodedata
        data = json.loads(path.read_text(encoding="utf-8"))
        joined = "".join(str(w.get("word", w.get("text", ""))) for w in data["words"])
        return "".join(c for c in joined if not c.isspace() and not unicodedata.category(c).startswith("P"))

    def test_homophones_are_corrected_before_commit(self):
        self.write_payload([
            {"word": "嘉允，", "start": 0.0, "end": 0.2},
            {"word": "和", "start": 0.2, "end": 0.3},
            {"word": "嘉诺", "start": 0.3, "end": 0.5},
            {"word": "正在古堡探险", "start": 0.5, "end": 1.0},
            {"word": "。", "start": 1.0, "end": 1.1},
        ], "嘉允和嘉诺，正在古堡探险。")
        result = self.run_align("--shot", "shot_001")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("[FIX]", result.stdout)
        json_path = self.project / "build" / "alignment" / "shot_001.json"
        data = json.loads(json_path.read_text(encoding="utf-8"))
        chars = "".join(c for c in self.payload_chars(json_path) if not c.isspace())
        self.assertEqual(chars, "家允和家诺正在古堡探险")
        self.assertEqual(data["words"][0]["word"], "家允，")  # token punctuation preserved
        self.assertEqual(data["text"], self.SOURCE)
        self.assertEqual(data["words"][0]["start"], 0.0)  # timestamps untouched

    def test_drift_keeps_recognized_text_and_warns(self):
        self.write_payload([
            {"word": "家允和家诺探险", "start": 0.0, "end": 0.5},
        ], "家允和家诺探险。")
        result = self.run_align("--shot", "shot_001")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("[WARN]", result.stderr)
        json_path = self.project / "build" / "alignment" / "shot_001.json"
        self.assertEqual(self.payload_chars(json_path), "家允和家诺探险")

    def test_skip_path_repairs_existing_json_without_transcribe(self):
        alignment_dir = self.project / "build" / "alignment"
        alignment_dir.mkdir(parents=True)
        (alignment_dir / "shot_001.json").write_text(json.dumps({
            "text": "嘉允和嘉诺，正在古堡探险。",
            "words": [
                {"word": "嘉", "start": 0.0, "end": 0.1},
                {"word": "允", "start": 0.1, "end": 0.2},
                {"word": "和", "start": 0.2, "end": 0.3},
                {"word": "嘉", "start": 0.3, "end": 0.4},
                {"word": "诺", "start": 0.4, "end": 0.5},
                {"word": "正在古堡探险", "start": 0.5, "end": 1.0},
            ],
        }, ensure_ascii=False), encoding="utf-8")
        self.payload_file.write_text("{}", encoding="utf-8")  # CLI must not be invoked
        result = self.run_align("--shot", "shot_001")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("[FIX]", result.stdout)
        self.assertIn("[SKIP]", result.stdout)
        self.assertEqual(self.payload_chars(alignment_dir / "shot_001.json"), "家允和家诺正在古堡探险")


if __name__ == "__main__":
    unittest.main()
