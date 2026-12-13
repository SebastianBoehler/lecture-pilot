from __future__ import annotations

import os
from dataclasses import dataclass

from lecturepilot.core.models import ProviderCapability, ProviderSettings


class ProviderConfigurationError(RuntimeError):
    """Raised when the configured model cannot satisfy the harness contract."""


_PROVIDER_KEYS = {
    "anthropic": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "google": "GEMINI_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
}

_DEFAULT_CAPABILITIES = {
    ProviderCapability.CHAT,
    ProviderCapability.TOOL_CALLS,
    ProviderCapability.STRUCTURED_JSON,
}

DEFAULT_MODEL = "openai/gpt-5.6-luna"


@dataclass(frozen=True)
class ProviderRegistry:
    model: str

    @classmethod
    def from_env(cls, model: str | None = None) -> "ProviderRegistry":
        configured = model or os.getenv("LECTUREPILOT_MODEL") or DEFAULT_MODEL
        return cls(model=configured)

    @property
    def provider(self) -> str:
        if "/" not in self.model or not self.model.partition("/")[2].strip():
            raise ProviderConfigurationError("Model must include a provider prefix.")
        return self.model.split("/", 1)[0].lower()

    def require_ready(self, required: list[ProviderCapability]) -> ProviderSettings:
        if (allowed := allowed_models()) and self.model not in allowed:
            raise ProviderConfigurationError("Requested model is not allowed by the server.")
        key_env = _PROVIDER_KEYS.get(self.provider)
        if not key_env:
            raise ProviderConfigurationError(f"Unsupported provider prefix: {self.provider}")
        missing = [capability for capability in required if capability not in _DEFAULT_CAPABILITIES]
        if missing:
            names = ", ".join(item.value for item in missing)
            raise ProviderConfigurationError(
                f"Model {self.model} lacks required capabilities: {names}"
            )
        if not os.getenv(key_env, "").strip():
            raise ProviderConfigurationError(f"{key_env} is required for model {self.model}.")
        return ProviderSettings(
            provider=self.provider,
            model=self.model,
            api_key_env=key_env,
            capabilities=set(_DEFAULT_CAPABILITIES),
        )


def allowed_models() -> frozenset[str]:
    configured = os.getenv("LECTUREPILOT_ALLOWED_MODELS", "").strip()
    if configured:
        return frozenset(model.strip() for model in configured.split(",") if model.strip())
    return frozenset()


def workload_settings(settings: ProviderSettings, tier: str) -> ProviderSettings:
    env_names = {
        "utility": "LECTUREPILOT_UTILITY_MODEL",
        "critic": "LECTUREPILOT_CRITIC_MODEL",
        "authoring": "LECTUREPILOT_AUTHORING_MODEL",
    }
    configured = os.getenv(env_names[tier], "").strip()
    if not configured and settings.model == "anthropic/claude-sonnet-5-5":
        configured = (
            "anthropic/claude-haiku-5-5" if tier == "utility" else "anthropic/claude-opus-5-5"
        )
    if not configured or configured == settings.model:
        return settings
    return ProviderRegistry.from_env(configured).require_ready(
        [ProviderCapability.CHAT, ProviderCapability.STRUCTURED_JSON]
    )
