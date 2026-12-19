#!/usr/bin/env python3
"""HTTP client for the official YoVoice persistent `serve` API.

The client intentionally processes one generation at a time because YoVoice
serve documents a single active upload/generation and no server-side queue.
"""
from __future__ import annotations

import hashlib
import json
import os
import shlex
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from yovoice_auth import client_token
from common import ProjectError
from voice_events import validate_tts_control_value


class YoVoiceHTTPError(ProjectError):
    def __init__(self, message: str, status: int | None = None, code: str | None = None):
        super().__init__(message)
        self.status = status
        self.code = code


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class YoVoiceServeClient:
    def __init__(self, base_url: str, token: str, *, request_timeout_sec: float = 30.0):
        self.base_url = base_url.rstrip("/")
        self.token = token.strip()
        self.opener = urllib.request.build_opener(_NoRedirect())
        self.request_timeout_sec = max(1.0, float(request_timeout_sec))
        if not self.token:
            raise ProjectError("YoVoice serve Token 为空；请设置 token_env 指定的环境变量")
        if len(self.token) < 32:
            raise ProjectError("YoVoice serve Token 少于 32 个字符；请检查 YOVOICE_API_TOKEN")

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        binary_body: bytes | None = None,
        content_type: str | None = None,
        timeout: float | None = None,
    ) -> tuple[bytes, dict[str, str], int]:
        url = path if path.startswith("http://") or path.startswith("https://") else self.base_url + (path if path.startswith("/") else "/" + path)
        if urllib.parse.urlsplit(url)[:2] != urllib.parse.urlsplit(self.base_url)[:2]:
            raise ProjectError("拒绝将 YoVoice 凭据发送到其他服务地址")
        headers = {"Authorization": f"Bearer {self.token}"}
        body: bytes | None = None
        if json_body is not None:
            body = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        elif binary_body is not None:
            body = binary_body
            headers["Content-Type"] = content_type or "application/octet-stream"
        request = urllib.request.Request(url, data=body, headers=headers, method=method.upper())
        try:
            with self.opener.open(request, timeout=timeout or self.request_timeout_sec) as response:
                return response.read(), dict(response.headers.items()), response.status
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            try:
                payload = json.loads(raw.decode("utf-8", errors="replace"))
            except Exception:
                payload = {}
            error = payload.get("error", {}) if isinstance(payload, dict) else {}
            code = error.get("code") if isinstance(error, dict) else None
            detail = error.get("params", {}).get("detail") if isinstance(error, dict) and isinstance(error.get("params"), dict) else None
            message = detail or (error.get("message") if isinstance(error, dict) else None) or raw.decode("utf-8", errors="replace")[:1000] or str(exc)
            if exc.code in (401, 403):
                message = "YoVoice 认证失败，请用 bash yovoice/start.sh 和 bash web/start.sh 重新启动。"
            elif exc.code == 409 and code and "busy" in str(code).lower():
                message = f"YoVoice serve 当前繁忙（HTTP 409）。{message}"
            raise YoVoiceHTTPError(f"HTTP {exc.code}: {message}", exc.code, str(code) if code else None) from exc
        except urllib.error.URLError as exc:
            raise ProjectError(f"无法连接 YoVoice serve：{url}；{exc.reason}") from exc
        except TimeoutError as exc:
            raise ProjectError(f"请求 YoVoice serve 超时：{url}") from exc

    def request_json(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        body, _, _ = self._request(method, path, **kwargs)
        try:
            payload = json.loads(body.decode("utf-8-sig"))
        except json.JSONDecodeError as exc:
            raise ProjectError(f"YoVoice serve 返回的不是有效 JSON：{path}") from exc
        if not isinstance(payload, dict):
            raise ProjectError(f"YoVoice serve JSON 结构异常：{path}")
        return payload

    def get_status(self) -> dict[str, Any]:
        return self.request_json("GET", "/v1/status")

    def get_models(self) -> dict[str, Any]:
        return self.request_json("GET", "/v1/models")

    def get_openapi(self) -> dict[str, Any] | None:
        try:
            # The OpenAPI document is published by the running service. Some
            # versions may protect it; API generation remains usable without it.
            body, _, _ = self._request("GET", "/docs/openapi.json", timeout=min(self.request_timeout_sec, 10.0))
            data = json.loads(body.decode("utf-8-sig"))
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def upload_voice(self, reference_path: Path, name: str) -> dict[str, Any]:
        try:
            data = reference_path.read_bytes()
        except OSError as exc:
            raise ProjectError(f"无法读取参考音频：{reference_path}：{exc}") from exc
        if len(data) > 20 * 1024 * 1024:
            raise ProjectError("参考音频超过 YoVoice API 的 20 MB 限制")
        query = urllib.parse.urlencode({"name": name})
        return self.request_json(
            "POST", f"/v1/voices?{query}", binary_body=data,
            content_type="application/octet-stream",
        )

    def submit_job(self, request_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Submit the already validated Generation payload.

        The validated IndexTTS payload is sent unchanged to the Generation
        endpoint; model controls stay at the top level, not in modelOptions.
        """
        return self.request_json("PUT", f"/v1/jobs/{request_id}", json_body=dict(payload))

    def get_job(self, request_id: str) -> dict[str, Any]:
        return self.request_json("GET", f"/v1/jobs/{request_id}")

    def download_audio(self, job: dict[str, Any], output_path: Path) -> None:
        # API versions may expose downloadPath or audio id under slightly
        # different wrappers; prefer documented downloadPath.
        data = _find_value(job, {"downloadPath", "download_path"})
        audio_id = _find_value(job, {"audioId", "audio_id"})
        if not audio_id:
            audio_id = _find_value(job, {"id"}, skip_keys={"requestId", "request_id", "jobId", "job_id"})
        if data:
            download_path = str(data)
            if download_path.startswith("http://") or download_path.startswith("https://"):
                path = download_path
            elif download_path.startswith("/"):
                path = download_path
            else:
                path = "/" + download_path
        elif audio_id:
            path = f"/v1/audio/{urllib.parse.quote(str(audio_id), safe='')}"
        else:
            raise ProjectError(f"YoVoice 任务完成，但响应中找不到 downloadPath/audio id：{json.dumps(job, ensure_ascii=False)[:1000]}")
        body, _, _ = self._request("GET", path, timeout=max(self.request_timeout_sec, 120.0))
        if len(body) <= 44 or body[:4] != b"RIFF" or body[8:12] != b"WAVE":
            raise ProjectError("YoVoice serve 下载结果不是有效 WAV（RIFF/WAVE 校验失败）")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        temp = output_path.with_name(f".{output_path.stem}.download-{os.getpid()}.wav")
        with temp.open("xb") as stream:
            stream.write(body)
        os.replace(temp, output_path)


def _find_value(value: Any, wanted: set[str], *, skip_keys: set[str] | None = None) -> Any:
    skip = skip_keys or set()
    if isinstance(value, dict):
        for key, item in value.items():
            if key in wanted and key not in skip and item not in (None, ""):
                return item
        for key, item in value.items():
            if key not in skip:
                found = _find_value(item, wanted, skip_keys=skip)
                if found not in (None, ""):
                    return found
    elif isinstance(value, list):
        for item in value:
            found = _find_value(item, wanted, skip_keys=skip)
            if found not in (None, ""):
                return found
    return None


def _resolve_openapi_ref(openapi: dict[str, Any], ref: str) -> Any:
    """Resolve a local JSON Pointer such as #/components/requestBodies/Generation."""
    if not isinstance(ref, str) or not ref.startswith("#/"):
        return None
    node: Any = openapi
    for raw_part in ref[2:].split("/"):
        part = raw_part.replace("~1", "/").replace("~0", "~")
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def _request_body_properties(openapi: dict[str, Any] | None) -> set[str]:
    """Return top-level JSON request properties, following requestBody/schema refs."""
    if not isinstance(openapi, dict):
        return set()
    paths = openapi.get("paths", {})
    if not isinstance(paths, dict):
        return set()
    operation = paths.get("/v1/jobs/{requestId}", {})
    operation = operation.get("put", {}) if isinstance(operation, dict) else {}
    request_body = operation.get("requestBody", {}) if isinstance(operation, dict) else {}
    if not isinstance(request_body, dict):
        return set()

    # The live YoVoice OpenAPI uses a RequestBody reference:
    # requestBody: {$ref: "#/components/requestBodies/Generation"}.
    body_ref = request_body.get("$ref")
    if isinstance(body_ref, str):
        resolved_body = _resolve_openapi_ref(openapi, body_ref)
        if isinstance(resolved_body, dict):
            request_body = resolved_body

    content = request_body.get("content", {})
    if not isinstance(content, dict):
        return set()
    json_content = content.get("application/json", {})
    if not isinstance(json_content, dict):
        return set()
    schema = json_content.get("schema", {})

    visited: set[str] = set()

    def collect(node: Any) -> set[str]:
        if not isinstance(node, dict):
            return set()
        result: set[str] = set()
        ref = node.get("$ref")
        if isinstance(ref, str):
            if ref in visited:
                return result
            visited.add(ref)
            target = _resolve_openapi_ref(openapi, ref)
            if target is not None:
                result |= collect(target)
        properties = node.get("properties")
        if isinstance(properties, dict):
            result.update(str(key) for key in properties)
        for key in ("allOf", "oneOf", "anyOf"):
            children = node.get(key, [])
            if isinstance(children, list):
                for child in children:
                    result |= collect(child)
        return result

    return collect(schema)


def _normalise_job(payload: dict[str, Any]) -> dict[str, Any]:
    for key in ("job", "data", "result"):
        nested = payload.get(key)
        if isinstance(nested, dict) and ("status" in nested or "state" in nested):
            return nested
    return payload


def _fingerprint(payload: dict[str, Any]) -> str:
    """Fingerprint the full Generation request so all supported voice controls invalidate cache."""
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _load_state(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(value, dict):
            value.setdefault("voice_cache", {})
            value.setdefault("jobs", {})
            return value
    except (OSError, json.JSONDecodeError):
        pass
    return {"version": 1, "voice_cache": {}, "jobs": {}}


def _save_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp, path)


def _reference_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def build_generation_payload(
    text: str, model: str, voice_id: str, emotion_text: str,
    emotion_weight: float = 0.6, speed: float = 1.0, *, mode: str = "text", seed: int = -1,
) -> dict[str, Any]:
    """Build the minimal YoVoice Generation payload for IndexTTS 2.5."""
    if model != "index-2.5-q8":
        raise ProjectError("serve TTS 模型必须是 index-2.5-q8")
    if not text.strip():
        raise ProjectError("TTS 正文不能为空")
    if not voice_id.strip():
        raise ProjectError("IndexTTS serve 请求缺少 voiceId")
    validate_tts_control_value(mode, "mode")
    validate_tts_control_value(seed, "seed")
    if mode == "text" and not emotion_text.strip():
        raise ProjectError("IndexTTS serve 请求缺少 emotionText")
    emotion_weight = validate_tts_control_value(
        emotion_weight, "emotion_weight", "emotionStrength"
    )
    speed = validate_tts_control_value(speed, "speed", "speed")
    return {
        "text": text,
        "modelId": model,
        "voiceId": voice_id,
        "mode": mode,
        **({"emotionText": emotion_text} if mode == "text" else {}),
        **({"seed": seed} if seed != -1 else {}),
        "emotionStrength": emotion_weight,
        "speed": speed,
    }


def generate_with_serve(
    *,
    project_dir: Path,
    shot: dict[str, Any],
    text_path: Path,
    final_wav: Path,
    tts_cfg: dict[str, Any],
    serve_cfg: dict[str, Any],
    force: bool = False,
    dry_run: bool = False,
    verbose: bool = False,
) -> tuple[str, float]:
    """Generate one IndexTTS 2.5 event through a persistent YoVoice service."""
    total_started = time.time()
    base_url = str(serve_cfg.get("base_url", "http://127.0.0.1:8080")).rstrip("/")
    token_env = str(serve_cfg.get("token_env", "YOVOICE_API_TOKEN"))
    if dry_run and not verbose:
        return f"serve {base_url}", 0.0

    if not dry_run:
        client = YoVoiceServeClient(
            base_url, client_token(base_url, token_env),
            request_timeout_sec=float(serve_cfg.get("request_timeout_sec", 30)),
        )
    event_id = str(shot["id"])
    text = text_path.read_text(encoding="utf-8-sig").strip()
    model = str(tts_cfg.get("model", "")).strip()
    emotion_text = str(tts_cfg.get("emotion_text", "")).strip()
    emotion_weight = validate_tts_control_value(tts_cfg.get("emotion_weight", 0.6), "emotion_weight", "emotionStrength")
    speed = validate_tts_control_value(tts_cfg.get("speed", 1.0), "speed", "speed")
    if model != "index-2.5-q8":
        raise ProjectError("serve TTS 模型必须是 index-2.5-q8")
    if not text:
        raise ProjectError(f"旁白 TXT 为空：{text_path}")
    mode = validate_tts_control_value(tts_cfg.get("mode", "text"), "mode")
    seed = validate_tts_control_value(tts_cfg.get("seed", -1), "seed")
    if mode == "text" and not emotion_text:
        raise ProjectError(f"语音事件 {event_id} 缺少 emotion_text")

    reference_value = tts_cfg.get("reference")
    reference_path = Path(str(reference_value)).expanduser() if reference_value else None
    if reference_path and not reference_path.is_absolute():
        reference_path = (project_dir / reference_path).resolve()

    # A pre-registered voice ID can be supplied per speaker. Otherwise upload
    # the speaker's fixed reference audio once and cache the returned voiceId.
    raw_voice_id = tts_cfg.get("voice_id") or serve_cfg.get("voice_id")
    voice_id = str(raw_voice_id).strip() if raw_voice_id else ""
    if not voice_id:
        if reference_path is None:
            raise ProjectError(
                f"serve 模式需要为声音角色配置 reference 或预先登记的 voice_id：{tts_cfg.get('speaker_id', '')}"
            )
        if not reference_path.is_file():
            raise ProjectError(f"参考音频不存在：{reference_path}")

    state_path = project_dir / "build" / "yovoice_serve_state.json"
    state = _load_state(state_path)
    if not voice_id:
        cache_key = hashlib.sha256(
            (
                base_url + "|" + str(reference_path.resolve()) + "|" +
                _reference_sha256(reference_path)
            ).encode("utf-8")
        ).hexdigest()
        cache = state.get("voice_cache", {}).get(cache_key, {})
        if isinstance(cache, dict):
            voice_id = str(cache.get("voice_id", "")).strip()

        if not voice_id and not dry_run:
            name = str(serve_cfg.get("reference_voice_name", "story-voice"))
            queue_wait = float(serve_cfg.get("queue_wait_timeout_sec", 1800))
            queue_start = time.time()
            while True:
                try:
                    voice_payload = client.upload_voice(reference_path, name)
                    break
                except YoVoiceHTTPError as exc:
                    if (
                        exc.status == 409 and exc.code and "busy" in exc.code.lower()
                        and time.time() - queue_start < queue_wait
                    ):
                        time.sleep(float(serve_cfg.get("busy_retry_interval_sec", 3)))
                        continue
                    raise

            voice_id = str(
                _find_value(voice_payload, {"id", "voiceId", "voice_id"}) or ""
            ).strip()
            if not voice_id:
                raise ProjectError(
                    "YoVoice 上传参考音频成功，但返回中没有 voice id：" +
                    json.dumps(voice_payload, ensure_ascii=False)[:1000]
                )
            state.setdefault("voice_cache", {})[cache_key] = {
                "voice_id": voice_id,
                "name": name,
            }
            _save_state(state_path, state)

    def show_request(request_id: str, body: dict[str, Any]) -> None:
        details = (
            f"[{event_id}] PUT {base_url}/v1/jobs/{request_id}\n"
            f"reference={reference_path} output={final_wav}\n"
            + json.dumps(body, ensure_ascii=False, indent=2)
        )
        # Keep a pasted preview harmless in interactive zsh, even without interactive_comments.
        print(f": {shlex.quote(details)}" if dry_run else details, file=sys.stderr)


    if dry_run:
        preview = build_generation_payload(
            text, model, voice_id or "<上传参考音频后获取>", emotion_text, emotion_weight, speed, mode=mode, seed=seed
        )
        show_request("{request_id}", preview)
        return f"serve {base_url}", 0.0

    props = _request_body_properties(client.get_openapi())
    payload = build_generation_payload(
        text, model, voice_id, emotion_text, emotion_weight, speed, mode=mode, seed=seed
    )
    required_fields = set(payload)
    if props:
        missing_fields = sorted(required_fields - props)
        if missing_fields:
            raise ProjectError(
                "当前 YoVoice Generation Schema 缺少 IndexTTS 2.5 必需字段：" +
                ", ".join(missing_fields)
            )

    fingerprint = _fingerprint(payload)
    jobs = state.setdefault("jobs", {})
    previous = jobs.get(event_id, {}) if isinstance(jobs, dict) else {}
    if (
        not force and isinstance(previous, dict)
        and previous.get("fingerprint") == fingerprint
        and previous.get("request_id")
    ):
        request_id = str(previous["request_id"])
    else:
        request_id = uuid.uuid4().hex
        jobs[event_id] = {
            "fingerprint": fingerprint,
            "request_id": request_id,
            "status": "submitting",
        }
        _save_state(state_path, state)

    # Resume the same request after interruption; terminal failures get a new ID.
    try:
        job = _normalise_job(client.get_job(request_id))
        status = str(job.get("status", job.get("state", ""))).lower()
    except YoVoiceHTTPError as exc:
        if exc.status != 404:
            raise
        status, job = "", {}

    if status in ("failed", "cancelled", "timed_out"):
        request_id = uuid.uuid4().hex
        jobs[event_id] = {
            "fingerprint": fingerprint,
            "request_id": request_id,
            "status": "submitting",
        }
        _save_state(state_path, state)
        status, job = "", {}

    if verbose:
        if status in ("running", "completed"):
            print(f"[{event_id}] 复用任务 {request_id} ({status})", file=sys.stderr)
        else:
            show_request(request_id, payload)
    if status not in ("running", "completed"):
        queue_wait = float(serve_cfg.get("queue_wait_timeout_sec", 1800))
        queue_start = time.time()
        while True:
            try:
                job = _normalise_job(client.submit_job(request_id, payload))
                status = str(job.get("status", job.get("state", "running"))).lower()
                break
            except YoVoiceHTTPError as exc:
                if (
                    exc.status == 409 and exc.code and "busy" in exc.code.lower()
                    and time.time() - queue_start < queue_wait
                ):
                    time.sleep(float(serve_cfg.get("busy_retry_interval_sec", 3)))
                    continue
                raise

    generation_timeout = float(serve_cfg.get("generation_timeout_sec", 1800))
    poll_interval = max(1.0, float(serve_cfg.get("poll_interval_sec", 3)))
    generation_started = time.time()
    while status in ("running", "submitting", "queued"):
        if time.time() - generation_started > generation_timeout:
            raise ProjectError(
                f"YoVoice serve 生成超时（>{generation_timeout:.0f}s），requestId={request_id}；"
                "任务可能仍在服务端运行，可再次执行同一事件恢复查询"
            )
        time.sleep(poll_interval)
        job = _normalise_job(client.get_job(request_id))
        status = str(job.get("status", job.get("state", ""))).lower()
        jobs[event_id] = {
            "fingerprint": fingerprint,
            "request_id": request_id,
            "status": status,
        }
        _save_state(state_path, state)

    if status != "completed":
        err = _find_value(job, {"error", "message", "detail"})
        raise ProjectError(
            f"YoVoice serve 任务失败：status={status or 'unknown'}，"
            f"{err or json.dumps(job, ensure_ascii=False)[:1000]}"
        )

    temp_path = final_wav.with_name(f".{final_wav.stem}.serve-{os.getpid()}.wav")
    temp_path.unlink(missing_ok=True)
    client.download_audio(job, temp_path)
    final_wav.parent.mkdir(parents=True, exist_ok=True)
    os.replace(temp_path, final_wav)
    jobs[event_id] = {
        "fingerprint": fingerprint,
        "request_id": request_id,
        "status": "completed",
    }
    _save_state(state_path, state)
    return request_id, time.time() - total_started
