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

DEFAULT_MODEL = "openai/gpt-6-luna"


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


TIER_MODELS = {
    "utility": "LECTUREPILOT_UTILITY_MODEL",
    "critic": "LECTUREPILOT_CRITIC_MODEL",
    "authoring": "LECTUREPILOT_AUTHORING_MODEL",
    "grading": "LECTUREPILOT_GRADING_MODEL",
    "review": "LECTUREPILOT_REVIEW_MODEL",
}

# Per base model, the model and reasoning effort each tier uses unless its environment
# variables say otherwise. OpenAI values come from benchmarks (docs/models.md); a tier
# missing here runs on the base model at low effort.
_OPENAI_ROUTES = {
    "grading": ("openai/gpt-6.2-sol", "low"),
    "authoring": ("openai/gpt-6.2-sol", "low"),
    "review": ("openai/gpt-6.3-astra", "medium"),
}
ROUTES: dict[str, dict[str, tuple[str, str]]] = {
    "openai/gpt-6-luna": _OPENAI_ROUTES,
    "openai/gpt-5.6-luna": _OPENAI_ROUTES,
    "anthropic/claude-sonnet-5-5": {
        "utility": ("anthropic/claude-haiku-5-5", "low"),
        "critic": ("anthropic/claude-opus-5-5", "high"),
        "authoring": ("anthropic/claude-opus-5-5", "high"),
        "grading": ("anthropic/claude-opus-5-5", "low"),
        "review": ("anthropic/claude-opus-5-5", "high"),
    },
}


def _route(settings: ProviderSettings, tier: str) -> tuple[str, str]:
    model, effort = ROUTES.get(settings.model, {}).get(tier, (settings.model, "low"))
    model = os.getenv(TIER_MODELS[tier], "").strip() or model
    effort = os.getenv(f"{TIER_MODELS[tier].removesuffix('_MODEL')}_EFFORT", "").strip() or effort
    return model, effort


def workload_settings(settings: ProviderSettings, tier: str) -> ProviderSettings:
    configured, _ = _route(settings, tier)
    if configured == settings.model:
        return settings
    return ProviderRegistry.from_env(configured).require_ready(
        [ProviderCapability.CHAT, ProviderCapability.STRUCTURED_JSON]
    )


def workload_effort(settings: ProviderSettings, tier: str | None) -> str:
    """Reasoning effort for a tier, given the base (not the tier's) settings."""
    return _route(settings, tier)[1] if tier else "low"
