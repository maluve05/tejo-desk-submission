"""Clean-room defense-in-depth starter for AI security hackathons."""

from .elevenlabs_voice import ContentAddressedTTSCache, ElevenLabsClient, VoiceService
from .security_gate import (
    DefensePipeline,
    DefenseResult,
    EgressSecretScrubber,
    GuardDecision,
    HashChainedAuditLog,
    InputGuard,
    ToolPolicyGate,
    normalize_text,
)

__all__ = [
    "ContentAddressedTTSCache",
    "DefensePipeline",
    "DefenseResult",
    "EgressSecretScrubber",
    "ElevenLabsClient",
    "GuardDecision",
    "HashChainedAuditLog",
    "InputGuard",
    "ToolPolicyGate",
    "VoiceService",
    "normalize_text",
]
