from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from common import ProjectError
from generate_tts import build_command, format_cli_command, resolve_event_tts_config


class MultiSpeakerTtsConfigTests(unittest.TestCase):
    def test_cli_uses_fixed_speaker_reference_and_event_controls(self):
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp)
            (project / "assets" / "reference").mkdir(parents=True)
            reference = project / "assets" / "reference" / "brother.wav"
            reference.write_bytes(b"reference")
            text_file = project / "build" / "voice_001.txt"
            text_file.parent.mkdir(parents=True)
            text_file.write_text("小心一点！", encoding="utf-8")
            tts = {
                "model": "index-2.5-q8",
                "defaults": {"emotion_weight": 0.6, "speed": 1.0},
                "voices": {
                    "voice_brother": {"reference": "assets/reference/brother.wav"}
                },
            }
            event = {
                "id": "voice_001",
                "shot_id": "shot_001",
                "speaker_id": "voice_brother",
                "text": "小心一点！",
                "emotion_text": "紧张、警觉，担心前方存在危险。",
                "emotion_weight": 0.8,
                "speed": 1.12,
            }
            resolved, _serve = resolve_event_tts_config(tts, event)
            command = build_command("yovoice", project, text_file, project / "out.wav", resolved)

            preview = format_cli_command(command, project)
            self.assertIn(f'--emotion-text "{event["emotion_text"]}" --emotion-strength=0.8 --speed=1.12', preview)
            self.assertIn(str(reference.resolve()), command)
            self.assertEqual(command[command.index("--emotion-text") + 1], event["emotion_text"])
            self.assertEqual(command[command.index("--model") + 1], "index-2.5-q8")
            self.assertEqual(command[command.index("--emotion-strength") + 1], "0.8")
            self.assertEqual(command[command.index("--speed") + 1], "1.12")
            self.assertEqual(
                {command[i] for i, value in enumerate(command) if value.startswith("--")},
                {"--model", "--text-file", "--reference", "--emotion-text",
                 "--emotion-strength", "--speed", "--output"},
            )
            for forbidden in (
                "--reference-text", "--voice-description", "--temperature",
                "--top-p", "--top-k", "--emotion-mode",
            ):
                self.assertNotIn(forbidden, command)

    def test_event_controls_fall_back_to_project_defaults(self):
        tts = {
            "model": "index-2.5-q8",
            "defaults": {"emotion_weight": 0.55, "speed": 0.96},
            "voices": {"voice_narrator": {"reference": "assets/reference/narrator.wav"}},
        }
        resolved, _ = resolve_event_tts_config(
            tts, {"id": "voice_001", "speaker_id": "voice_narrator", "emotion_text": "自然、平静。"}
        )
        self.assertEqual(resolved["emotion_weight"], 0.55)
        self.assertEqual(resolved["speed"], 0.96)

    def test_event_controls_override_project_defaults(self):
        tts = {
            "model": "index-2.5-q8",
            "defaults": {"emotion_weight": 0.6, "speed": 1.0},
            "voices": {"voice_boy": {"reference": "assets/reference/boy.wav"}},
        }
        resolved, _ = resolve_event_tts_config(
            tts, {
                "id": "voice_001", "speaker_id": "voice_boy",
                "emotion_weight": 0.82, "speed": 1.15,
            }
        )
        self.assertEqual(resolved["emotion_weight"], 0.82)
        self.assertEqual(resolved["speed"], 1.15)

    def test_rejects_invalid_project_defaults(self):
        tts = {
            "model": "index-2.5-q8",
            "defaults": {"emotion_weight": 1.2, "speed": 1.0},
            "voices": {"voice_narrator": {"reference": "assets/reference/narrator.wav"}},
        }
        with self.assertRaises(ProjectError):
            resolve_event_tts_config(tts, {"id": "voice_001", "speaker_id": "voice_narrator"})

    def test_each_speaker_resolves_to_its_own_fixed_reference(self):
        tts = {
            "model": "index-2.5-q8",
            "serve": {"base_url": "http://127.0.0.1:8080"},
            "voices": {
                "voice_brother": {"reference": "assets/reference/brother.wav"},
                "voice_younger": {"reference": "assets/reference/younger.wav"},
            },
        }
        brother, _ = resolve_event_tts_config(
            tts, {"id": "voice_001", "speaker_id": "voice_brother", "emotion_text": "坚定。"}
        )
        younger, _ = resolve_event_tts_config(
            tts, {"id": "voice_002", "speaker_id": "voice_younger", "emotion_text": "害怕。"}
        )
        self.assertEqual(brother["reference"], "assets/reference/brother.wav")
        self.assertEqual(younger["reference"], "assets/reference/younger.wav")
        self.assertNotEqual(brother["reference"], younger["reference"])

    def test_preconfigured_voice_id_is_forwarded_to_serve(self):
        tts = {
            "model": "index-2.5-q8",
            "serve": {"base_url": "http://127.0.0.1:8080"},
            "voices": {"voice_younger": {"voice_id": "voice-id-younger"}},
        }
        event = {
            "id": "voice_002", "speaker_id": "voice_younger",
            "emotion_text": "自然、好奇。",
        }
        resolved, serve = resolve_event_tts_config(tts, event)
        self.assertEqual(serve["voice_id"], "voice-id-younger")
        self.assertEqual(resolved["voice_id"], "voice-id-younger")

    def test_rejects_non_index_tts_model_configuration(self):
        tts = {"model": "other-tts-model", "voices": {}}
        with self.assertRaises(ProjectError):
            resolve_event_tts_config(tts, {"id": "voice_001", "speaker_id": "voice_narrator"})

    def test_global_serve_voice_id_cannot_override_other_speakers(self):
        tts = {
            "model": "index-2.5-q8",
            "serve": {
                "base_url": "http://127.0.0.1:8080",
                "voice_id": "global-wrong-voice",
            },
            "voices": {
                "voice_brother": {"voice_id": "brother-id"},
                "voice_younger": {"reference": "assets/reference/younger.wav"},
            },
        }
        _brother_cfg, brother_serve = resolve_event_tts_config(
            tts, {"id": "voice_001", "speaker_id": "voice_brother"}
        )
        _younger_cfg, younger_serve = resolve_event_tts_config(
            tts, {"id": "voice_002", "speaker_id": "voice_younger"}
        )
        self.assertEqual(brother_serve["voice_id"], "brother-id")
        self.assertNotIn("voice_id", younger_serve)

    def test_cli_requires_local_reference_audio(self):
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp)
            text_file = project / "text.txt"
            text_file.write_text("你好。", encoding="utf-8")
            with self.assertRaises(ProjectError):
                build_command(
                    "yovoice", project, text_file, project / "out.wav",
                    {"model": "index-2.5-q8", "emotion_text": "自然、平静。"},
                )


if __name__ == "__main__":
    unittest.main()
