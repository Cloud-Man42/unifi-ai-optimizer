"""Read-only AI explanation layer for optimizer recommendations."""

from __future__ import annotations

import json
from typing import Protocol

import httpx

from app.config import Settings
from app.models import Recommendation


class AIError(Exception):
    """Raised when the local AI runtime cannot produce an explanation."""


class AIClientProtocol(Protocol):
    def explain_recommendation(self, recommendation: Recommendation) -> str: ...

    def evaluate_wifi_quality(self, context: dict, settings: Settings) -> str: ...


class OllamaAIClient:
    """Ollama-backed local model client.

    The AI layer is intentionally read-only. It receives optimizer findings and
    returns operator guidance; execution remains gated by backend safety logic.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._base_url = settings.ai_base_url.rstrip("/")

    def explain_recommendation(self, recommendation: Recommendation) -> str:
        prompt = _build_recommendation_prompt(recommendation)
        payload = {
            "model": self._settings.ai_model,
            "prompt": prompt,
            "stream": False,
            "options": {
                "temperature": 0.2,
                "num_ctx": 1024,
                "num_predict": 500,
            },
        }
        try:
            response = httpx.post(
                f"{self._base_url}/api/generate",
                json=payload,
                timeout=self._settings.ai_timeout_seconds,
            )
        except httpx.RequestError as exc:
            raise AIError(f"Failed to connect to AI provider: {exc}") from exc

        if response.status_code >= 400:
            raise AIError(f"AI provider returned HTTP {response.status_code}: {response.text[:200]}")

        try:
            data = response.json()
        except ValueError as exc:
            raise AIError("AI provider returned invalid JSON") from exc

        explanation = data.get("response")
        if not isinstance(explanation, str) or not explanation.strip():
            raise AIError("AI provider returned an empty explanation")
        return explanation.strip()

    def evaluate_wifi_quality(self, context: dict, settings: Settings) -> str:
        prompt = _build_wifi_quality_prompt(context)
        payload = {
            "model": settings.ai_model,
            "prompt": prompt,
            "stream": False,
            "options": {
                "temperature": settings.ai_watch_temperature,
                "num_ctx": 4096,
                "num_predict": settings.ai_watch_max_tokens,
            },
        }
        try:
            response = httpx.post(
                f"{self._base_url}/api/generate",
                json=payload,
                timeout=settings.ai_timeout_seconds,
            )
        except httpx.RequestError as exc:
            raise AIError(f"Failed to connect to AI provider: {exc}") from exc

        if response.status_code >= 400:
            raise AIError(f"AI provider returned HTTP {response.status_code}: {response.text[:200]}")

        try:
            data = response.json()
        except ValueError as exc:
            raise AIError("AI provider returned invalid JSON") from exc

        result = data.get("response")
        if not isinstance(result, str) or not result.strip():
            raise AIError("AI provider returned an empty quality assessment")
        return result.strip()


def create_ai_client(settings: Settings) -> AIClientProtocol:
    if settings.ai_provider != "ollama":
        raise AIError(f"Unsupported AI_PROVIDER '{settings.ai_provider}'")
    return OllamaAIClient(settings)


def _build_recommendation_prompt(recommendation: Recommendation) -> str:
    payload = recommendation.model_dump(mode="json")
    return (
        "You are a senior UniFi wireless network engineer. Explain this optimizer finding "
        "for an operator in clear English. Do not invent facts. Do not claim that a change "
        "has already been made. Keep the answer practical and safe.\n\n"
        "Return these sections:\n"
        "1. What this means\n"
        "2. Why it matters\n"
        "3. Recommended next step\n"
        "4. Risk and rollback note\n\n"
        f"Optimizer finding JSON:\n{json.dumps(payload, indent=2)}"
    )


def _build_wifi_quality_prompt(context: dict) -> str:
    return (
        "You are a senior UniFi wireless network engineer monitoring WiFi quality continuously. "
        "Review the JSON telemetry and rule findings below. Do not invent devices, metrics, or "
        "changes. Do not claim any action has already been taken. Focus on operator guidance.\n\n"
        "Return ONLY valid JSON with this exact shape:\n"
        "{\n"
        '  "quality_score": 0-100,\n'
        '  "overall_status": "good|degraded|critical",\n'
        '  "summary": "one short paragraph",\n'
        '  "concerns": [{"severity": "low|medium|high|critical", "title": "...", "detail": "..."}],\n'
        '  "suggestions": ["actionable next step", "..."]\n'
        "}\n\n"
        f"WiFi quality context JSON:\n{json.dumps(context, indent=2)}"
    )
