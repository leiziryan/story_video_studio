import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from common import ProjectError, load_json
from test_story_continuity_schema import video_shot
from visual_tasks import build_task, check_story, check_timing, timing_record
from visuals import save
from voice_timeline import voice_signature


class PythonVisualTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        a = video_shot("a", "garden", None, "establishing")
        b = video_shot("b", "garden", "a", "continuous_action")
        a.update(
            voice_events=[
                {
                    "id": "one",
                    "type": "narration",
                    "text": "风来了",
                    "speaker_id": "n",
                    "emotion_text": "轻柔",
                }
            ],
            camera_motion="none",
        )
        b.update(
            voice_events=[],
            estimated_seconds=0.5,
            visual_mode="video",
            camera_motion="none",
            animation={"action": "抬头", "motion_level":"subtle"},
        )
        self.story = {
            "schema_version": "3.1",
            "project_title": "测试",
            "shots": [a, b],
            "scenes": [{"id": "garden"}],
            "voice_cast": [{"id": "n", "type": "narrator", "name": "旁白"}],
            "characters": [],
            "visual_plan": {"video_backend":"threejs","strategy":"full_animation"},
        }
        self.cfg = {
            "video": {"width": 160, "height": 210, "fps": 24},
            "timing": {"tail_padding_sec": 0.25},
            "transitions": {"default_duration_sec": 0.4},
            "audio": {
                "sound_effects": [
                    {
                        "file": "assets/sfx/x.wav",
                        "shot_id": "a",
                        "offset_sec": 0,
                        "volume": 0.1,
                    }
                ]
            },
        }
        self.tl = {}
        for s in [a, b]:
            sid = s["id"]
            self.tl[sid] = {
                "duration_sec": 0.5,
                "voice_signature": voice_signature(s),
                "events": []
                if sid == "b"
                else [
                    {"id": "one", "start_sec": 0, "end_sec": 0.5, "duration_sec": 0.5}
                ],
            }
            folder = self.root / "animation/shots" / sid
            ref = {"id":"garden","version":1}
            save(folder/"shot.json",dict(contract=1,id=sid,mode="video",scene=ref,actors=[]))
            save(folder/"motion.json",{"freeze":True})
            save(folder/"effects.json",dict(sound_effects=[dict(file="assets/sfx/x.wav",offset_sec=.1)]))
        save(self.root/"animation/scenes/garden/1/scene.json",dict(contract=1,asset=ref,layers=[],
             camera=dict(type="orthographic",height=2,position=[0,0,4],target=[0,0,0])))
        for rel in ("voice/a.wav", "voice/b.wav", "sfx/x.wav"):
            p = self.root / "assets" / rel
            p.parent.mkdir(exist_ok=True, parents=True)
            with wave.open(str(p), "wb") as w:
                w.setparams((1, 2, 48000, 0, "NONE", ""))
                w.writeframes(bytes(48000))
        save(self.root / "story.json", self.story)
        save(self.root / "render_config.json", self.cfg)
        save(self.root / "build/voice_timeline.json", {"shots": self.tl})

    def cli(self, *args, script="visuals", ok=True):
        result = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts" / f"{script}.py"),
                str(self.root),
                *args,
            ],
            capture_output=True,
            check=False,
            text=True,
        )
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)

    def test_invalid_beat_and_stale_voice(self):
        self.story["shots"][1]["animation"]["beats"] = [
            {"event_id": "one", "action": "跑"}
        ]
        with self.assertRaises(ProjectError):
            check_story(self.story)
        self.story["shots"][0]["voice_events"][0]["text"] = "改词"
        with self.assertRaises(ProjectError):
            build_task(self.root, self.story, self.cfg, 0, self.tl)

    def test_same_duration_changed_cue(self):
        task = build_task(self.root, self.story, self.cfg, 0, self.tl)
        task["shot"]["visual_mode"] = "video"
        record = self.root / "animation/shots/a/rendered_timing.json"
        save(record, timing_record(task))
        check_timing(self.root, task)
        task["voice_timeline"][0]["end_sec"] = 0.4
        with self.assertRaisesRegex(ProjectError, "节奏"):
            check_timing(self.root, task)

    def test_pipeline(self):
        self.cli("prepare", "--all")
        self.assertEqual(
            load_json(self.root / "build/visual_tasks/a.json")["frames"], 22
        )
        self.cli("render", "--all")
        self.cli("render", "--all")
        self.assertFalse(
            (self.root / "history/b").exists()
            and len(list((self.root / "history/b").iterdir())) > 1
        )
        self.cli("preview", "--all")
        self.cli("backup", "--shot", "b")
        self.cli("render", "--shot", "b")
        self.assertTrue(list(self.root.glob("history/b/*/animation/shots/b/shot.json")))
        self.assertEqual(
            len(load_json(self.root / "render_config.json")["audio"]["sound_effects"]),
            3,
        )
        for sid in "ab":
            self.assertTrue((self.root / f"build/previews/{sid}.mp4").stat().st_size)
        cfg = load_json(self.root / "render_config.json")
        cfg["tts"] = {
            "model": "index-2.5-q8",
            "backend": "cli",
            "voices": {"n": {"reference": "assets/voice/a.wav"}},
        }
        save(self.root / "render_config.json", cfg)
        (self.root / "assets/voice_events").mkdir()
        (self.root / "assets/voice_events/one.wav").write_bytes(
            (self.root / "assets/voice/a.wav").read_bytes()
        )
        self.cli(script="validate")
        self.cli(script="subtitle_builder")
        self.cli(script="render")
        self.assertTrue((self.root / "build/final.mp4").stat().st_size)
        target = self.root / "assets/videos/b.mp4"
        before = target.read_bytes()
        (self.root / "animation/shots/b/shot.json").write_text("raise ValueError()")
        self.cli("render", "--shot", "b", ok=False)
        self.assertEqual(before, target.read_bytes())
