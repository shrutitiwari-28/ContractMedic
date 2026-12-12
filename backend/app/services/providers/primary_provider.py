from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, Optional

from backend.app.core.config import AISettings, load_ai_settings
from backend.app.services.ai_provider_service import AIProvider, AIResponse


HttpPostFn = Callable[[str, Dict[str, str], Dict[str, Any], float], Dict[str, Any]]


def _default_http_post(
    url: str,
    headers: Dict[str, str],
    payload: Dict[str, Any],
    timeout_seconds: float,
) -> Dict[str, Any]:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url=url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
            raw_text = resp.read().decode("utf-8", errors="replace")
            return {"status": getattr(resp, "status", 200), "body": raw_text}
    except urllib.error.HTTPError as exc:
        err_text = exc.read().decode("utf-8", errors="replace") if exc.fp else str(exc)
        return {"status": exc.code, "body": err_text}
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, TimeoutError):
            return {"status": 408, "body": f"Request timed out: {exc.reason}"}
        return {"status": 503, "body": f"Network error: {exc.reason}"}
    except TimeoutError as exc:
        return {"status": 408, "body": f"Request timed out: {exc}"}


def _map_http_error(status: int, raw_body: str) -> tuple[str, str]:
    lowered = raw_body.lower()
    if status in (401, 403):
        return "AUTH_ERROR", "AI provider rejected credentials or authorization."
    if status == 429 or "resource_exhausted" in lowered or "quota" in lowered or "rate limit" in lowered:
        return "QUOTA_EXCEEDED", "AI provider rate limit or quota exceeded."
    if status == 408 or "timed out" in lowered or "timeout" in lowered:
        return "TIMEOUT", "AI provider request timed out."
    if status == 404 or "model" in lowered and ("not found" in lowered or "unavailable" in lowered):
        return "MODEL_UNAVAILABLE", "Configured AI model is unavailable."
    return "PROVIDER_ERROR", f"AI provider error (HTTP {status})."


def _extract_gemini_text(parsed_json: Dict[str, Any]) -> str:
    candidates = parsed_json.get("candidates") or []
    if not candidates:
        return ""
    content = candidates[0].get("content") or {}
    parts = content.get("parts") or []
    texts = [p.get("text", "") for p in parts if isinstance(p, dict) and isinstance(p.get("text"), str)]
    return "\n".join(t for t in texts if t).strip()


class PrimaryAIProvider(AIProvider):
    def __init__(
        self,
        settings: Optional[AISettings] = None,
        http_post: Optional[HttpPostFn] = None,
    ) -> None:
        self.settings = settings or load_ai_settings()
        self.provider_name = self.settings.provider_name
        self.model_name = self.settings.model_name
        self.timeout_seconds = self.settings.timeout_seconds
        self._http_post = http_post or _default_http_post

    def generate(self, prompt: str) -> Dict[str, Any]:
        start = time.perf_counter()
        if not prompt or not prompt.strip():
            return AIResponse(
                ok=False,
                provider=self.provider_name,
                model=self.model_name,
                error_code="INVALID_REQUEST",
                error_message="Prompt cannot be empty.",
                latency_ms=int((time.perf_counter() - start) * 1000),
            ).to_dict()

        if not self.settings.api_key:
            return AIResponse(
                ok=False,
                provider=self.provider_name,
                model=self.model_name,
                error_code="MISSING_CREDENTIALS",
                error_message="No AI provider API key configured in environment.",
                latency_ms=int((time.perf_counter() - start) * 1000),
            ).to_dict()

        endpoint = (
            f"{self.settings.base_url}/models/{self.model_name}:generateContent"
            f"?key={self.settings.api_key}"
        )
        headers = {"Content-Type": "application/json"}
        payload = {
            "contents": [
                {
                    "parts": [{"text": prompt}],
                }
            ]
        }

        http_res = self._http_post(endpoint, headers, payload, self.timeout_seconds)
        latency_ms = int((time.perf_counter() - start) * 1000)
        status = int(http_res.get("status", 500))
        raw_body = str(http_res.get("body", ""))

        if status < 200 or status >= 300:
            code, msg = _map_http_error(status, raw_body)
            return AIResponse(
                ok=False,
                provider=self.provider_name,
                model=self.model_name,
                content=raw_body[:500],
                error_code=code,
                error_message=msg,
                latency_ms=latency_ms,
            ).to_dict()

        try:
            parsed_json = json.loads(raw_body)
        except json.JSONDecodeError:
            return AIResponse(
                ok=False,
                provider=self.provider_name,
                model=self.model_name,
                content=raw_body[:500],
                error_code="INVALID_RESPONSE",
                error_message="AI provider returned non-JSON payload.",
                latency_ms=latency_ms,
            ).to_dict()

        text_out = _extract_gemini_text(parsed_json)
        usage_meta = parsed_json.get("usageMetadata") if isinstance(parsed_json.get("usageMetadata"), dict) else {}

        return AIResponse(
            ok=True,
            provider=self.provider_name,
            model=self.model_name,
            content=text_out,
            parsed={"text": text_out},
            latency_ms=latency_ms,
            usage=usage_meta,
        ).to_dict()