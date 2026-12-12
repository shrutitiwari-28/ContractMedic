from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class AISettings:
    provider_name: str
    model_name: str
    api_key: str
    timeout_seconds: float
    base_url: str


def load_ai_settings() -> AISettings:
    provider_name = (os.getenv("AI_PROVIDER_NAME") or "gemini").strip().lower()
    model_name = (os.getenv("AI_PROVIDER_MODEL") or "gemini-2.5-flash").strip()
    api_key = (os.getenv("AI_PROVIDER_API_KEY") or os.getenv("GEMINI_API_KEY") or "").strip()
    timeout_raw = (os.getenv("AI_PROVIDER_TIMEOUT_SECONDS") or "25.0").strip()
    try:
        timeout_seconds = max(1.0, float(timeout_raw))
    except ValueError:
        timeout_seconds = 25.0

    default_base = "https://generativelanguage.googleapis.com/v1beta"
    base_url = (os.getenv("AI_PROVIDER_BASE_URL") or default_base).strip().rstrip("/")

    return AISettings(
        provider_name=provider_name,
        model_name=model_name,
        api_key=api_key,
        timeout_seconds=timeout_seconds,
        base_url=base_url,
    )