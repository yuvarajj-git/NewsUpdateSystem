from __future__ import annotations

import logging
import os
import time
from typing import Any

import httpx

from src.llm.base import LLMError, extract_json_object

logger = logging.getLogger(__name__)


class OpenAICompatClient:
    """Supports Groq, OpenRouter, or any OpenAI-compatible chat completions API."""

    def __init__(self, cfg: dict[str, Any], limits: dict[str, Any]) -> None:
        self.name = cfg.get("name", "openai_compat")
        env_key = cfg.get("env_key", "GROQ_API_KEY")
        self.api_key = os.getenv(env_key, "").strip()
        self.models = [cfg["model"], *cfg.get("fallback_models", [])]
        self.api_base = cfg["api_base"].rstrip("/")
        self.temperature = float(cfg.get("temperature", 0.15))
        self.max_output_tokens = int(cfg.get("max_output_tokens", 4096))
        self.delay = float(cfg.get("request_delay_seconds", 4.0))
        self.timeout = float(cfg.get("timeout_seconds", 60))
        self.max_http_retries = int(limits.get("max_http_retries", 3))
        self.backoff_base = float(limits.get("backoff_base_seconds", 5.0))
        self._last_call = 0.0

    def available(self) -> bool:
        return bool(self.api_key)

    def generate_json(self, system_prompt: str, user_payload: str) -> dict[str, Any]:
        if not self.api_key:
            raise LLMError(f"{self.name} API key not set")

        url = f"{self.api_base}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        last_err: Exception | None = None

        for model in self.models:
            body = {
                "model": model,
                "temperature": self.temperature,
                "max_tokens": self.max_output_tokens,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_payload},
                ],
            }
            for attempt in range(self.max_http_retries):
                elapsed = time.monotonic() - self._last_call
                if elapsed < self.delay:
                    time.sleep(self.delay - elapsed)
                self._last_call = time.monotonic()

                try:
                    with httpx.Client(timeout=self.timeout) as client:
                        resp = client.post(url, headers=headers, json=body)
                    if resp.status_code in (429, 500, 502, 503, 504):
                        wait = self.backoff_base * (2 ** attempt)
                        logger.warning("%s %s HTTP %s, backing off %.1fs", self.name, model, resp.status_code, wait)
                        time.sleep(wait)
                        last_err = LLMError(f"HTTP {resp.status_code}: {resp.text[:200]}")
                        continue
                    resp.raise_for_status()
                    data = resp.json()
                    text = data["choices"][0]["message"]["content"]
                    return extract_json_object(text)
                except Exception as exc:
                    last_err = exc
                    logger.warning("%s %s attempt %d failed: %s", self.name, model, attempt + 1, exc)
        raise LLMError(f"{self.name} failed across models {self.models}: {last_err}")