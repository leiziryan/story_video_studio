from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class MultiSpeakerCliPipelineTests(unittest.TestCase):
    def test_cli_generates_each_speaker_event_and_assembles_shot_track(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = root / "project"
            (project / "assets" / "reference").mkdir(parents=True)
            (project / "build").mkdir()
            for speaker in ("narrator", "brother", "younger"):
                (project / "assets" / "reference" / f"{speaker}.wav").write_bytes(b"reference-" + speaker.encode())

            story = {
                "schema_version": "3.0",
                "characters": [
                    {"id": "char_brother", "name": "哥哥"},
                    {"id": "char_younger", "name": "弟弟"},
                ],
                "voice_cast": [
                    {"id": "voice_narrator", "type": "narrator", "name": "旁白"},
                    {"id": "voice_brother", "type": "character", "character_id": "char_brother", "name": "哥哥", "voice_description": "清亮男童声"},
                    {"id": "voice_younger", "type": "character", "character_id": "char_younger", "name": "弟弟"},
                ],
                "shots": [{
                    "id": "shot_001",
                    "shot_no": 1,
                    "estimated_seconds": 4,
                    "voice_events": [
                        {"id": "voice_001_001", "type": "narration", "speaker_id": "voice_narrator", "text": "兄弟俩来到河边。", "pause_after_sec": 0.2},
                        {"id": "voice_001_002", "type": "dialogue", "speaker_id": "voice_brother", "text": "小心一点！", "emotion_text": "警觉、担心前方存在危险。", "emotion_weight": 0.82, "speed": 1.12, "pause_after_sec": 0.3},
                        {"id": "voice_001_003", "type": "dialogue", "speaker_id": "voice_younger", "text": "哥哥，我们怎么过去呀？", "emotion_text": "疑惑、好奇，想知道接下来怎么办。", "speed": 0.94, "pause_after_sec": 0},
                    ],
                }],
            }
            (project / "story.json").write_text(json.dumps(story, ensure_ascii=False), encoding="utf-8")
            config = {
                "tts": {
                    "backend": "cli",
                    "cli_path": "yovoice",
                    "model": "index-2.5-q8",
                    "defaults": {"emotion_weight": 0.6, "speed": 1.0},
                    "voices": {
                        "voice_narrator": {
                            "reference": "assets/reference/narrator.wav",

                        },
                        "voice_brother": {
                            "reference": "assets/reference/brother.wav",

                        },
                        "voice_younger": {
                            "reference": "assets/reference/younger.wav",

                        },
                    },
                    "text_dir": "build/tts_text",
                    "event_output_dir": "assets/voice_events",
                    "output_dir": "assets/voice",
                    "timeout_sec": 30,
                    "retries": 0,
                }
            }
            (project / "render_config.json").write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")

            fake_bin = root / "fake-bin"
            fake_bin.mkdir()
            log_path = root / "yovoice_calls.jsonl"
            fake_yovoice = fake_bin / "yovoice"
            fake_yovoice.write_text(
                "#!/usr/bin/env python3\n"
                "import json, os, sys, wave\n"
                "args=sys.argv[1:]\n"
                "with open(os.environ['TTS_TEST_LOG'], 'a', encoding='utf-8') as log: log.write(json.dumps(args, ensure_ascii=False)+chr(10))\n"
                "out=args[args.index('--output')+1]\n"
                "with wave.open(out, 'wb') as wav:\n"
                " wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(24000); wav.writeframes(b'\\\\x00\\\\x00'*12000)\n",
                encoding="utf-8",
            )
            fake_ffmpeg = fake_bin / "ffmpeg"
            fake_ffmpeg.write_text(
                "#!/usr/bin/env python3\n"
                "import sys, wave\n"
                "with wave.open(sys.argv[-1], 'wb') as wav:\n"
                " wav.setnchannels(2); wav.setsampwidth(2); wav.setframerate(48000); wav.writeframes(b'\\\\x00\\\\x00\\\\x00\\\\x00'*24000)\n",
                encoding="utf-8",
            )
            fake_ffprobe = fake_bin / "ffprobe"
            fake_ffprobe.write_text("#!/usr/bin/env python3\nprint('0.5')\n", encoding="utf-8")
            for executable in (fake_yovoice, fake_ffmpeg, fake_ffprobe):
                executable.chmod(0o755)

            env = {
                **os.environ,
                "PATH": str(fake_bin) + os.pathsep + os.environ.get("PATH", ""),
                "TTS_TEST_LOG": str(log_path),
            }
            prepare = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "prepare_tts.py"), str(project)],
                cwd=str(ROOT), env=env, text=True, capture_output=True, timeout=30,
            )
            self.assertEqual(prepare.returncode, 0, prepare.stdout + prepare.stderr)
            manifest = json.loads((project / "build" / "tts_manifest.json").read_text(encoding="utf-8"))
            manifest_events = {event["id"]: event for event in manifest["events"]}
            self.assertEqual(manifest_events["voice_001_001"]["emotion_weight"], 0.6)
            self.assertEqual(manifest_events["voice_001_001"]["speed"], 1.0)
            self.assertEqual(manifest_events["voice_001_002"]["emotion_weight"], 0.82)
            self.assertEqual(manifest_events["voice_001_002"]["speed"], 1.12)
            self.assertEqual(manifest_events["voice_001_003"]["emotion_weight"], 0.6)
            self.assertEqual(manifest_events["voice_001_003"]["speed"], 0.94)

            generate = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "generate_tts.py"), str(project), "--all"],
                cwd=str(ROOT), env=env, text=True, capture_output=True, timeout=60,
            )
            self.assertEqual(generate.returncode, 0, generate.stdout + generate.stderr)

            event_dir = project / "assets" / "voice_events"
            self.assertEqual(
                sorted(path.name for path in event_dir.glob("*.wav")),
                ["voice_001_001.wav", "voice_001_002.wav", "voice_001_003.wav"],
            )
            self.assertTrue((project / "assets" / "voice" / "shot_001.wav").is_file())
            timeline = json.loads((project / "build" / "voice_timeline.json").read_text(encoding="utf-8"))
            events = timeline["shots"]["shot_001"]["events"]
            self.assertEqual([event["speaker_id"] for event in events], [
                "voice_narrator", "voice_brother", "voice_younger"
            ])
            self.assertAlmostEqual(events[1]["start_sec"], 0.7)
            self.assertAlmostEqual(events[2]["start_sec"], 1.5)

            commands = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(commands), 3)
            self.assertTrue(all("--voice-description" not in command for command in commands))
            self.assertTrue(all("--temperature" not in command for command in commands))
            self.assertTrue(all("--emotion-strength" in command and "--speed" in command for command in commands))
            expected = {
                "voice_narrator": ("narrator.wav", "自然、平静，吐字清晰，语气亲切。", 0.6, 1.0),
                "voice_brother": ("brother.wav", "警觉、担心前方存在危险。", 0.82, 1.12),
                "voice_younger": ("younger.wav", "疑惑、好奇，想知道接下来怎么办。", 0.6, 0.94),
            }
            for command, speaker_id in zip(commands, expected):
                filename, emotion_text, emotion_weight, speed = expected[speaker_id]
                self.assertIn(filename, command[command.index("--reference") + 1])
                self.assertEqual(command[command.index("--emotion-text") + 1], emotion_text)
                self.assertEqual(float(command[command.index("--emotion-strength") + 1]), emotion_weight)
                self.assertEqual(float(command[command.index("--speed") + 1]), speed)


if __name__ == "__main__":
    unittest.main()
