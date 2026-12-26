"""Activation gate and the only record a probe may emit."""

from collections.abc import Mapping
from typing import Annotated, Any, Literal

from pydantic import Field, SecretStr, SerializerFunctionWrapHandler, model_serializer

from app.contracts.common import Count, Wire

Provider = Literal["nvidia", "upstox", "nse_mcp"]
Code = Literal[
    "ELIGIBLE_UNVERIFIED",
    "SYNTHETIC_OK",
    # Activation, in the order checked
    "MODE_OFFLINE",
    "MODE_UNKNOWN",
    "PERMISSION_MISSING",
    "CREDENTIAL_MISSING",
    "TELEMETRY_ENABLED",
    "LIVE_TRANSPORT_DENIED",
    "PROBE_BUSY",
    # Transport
    "TIMEOUT",
    "RATE_LIMITED",
    "SOURCE_UNAVAILABLE",
    "CREDENTIAL_REJECTED",
    "REQUEST_REJECTED",
    "PROVIDER_ERROR",
    # Content
    "RESPONSE_TOO_LARGE",
    "INVALID_OUTPUT",
    "STALE_DATA",
    "OUTPUT_TRUNCATED",
    "TOOL_DENIED",
    "INVALID_ARGUMENT",
    "CAPABILITY_MISSING",
    "SCHEMA_DRIFT",
    "IDENTITY_MISMATCH",
]


class Diagnostic(Wire):
    """Allowlisted fields only, always marked synthetic. Provider text has nowhere to go."""

    evidence: Literal["synthetic_offline"] = "synthetic_offline"
    provider: Provider
    code: Code
    attempts: Count = 0
    elapsed_ms: Count = 0
    schema_fingerprint: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")] | None = None
    # MCP only. None means not observed. The count is the most seen in any attempt.
    unapproved_tools: Count | None = None
    handshake_changed: bool | None = None

    @model_serializer(mode="wrap")
    def _marked(self, dump: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """No dump option may leave the marker out."""
        return {"evidence": self.evidence, **dump(self)}


_ACCESS: dict[Provider, tuple[str, str]] = {
    "nvidia": ("QUANTORA_PROBE_NVIDIA_PERMITTED", "NVIDIA_API_KEY"),
    "upstox": ("QUANTORA_PROBE_UPSTOX_PERMITTED", "UPSTOX_ACCESS_TOKEN"),
    "nse_mcp": ("QUANTORA_PROBE_NSE_MCP_PERMITTED", "NSE_MCP_TOKEN"),
}
PROVIDERS = tuple(_ACCESS)

# LangSmith also honours the older V2 names, so checking LANGSMITH_TRACING alone is not enough.
_TRACING = (
    "LANGSMITH_TRACING",
    "LANGSMITH_TRACING_V2",
    "LANGCHAIN_TRACING",
    "LANGCHAIN_TRACING_V2",
    "LANGFUSE_TRACING_ENABLED",
)


def telemetry_off(env: Mapping[str, str]) -> bool:
    """Absent counts as off because the probes never construct an exporter."""
    return all(env.get(name, "false").lower() == "false" for name in _TRACING)


def gate(provider: Provider, env: Mapping[str, str]) -> SecretStr | Code:
    """Return the credential, or the first reason to refuse. Later checks are not evaluated."""
    mode = env.get("QUANTORA_MODE", "offline_replay")
    if mode == "offline_replay":
        return "MODE_OFFLINE"
    if mode != "connected_evaluation":
        return "MODE_UNKNOWN"
    permission, credential = _ACCESS[provider]
    if env.get(permission) != "true":
        return "PERMISSION_MISSING"
    secret = env.get(credential, "")
    if not secret or not secret.isascii() or not secret.isprintable() or " " in secret:
        return "CREDENTIAL_MISSING"
    if not telemetry_off(env):
        return "TELEMETRY_ENABLED"
    return SecretStr(secret)
