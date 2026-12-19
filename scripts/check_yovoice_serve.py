#!/usr/bin/env python3
"""Check a running YoVoice serve instance and print API capabilities."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from yovoice_auth import client_token
from common import ProjectError, get_project_files
from voice_events import flatten_voice_events, resolve_event_tts_controls
from yovoice_serve_client import YoVoiceServeClient, _request_body_properties


def walk(value: Any):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk(child)


def main() -> int:
    parser = argparse.ArgumentParser(description="检查 YoVoice serve 连接、模型和 OpenAPI 能力")
    parser.add_argument("project_dir", type=Path)
    args = parser.parse_args()
    try:
        story, config = get_project_files(args.project_dir.resolve())
        tts = config.get("tts", {})
        serve = tts.get("serve", {}) if isinstance(tts, dict) else {}
        if not isinstance(serve, dict):
            raise ProjectError("render_config.json 的 tts.serve 必须是对象")
        base_url = str(serve.get("base_url", "http://127.0.0.1:8080"))
        token_env = str(serve.get("token_env", "YOVOICE_API_TOKEN"))
        token = client_token(base_url, token_env)
        client = YoVoiceServeClient(base_url, token, request_timeout_sec=float(serve.get("request_timeout_sec", 30)))
        status = client.get_status()
        models = client.get_models()
        model_id = str(tts.get("model", "")).strip()
        if model_id != "index-2.5-q8":
            raise ProjectError("render_config.json 的 tts.model 必须设置为 index-2.5-q8")
        model_entries = [x for x in walk(models) if model_id and any(str(x.get(k, "")) == model_id for k in ("id", "modelId", "model_id"))]
        openapi = client.get_openapi()
        props = sorted(_request_body_properties(openapi))
        paths = sorted((openapi or {}).get("paths", {}).keys())
        print(f"YoVoice serve: {base_url}")
        print(f"Status: {json.dumps(status, ensure_ascii=False)}")
        print(f"Configured model: {model_id or '(not set)'}")
        print("Model in /v1/models: " + ("found" if model_entries else "not confirmed; inspect /v1/models below"))
        if model_entries:
            print(json.dumps(model_entries[0], ensure_ascii=False, indent=2)[:5000])
        else:
            print("/v1/models response:")
            print(json.dumps(models, ensure_ascii=False, indent=2)[:6000])
        if openapi:
            print("PUT /v1/jobs/{requestId} properties:")
            print(", ".join(props) if props else "(could not infer; check /docs/openapi.json)")
            required_fields = {"text", "modelId", "voiceId", "mode", "emotionStrength", "speed"}
            for event in flatten_voice_events(story):
                controls = resolve_event_tts_controls(tts, event)
                if controls["mode"] == "text":
                    required_fields.add("emotionText")
                if controls["seed"] != -1:
                    required_fields.add("seed")
            missing_fields = sorted(required_fields - set(props))
            if props and missing_fields:
                raise ProjectError(
                    "当前 YoVoice Generation Schema 不支持 IndexTTS 2.5 所需字段：" +
                    ", ".join(missing_fields)
                )
            print("IndexTTS 2.5 project controls: " + ("ready" if props and not missing_fields else "not confirmed"))
            print("Transcribe endpoint in OpenAPI: " + ("yes" if any("transcrib" in p.lower() for p in paths) else "no"))
        else:
            print("OpenAPI discovery unavailable; open this URL manually:")
            print(base_url.rstrip("/") + "/docs/openapi.json")
        if not model_entries:
            print("[WARN] 无法从 /v1/models 响应中自动匹配配置模型；实际生成时由服务端再次校验。")
        return 0
    except (ProjectError, ValueError, TypeError, KeyError) as exc:
        print(f"检查失败：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
