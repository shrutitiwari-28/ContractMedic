from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from typing import Any, Dict, Optional

from backend.app.services.ai_provider_service import AIProvider, AIResponse
from backend.app.services.providers.primary_provider import (
    HttpPostFn,
    _default_http_post,
    _extract_gemini_text,
    _map_http_error,
)


@dataclass(frozen=True)
class SecondaryAISettings:
    provider_name: str
    model_name: str
    api_key: str
    timeout_seconds: float
    base_url: str


def load_secondary_ai_settings() -> SecondaryAISettings:
    provider_name = (os.getenv("SECONDARY_AI_PROVIDER_NAME") or "gemini-secondary").strip().lower()
    model_name = (os.getenv("SECONDARY_AI_MODEL") or "gemini-2.5-flash").strip()
    api_key = (os.getenv("SECONDARY_AI_API_KEY") or "").strip()
    timeout_raw = (os.getenv("SECONDARY_AI_TIMEOUT_SECONDS") or "25.0").strip()
    try:
        timeout_seconds = max(1.0, float(timeout_raw))
    except ValueError:
        timeout_seconds = 25.0

    default_base = "https://generativelanguage.googleapis.com/v1beta"
    base_url = (os.getenv("SECONDARY_AI_BASE_URL") or default_base).strip().rstrip("/")

    return SecondaryAISettings(
        provider_name=provider_name,
        model_name=model_name,
        api_key=api_key,
        timeout_seconds=timeout_seconds,
        base_url=base_url,
    )


class SecondaryAIProvider(AIProvider):
    def __init__(
        self,
        settings: Optional[SecondaryAISettings] = None,
        http_post: Optional[HttpPostFn] = None,
    ) -> None:
        self.settings = settings or load_secondary_ai_settings()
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
                error_code="SECONDARY_NOT_CONFIGURED",
                error_message="Secondary AI provider API key is not configured.",
                latency_ms=int((time.perf_counter() - start) * 1000),
            ).to_dict()

        endpoint = (
            f"{self.settings.base_url}/models/{self.model_name}:generateContent"
            f"?key={self.settings.api_key}"
        )
        headers = {"Content-Type": "application/json"}
        payload = {"contents": [{"parts": [{"text": prompt}]}]}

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
                error_message="Secondary AI provider returned non-JSON payload.",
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