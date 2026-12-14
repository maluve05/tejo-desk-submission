"""Anthropic `/v1/messages` adapter built on `httpx`."""
from __future__ import annotations

import os
from typing import Any

import httpx

from ..schemas import LLMMessage, LLMResponse


class AnthropicAdapter:
    """Calls Anthropic Messages API directly over `httpx`."""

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
        self.base_url = (base_url or os.getenv("ANTHROPIC_BASE_URL", "https://api.anthropic.com")).rstrip("/")
        self.api_key = api_key if api_key is not None else os.getenv("ANTHROPIC_API_KEY", "")
        self.model = model or os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-5")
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
        system_parts = [m.content for m in messages if m.role == "system"]
        convo = [{"role": m.role, "content": m.content} for m in messages if m.role != "system"]
        headers = {
            "Content-Type": "application/json",
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
        }
        payload: dict[str, Any] = {
            "model": target_model,
            "max_tokens": 1024,
            "temperature": temperature,
            "messages": convo,
        }
        if system_parts:
            payload["system"] = "\n\n".join(system_parts)

        url = f"{self.base_url}/v1/messages"
        if self._external_client is not None:
            resp = self._external_client.post(url, headers=headers, json=payload, timeout=self.timeout)
        else:
            with httpx.Client(transport=self._transport, timeout=self.timeout) as client:
                resp = client.post(url, headers=headers, json=payload)

        resp.raise_for_status()
        data = resp.json()
        blocks = data.get("content") or []
        text = "".join(str(b.get("text", "")) for b in blocks if b.get("type") == "text")
        usage = data.get("usage") or {}
        return LLMResponse(
            text=text,
            model=str(data.get("model", target_model)),
            input_tokens=int(usage.get("input_tokens", 0)),
            output_tokens=int(usage.get("output_tokens", 0)),
        )
