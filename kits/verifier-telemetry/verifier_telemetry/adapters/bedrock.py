"""AWS Bedrock Converse API adapter built on `boto3` / `botocore`."""
from __future__ import annotations

import os
from typing import Any

from ..schemas import LLMMessage, LLMResponse


class BedrockConverseAdapter:
    """Calls Amazon Bedrock `converse` API using IAM/SigV4 (`boto3`) or an injected test client."""

    def __init__(
        self,
        *,
        region_name: str | None = None,
        model: str | None = None,
        client: Any | None = None,
    ) -> None:
        self.region_name = region_name or os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION") or "us-east-1"
        self.model = model or os.getenv("BEDROCK_MODEL_ID", "anthropic.claude-3-5-sonnet-20241022-v2:0")
        if client is not None:
            self._client = client
        else:
            import boto3

            self._client = boto3.client("bedrock-runtime", region_name=self.region_name)

    def generate(
        self,
        messages: list[LLMMessage],
        *,
        model: str | None = None,
        temperature: float = 0.0,
    ) -> LLMResponse:
        target_model = model or self.model
        system_blocks = [{"text": m.content} for m in messages if m.role == "system"]
        convo = [
            {"role": m.role, "content": [{"text": m.content}]}
            for m in messages
            if m.role != "system"
        ]
        request: dict[str, Any] = {
            "modelId": target_model,
            "messages": convo,
            "inferenceConfig": {"temperature": float(temperature), "maxTokens": 1024},
        }
        if system_blocks:
            request["system"] = system_blocks

        response = self._client.converse(**request)
        blocks = response.get("output", {}).get("message", {}).get("content", [])
        text = "".join(str(b.get("text", "")) for b in blocks if isinstance(b, dict) and "text" in b)
        usage = response.get("usage") or {}
        return LLMResponse(
            text=text,
            model=target_model,
            input_tokens=int(usage.get("inputTokens", 0)),
            output_tokens=int(usage.get("outputTokens", 0)),
        )
