import pytest

from lecturepilot.core.models import ProviderSettings
from lecturepilot.llm.providers import workload_settings, ProviderConfigurationError


@pytest.fixture
def primary():
    return ProviderSettings(
        provider="openai", model="openai/main", api_key_env="OPENAI_API_KEY", capabilities=set()
    )


def test_unset_tiers_preserve_explicit_primary_model(primary, monkeypatch):
    monkeypatch.delenv("LECTUREPILOT_UTILITY_MODEL", raising=False)
    monkeypatch.delenv("LECTUREPILOT_CRITIC_MODEL", raising=False)
    assert workload_settings(primary, "utility") is primary
    assert workload_settings(primary, "critic") is primary


def test_utility_model_requires_allowlist_and_its_own_credential(primary, monkeypatch):
    monkeypatch.setenv("LECTUREPILOT_UTILITY_MODEL", "gemini/utility")
    monkeypatch.setenv("LECTUREPILOT_ALLOWED_MODELS", "openai/main")
    with pytest.raises(ProviderConfigurationError, match="not allowed"):
        workload_settings(primary, "utility")
    monkeypatch.setenv("LECTUREPILOT_ALLOWED_MODELS", "openai/main,gemini/utility")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(ProviderConfigurationError, match="GEMINI_API_KEY"):
        workload_settings(primary, "utility")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    assert workload_settings(primary, "utility").model == "gemini/utility"


def test_critic_tier_selects_only_the_configured_model(primary, monkeypatch):
    monkeypatch.setenv("LECTUREPILOT_CRITIC_MODEL", "openai/critic")
    monkeypatch.setenv("LECTUREPILOT_ALLOWED_MODELS", "openai/main,openai/critic")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    assert workload_settings(primary, "critic").model == "openai/critic"


def test_routes_pick_a_tier_model_and_effort_that_env_can_override(monkeypatch):
    from lecturepilot.llm import providers

    for name in providers.TIER_MODELS.values():
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.removesuffix("_MODEL") + "_EFFORT", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    base = providers.ProviderRegistry("openai/base").require_ready([])
    monkeypatch.setitem(providers.ROUTES, "openai/base", {"grading": ("openai/strong", "medium")})
    assert workload_settings(base, "grading").model == "openai/strong"
    assert providers.workload_effort(base, "grading") == "medium"
    assert workload_settings(base, "utility") is base  # unrouted tiers keep the base model
    assert providers.workload_effort(base, "utility") == "low"
    assert providers.workload_effort(base, None) == "low"
    monkeypatch.setenv("LECTUREPILOT_GRADING_MODEL", "openai/other")
    monkeypatch.setenv("LECTUREPILOT_GRADING_EFFORT", "high")
    assert workload_settings(base, "grading").model == "openai/other"
    assert providers.workload_effort(base, "grading") == "high"


def test_the_grader_runs_on_the_grading_tier():
    from lecturepilot.study_api.answers import StoredAnswer
    from lecturepilot.study_api.grader import grade_call

    from study_api_support import _item, private

    item = _item("g", "free_response", private=private("g", ("k1", "k2")))
    assert grade_call(item, StoredAnswer(markdown="x"), []).tier == "grading"
