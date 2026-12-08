from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from yovoice_serve_client import generate_with_serve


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

    def do_GET(self):
        path = urlparse(self.path).path
        if self.headers.get("Authorization") != "Bearer " + self.server.token:
            self._json({"error": {"code": "unauthorized"}}, 401)
            return
        if path == "/docs/openapi.json":
            self._json({"paths": {"/v1/jobs/{requestId}": {"put": {"requestBody": {"content": {"application/json": {"schema": {"type": "object", "properties": {"requestId": {}, "text": {}, "modelId": {}, "voiceId": {}, "referenceText": {}, "modelOptions": {}}}}}}}}}})
        elif path == "/v1/status":
            self._json({"engine": "ready", "activity": "idle"})
        elif path == "/v1/models":
            self._json({"models": [{"id": "cosyvoice3-0.5b-q8", "generationOptions": [{"name": "speed"}]}]})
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
        if self.headers.get("Authorization") != "Bearer " + self.server.token:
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
        if self.headers.get("Authorization") != "Bearer " + self.server.token:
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
        tmp = tempfile.TemporaryDirectory()
        cls.tmp = tmp
        wav = Path(tmp.name) / "mock.wav"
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
        (self.project / "assets" / "voice").mkdir(parents=True)
        self.reference = self.project / "assets" / "reference" / "reference.wav"
        self.reference.write_bytes(self.server.wav_bytes)
        os.environ["TEST_YOVOICE_TOKEN"] = self.server.token
        self.server.jobs.clear()
        self.server.requests.clear()
        self.server.voice_uploads = 0

    def tearDown(self):
        import shutil
        shutil.rmtree(self.work, ignore_errors=True)
        os.environ.pop("TEST_YOVOICE_TOKEN", None)

    def _run_shot(self, shot_id="shot_001", force=False):
        text_path = self.project / "build" / "tts_text" / f"{shot_id}.txt"
        text_path.write_text("你好，欢迎来到森林。", encoding="utf-8")
        final_wav = self.project / "assets" / "voice" / f"{shot_id}.wav"
        req, elapsed = generate_with_serve(
            project_dir=self.project,
            shot={"id": shot_id},
            text_path=text_path,
            final_wav=final_wav,
            tts_cfg={
                "model": "cosyvoice3-0.5b-q8",
                "reference": "assets/reference/reference.wav",
                "reference_text": "这是参考音频文本。",
                "options": {"speed": 1.0},
            },
            serve_cfg={
                "base_url": self.base_url,
                "token_env": "TEST_YOVOICE_TOKEN",
                "model_options_key": "cosyvoice3",
                "reference_text_field": "auto",
                "poll_interval_sec": 1,
            },
            force=force,
        )
        return req, final_wav

    def test_upload_reference_once_and_send_transcript_and_options(self):
        _, wav1 = self._run_shot("shot_001")
        _, wav2 = self._run_shot("shot_002")
        self.assertTrue(wav1.is_file() and wav2.is_file())
        self.assertEqual(self.server.voice_uploads, 1)
        self.assertEqual(self.server.requests[0]["voiceId"], "voice-test-1")
        self.assertEqual(self.server.requests[0]["referenceText"], "这是参考音频文本。")
        self.assertEqual(self.server.requests[0]["modelOptions"], {"cosyvoice3": {"speed": 1.0}})

    def test_force_uses_new_request_id(self):
        first, _ = self._run_shot("shot_001")
        second, _ = self._run_shot("shot_001", force=True)
        self.assertNotEqual(first, second)

    def test_generate_tts_cli_dispatches_to_serve_backend(self):
        story = {"shots": [{"id": "shot_001", "narration": "你好，欢迎来到森林。"}]}
        (self.project / "story.json").write_text(json.dumps(story, ensure_ascii=False), encoding="utf-8")
        config = {
            "tts": {
                "backend": "serve",
                "model": "cosyvoice3-0.5b-q8",
                "reference": "assets/reference/reference.wav",
                "reference_text": "这是参考音频文本。",
                "options": {"speed": 1.0},
                "text_dir": "build/tts_text",
                "output_dir": "assets/voice",
                "serve": {
                    "base_url": self.base_url,
                    "token_env": "TEST_YOVOICE_TOKEN",
                    "model_options_key": "cosyvoice3",
                    "reference_text_field": "auto",
                    "poll_interval_sec": 1,
                },
            }
        }
        (self.project / "render_config.json").write_text(json.dumps(config), encoding="utf-8")
        (self.project / "build" / "tts_text" / "shot_001.txt").write_text("你好，欢迎来到森林。", encoding="utf-8")
        fake_bin = self.work / "fake-bin"
        fake_bin.mkdir()
        fake_ffmpeg = fake_bin / "ffmpeg"
        fake_ffmpeg.write_text(
            "#!/usr/bin/env python3\\n"
            "import sys, wave\\n"
            "with wave.open(sys.argv[-1], 'wb') as out:\\n"
            " out.setnchannels(2); out.setsampwidth(2); out.setframerate(48000)\\n"
            " out.writeframes(b'\\\\x00\\\\x00\\\\x00\\\\x00' * 4800)\\n",
            encoding="utf-8",
        )
        fake_ffprobe = fake_bin / "ffprobe"
        fake_ffprobe.write_text("#!/usr/bin/env python3\\nprint('0.1')\\n", encoding="utf-8")
        fake_ffmpeg.chmod(0o755)
        fake_ffprobe.chmod(0o755)

        script = Path(__file__).resolve().parents[1] / "scripts" / "generate_tts.py"
        result = subprocess.run(
            [sys.executable, str(script), str(self.project), "--shot", "shot_001"],
            cwd=str(script.parents[1]), text=True, capture_output=True, timeout=30,
            env={
                **os.environ,
                "PATH": str(fake_bin) + os.pathsep + os.environ.get("PATH", ""),
                "TEST_YOVOICE_TOKEN": self.server.token,
            },
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((self.project / "assets" / "voice_events" / "shot_001_narration.wav").is_file())
        self.assertTrue((self.project / "assets" / "voice" / "shot_001.wav").is_file())

    def test_two_reference_voices_switch_without_restarting_the_serve_client(self):
        second_reference = self.project / "assets" / "reference" / "second.wav"
        second_reference.write_bytes(self.server.wav_bytes + b"voice-two")
        outputs = []
        for event_id, speaker, reference, reference_text, text in [
            ("voice_brother_001", "brother", self.reference, "哥哥参考原文", "小心一点！"),
            ("voice_younger_001", "younger", second_reference, "弟弟参考原文", "等等我！"),
        ]:
            text_path = self.project / "build" / "tts_text" / f"{event_id}.txt"
            text_path.write_text(text, encoding="utf-8")
            output = self.project / "assets" / "voice" / f"{event_id}.wav"
            generate_with_serve(
                project_dir=self.project,
                shot={"id": event_id},
                text_path=text_path,
                final_wav=output,
                tts_cfg={
                    "model": "cosyvoice3-0.5b-q8",
                    "reference": str(reference),
                    "reference_text": reference_text,
                    "options": {"speed": 1.0},
                },
                serve_cfg={
                    "base_url": self.base_url,
                    "token_env": "TEST_YOVOICE_TOKEN",
                    "model_options_key": "cosyvoice3",
                    "reference_voice_name": speaker,
                    "poll_interval_sec": 1,
                },
            )
            outputs.append(output)

        self.assertTrue(all(path.is_file() for path in outputs))
        self.assertEqual(self.server.voice_uploads, 2)
        self.assertEqual(self.server.requests[0]["voiceId"], "voice-test-1")
        self.assertEqual(self.server.requests[1]["voiceId"], "voice-test-2")
        self.assertEqual(self.server.requests[0]["referenceText"], "哥哥参考原文")
        self.assertEqual(self.server.requests[1]["referenceText"], "弟弟参考原文")
        self.assertEqual(self.server.requests[0]["modelId"], self.server.requests[1]["modelId"])

    def test_preconfigured_serve_voice_id_does_not_require_local_reference_file(self):
        text_path = self.project / "build" / "tts_text" / "voice_preconfigured.txt"
        text_path.write_text("我已经准备好了。", encoding="utf-8")
        output = self.project / "assets" / "voice" / "voice_preconfigured.wav"
        generate_with_serve(
            project_dir=self.project,
            shot={"id": "voice_preconfigured"},
            text_path=text_path,
            final_wav=output,
            tts_cfg={
                "model": "cosyvoice3-0.5b-q8",
                "reference_text": "服务端已登记音色的参考原文",
            },
            serve_cfg={
                "base_url": self.base_url,
                "token_env": "TEST_YOVOICE_TOKEN",
                "voice_id": "preconfigured-voice-id",
                "model_options_key": "cosyvoice3",
                "poll_interval_sec": 1,
            },
        )
        self.assertTrue(output.is_file())
        self.assertEqual(self.server.voice_uploads, 0)
        self.assertEqual(self.server.requests[0]["voiceId"], "preconfigured-voice-id")
        self.assertEqual(self.server.requests[0]["referenceText"], "服务端已登记音色的参考原文")

    def test_cosyvoice3_reference_text_wins_over_voice_description(self):
        text_path = self.project / "build" / "tts_text" / "voice_style_conflict.txt"
        text_path.write_text("轻轻地说话。", encoding="utf-8")
        output = self.project / "assets" / "voice" / "voice_style_conflict.wav"
        generate_with_serve(
            project_dir=self.project,
            shot={"id": "voice_style_conflict"},
            text_path=text_path,
            final_wav=output,
            tts_cfg={
                "model": "cosyvoice3-0.5b-q8",
                "reference": "assets/reference/reference.wav",
                "reference_text": "这是参考音频文本。",
                "voice_description": "温柔、轻声、带有疑问语气",
            },
            serve_cfg={
                "base_url": self.base_url,
                "token_env": "TEST_YOVOICE_TOKEN",
                "model_options_key": "cosyvoice3",
                "poll_interval_sec": 1,
            },
        )
        self.assertTrue(output.is_file())
        request = self.server.requests[0]
        self.assertEqual(request["referenceText"], "这是参考音频文本。")
        self.assertNotIn("voiceDescription", request)
        self.assertNotIn("voice_description", request)
        self.assertNotIn("instruction", request)


if __name__ == "__main__":
    unittest.main()
