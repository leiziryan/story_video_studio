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
        self.enterContext(patch.dict("os.environ", {"HOME": str(root)}))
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

    def test_save_with_unrelated_symlink_and_unchanged_data(self):
        folder = self.path / "build/narrator_ab2"
        folder.mkdir()
        link = folder / "ref.wav"
        link.symlink_to("../../assets/reference/voice_narrator.wav")
        body = {"data": self.data, "revision": self.rev}
        with patch.object(studio, "write", wraps=studio.write) as writes:
            result = self.client.put(self.url, json=body)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertTrue(link.is_symlink())
        self.assertEqual(len(result.json()["versions"]), 1)
        self.assertEqual([call.args[0] for call in writes.call_args_list[1:]],
                         [self.path / file for file in studio.FILES.values()])

    def test_save_rejects_linked_write_paths_before_backup(self):
        body = {"data": self.data, "revision": self.rev}
        for target in (self.path / "assets", self.path / "animation/shots",
                       self.path / "story.json", studio.HISTORY):
            with self.subTest(target=target):
                original = target.with_suffix(".original")
                if target.exists():
                    target.rename(original)
                target.symlink_to(original)
                try:
                    with patch.object(studio, "write") as writes:
                        self.assertEqual(self.client.put(self.url, json=body).status_code, 400)
                        writes.assert_not_called()
                finally:
                    target.unlink()
                    if original.exists():
                        original.rename(target)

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
    def test_preview_rejects_linked_inputs_and_outputs(self):
        sid = self.data["story"]["shots"][0]["id"]
        for relative in ("build/previews", f"build/previews/{sid}.mp4",
                         "build/voice_timeline.json", f"assets/images/{sid}.png"):
            link = self.path / relative
            link.parent.mkdir(exist_ok=True)
            link.symlink_to(self.path.parent / "missing")
            for selection in ({"shot": sid}, {}):
                with self.subTest(relative=relative, selection=selection):
                    result = self.client.post(
                        "/api/run/test/preview",
                        json={"revision": self.rev, **selection},
                    )
                    self.assertEqual(result.status_code, 400, result.text)
                    self.assertIn(relative, result.json()["detail"])
            link.unlink()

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
        ref = self.path / "build/narrator_ab2/ref.wav"
        ref.parent.mkdir()
        ref.symlink_to("../../assets/reference/voice_narrator.wav")
        self.task("preview", shot=sid)
        self.assertTrue(ref.is_symlink())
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

    def test_lab_invalid_reference_and_controls(self):
        ref = self.path / "assets/reference/a.wav"
        ref.write_bytes(b"sample")
        (ref.parent / "link.wav").symlink_to(ref)
        params = dict(backend="serve", references=["assets/reference/a.wav"], text="测试",
                      mode="speaker", seed=0)
        for bad in ({"references": ["../a.wav"]}, {"references": ["assets/reference/link.wav"]},
                    {"references": []}, {"seed": -2}, {"speed": 0.1}, {"mode": "text"},
                    {"backend": "other"}, {"text": ""}):
            res = self.client.post("/api/run/test/tts-lab",
                                   json=dict(revision=self.rev, trial={**params, **bad}))
            self.assertEqual(res.status_code, 422, bad)
        for groups in ([], ["bad"], [{"mode": "speaker"}, {"seed": -2}]):
            res = self.client.post("/api/run/test/tts-lab",
                                   json=dict(revision=self.rev, trial=dict(params, groups=groups)))
            self.assertEqual(res.status_code, 422)
            if len(groups) == 2:
                self.assertIn("第 2 组", res.json()["detail"])
        self.assertFalse((self.path / "build/tts_lab").exists())

    @unittest.skipUnless(shutil.which("ffprobe"), "requires ffprobe")
    def test_lab_isolation(self):
        import os
        import threading
        from http.server import ThreadingHTTPServer
        from tests.test_yovoice_serve_client import FakeYoVoiceHandler, make_wav

        # Keep the mock HTTP service isolated from the repository credential,
        # including the subprocess launched by the workbench.
        sandbox = Path(self.enterContext(tempfile.TemporaryDirectory()))
        shutil.copytree(studio.ROOT / "scripts", sandbox / "scripts",
                        ignore=shutil.ignore_patterns("__pycache__"))
        for subdir in ("schemas", "configs"):
            (sandbox / subdir).symlink_to(studio.ROOT / subdir)
        self.enterContext(patch.object(studio, "ROOT", sandbox))
        self.enterContext(patch("yovoice_auth.token_file", return_value=sandbox / "yovoice.token"))
        refs = ["assets/reference/甲.wav", "assets/reference/b.wav"]
        server = ThreadingHTTPServer(("127.0.0.1", 0), FakeYoVoiceHandler)
        server.token, server.jobs, server.requests, server.voice_uploads = "x" * 64, {}, [], 0
        server.wav_bytes = make_wav(self.path / refs[0])
        make_wav(self.path / refs[1])
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        tts = self.data["config"]["tts"]
        tts["serve"]["base_url"] = f"http://127.0.0.1:{server.server_port}"
        tts["voices"]["voice_narrator"]["voice_id"] = "production"
        studio.write(self.path / "render_config.json", self.data["config"])
        self.rev = studio.revision(self.data)
        for file in ("assets/voice/shot.wav", "assets/voice_events/e.wav",
                     "build/yovoice_serve_state.json", "build/tts_event_state.json",
                     "build/tts_text/e.txt", "build/voice_timeline.json"):
            f = self.path / file
            f.parent.mkdir(exist_ok=True, parents=True)
            f.write_bytes(b"unchanged")
        def snapshot():
            return {p: p.read_bytes() for p in self.path.rglob("*")
                    if p.is_file() and "tts_lab" not in p.parts}
        before = snapshot()
        trial = dict(backend="serve", references=refs, text="米粒来到池塘边。",
                     mode="text", emotion_text="惊讶", emotion_weight=0.3, speed=0.95, seed=0)
        with patch.dict(os.environ, {"YOVOICE_API_TOKEN": server.token}):
            self.task("tts-lab", trial=trial)
        status = "/api/yovoice/status?name=test"
        with patch.dict(os.environ, {"YOVOICE_API_TOKEN": server.token}):
            self.assertEqual(self.client.get(status).json()["state"], "ok")
        with patch.dict(os.environ, {"YOVOICE_API_TOKEN": "y" * 64}):
            response = self.client.get(status)
            self.assertEqual(response.json()["state"], "unauthorized")
            self.assertNotIn("y" * 64, response.text)
            self.assertNotIn(server.token, response.text)
        self.assertEqual([r["voiceId"] for r in server.requests], ["voice-test-1", "voice-test-2"])
        self.assertTrue(all(r["seed"] == 0 and r["text"] == trial["text"] for r in server.requests))
        groups = [
            dict(mode="text", emotion_text="惊讶", emotion_weight=0.3, speed=0.95, seed=2026),
            dict(mode="speaker", emotion_text="", emotion_weight=0.5, speed=1, seed=73),
            dict(mode="text", emotion_text="好奇", emotion_weight=0, speed=1.1, seed=42),
        ]
        batch = dict(backend="serve", references=refs[:1], text=trial["text"], groups=groups)
        bad = self.client.post("/api/run/test/tts-lab",
                               json=dict(revision=self.rev, trial=dict(batch, references=refs)))
        self.assertEqual(bad.status_code, 422)
        with patch.dict(os.environ, {"YOVOICE_API_TOKEN": server.token}):
            self.task("tts-lab", trial=batch)
        self.assertEqual(server.voice_uploads, 2)
        self.assertEqual(len(server.requests), 5)
        for group, body in zip(groups, server.requests[2:], strict=True):
            self.assertEqual(body["voiceId"], "voice-test-1")
            self.assertEqual(body["text"], trial["text"])
            self.assertEqual(body["mode"], group["mode"])
            self.assertEqual(body.get("emotionText", ""), group["emotion_text"])
            self.assertEqual(body["emotionStrength"], group["emotion_weight"])
            self.assertEqual(body["speed"], group["speed"])
            self.assertEqual(body["seed"], group["seed"])
        with tempfile.TemporaryDirectory() as tmp:
            cli = Path(tmp) / "yovoice"
            cli.write_text("""#!/bin/sh
while [ "$#" -gt 0 ]; do
 case "$1" in
 --reference) ref="$2";;
 --output) out="$2";;
 --emotion-mode) mode="$2";;
 --seed) seed="$2";;
 --emotion-text) exit 1;;
 esac
 shift
done
test "$mode" = speaker && (test "$seed" = 73 || test "$seed" = 42) && cp "$ref" "$out"
""")
            cli.chmod(0o755)
            with patch.dict(os.environ, {"PATH": tmp + os.pathsep + os.environ["PATH"]}):
                self.task("tts-lab", trial={**trial, "references": refs[:1], "backend": "cli",
                                             "mode": "speaker", "seed": 73})
                self.task("tts-lab", trial=dict(batch, backend="cli",
                    groups=[groups[1], dict(groups[1], seed=42)]))
        result = self.client.get("/api/tts-lab/test").json()
        self.assertEqual(set(result["references"]), set(refs))
        self.assertEqual([s["seed"] for s in result["samples"]], [42, 73, 73, 42, 73, 2026, 0, 0])
        rows = result["samples"]
        self.assertEqual([r.get("group") for r in rows], [2, 1, None, 3, 2, 1, None, None])
        self.assertEqual(rows[3]["batch"], rows[5]["batch"])
        self.assertNotEqual(rows[0]["batch"], rows[3]["batch"])
        for s in result["samples"]:
            self.assertTrue(s["file"].startswith("build/tts_lab/"))
            self.assertEqual(self.client.get("/api/media/test/" + s["file"]).content, server.wav_bytes)
        self.assertEqual(snapshot(), before)

    def test_balance_without_tts(self):
        from voice_timeline import assemble_shot_audio, write_voice_timeline, voice_signature
        from voice_balance import measure

        story = self.data["story"]
        shot = story["shots"][0]
        sid = shot["id"]
        events = studio.flatten_voice_events(story)
        eid = events[0]["id"]
        source = self.path / "assets/voice_events" / f"{eid}.wav"
        audio = self.path / "assets/voice" / f"{sid}.wav"
        with wave.open(str(source), "wb") as w:
            w.setparams((1, 2, 24000, 0, "NONE", ""))
            w.writeframes((2400*np.sin(np.arange(24000)*2*np.pi*440/24000)).astype("<i2").tobytes())
        entry = assemble_shot_audio(shot_id=sid, events=events, event_paths={eid:source},
                                    output_path=audio)
        entry["voice_signature"] = voice_signature(shot)
        timeline = self.path / "build/voice_timeline.json"
        write_voice_timeline(timeline, {sid:entry})
        original, raw, timing = audio.read_bytes(), source.read_bytes(), timeline.read_bytes()
        folder = self.path / "build/voice_balance"
        self.task("balance", balance={"mode":"analyze"})
        report = self.client.get(self.url).json()["balance"]
        self.assertEqual(report["ready"], [sid])
        self.assertGreater(report["roles"]["voice_narrator"]["auto"], 0)
        self.task("balance", balance={"mode":"audition", "sid":sid})
        self.assertEqual(audio.read_bytes(), original)
        self.assertAlmostEqual(measure(folder / "audition.wav")[0], -18, delta=0.2)
        self.task("balance", balance={"mode":"apply"})
        self.assertEqual(audio.read_bytes(), (folder / "audition.wav").read_bytes())
        self.assertEqual(next(folder.glob("shot_001-*.wav")).read_bytes(), original)
        before = audio.stat().st_mtime_ns
        self.task("balance", balance={"mode":"apply"})
        self.assertEqual(before, audio.stat().st_mtime_ns)
        self.task("balance", balance={"mode":"apply","auto":False,"trims":{"voice_narrator":-3}})
        self.assertAlmostEqual(measure(audio)[0], report["roles"]["voice_narrator"]["lufs"]-3, delta=0.2)
        self.assertEqual(timeline.read_bytes(), timing)
        self.assertEqual(source.read_bytes(), raw)
        source.unlink()
        before = audio.read_bytes()
        self.task("balance", balance={"mode":"apply"})
        self.assertEqual(audio.read_bytes(), before)
        self.assertIn(sid, self.client.get(self.url).json()["balance"]["skipped"])

    def test_balance_multiple_roles_and_peak_limit(self):
        from voice_timeline import assemble_shot_audio, write_voice_timeline, voice_signature
        from voice_balance import measure, process
        story = self.data["story"]
        story["voice_cast"].append(dict(story["voice_cast"][0], id="voice_001",
            type="character", character_id="char_001", name="小兔"))
        first = story["shots"][0]
        line = first["voice_events"][0]
        first["voice_events"].append(dict(line, id="voice_001_002", type="dialogue",
                                           speaker_id="voice_001"))
        story["shots"].append(dict(first, id="shot_002",
                                    voice_events=[dict(line, id="voice_002_001")]))
        studio.write(self.path / "story.json", story)
        entries = {}
        for shot in story["shots"]:
            sid = shot["id"]
            events = studio.flatten_voice_events(story, {sid})
            paths = {}
            for e in events:
                path = self.path / "assets/voice_events" / (e["id"]+".wav")
                paths[e["id"]] = path
                amplitude = 26000 if e["speaker_id"] == "voice_001" else 1800
                with wave.open(str(path), "wb") as w:
                    w.setparams((1,2,24000,0,"NONE",""))
                    w.writeframes((amplitude*np.sin(np.arange(24000)*2*np.pi*440/24000)).astype("<i2").tobytes())
            entries[sid] = assemble_shot_audio(shot_id=sid, events=events, event_paths=paths,
                output_path=self.path / "assets/voice" / (sid+".wav"))
            entries[sid]["voice_signature"] = voice_signature(shot)
        write_voice_timeline(self.path / "build/voice_timeline.json", entries)
        report = process(self.path, {"mode":"apply"})
        self.assertLess(report["roles"]["voice_001"]["auto"], 0)
        self.assertGreater(report["roles"]["voice_narrator"]["auto"], 0)
        mixed = self.path / "assets/voice/shot_001.wav"
        with wave.open(str(mixed)) as wav:
            pcm = np.frombuffer(wav.readframes(wav.getnframes()), "<i2").reshape(-1,2)
        self.assertAlmostEqual(float(np.max(pcm[:48000]))/np.max(pcm[-48000:]), 1, delta=.03)
        with patch("voice_balance.measure", side_effect=AssertionError("cache miss")):
            report = process(self.path, {"mode":"apply","trims":{"voice_001":12},"peak":-6})
        self.assertEqual(report["changed"], ["shot_001"])
        self.assertEqual(report["roles"]["voice_001"]["limited"], 1)
        self.assertLessEqual(measure(mixed)[1], -6)

    def test_task_paths(self):
        shot = self.data["story"]["shots"][0]
        sid = shot["id"]
        shot["visual_mode"] = "video"
        eid = shot["voice_events"][0]["id"]
        unrelated = self.path / "build/narrator_ab2/ref.wav"
        unrelated.parent.mkdir()
        unrelated.symlink_to("../../assets/reference/voice_narrator.wav")
        targets = {
            "balance": "build/voice_balance",
            "prepare": "build/tts_manifest.csv",
            "tts-plan": f"build/tts_text/{eid}.txt",
            "tts": "build/voice_timeline.json.tmp",
            "visual-prepare": f"build/visual_tasks/{sid}.json",
            "visual-render": f"animation/shots/{sid}/render.py",
            "preview": f"build/previews/{sid}.mp4",
            "backup": f"animation/shots/{sid}/nested/file.py",
            "review": f"build/review/{sid}",
            "subtitles": self.data["config"]["subtitles"].get("output_srt", "build/subtitles.srt"),
            "validate": f"assets/voice_events/{eid}.wav",
            "render": self.data["config"].get("output", "build/final.mp4"),
        }
        self.assertEqual(set(targets), set(studio.ACTIONS) - {"tts-lab"})
        for action, relative in targets.items():
            with self.subTest(action=action):
                chosen = sid if "--all" in studio.ACTIONS[action] else None
                studio.check_task_paths(self.path, self.data, action, chosen)
                target = self.path / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.symlink_to(self.path.parent / "outside")
                try:
                    with self.assertRaises(studio.HTTPException) as caught:
                        studio.check_task_paths(self.path, self.data, action, chosen)
                    self.assertEqual(caught.exception.status_code, 400)
                    self.assertIn(relative, caught.exception.detail)
                finally:
                    target.unlink()

    def test_lab_ignores_unrelated_links_and_protects_state(self):
        lab = self.path / "build/tts_lab"
        lab.mkdir()
        (lab / "123").symlink_to(self.path.parent)
        self.assertEqual(studio.tts_lab.samples(self.path), [])
        self.assertEqual(studio.tts_lab.lab_dir(self.path, serve=True), lab)
        (lab / "build").symlink_to(self.path.parent)
        with self.assertRaises(studio.ProjectError):
            studio.tts_lab.lab_dir(self.path, serve=True)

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
