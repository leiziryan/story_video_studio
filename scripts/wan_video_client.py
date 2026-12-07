"""Minimal DashScope HTTP client for Wan image-to-video generation."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


class WanApiError(RuntimeError):
    """Raised when a DashScope Wan API request fails."""


class DashScopeWanClient:
    def __init__(
        self,
        api_key: str,
        base_url: str,
        request_timeout_sec: float = 60.0,
        download_timeout_sec: float = 180.0,
    ) -> None:
        if not api_key:
            raise WanApiError("缺少 DashScope API Key")
        if not base_url.startswith("https://"):
            raise WanApiError("Wan API base_url 必须使用 HTTPS")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.request_timeout_sec = request_timeout_sec
        self.download_timeout_sec = download_timeout_sec

    def _request_json(self, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        # The video-synthesis POST must explicitly enable async execution.
        # The task-query GET endpoint only requires Authorization; sending
        # X-DashScope-Async on GET can trigger AccessDenied for this API.
        if method.upper() == "POST":
            headers["X-DashScope-Async"] = "enable"

        request = urllib.request.Request(
            self.base_url + path,
            data=data,
            method=method,
            headers=headers,
        )
        try:
            with urllib.request.urlopen(request, timeout=self.request_timeout_sec) as response:
                raw = response.read()
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise WanApiError(f"Wan API HTTP {exc.code}: {body[:2000]}") from exc
        except urllib.error.URLError as exc:
            raise WanApiError(f"Wan API 网络请求失败：{exc.reason}") from exc
        try:
            result = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise WanApiError("Wan API 返回的不是有效 JSON") from exc
        if not isinstance(result, dict):
            raise WanApiError("Wan API 返回结构不是 JSON 对象")
        if result.get("code"):
            raise WanApiError(
                f"Wan API 错误 {result.get('code')}: {result.get('message', '无错误详情')}"
            )
        return result

    def create_task(self, payload: dict[str, Any]) -> dict[str, Any]:
        result = self._request_json(
            "POST",
            "/services/aigc/video-generation/video-synthesis",
            payload,
        )
        output = result.get("output")
        if not isinstance(output, dict) or not output.get("task_id"):
            raise WanApiError(f"Wan API 创建任务未返回 task_id：{result}")
        return result

    def get_task(self, task_id: str) -> dict[str, Any]:
        return self._request_json("GET", f"/tasks/{task_id}")

    def download_video(self, video_url: str, destination: Path) -> None:
        if not video_url.startswith("https://"):
            raise WanApiError("Wan 返回的视频 URL 必须是 HTTPS")
        destination.parent.mkdir(parents=True, exist_ok=True)
        request = urllib.request.Request(video_url, method="GET")
        try:
            with urllib.request.urlopen(request, timeout=self.download_timeout_sec) as response:
                with destination.open("wb") as output:
                    while chunk := response.read(1024 * 1024):
                        output.write(chunk)
        except urllib.error.HTTPError as exc:
            raise WanApiError(f"下载 Wan 视频失败，HTTP {exc.code}") from exc
        except urllib.error.URLError as exc:
            raise WanApiError(f"下载 Wan 视频网络错误：{exc.reason}") from exc
        if not destination.is_file() or destination.stat().st_size < 1024:
            raise WanApiError("下载的视频文件为空或过小")
