from __future__ import annotations

import sys
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from common import ProjectError
from generate_tts import event_fingerprint, build_command, format_cli_command, resolve_event_tts_config


class MultiSpeakerTtsConfigTests(unittest.TestCase):
    def test_speaker_controls_and_partial_event_overrides(self):
        with tempfile.TemporaryDirectory() as folder:
            project = Path(folder)
            (project / "ref.wav").touch()
            voice = dict(reference="ref.wav", mode="speaker", seed=2026, speed=0.95, emotion_weight=0.3)
            tts = dict(model="index-2.5-q8", voices={"a": voice, "b": {"reference": "ref.wav"}},
                       defaults=dict(mode="text", seed=17, speed=1.1, emotion_weight=0.6))
            event = dict(id="e", speaker_id="a", text="晚安", emotion_text="平静")
            def resolved(**changes):
                return resolve_event_tts_config(tts, {**event, **changes})[0]

            def command(**changes):
                return build_command("yovoice", project, project/"in.txt", project/"out.wav", resolved(**changes))

            self.assertEqual(resolved(speaker_id="b")["seed"], 17)
            self.assertEqual(resolved(speed=1.2)["emotion_weight"], 0.3)
            self.assertEqual(resolved(emotion_weight=0)["speed"], 0.95)
            args = command(seed=0)
            self.assertEqual(args[args.index("--emotion-mode")+1], "speaker")
            self.assertNotIn("--emotion-text", args)
            self.assertEqual(args[args.index("--seed")+1], "0")
            args = command(mode="text", seed=-1, speed=1.2, emotion_weight=0)
            self.assertEqual(args[args.index("--emotion-mode") + 1], "text")
            self.assertIn("--emotion-text", args)
            self.assertNotIn("--seed", args)
            self.assertEqual(args[args.index("--speed")+1], "1.2")
            self.assertEqual(args[args.index("--emotion-strength")+1], "0.0")
            def fingerprint(**changes):
                return event_fingerprint(event, "cli", resolved(**changes), {}, project)

            self.assertEqual(fingerprint(), fingerprint(emotion_text="高兴"))
            self.assertNotEqual(fingerprint(), fingerprint(mode="text"))
            self.assertNotEqual(fingerprint(), fingerprint(seed=0))
            for changes in [dict(mode="bad"), dict(seed=True), dict(seed=-2), dict(seed=1.5)]:
                with self.assertRaises(ProjectError):
                    resolved(**changes)

    def test_demo_narration_inherits_plan_a(self):
        demo = ROOT / "projects/demo"
        tts = json.loads((demo / "render_config.json").read_text())["tts"]
        story = json.loads((demo / "story.json").read_text())
        for shot in story["shots"]:
            for event in shot["voice_events"]:
                cfg, _ = resolve_event_tts_config(tts, event)
                if event["type"] == "narration":
                    self.assertEqual((cfg["mode"], cfg["emotion_weight"], cfg["speed"], cfg["seed"]),
                                     ("text", 0.3, 0.95, 2026))
                else:
                    self.assertEqual((cfg["mode"], cfg["seed"]), ("text", -1))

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
                {"--model", "--text-file", "--reference", "--emotion-mode", "--emotion-text",
                 "--emotion-strength", "--speed", "--output"},
            )
            for forbidden in (
                "--reference-text", "--voice-description", "--temperature",
                "--top-p", "--top-k",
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
