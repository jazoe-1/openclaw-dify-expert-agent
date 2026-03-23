from openclaw_dify_expert_agent.application.services.llm_model_selection import (
    LLMModelSelectionService,
)
from openclaw_dify_expert_agent.domain.expert import (
    MODEL_PROFILE_BALANCED_TEXT,
    MODEL_PROFILE_SMALL_TEXT,
)
from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus


class FakeDifyClient:
    def get_ranked_llm_models(self) -> tuple[ProbeResult, list[dict[str, object]]]:
        return (
            ProbeResult(name="models", status=ProbeStatus.OK, detail="ok"),
            [
                {"provider": "provider-a", "model": "qwen3:32b", "mode": "chat", "status": "active"},
                {"provider": "provider-a", "model": "qwen3:8b", "mode": "chat", "status": "active"},
                {"provider": "provider-b", "model": "gemini-2.0-flash-lite", "mode": "chat", "status": "active"},
                {"provider": "provider-c", "model": "qwen2.5-vl:7b", "mode": "chat", "status": "active"},
            ],
        )


class FakeLoginDifyClient(FakeDifyClient):
    def __init__(self) -> None:
        self.login_calls = 0

    def login(self) -> ProbeResult:
        self.login_calls += 1
        return ProbeResult(name="login", status=ProbeStatus.OK, detail="ok")


class FakeProviderPenaltyClient:
    def login(self) -> ProbeResult:
        return ProbeResult(name="login", status=ProbeStatus.OK, detail="ok")

    def get_ranked_llm_models(self) -> tuple[ProbeResult, list[dict[str, object]]]:
        return (
            ProbeResult(name="models", status=ProbeStatus.OK, detail="ok"),
            [
                {
                    "provider": "langgenius/openrouter/openrouter",
                    "model": "openai/gpt-4.1-nano",
                    "mode": "chat",
                    "status": "active",
                },
                {
                    "provider": "langgenius/gemini/google",
                    "model": "gemini-2.0-flash-lite",
                    "mode": "chat",
                    "status": "active",
                },
            ],
        )


def test_small_text_profile_prefers_smaller_non_multimodal_models() -> None:
    probe, model = LLMModelSelectionService(FakeDifyClient()).select_model(
        profile=MODEL_PROFILE_SMALL_TEXT,
    )

    assert probe.status == ProbeStatus.OK
    assert model is not None
    assert model["model"] == "gemini-2.0-flash-lite"


def test_balanced_text_profile_prefers_mid_sized_text_models() -> None:
    probe, model = LLMModelSelectionService(FakeDifyClient()).select_model(
        profile=MODEL_PROFILE_BALANCED_TEXT,
    )

    assert probe.status == ProbeStatus.OK
    assert model is not None
    assert model["model"] == "qwen3:8b"


def test_model_selection_logs_in_when_client_supports_it() -> None:
    client = FakeLoginDifyClient()

    probe, model = LLMModelSelectionService(client).select_model(profile=MODEL_PROFILE_SMALL_TEXT)

    assert probe.status == ProbeStatus.OK
    assert model is not None
    assert client.login_calls == 1


def test_small_text_profile_penalizes_openrouter_aggregator_models() -> None:
    probe, model = LLMModelSelectionService(FakeProviderPenaltyClient()).select_model(
        profile=MODEL_PROFILE_SMALL_TEXT,
    )

    assert probe.status == ProbeStatus.OK
    assert model is not None
    assert model["provider"] == "langgenius/gemini/google"


def test_size_estimation_does_not_treat_gemini_as_mini() -> None:
    service = LLMModelSelectionService(FakeDifyClient())

    assert service._estimated_model_size("gemini-2.0-flash-lite") == 3.0
    assert service._estimated_model_size("gemini-1.5-flash") == 5.0
