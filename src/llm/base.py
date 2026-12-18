from __future__ import annotations

import json
import re
from typing import Any


class LLMError(RuntimeError):
    """Raised when an LLM call fails after configured retries."""


def extract_json_object(raw_text: str) -> dict[str, Any]:
    text = (raw_text or "").strip()
    if not text:
        raise LLMError("Empty response from LLM")
    # Strip markdown code fences if present
    fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, flags=re.DOTALL)
    if fence_match:
        text = fence_match.group(1)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end <= start:
            raise LLMError("No JSON object found in LLM output")
        try:
            data = json.loads(text[start : end + 1])
        except json.JSONDecodeError as exc:
            raise LLMError(f"Malformed JSON from LLM: {exc}") from exc
    if not isinstance(data, dict):
        raise LLMError("LLM output root must be a JSON object")
    return data