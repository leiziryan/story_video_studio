#!/usr/bin/env python3
"""HTTP client for the official YoVoice persistent `serve` API.

The client intentionally processes one generation at a time because YoVoice
serve documents a single active upload/generation and no server-side queue.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from common import ProjectError


class YoVoiceHTTPError(ProjectError):
    def __init__(self, message: str, status: int | None = None, code: str | None = None):
        super().__init__(message)
        self.status = status
        self.code = code


class YoVoiceServeClient:
    def __init__(self, base_url: str, token: str, *, request_timeout_sec: float = 30.0):
        self.base_url = base_url.rstrip("/")
        self.token = token.strip()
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
            with urllib.request.urlopen(request, timeout=timeout or self.request_timeout_sec) as response:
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
                message = f"YoVoice serve 认证失败（HTTP {exc.code}），检查 Token 环境变量。{message}"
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

        CosyVoice3's reference transcript is the top-level `referenceText`
        Generation field. It must not be added to modelOptions, which is only
        for advanced options supported by a model family.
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
        temp.write_bytes(body)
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


def _fingerprint(text: str, model: str, voice_id: str, options: dict[str, Any], reference_text: str) -> str:
    raw = json.dumps({"text": text, "model": model, "voice": voice_id, "options": options, "reference_text": reference_text}, ensure_ascii=False, sort_keys=True)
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
) -> tuple[str, float]:
    """Generate one WAV through a persistent YoVoice HTTP service."""
    total_started = time.time()
    base_url = str(serve_cfg.get("base_url", "http://127.0.0.1:8080")).rstrip("/")
    token_env = str(serve_cfg.get("token_env", "YOVOICE_API_TOKEN"))
    token = os.environ.get(token_env, "")
    if dry_run:
        return f"serve {base_url} (token from {token_env})", 0.0
    client = YoVoiceServeClient(
        base_url, token,
        request_timeout_sec=float(serve_cfg.get("request_timeout_sec", 30)),
    )
    shot_id = str(shot["id"])
    text = text_path.read_text(encoding="utf-8-sig").strip()
    if not text:
        raise ProjectError(f"旁白 TXT 为空：{text_path}")

    model = str(tts_cfg.get("model", "")).strip()
    if not model:
        raise ProjectError("tts.model 未配置")
    options = tts_cfg.get("options", {})
    by_shot = tts_cfg.get("by_shot", {})
    shot_cfg = by_shot.get(shot_id, {}) if isinstance(by_shot, dict) else {}
    shot_cfg = shot_cfg if isinstance(shot_cfg, dict) else {}
    shot_options = shot_cfg.get("options", {}) if isinstance(shot_cfg.get("options", {}), dict) else {}
    merged_options = {**(options if isinstance(options, dict) else {}), **shot_options}
    # `by_shot` may override model and reference settings too.
    model = str(shot_cfg.get("model", model)).strip()
    reference_value = shot_cfg.get("reference", tts_cfg.get("reference"))
    reference_path = Path(str(reference_value)).expanduser() if reference_value else None
    if reference_path and not reference_path.is_absolute():
        reference_path = (project_dir / reference_path).resolve()
    if model.startswith("cosyvoice3") and (not reference_path or not reference_path.is_file()):
        raise ProjectError(f"CosyVoice3 需要有效的参考音频，分镜 {shot_id}：{reference_path}")
    if reference_path and not reference_path.is_file():
        raise ProjectError(f"参考音频不存在：{reference_path}")

    reference_text = str(shot_cfg.get("reference_text", tts_cfg.get("reference_text", ""))).strip()
    name = str(serve_cfg.get("reference_voice_name", f"story-narrator-{project_dir.name}"))
    cache_key = ""
    # JSON null becomes Python None. Never stringify it: str(None) == "None"
    # is truthy and would be sent as a fake voiceId, skipping reference upload.
    raw_voice_id = shot_cfg.get("voice_id")
    if raw_voice_id is None:
        raw_voice_id = serve_cfg.get("voice_id")
    voice_id = "" if raw_voice_id is None else str(raw_voice_id).strip()
    if voice_id.lower() in {"", "none", "null", "undefined"}:
        voice_id = ""
    state_path = project_dir / "build" / "yovoice_serve_state.json"
    state = _load_state(state_path)
    if not voice_id:
        if reference_path is None:
            raise ProjectError("serve 模式需要配置 tts.reference 或 tts.serve.voice_id")
        cache_key = hashlib.sha256((base_url + "|" + str(reference_path.resolve()) + "|" + _reference_sha256(reference_path)).encode("utf-8")).hexdigest()
        cache = state.get("voice_cache", {}).get(cache_key, {})
        if isinstance(cache, dict):
            voice_id = str(cache.get("voice_id", "")).strip()
        if not voice_id:
            queue_wait = float(serve_cfg.get("queue_wait_timeout_sec", 1800))
            queue_start = time.time()
            while True:
                try:
                    voice_payload = client.upload_voice(reference_path, name)
                    break
                except YoVoiceHTTPError as exc:
                    if exc.status == 409 and exc.code and "busy" in exc.code.lower() and time.time() - queue_start < queue_wait:
                        time.sleep(float(serve_cfg.get("busy_retry_interval_sec", 3)))
                        continue
                    raise
            voice_id = str(_find_value(voice_payload, {"id", "voiceId", "voice_id"}) or "").strip()
            if not voice_id:
                raise ProjectError(f"YoVoice 上传参考音频成功，但返回中没有 voice id：{json.dumps(voice_payload, ensure_ascii=False)[:1000]}")
            state.setdefault("voice_cache", {})[cache_key] = {"voice_id": voice_id, "name": name}
            _save_state(state_path, state)

    props = _request_body_properties(client.get_openapi())
    payload: dict[str, Any] = {"text": text, "modelId": model, "voiceId": voice_id}
    if merged_options:
        model_options_key = str(serve_cfg.get("model_options_key", "cosyvoice3")).strip()
        if not model_options_key:
            raise ProjectError("tts.serve.model_options_key 必须配置，例如从 /v1/models 和 /docs/openapi.json 核对")
        payload["modelOptions"] = {model_options_key: merged_options}
    ref_field_cfg = serve_cfg.get("reference_text_field", "auto")
    if reference_text:
        if ref_field_cfg == "auto":
            field_name = "referenceText"
            if props and field_name not in props:
                raise ProjectError(
                    "当前 YoVoice OpenAPI 的 Generation 请求没有声明 referenceText；"
                    "为避免静默退化为仅使用参考音频，本次停止生成。"
                )
        elif isinstance(ref_field_cfg, str) and ref_field_cfg.strip():
            field_name = ref_field_cfg.strip()
            if props and field_name not in props:
                raise ProjectError(
                    f"tts.serve.reference_text_field={field_name!r} 不在当前 Generation Schema 中。"
                )
        else:
            raise ProjectError("已配置 reference_text，但 tts.serve.reference_text_field 无效。")
        payload[field_name] = reference_text
        print(
            f"[INFO] {shot_id}: 参考原文已作为 Generation 顶层字段 {field_name} 提交 "
            f"（字符数：{len(reference_text)}）"
        )

    voice_description = str(shot_cfg.get("voice_description", tts_cfg.get("voice_description", ""))).strip()
    if voice_description:
        description_field = next((candidate for candidate in ("voiceDescription", "voice_description", "instruction") if candidate in props), None)
        if description_field:
            payload[description_field] = voice_description
        else:
            print(f"[WARN] {shot_id}: 当前 serve OpenAPI 未声明 voice description 字段；忽略该参数。")

    language = str(shot_cfg.get("language", tts_cfg.get("language", ""))).strip()
    if language:
        language_field = next((candidate for candidate in ("language", "languageCode") if candidate in props), None)
        if language_field:
            payload[language_field] = language
        else:
            print(f"[WARN] {shot_id}: 当前 serve OpenAPI 未声明 language 字段；忽略该参数。")

    fingerprint = _fingerprint(text, model, voice_id, merged_options, reference_text if any(k in payload for k in ("referenceText", "referenceTranscript", "transcript")) else "")
    jobs = state.setdefault("jobs", {})
    previous = jobs.get(shot_id, {}) if isinstance(jobs, dict) else {}
    if not force and isinstance(previous, dict) and previous.get("fingerprint") == fingerprint and previous.get("request_id"):
        request_id = str(previous["request_id"])
    else:
        request_id = uuid.uuid4().hex
        jobs[shot_id] = {"fingerprint": fingerprint, "request_id": request_id, "status": "submitting"}
        _save_state(state_path, state)

    # Reuse an in-flight/completed request id for crash-safe recovery. A terminal
    # failure cannot be restarted with the same ID; use a new ID on next attempt.
    try:
        job = client.get_job(request_id)
        job = _normalise_job(job)
        status = str(job.get("status", job.get("state", ""))).lower()
    except YoVoiceHTTPError as exc:
        if exc.status != 404:
            raise
        status = ""
        job = {}
    if status in ("failed", "cancelled", "timed_out"):
        request_id = uuid.uuid4().hex
        jobs[shot_id] = {"fingerprint": fingerprint, "request_id": request_id, "status": "submitting"}
        _save_state(state_path, state)
        status = ""
        job = {}

    if status not in ("running", "completed"):
        queue_wait = float(serve_cfg.get("queue_wait_timeout_sec", 1800))
        queue_start = time.time()
        while True:
            try:
                job = client.submit_job(request_id, payload)
                job = _normalise_job(job)
                status = str(job.get("status", job.get("state", "running"))).lower()
                break
            except YoVoiceHTTPError as exc:
                if exc.status == 409 and exc.code and "busy" in exc.code.lower() and time.time() - queue_start < queue_wait:
                    time.sleep(float(serve_cfg.get("busy_retry_interval_sec", 3)))
                    continue
                raise

    generation_timeout = float(serve_cfg.get("generation_timeout_sec", tts_cfg.get("timeout_sec", 1800)))
    poll_interval = max(1.0, float(serve_cfg.get("poll_interval_sec", 3)))
    generation_started = time.time()
    while status == "running" or status == "submitting" or status == "queued":
        if time.time() - generation_started > generation_timeout:
            raise ProjectError(f"YoVoice serve 生成超时（>{generation_timeout:.0f}s），requestId={request_id}；任务可能仍在服务端运行，可再次执行同一 shot 恢复查询")
        time.sleep(poll_interval)
        job = _normalise_job(client.get_job(request_id))
        status = str(job.get("status", job.get("state", ""))).lower()
        jobs[shot_id] = {"fingerprint": fingerprint, "request_id": request_id, "status": status}
        _save_state(state_path, state)

    if status != "completed":
        err = _find_value(job, {"error", "message", "detail"})
        raise ProjectError(f"YoVoice serve 任务失败：status={status or 'unknown'}，{err or json.dumps(job, ensure_ascii=False)[:1000]}")

    temp_path = final_wav.with_name(f".{final_wav.stem}.serve-{os.getpid()}.wav")
    temp_path.unlink(missing_ok=True)
    client.download_audio(job, temp_path)
    final_wav.parent.mkdir(parents=True, exist_ok=True)
    os.replace(temp_path, final_wav)
    jobs[shot_id] = {"fingerprint": fingerprint, "request_id": request_id, "status": "completed"}
    _save_state(state_path, state)
    return request_id, time.time() - total_started
