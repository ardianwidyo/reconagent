"""Gemini API adapter (`google-genai`) implementing `LLMClient`."""

import json
from typing import Any

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from reconagent.adapters.ports import LLMResponse
from reconagent.errors import LLMError

_TRANSIENT_CODES = frozenset({408, 429, 500, 502, 503, 504})


class TransientLLMError(LLMError):
    """Rate limit (429), timeout, or 5xx error eligible for backoff/fallback."""


def is_transient_llm_error(error: Exception) -> bool:
    if isinstance(error, (TransientLLMError, TimeoutError, ConnectionError)):
        return True
    if "timed out" in str(error).lower() or "timeout" in type(error).__name__.lower():
        return True
    if isinstance(error, genai_errors.APIError):
        return getattr(error, "code", None) in _TRANSIENT_CODES
    return False


class GeminiLLMClient:
    """Thin wrapper over `google-genai` structured JSON generation."""

    def __init__(self, api_key: str, client: Any | None = None) -> None:
        self._client = client or genai.Client(api_key=api_key)

    def generate_json(
        self,
        *,
        model: str,
        system_prompt: str,
        user_prompt: str,
        schema: type[Any],
        timeout_seconds: float,
    ) -> LLMResponse:
        schema_json = json.dumps(schema.model_json_schema(), indent=2)
        instruction = (
            f"{system_prompt}\n\n"
            f"Return ONLY a single JSON object matching this JSON Schema:\n{schema_json}"
        )
        config = types.GenerateContentConfig(
            system_instruction=instruction,
            response_mime_type="application/json",
            temperature=0.0,
            http_options=types.HttpOptions(timeout=int(timeout_seconds * 1000)),
        )
        try:
            response = self._client.models.generate_content(
                model=model,
                contents=user_prompt,
                config=config,
            )
        except Exception as error:
            if is_transient_llm_error(error):
                raise TransientLLMError(f"LLM transient failure ({model}): {error}") from error
            raise LLMError(f"LLM failure ({model}): {error}") from error
        return _parse_response(response, model)


def _parse_response(response: Any, model: str) -> LLMResponse:
    text = getattr(response, "text", None) or ""
    usage = getattr(response, "usage_metadata", None)
    prompt_tokens = int(getattr(usage, "prompt_token_count", 0) or 0)
    output_tokens = int(getattr(usage, "candidates_token_count", 0) or 0)
    return LLMResponse(
        text=text,
        model=model,
        input_tokens=prompt_tokens,
        output_tokens=output_tokens,
    )
