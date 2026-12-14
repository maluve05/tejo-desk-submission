"""Factory selecting an `LLMPort` adapter via `LLM_PROVIDER`."""
from __future__ import annotations

import os
from typing import Any

from .anthropic import AnthropicAdapter
from .bedrock import BedrockConverseAdapter
from .openai_compat import OpenAICompatAdapter


def create_llm_adapter(
    provider: str | None = None,
    **kwargs: Any,
) -> OpenAICompatAdapter | AnthropicAdapter | BedrockConverseAdapter:
    """Instantiate an `LLMPort` adapter selected by `provider` or `LLM_PROVIDER`."""
    selected = (provider or os.getenv("LLM_PROVIDER", "openai_compat")).strip().lower()
    if selected in ("openai_compat", "openai", "azure", "foundry", "gemini", "local"):
        return OpenAICompatAdapter(**kwargs)
    if selected == "anthropic":
        return AnthropicAdapter(**kwargs)
    if selected in ("bedrock", "aws_bedrock"):
        return BedrockConverseAdapter(**kwargs)
    raise ValueError(f"Unsupported LLM_PROVIDER: {selected}")


__all__ = ["AnthropicAdapter", "BedrockConverseAdapter", "OpenAICompatAdapter", "create_llm_adapter"]
