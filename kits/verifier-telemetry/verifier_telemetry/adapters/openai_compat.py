"""OpenAI-compatible `/chat/completions` adapter (OpenAI, Azure/Foundry, Gemini compat, local)."""
from __future__ import annotations

import os
from typing import Any

import httpx

from ..schemas import LLMMessage, LLMResponse


class OpenAICompatAdapter:
    """Calls any OpenAI-compatible `/v1/chat/completions` endpoint over HTTP."""

    def __init__(
        self,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        timeout: float = 30.0,
        client: httpx.Client | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = (base_url or os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")).rstrip("/")
        self.api_key = api_key if api_key is not None else os.getenv("LLM_API_KEY", "")
        self.model = model or os.getenv("LLM_MODEL", "gpt-4o-mini")
        self.timeout = timeout
        self._external_client = client
        self._transport = transport

    def generate(
        self,
        messages: list[LLMMessage],
        *,
        model: str | None = None,
        temperature: float = 0.0,
    ) -> LLMResponse:
        target_model = model or self.model
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload: dict[str, Any] = {
            "model": target_model,
            "temperature": temperature,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
        }
        url = f"{self.base_url}/chat/completions"

        if self._external_client is not None:
            resp = self._external_client.post(url, headers=headers, json=payload, timeout=self.timeout)
        else:
            with httpx.Client(transport=self._transport, timeout=self.timeout) as client:
                resp = client.post(url, headers=headers, json=payload)

        resp.raise_for_status()
        data = resp.json()
        choice_text = data["choices"][0]["message"]["content"]
        usage = data.get("usage") or {}
        return LLMResponse(
            text=choice_text,
            model=str(data.get("model", target_model)),
            input_tokens=int(usage.get("prompt_tokens", 0)),
            output_tokens=int(usage.get("completion_tokens", 0)),
        )
