from pathlib import Path
from uuid import UUID

import json

from openclaw_dify_expert_agent.application.services.workflow_spec import WorkflowSpecService
from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus
from openclaw_dify_expert_agent.domain.workflow_spec import WorkflowSpec


class FakeDifyClient:
    def login(self) -> ProbeResult:
        return ProbeResult(name="login", status=ProbeStatus.OK, detail="ok")

    def create_app(self, *, name: str, mode: str, description: str = "") -> tuple[ProbeResult, dict[str, str]]:
        return (
            ProbeResult(name="create", status=ProbeStatus.OK, detail="ok"),
            {"id": "app-1", "name": name, "mode": mode},
        )

    def get_draft_workflow(self, app_id: str) -> tuple[ProbeResult, dict[str, str]]:
        return (
            ProbeResult(name="draft", status=ProbeStatus.OK, detail="ok"),
            {"hash": "draft-hash-1"},
        )

    def sync_draft_workflow(
        self,
        *,
        app_id: str,
        graph: dict[str, object],
        features: dict[str, object],
        environment_variables: list[dict[str, object]] | None = None,
        conversation_variables: list[dict[str, object]] | None = None,
        draft_hash: str | None = None,
    ) -> tuple[ProbeResult, dict[str, str] | None]:
        return (
            ProbeResult(name="sync", status=ProbeStatus.OK, detail="ok"),
            {"hash": "draft-hash-2"},
        )

    def run_draft_workflow(
        self,
        *,
        app_id: str,
        inputs: dict[str, str],
        files: list[dict[str, object]] | None = None,
    ) -> tuple[ProbeResult, list[dict[str, object]]]:
        return (
            ProbeResult(name="run", status=ProbeStatus.OK, detail="ok"),
            [
                {
                    "event": "workflow_finished",
                    "workflow_run_id": "run-1",
                    "task_id": "task-1",
                    "data": {"status": "succeeded", "outputs": {"text": "ok"}},
                }
            ],
        )

    def publish_workflow(
        self,
        *,
        app_id: str,
        marked_name: str = "",
        marked_comment: str = "",
    ) -> tuple[ProbeResult, dict[str, str]]:
        return (
            ProbeResult(name="publish", status=ProbeStatus.OK, detail="ok"),
            {"created_at": "now"},
        )


class DraftFailureFallbackClient(FakeDifyClient):
    def __init__(self) -> None:
        self.deleted_api_key_id: str | None = None
        self.published_user: str | None = None

    def run_draft_workflow(
        self,
        *,
        app_id: str,
        inputs: dict[str, str],
        files: list[dict[str, object]] | None = None,
    ) -> tuple[ProbeResult, list[dict[str, object]]]:
        return (
            ProbeResult(name="run", status=ProbeStatus.WARN, detail="draft failed"),
            [
                {
                    "event": "workflow_finished",
                    "workflow_run_id": "run-draft-1",
                    "task_id": "task-draft-1",
                    "data": {"status": "failed", "error": "draft failed"},
                }
            ],
        )

    def create_app_api_key(self, app_id: str) -> tuple[ProbeResult, dict[str, str]]:
        return (
            ProbeResult(name="create_api_key", status=ProbeStatus.OK, detail="ok"),
            {"id": "key-1", "token": "app-token-1"},
        )

    def delete_app_api_key(self, app_id: str, api_key_id: str) -> ProbeResult:
        self.deleted_api_key_id = api_key_id
        return ProbeResult(name="delete_api_key", status=ProbeStatus.OK, detail="ok")

    def run_published_workflow(
        self,
        *,
        app_token: str,
        inputs: dict[str, object],
        user: str,
        files: list[dict[str, object]] | None = None,
    ) -> tuple[ProbeResult, dict[str, object]]:
        self.published_user = user
        return (
            ProbeResult(name="published_run", status=ProbeStatus.OK, detail="ok"),
            {
                "task_id": "task-published-1",
                "workflow_run_id": "run-published-1",
                "data": {"status": "succeeded", "outputs": {"text": "ok"}},
            },
        )


def test_workflow_spec_from_mapping_requires_core_fields() -> None:
    spec = WorkflowSpec.from_mapping(
        {
            "app_name": "Spec Workflow",
            "validation_query": "Say hello.",
            "graph": {"nodes": [], "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1}},
            "features": {"retriever_resource": {"enabled": False}},
        }
    )

    assert spec.app_name == "Spec Workflow"
    assert spec.mode == "workflow"


def test_workflow_spec_service_builds_and_runs() -> None:
    service = WorkflowSpecService(FakeDifyClient())
    spec = WorkflowSpec.from_mapping(
        {
            "app_name": "Spec Workflow",
            "validation_query": "Say hello.",
            "graph": {"nodes": [], "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1}},
            "features": {"retriever_resource": {"enabled": False}},
            "publish": True,
        }
    )

    result = service.build_and_validate(spec)

    assert result.run_status == "succeeded"
    assert result.published is True
    assert result.draft_hash == "draft-hash-2"


def test_workflow_spec_service_can_fallback_to_published_validation() -> None:
    client = DraftFailureFallbackClient()
    service = WorkflowSpecService(client)
    spec = WorkflowSpec.from_mapping(
        {
            "app_name": "Spec Workflow",
            "validation_query": "Say hello.",
            "graph": {"nodes": [], "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1}},
            "features": {"retriever_resource": {"enabled": False}},
            "fallback_to_published_on_failure": True,
            "published_validation_user": "ocde-validator",
        }
    )

    result = service.build_and_validate(spec)

    assert result.run_status == "succeeded"
    assert result.run_source == "published"
    assert result.published is True
    assert client.deleted_api_key_id == "key-1"
    assert client.published_user is not None
    assert str(UUID(client.published_user)) == client.published_user


def test_workflow_spec_normalizes_non_uuid_validation_user() -> None:
    spec = WorkflowSpec(
        app_name="Spec Workflow",
        validation_query="Say hello.",
        graph={"nodes": [], "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1}},
        features={"retriever_resource": {"enabled": False}},
        published_validation_user="ocde-validator",
    )

    assert str(UUID(spec.published_validation_user)) == spec.published_validation_user
