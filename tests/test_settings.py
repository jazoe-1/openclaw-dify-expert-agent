from openclaw_dify_expert_agent.infrastructure.config.settings import (
    DEFAULT_DOCKER_WORKFLOW_SERVICE_API_BASE_URL,
    Settings,
)


def test_workflow_service_api_base_url_uses_explicit_override() -> None:
    settings = Settings(
        dify_base_url="http://127.0.0.1",
        dify_workflow_service_api_base_url="http://custom-internal-host",
    )

    assert settings.workflow_service_api_base_url == "http://custom-internal-host"


def test_workflow_service_api_base_url_prefers_standard_docker_alias_for_local_dify() -> None:
    settings = Settings(
        dify_base_url="http://127.0.0.1",
        dify_workflow_service_api_base_url=None,
    )

    assert settings.workflow_service_api_base_url == DEFAULT_DOCKER_WORKFLOW_SERVICE_API_BASE_URL


def test_workflow_service_api_base_url_falls_back_to_public_base_for_remote_dify() -> None:
    settings = Settings(
        dify_base_url="https://dify.example.com",
        dify_workflow_service_api_base_url=None,
    )

    assert settings.workflow_service_api_base_url == "https://dify.example.com"
