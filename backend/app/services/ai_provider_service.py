from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional


@dataclass
class AIResponse:
    ok: bool
    provider: str
    model: str
    content: str = ""
    parsed: Optional[Dict[str, Any]] = None
    error_code: Optional[str] = None  # e.g., "QUOTA_EXCEEDED", "TIMEOUT", "AUTH_ERROR", "UNAVAILABLE", "INVALID_RESPONSE"
    error_message: Optional[str] = None
    latency_ms: Optional[int] = None
    usage: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ok": self.ok,
            "provider": self.provider,
            "model": self.model,
            "content": self.content,
            "parsed": self.parsed,
            "error_code": self.error_code,
            "error_message": self.error_message,
            "latency_ms": self.latency_ms,
            "usage": self.usage,
        }


class AIProvider:
    provider_name: str = "base"
    model_name: str = "default"
    timeout_seconds: float = 20.0

    def generate(self, prompt: str) -> Dict[str, Any]:
        raise NotImplementedError("Subclasses must implement generate(prompt)")


class MockAIProvider(AIProvider):
    provider_name = "mock"
    model_name = "mock-reasoning-v1"
    timeout_seconds = 5.0

    def __init__(self, response_payload: Optional[Dict[str, Any]] = None, simulate_error: Optional[str] = None) -> None:
        self.response_payload = response_payload or {"status": "ok", "summary": "Mock reasoning output"}
        self.simulate_error = simulate_error
        self.calls: int = 0

    def generate(self, prompt: str) -> Dict[str, Any]:
        self.calls += 1
        if not prompt or not prompt.strip():
            return AIResponse(
                ok=False,
                provider=self.provider_name,
                model=self.model_name,
                error_code="INVALID_REQUEST",
                error_message="Prompt cannot be empty",
            ).to_dict()

        if self.simulate_error:
            return AIResponse(
                ok=False,
                provider=self.provider_name,
                model=self.model_name,
                error_code=self.simulate_error,
                error_message=f"Simulated provider error: {self.simulate_error}",
            ).to_dict()

        return AIResponse(
            ok=True,
            provider=self.provider_name,
            model=self.model_name,
            content=str(self.response_payload),
            parsed=self.response_payload,
            latency_ms=1,
            usage={"prompt_tokens_est": max(1, len(prompt) // 4), "completion_tokens_est": 25},
        ).to_dict()