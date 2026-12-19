from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from yovoice_serve_client import build_generation_payload, generate_with_serve


def make_wav(path: Path) -> bytes:
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(24000)
        out.writeframes(b"\x00\x00" * 2400)
    return path.read_bytes()


class FakeYoVoiceHandler(BaseHTTPRequestHandler):
    server_version = "FakeYoVoice/1.0"

    def log_message(self, *_args):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self):
        return self.headers.get("Authorization") == "Bearer " + self.server.token

    def do_GET(self):
        path = urlparse(self.path).path
        if not self._authorized():
            self._json({"error": {"code": "unauthorized"}}, 401)
            return
        if path == "/docs/openapi.json":
            props = {
                "text": {}, "modelId": {}, "voiceId": {},
                "mode": {}, "emotionText": {}, "emotionStrength": {}, "speed": {},
                "referenceText": {}, "modelOptions": {}, "seed": {},
            }
            self._json({
                "paths": {
                    "/v1/jobs/{requestId}": {
                        "put": {
                            "requestBody": {
                                "content": {
                                    "application/json": {
                                        "schema": {"type": "object", "properties": props}
                                    }
                                }
                            }
                        }
                    }
                }
            })
        elif path == "/v1/status":
            self._json({"engine": "ready", "activity": "idle"})
        elif path == "/v1/models":
            self._json({"models": [{"id": "index-2.5-q8"}]})
        elif path.startswith("/v1/jobs/"):
            rid = path.rsplit("/", 1)[-1]
            job = self.server.jobs.get(rid)
            if job is None:
                self._json({"error": {"code": "not_found"}}, 404)
            else:
                self._json(job)
        elif path == "/v1/audio/audio-test":
            body = self.server.wav_bytes
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self._json({"error": {"code": "not_found"}}, 404)

    def do_POST(self):
        path = urlparse(self.path).path
        if not self._authorized():
            self._json({"error": {"code": "unauthorized"}}, 401)
            return
        size = int(self.headers.get("Content-Length", "0"))
        self.rfile.read(size)
        if path == "/v1/voices":
            self.server.voice_uploads += 1
            self._json({"id": f"voice-test-{self.server.voice_uploads}"})
        else:
            self._json({"error": {"code": "not_found"}}, 404)

    def do_PUT(self):
        path = urlparse(self.path).path
        if not self._authorized():
            self._json({"error": {"code": "unauthorized"}}, 401)
            return
        size = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(size).decode())
        rid = path.rsplit("/", 1)[-1]
        self.server.requests.append(payload)
        job = {"status": "completed", "downloadPath": "/v1/audio/audio-test"}
        self.server.jobs[rid] = job
        self._json(job)


class YoVoiceServeClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeYoVoiceHandler)
        cls.server.token = "x" * 64
        cls.server.jobs = {}
        cls.server.requests = []
        cls.server.voice_uploads = 0
        cls.tmp = tempfile.TemporaryDirectory()
        wav = Path(cls.tmp.name) / "mock.wav"
        cls.server.wav_bytes = make_wav(wav)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)
        cls.tmp.cleanup()

    def setUp(self):
        self.work = Path(tempfile.mkdtemp())
        self.project = self.work / "project"
        (self.project / "build").mkdir(parents=True)
        (self.project / "assets" / "reference").mkdir(parents=True)
        (self.project / "build" / "tts_text").mkdir(parents=True)
        (self.project / "assets" / "voice_events").mkdir(parents=True)
        self.reference = self.project / "assets" / "reference" / "reference.wav"
        self.reference.write_bytes(self.server.wav_bytes)
        os.environ["TEST_YOVOICE_TOKEN"] = self.server.token
        self.server.jobs.clear()
        self.server.requests.clear()
        self.server.voice_uploads = 0

    def tearDown(self):
        shutil.rmtree(self.work, ignore_errors=True)
        os.environ.pop("TEST_YOVOICE_TOKEN", None)

    def _generate(
        self, event_id="voice_001", emotion_text="自然、平静。",
        emotion_weight=0.6, speed=1.0, reference=None, voice_id=None, force=False, mode="text", seed=-1,
    ):
        text_path = self.project / "build" / "tts_text" / f"{event_id}.txt"
        text_path.write_text("你好，欢迎来到森林。", encoding="utf-8")
        output = self.project / "assets" / "voice_events" / f"{event_id}.wav"
        return generate_with_serve(
            project_dir=self.project,
            shot={"id": event_id},
            text_path=text_path,
            final_wav=output,
            tts_cfg={
                "model": "index-2.5-q8",
                "reference": str(reference or self.reference),
                "voice_id": voice_id or "",
                "emotion_text": emotion_text,
                "mode": mode, "seed": seed,
                "emotion_weight": emotion_weight,
                "speed": speed,
            },
            serve_cfg={
                "base_url": self.base_url,
                "token_env": "TEST_YOVOICE_TOKEN",
                "reference_voice_name": event_id.split("_")[0],
                "poll_interval_sec": 1,
            },
            force=force,
        ), output

    def test_speaker_omits_text_and_seed_changes_request(self):
        self._generate(mode="speaker", seed=0, emotion_text="")
        self._generate(mode="speaker", seed=2026, emotion_text="")
        self._generate(mode="text", seed=2026)
        a, b, c = self.server.requests
        self.assertEqual((a["mode"], a["seed"], b["seed"]), ("speaker", 0, 2026))
        self.assertNotIn("emotionText", a)
        self.assertEqual((c["mode"], c["seed"]), ("text", 2026))
        self.assertIn("emotionText", c)

    def test_payload_contains_only_index_tts_emotion_fields(self):
        payload = build_generation_payload(
            "你好。", "index-2.5-q8", "voice-123", "温柔、平静。", 0.72, 1.15
        )
        self.assertEqual(
            payload,
            {
                "text": "你好。",
                "modelId": "index-2.5-q8",
                "voiceId": "voice-123",
                "mode": "text",
                "emotionText": "温柔、平静。",
                "emotionStrength": 0.72,
                "speed": 1.15,
            },
        )
        for forbidden in ("referenceText", "modelOptions", "voiceDescription", "language"):
            self.assertNotIn(forbidden, payload)

    def test_reference_upload_is_cached_and_emotion_is_per_event(self):
        (_, wav1) = self._generate("voice_001", "兴奋、开心，语调上扬。")
        (_, wav2) = self._generate("voice_002", "紧张、害怕，语速稍快。")
        self.assertTrue(wav1.is_file() and wav2.is_file())
        self.assertEqual(self.server.voice_uploads, 1)
        self.assertEqual(self.server.requests[0]["voiceId"], "voice-test-1")
        self.assertEqual(self.server.requests[1]["voiceId"], "voice-test-1")
        self.assertEqual(self.server.requests[0]["emotionText"], "兴奋、开心，语调上扬。")
        self.assertEqual(self.server.requests[1]["emotionText"], "紧张、害怕，语速稍快。")
        self.assertEqual(self.server.requests[0]["emotionStrength"], 0.6)
        self.assertEqual(self.server.requests[0]["speed"], 1.0)
        self.assertEqual(self.server.requests[1]["emotionStrength"], 0.6)
        self.assertEqual(self.server.requests[1]["speed"], 1.0)
        self.assertTrue(all(x["mode"] == "text" for x in self.server.requests))
        self.assertTrue(all(x["modelId"] == "index-2.5-q8" for x in self.server.requests))
        expected = {"text", "modelId", "voiceId", "mode", "emotionText", "emotionStrength", "speed"}
        self.assertTrue(all(set(x) == expected for x in self.server.requests))

    def test_two_reference_voices_switch_without_restarting_serve(self):
        second_reference = self.project / "assets" / "reference" / "second.wav"
        second_reference.write_bytes(self.server.wav_bytes + b"voice-two")
        (_, wav1) = self._generate("brother_001", "坚定、沉着。", reference=self.reference)
        (_, wav2) = self._generate("younger_001", "害怕、紧张。", reference=second_reference)
        self.assertTrue(wav1.is_file() and wav2.is_file())
        self.assertEqual(self.server.voice_uploads, 2)
        self.assertEqual(self.server.requests[0]["voiceId"], "voice-test-1")
        self.assertEqual(self.server.requests[1]["voiceId"], "voice-test-2")

    def test_preconfigured_voice_id_does_not_require_local_reference(self):
        text_path = self.project / "build" / "tts_text" / "preconfigured.txt"
        text_path.write_text("我已经准备好了。", encoding="utf-8")
        output = self.project / "assets" / "voice_events" / "preconfigured.wav"
        generate_with_serve(
            project_dir=self.project,
            shot={"id": "preconfigured"},
            text_path=text_path,
            final_wav=output,
            tts_cfg={
                "model": "index-2.5-q8",
                "voice_id": "registered-voice",
                "emotion_text": "自然、平静。",
            },
            serve_cfg={
                "base_url": self.base_url,
                "token_env": "TEST_YOVOICE_TOKEN",
                "poll_interval_sec": 1,
            },
        )
        self.assertTrue(output.is_file())
        self.assertEqual(self.server.voice_uploads, 0)
        self.assertEqual(self.server.requests[0]["voiceId"], "registered-voice")

    def test_force_uses_new_request_id(self):
        first, _ = self._generate("force_event", "自然、平静。")
        second, _ = self._generate("force_event", "自然、平静。", force=True)
        self.assertNotEqual(first[0], second[0])

    def test_emotion_change_uses_new_request_id_for_same_event(self):
        first, _ = self._generate("emotion_event", "平静、自然。", emotion_weight=0.6, speed=1.0)
        second, _ = self._generate(
            "emotion_event", "愤怒、语气强烈。", emotion_weight=0.85, speed=1.18
        )
        self.assertNotEqual(first[0], second[0])
        self.assertEqual(len(self.server.requests), 2)
        self.assertNotEqual(
            self.server.requests[0]["emotionText"],
            self.server.requests[1]["emotionText"],
        )
        self.assertEqual(self.server.requests[1]["emotionStrength"], 0.85)
        self.assertEqual(self.server.requests[1]["speed"], 1.18)

    def test_generate_tts_dispatches_to_serve_backend(self):
        story = {
            "voice_cast": [{"id": "voice_narrator", "type": "narrator", "name": "旁白"}],
            "shots": [{"id": "shot_001", "voice_events": [{
                "id": "voice_001_001", "type": "narration", "speaker_id": "voice_narrator",
                "text": "你好，欢迎来到森林。", "emotion_text": "自然、平静，亲切地欢迎来访的朋友",
            }]}],
        }
        (self.project / "story.json").write_text(
            json.dumps(story, ensure_ascii=False), encoding="utf-8"
        )
        config = {
            "tts": {
                "backend": "serve",
                "model": "index-2.5-q8",
                "voices": {
                    "voice_narrator": {
                        "reference": "assets/reference/reference.wav"
                    }
                },
                "text_dir": "build/tts_text",
                "event_output_dir": "assets/voice_events",
                "output_dir": "assets/voice",
                "serve": {
                    "base_url": self.base_url,
                    "token_env": "TEST_YOVOICE_TOKEN",
                    "poll_interval_sec": 1,
                },
            }
        }
        (self.project / "render_config.json").write_text(
            json.dumps(config, ensure_ascii=False), encoding="utf-8"
        )
        fake_bin = self.work / "fake-bin"
        fake_bin.mkdir()
        fake_ffmpeg = fake_bin / "ffmpeg"
        fake_ffmpeg.write_text(
            "#!/usr/bin/env python3\n"
            "import sys, wave\n"
            "with wave.open(sys.argv[-1], 'wb') as out:\n"
            " out.setnchannels(2); out.setsampwidth(2); out.setframerate(48000)\n"
            " out.writeframes(b'\\x00\\x00\\x00\\x00' * 4800)\n",
            encoding="utf-8",
        )
        fake_ffprobe = fake_bin / "ffprobe"
        fake_ffprobe.write_text("#!/usr/bin/env python3\nprint('0.1')\n", encoding="utf-8")
        fake_ffmpeg.chmod(0o755)
        fake_ffprobe.chmod(0o755)

        script = ROOT / "scripts" / "generate_tts.py"
        result = subprocess.run(
            [sys.executable, str(script), str(self.project), "--shot", "shot_001"],
            cwd=str(ROOT), text=True, capture_output=True, timeout=30,
            env={
                **os.environ,
                "PATH": str(fake_bin) + os.pathsep + os.environ.get("PATH", ""),
                "TEST_YOVOICE_TOKEN": self.server.token,
            },
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(
            (self.project / "assets" / "voice_events" / "voice_001_001.wav").is_file()
        )
        self.assertTrue((self.project / "assets" / "voice" / "shot_001.wav").is_file())
        self.assertEqual(self.server.requests[0]["mode"], "text")
        self.assertEqual(self.server.requests[0]["emotionText"], story["shots"][0]["voice_events"][0]["emotion_text"])
        self.assertEqual(self.server.requests[0]["emotionStrength"], 0.6)
        self.assertEqual(self.server.requests[0]["speed"], 1.0)


if __name__ == "__main__":
    unittest.main()
