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

    def test_demo_voice_events(self):
        demo = studio.load(studio.ROOT / "projects/demo")
        self.assertEqual(studio.errors(demo), [])
        self.assertEqual(len(studio.flatten_voice_events(demo["story"])), 8)

    def test_voice_events_required_even_without_schema_version(self):
        self.data["story"].pop("schema_version")
        shot = self.data["story"]["shots"][0]
        del shot["voice_events"]
        self.assertIn("voice_events", str(self.client.post("/api/check", json=self.data).json()))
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
            400,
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

    def task(self, action):
        r = self.client.post("/api/run/test/" + action, json={"revision": self.rev})
        self.assertEqual(r.status_code, 200, r.text)
        log = self.client.get("/api/log/" + r.json()).text
        rows = [json.loads(l[6:]) for l in log.splitlines() if l.startswith("data: ")]
        self.assertEqual(rows[-1]["code"], 0, log)

    def test_prepare(self):
        self.task("prepare")
        a = studio.read(self.path / "build/tts_manifest.json")["events"]
        self.assertEqual(
            [(x["emotion_weight"], x["speed"]) for x in a], [(0.6, 1), (0.75, 1.08)]
        )

    @unittest.skipUnless(
        shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg"
    )
    def test_render(self):
        from voice_timeline import assemble_shot_audio, write_voice_timeline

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
        write_voice_timeline(
            self.path / "build/voice_timeline.json", {"shot_001": timeline}
        )
        self.task("validate")
        self.task("render")
        self.assertIn("build/subtitles.srt", self.client.get(self.url).json()["files"])
        self.assertGreater(
            len(self.client.get("/api/media/test/build/final.mp4").content), 500
        )
