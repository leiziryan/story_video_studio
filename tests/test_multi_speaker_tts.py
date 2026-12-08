from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from generate_tts import build_command, resolve_event_tts_config


class MultiSpeakerTtsConfigTests(unittest.TestCase):
    def test_each_speaker_gets_its_own_reference_and_options_for_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp)
            (project / "assets" / "reference").mkdir(parents=True)
            reference = project / "assets" / "reference" / "brother.wav"
            reference.write_bytes(b"reference")
            text_file = project / "build" / "voice_001.txt"
            text_file.parent.mkdir(parents=True)
            text_file.write_text("小心一点！", encoding="utf-8")
            tts = {
                "model": "cosyvoice3-0.5b-q8",
                "reference": "assets/reference/default.wav",
                "reference_text": "默认参考文本",
                "options": {"speed": 1.0},
                "voices": {
                    "voice_brother": {
                        "reference": "assets/reference/brother.wav",
                        "reference_text": "哥哥参考音频原文",
                        "options": {"speed": 0.92},
                    }
                },
                "by_event": {"voice_001": {"options": {"temperature": 0.6}}},
            }
            event = {
                "id": "voice_001", "shot_id": "shot_001",
                "speaker_id": "voice_brother", "text": "小心一点！",
            }
            resolved, _serve = resolve_event_tts_config(tts, event)
            command = build_command("yovoice", project, text_file, project / "out.wav", resolved)
            self.assertIn(str(reference), command)
            self.assertIn("哥哥参考音频原文", command)
            self.assertIn("speed=0.92", command)
            self.assertIn("temperature=0.6", command)
            self.assertNotIn("默认参考文本", command)

    def test_legacy_global_reference_remains_supported(self):
        tts = {
            "model": "cosyvoice3-0.5b-q8",
            "reference": "assets/reference/narrator.wav",
            "reference_text": "旁白参考原文",
            "options": {"speed": 1.0},
        }
        event = {
            "id": "shot_001_narration", "shot_id": "shot_001",
            "speaker_id": "voice_narrator", "text": "很久很久以前",
        }
        resolved, _serve = resolve_event_tts_config(tts, event)
        self.assertEqual(resolved["reference"], "assets/reference/narrator.wav")
        self.assertEqual(resolved["reference_text"], "旁白参考原文")
        self.assertEqual(resolved["options"]["speed"], 1.0)

    def test_speaker_specific_voice_id_is_forwarded_to_serve_config(self):
        tts = {
            "model": "cosyvoice3-0.5b-q8",
            "serve": {"base_url": "http://127.0.0.1:8080"},
            "voices": {
                "voice_younger": {
                    "voice_id": "voice-id-younger",
                    "reference_text": "弟弟参考原文",
                }
            },
        }
        event = {
            "id": "voice_002", "shot_id": "shot_002",
            "speaker_id": "voice_younger", "text": "哥哥，等等我！",
        }
        resolved, serve = resolve_event_tts_config(tts, event)
        self.assertEqual(serve["voice_id"], "voice-id-younger")
        self.assertEqual(resolved["reference_text"], "弟弟参考原文")


if __name__ == "__main__":
    unittest.main()
