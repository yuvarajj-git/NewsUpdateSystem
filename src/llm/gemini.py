from __future__ import annotations

import logging
import os
import time
from typing import Any

import httpx

from src.llm.base import LLMError, extract_json_object

logger = logging.getLogger(__name__)


class GeminiClient:
    def __init__(self, cfg: dict[str, Any], limits: dict[str, Any]) -> None:
        self.api_key = os.getenv("GEMINI_API_KEY", "").strip()
        self.models = [cfg["model"], *cfg.get("fallback_models", [])]
        self.api_base = cfg.get("api_base", "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
        self.temperature = float(cfg.get("temperature", 0.15))
        self.max_output_tokens = int(cfg.get("max_output_tokens", 4096))
        self.delay = float(cfg.get("request_delay_seconds", 6.0))
        self.timeout = float(cfg.get("timeout_seconds", 60))
        self.max_http_retries = int(limits.get("max_http_retries", 3))
        self.backoff_base = float(limits.get("backoff_base_seconds", 5.0))
        self._last_call = 0.0

    def available(self) -> bool:
        return bool(self.api_key)

    def generate_json(self, system_prompt: str, user_payload: str) -> dict[str, Any]:
        if not self.api_key:
            raise LLMError("GEMINI_API_KEY not set")

        last_err: Exception | None = None
        for model in self.models:
            url = f"{self.api_base}/models/{model}:generateContent?key={self.api_key}"
            body = {
                "system_instruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"role": "user", "parts": [{"text": user_payload}]}],
                "generationConfig": {
                    "temperature": self.temperature,
                    "maxOutputTokens": self.max_output_tokens,
                    "responseMimeType": "application/json",
                },
            }
            for attempt in range(self.max_http_retries):
                elapsed = time.monotonic() - self._last_call
                if elapsed < self.delay:
                    time.sleep(self.delay - elapsed)
                self._last_call = time.monotonic()

                try:
                    with httpx.Client(timeout=self.timeout) as client:
                        resp = client.post(url, json=body)
                    if resp.status_code in (429, 500, 502, 503, 504):
                        wait = self.backoff_base * (2 ** attempt)
                        logger.warning("Gemini %s HTTP %s, backing off %.1fs", model, resp.status_code, wait)
                        time.sleep(wait)
                        last_err = LLMError(f"HTTP {resp.status_code}: {resp.text[:200]}")
                        continue
                    resp.raise_for_status()
                    data = resp.json()
                    text = data["candidates"][0]["content"]["parts"][0]["text"]
                    return extract_json_object(text)
                except Exception as exc:
                    last_err = exc
                    logger.warning("Gemini %s attempt %d failed: %s", model, attempt + 1, exc)
        raise LLMError(f"Gemini failed across models {self.models}: {last_err}")