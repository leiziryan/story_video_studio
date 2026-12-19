"""Integration tests run in temporary projects; never invoke a paid provider."""

import json
import shutil
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
from fastapi.testclient import TestClient

from web.backend import main as studio


class WorkbenchTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        swap = patch.multiple(studio, PROJECTS=root, HISTORY=root / ".versions")
        swap.start()
        self.addCleanup(swap.stop)
        self.client = self.enterContext(
            TestClient(
                studio.app, base_url="http://localhost", headers={"X-Studio": "local"}
            )
        )
        self.data = self.client.get("/api/meta").json()["template"]
        self.data["config"]["video"].update(width=320, height=320, fps=12)
        self.path = root / "test"
        self.url = "/api/project/test"
        result = self.client.put(self.url, json={"data": self.data})
        self.assertEqual(result.status_code, 200, result.text)
        self.rev = result.json()["revision"]

    def test_portrait_defaults(self):
        template = self.client.get("/api/meta").json()["template"]
        for data in (template, studio.load(studio.ROOT / "projects/demo")):
            video = data["config"]["video"]
            self.assertEqual(
                (video["width"], video["height"], video["fps"]), (1024, 1344, 24)
            )
            self.assertEqual(data["story"]["aspect_ratio"], "16:21")
            self.assertEqual(
                data["story"]["visual_plan"]["image_resolution"], "1024x1344"
            )

    def test_demo_voice_events(self):
        demo = studio.load(studio.ROOT / "projects/demo")
        self.assertEqual(studio.errors(demo), [])
        expected = [
            e["id"] for shot in demo["story"]["shots"] for e in shot["voice_events"]
        ]
        self.assertTrue(expected)
        self.assertEqual(
            [e["id"] for e in studio.flatten_voice_events(demo["story"])], expected
        )

    def test_voice_events_required_even_without_schema_version(self):
        self.data["story"].pop("schema_version")
        shot = self.data["story"]["shots"][0]
        del shot["voice_events"]
        self.assertIn(
            "voice_events", str(self.client.post("/api/check", json=self.data).json())
        )
        shot["voice_events"] = []
        self.assertEqual(studio.errors(self.data), [])

    def test_versions_and_conflicts(self):
        self.data["story"]["project_title"] = "第二版"
        body = {"data": self.data, "revision": self.rev}
        saved = self.client.put(self.url, json=body).json()
        old = self.client.get("/api/version/test/" + saved["versions"][0]).json()
        self.assertEqual(studio.revision(old), self.rev)
        self.assertEqual(self.client.put(self.url, json=body).status_code, 409)
        self.assertEqual(
            self.client.put(self.url, json={"data": self.data}).status_code, 409
        )

    def test_safety(self):
        self.assertEqual(
            self.client.post(
                "/api/check", json={}, headers={"origin": "https://example.org"}
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/api/run/test/video", json={"revision": self.rev}
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post("/api/run/test/bash", json={}).status_code, 404
        )
        self.assertEqual(self.client.get("/api/media/test/story.json").status_code, 404)
        self.data["config"]["output"] = "../file.mp4"
        self.assertTrue(studio.errors(self.data))
        self.data["config"]["output"] = "build/final.mp4"
        self.data["config"]["tts"]["cli_path"] = "/tmp/other"
        self.assertTrue(studio.errors(self.data))

    def test_controls(self):
        event = self.data["story"]["shots"][0]["voice_events"][0]
        for key, v in [
            ("mode", "invalid"),
            ("seed", -2),
            ("speed", 2.1),
            ("emotion_weight", -1),
            ("emotion_text", " "),
            ("speaker_id", "missing"),
        ]:
            old = event.copy()
            event[key] = v
            self.assertTrue(studio.errors(self.data))
            event.clear()
            event.update(old)
        self.data["config"]["subtitles"]["margin_v"] = 601
        self.assertTrue(studio.errors(self.data))

    def task(self, action, **options):
        r = self.client.post(
            "/api/run/test/" + action, json={"revision": self.rev, **options}
        )
        self.assertEqual(r.status_code, 200, r.text)
        log = self.client.get("/api/log/" + r.json()).text
        rows = [json.loads(l[6:]) for l in log.splitlines() if l.startswith("data: ")]
        self.assertEqual(rows[-1]["code"], 0, log)

    def test_encoder_selection(self):
        from render import encoder_args, select_encoder

        self.assertIn("libx264", encoder_args({}))
        cfg = self.data["config"]["video"]
        self.assertIn("16M", encoder_args(cfg))
        self.assertIn("8M", encoder_args(cfg, False))
        with patch(
            "render.run_command", side_effect=studio.ProjectError("unavailable")
        ):
            self.assertEqual(select_encoder("ffmpeg", cfg)["encoder"], "libx264")
            with self.assertRaises(studio.ProjectError):
                select_encoder("ffmpeg", dict(cfg, hardware_fallback=False))

    @unittest.skipUnless(
        shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg"
    )
    def test_python_animation(self):
        from voice_timeline import voice_signature, write_voice_timeline

        shot = self.data["story"]["shots"][0]
        state = shot["continuity"].pop("frame_state")
        shot["continuity"].update(start_state=state, end_state=state)
        shot.update(
            visual_mode="video",
            animation={"action": "捧起小灯"},
            camera_motion="none",
            voice_events=[],
            estimated_seconds=1,
        )
        self.data["story"]["visual_plan"]["max_video_shots"] = 1
        saved = self.client.put(
            self.url, json={"revision": self.rev, "data": self.data}
        )
        self.assertEqual(saved.status_code, 200, saved.text)
        self.rev = saved.json()["revision"]
        sid = shot["id"]
        with wave.open(str(self.path / "assets/voice/shot_001.wav"), "wb") as w:
            w.setparams((1, 2, 24000, 0, "NONE", ""))
            w.writeframes(bytes(48000))
        write_voice_timeline(
            self.path / "build/voice_timeline.json",
            {
                sid: {
                    "events": [],
                    "duration_sec": 1,
                    "voice_signature": voice_signature(shot),
                }
            },
        )
        self.task("visual-prepare", shot=sid)
        self.assertEqual(
            studio.read(self.path / "build/visual_tasks/shot_001.json")["frames"], 22
        )
        source = self.path / "animation/shots" / sid / "render.py"
        source.parent.mkdir(parents=True)
        source.write_text(
            "import numpy as np\nfrom shot_renderer import run\nrun(lambda task,i,t: np.zeros((320,320,3), dtype=np.uint8), keyframes=lambda task: [dict(time=.4,action='捧灯')])\n"
        )
        url = "/api/run/test/visual-render"
        for params, status in [
            ({"shot": sid}, 400),
            ({"shot": "../x", "trusted": True}, 422),
            ({"shot": "missing", "trusted": True}, 422),
        ]:
            self.assertEqual(
                self.client.post(
                    url, json={"revision": self.rev, **params}
                ).status_code,
                status,
            )
        self.task("visual-render", shot=sid, trusted=True)
        self.task("preview", shot=sid)
        self.assertFalse((self.path / "build/review").exists())
        self.task("review")
        self.assertTrue(
            any(
                "捧灯" in x["labels"]
                for x in studio.read(
                    self.path / "build/review" / sid / "review_manifest.json"
                )["samples"]
            )
        )
        self.task("review", shot=sid, detail=True)
        self.task("review", shot=sid, start=0.2, end=0.9, fps=10)
        result = self.client.get(self.url).json()["shot_info"][sid]["review"]
        self.assertEqual(result["mode"], "local")
        self.assertEqual(
            self.client.get("/api/media/test/" + result["pages"][0]).status_code, 200
        )
        for opts in [
            {"start": 0.2, "end": 0.9},
            {"shot": sid, "fps": 50, "start": 0, "end": 1},
        ]:
            self.assertEqual(
                self.client.post(
                    "/api/run/test/review", json={"revision": self.rev, **opts}
                ).status_code,
                422,
            )
        self.task("backup", shot=sid)
        info = self.client.get(self.url).json()
        self.assertEqual(info["sources"], [sid])
        self.assertEqual(info["tasks"], [sid])
        self.assertTrue(info["shot_info"][sid]["voice_current"])
        stamp = next(iter(info["shot_info"][sid]["backups"]))
        self.assertEqual(
            self.client.get(f"/api/history-preview/test/{sid}/{stamp}").status_code, 200
        )
        self.assertEqual(
            self.client.get(f"/api/history-preview/test/{sid}/bad").status_code, 404
        )
        self.assertIn("build/previews/shot_001.mp4", info["files"])
        self.assertEqual(
            self.client.get("/api/media/test/build/previews/shot_001.mp4").status_code,
            200,
        )
        self.task("render")

    def test_invalid_beat(self):
        self.data["story"]["shots"][0].update(
            visual_mode="video",
            camera_motion="none",
            animation={
                "action": "迈步",
                "beats": [{"event_id": "missing", "action": "抬腿"}],
            },
        )
        shot = self.data["story"]["shots"][0]
        state = shot["continuity"].pop("frame_state")
        shot["continuity"].update(start_state=state, end_state=state)
        self.data["story"]["visual_plan"]["max_video_shots"] = 1
        self.assertIn("无效台词", str(studio.errors(self.data)))

    def test_prepare(self):
        self.task("prepare")
        a = studio.read(self.path / "build/tts_manifest.json")["events"]
        self.assertEqual([(x["mode"], x["emotion_weight"], x["speed"], x["seed"]) for x in a], [("text", 0.3, 0.95, 2026)])

    @unittest.skipUnless(
        shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg"
    )
    def test_render(self):
        from voice_timeline import (
            assemble_shot_audio,
            write_voice_timeline,
            voice_signature,
        )

        self.task("prepare")
        cv2.imwrite(
            str(self.path / "assets/images/shot_001.png"),
            np.full((320, 320, 3), 140, np.uint8),
        )
        events = studio.read(self.path / "build/tts_manifest.json")["events"]
        paths = {e["id"]: self.path / e["expected_event_wav"] for e in events}
        refs = [
            self.path / v["reference"]
            for v in self.data["config"]["tts"]["voices"].values()
        ]
        for f in [*paths.values(), *refs]:
            with wave.open(str(f), "wb") as w:
                w.setparams((1, 2, 24000, 0, "NONE", ""))
                w.writeframes(bytes(24000))
        timeline = assemble_shot_audio(
            shot_id="shot_001",
            events=events,
            event_paths=paths,
            output_path=self.path / "assets/voice/shot_001.wav",
        )
        timeline["voice_signature"] = voice_signature(self.data["story"]["shots"][0])
        write_voice_timeline(
            self.path / "build/voice_timeline.json", {"shot_001": timeline}
        )
        self.task("preview")
        self.task("subtitles")
        self.task("validate")
        self.task("render")
        self.assertIn("build/subtitles.srt", self.client.get(self.url).json()["files"])
        self.assertGreater(
            len(self.client.get("/api/media/test/build/final.mp4").content), 500
        )
