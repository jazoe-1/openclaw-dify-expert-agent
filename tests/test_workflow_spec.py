from pathlib import Path
from uuid import UUID

import json

from openclaw_dify_expert_agent.application.services.workflow_spec import WorkflowSpecService
from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus
from openclaw_dify_expert_agent.domain.workflow_spec import WorkflowSpec


class FakeDifyClient:
    def __init__(self) -> None:
        self.draft_inputs: dict[str, object] | None = None
        self.draft_files: list[dict[str, object]] | None = None
        self.create_calls = 0
        self.app_summary_calls: list[str] = []

    def login(self) -> ProbeResult:
        return ProbeResult(name="login", status=ProbeStatus.OK, detail="ok")

    def create_app(self, *, name: str, mode: str, description: str = "") -> tuple[ProbeResult, dict[str, str]]:
        self.create_calls += 1
        return (
            ProbeResult(name="create", status=ProbeStatus.OK, detail="ok"),
            {"id": "app-1", "name": name, "mode": mode},
        )

    def get_app_summary(self, app_id: str) -> tuple[ProbeResult, dict[str, str] | None]:
        self.app_summary_calls.append(app_id)
        return (
            ProbeResult(name="app_summary", status=ProbeStatus.OK, detail="ok"),
            {"id": app_id, "name": f"Existing {app_id}", "mode": "workflow"},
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
        inputs: dict[str, object],
        files: list[dict[str, object]] | None = None,
    ) -> tuple[ProbeResult, list[dict[str, object]]]:
        self.draft_inputs = inputs
        self.draft_files = files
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
        super().__init__()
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


class DraftRetryClient(FakeDifyClient):
    def __init__(self) -> None:
        super().__init__()
        self.run_calls = 0

    def run_draft_workflow(
        self,
        *,
        app_id: str,
        inputs: dict[str, object],
        files: list[dict[str, object]] | None = None,
    ) -> tuple[ProbeResult, list[dict[str, object]]]:
        self.run_calls += 1
        if self.run_calls == 1:
            return ProbeResult(name="run", status=ProbeStatus.ERROR, detail="connection timeout"), []
        return super().run_draft_workflow(app_id=app_id, inputs=inputs, files=files)


class PublishedCertificationClient(FakeDifyClient):
    def __init__(self, *, status: str = "succeeded") -> None:
        super().__init__()
        self.deleted_api_key_id: str | None = None
        self.published_user: str | None = None
        self.status = status

    def create_app_api_key(self, app_id: str) -> tuple[ProbeResult, dict[str, str]]:
        return (
            ProbeResult(name="create_api_key", status=ProbeStatus.OK, detail="ok"),
            {"id": "key-cert-1", "token": "app-token-cert-1"},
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
        if self.status == "succeeded":
            return (
                ProbeResult(name="published_run", status=ProbeStatus.OK, detail="ok"),
                {
                    "task_id": "task-published-cert-1",
                    "workflow_run_id": "run-published-cert-1",
                    "data": {"status": "succeeded", "outputs": {"text": "ok"}},
                },
            )
        return (
            ProbeResult(name="published_run", status=ProbeStatus.WARN, detail="published failed"),
            {
                "task_id": "task-published-cert-1",
                "workflow_run_id": "run-published-cert-1",
                "data": {"status": "failed", "error": "published failed"},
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


def test_workflow_spec_from_mapping_accepts_validation_inputs_without_query() -> None:
    spec = WorkflowSpec.from_mapping(
        {
            "app_name": "Spec Workflow",
            "validation_inputs": {"document_text": "hello", "analysis_goal": "summarize"},
            "graph": {"nodes": [], "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1}},
            "features": {"retriever_resource": {"enabled": False}},
        }
    )

    assert spec.validation_query == ""
    assert spec.resolved_validation_inputs()["document_text"] == "hello"


def test_workflow_spec_service_builds_and_runs() -> None:
    client = FakeDifyClient()
    service = WorkflowSpecService(client)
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
    assert client.draft_inputs == {"query": "Say hello."}


def test_workflow_spec_service_uses_structured_validation_inputs() -> None:
    client = FakeDifyClient()
    service = WorkflowSpecService(client)
    spec = WorkflowSpec.from_mapping(
        {
            "app_name": "Long Text Workflow",
            "validation_inputs": {"document_text": "full text", "analysis_goal": "summarize"},
            "graph": {"nodes": [], "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1}},
            "features": {"retriever_resource": {"enabled": False}},
        }
    )

    result = service.build_and_validate(spec)

    assert result.run_status == "succeeded"
    assert client.draft_inputs == {"document_text": "full text", "analysis_goal": "summarize"}


def test_workflow_spec_service_passes_validation_files() -> None:
    client = FakeDifyClient()
    service = WorkflowSpecService(client)
    spec = WorkflowSpec.from_mapping(
        {
            "app_name": "File Workflow",
            "validation_query": "unused",
            "validation_files": [{"type": "document", "transfer_method": "remote_url", "url": "https://example.com/a.pdf"}],
            "graph": {"nodes": [], "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1}},
            "features": {"retriever_resource": {"enabled": False}},
        }
    )

    result = service.build_and_validate(spec)

    assert result.run_status == "succeeded"
    assert client.draft_files == [{"type": "document", "transfer_method": "remote_url", "url": "https://example.com/a.pdf"}]


def test_workflow_spec_service_syncs_existing_target_app_without_creating_new_app() -> None:
    client = FakeDifyClient()
    service = WorkflowSpecService(client)
    spec = WorkflowSpec.from_mapping(
        {
            "app_name": "Ignored Name",
            "validation_query": "Say hello.",
            "target_app_id": "existing-app-1",
            "graph": {"nodes": [], "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1}},
            "features": {"retriever_resource": {"enabled": False}},
        }
    )

    result = service.build_and_validate(spec)

    assert result.run_status == "succeeded"
    assert result.app_id == "existing-app-1"
    assert result.app_name == "Existing existing-app-1"
    assert client.create_calls == 0
    assert client.app_summary_calls == ["existing-app-1"]


def test_workflow_spec_service_rejects_missing_target_app() -> None:
    class MissingTargetClient(FakeDifyClient):
        def get_app_summary(self, app_id: str) -> tuple[ProbeResult, dict[str, str] | None]:
            self.app_summary_calls.append(app_id)
            return (
                ProbeResult(name="app_summary", status=ProbeStatus.WARN, detail=f"App {app_id} was not found."),
                None,
            )

    client = MissingTargetClient()
    service = WorkflowSpecService(client)
    spec = WorkflowSpec.from_mapping(
        {
            "app_name": "Ignored Name",
            "validation_query": "Say hello.",
            "target_app_id": "missing-app",
            "graph": {"nodes": [], "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1}},
            "features": {"retriever_resource": {"enabled": False}},
        }
    )

    try:
        service.build_and_validate(spec)
    except RuntimeError as exc:
        assert "not found" in str(exc)
    else:  # pragma: no cover - defensive
        raise AssertionError("Expected missing target app to raise RuntimeError.")


def test_workflow_spec_service_rejects_target_app_mode_mismatch() -> None:
    class ModeMismatchClient(FakeDifyClient):
        def get_app_summary(self, app_id: str) -> tuple[ProbeResult, dict[str, str] | None]:
            self.app_summary_calls.append(app_id)
            return (
                ProbeResult(name="app_summary", status=ProbeStatus.OK, detail="ok"),
                {"id": app_id, "name": f"Existing {app_id}", "mode": "chat"},
            )

    client = ModeMismatchClient()
    service = WorkflowSpecService(client)
    spec = WorkflowSpec.from_mapping(
        {
            "app_name": "Ignored Name",
            "validation_query": "Say hello.",
            "target_app_id": "existing-app-1",
            "graph": {"nodes": [], "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1}},
            "features": {"retriever_resource": {"enabled": False}},
        }
    )

    try:
        service.build_and_validate(spec)
    except RuntimeError as exc:
        assert "requires 'workflow'" in str(exc)
    else:  # pragma: no cover - defensive
        raise AssertionError("Expected target app mode mismatch to raise RuntimeError.")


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


def test_workflow_spec_service_retries_transient_draft_failure() -> None:
    client = DraftRetryClient()
    service = WorkflowSpecService(client)
    spec = WorkflowSpec.from_mapping(
        {
            "app_name": "Retry Workflow",
            "validation_query": "Say hello.",
            "graph": {"nodes": [], "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1}},
            "features": {"retriever_resource": {"enabled": False}},
        }
    )

    result = service.build_and_validate(spec)

    assert result.run_status == "succeeded"
    assert client.run_calls == 2


def test_workflow_spec_normalizes_non_uuid_validation_user() -> None:
    spec = WorkflowSpec(
        app_name="Spec Workflow",
        validation_query="Say hello.",
        graph={"nodes": [], "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1}},
        features={"retriever_resource": {"enabled": False}},
        published_validation_user="ocde-validator",
    )

    assert str(UUID(spec.published_validation_user)) == spec.published_validation_user


def test_workflow_spec_service_certifies_published_runtime_after_publish() -> None:
    client = PublishedCertificationClient()
    service = WorkflowSpecService(client)
    spec = WorkflowSpec.from_mapping(
        {
            "app_name": "Certified Workflow",
            "validation_query": "Say hello.",
            "graph": {"nodes": [], "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1}},
            "features": {"retriever_resource": {"enabled": False}},
            "publish": True,
            "published_certification_required": True,
        }
    )

    result = service.build_and_validate(spec)

    assert result.run_status == "succeeded"
    assert result.published is True
    assert result.published_certified is True
    assert client.deleted_api_key_id == "key-cert-1"
    assert client.published_user is not None


def test_workflow_spec_service_fails_when_published_certification_fails() -> None:
    client = PublishedCertificationClient(status="failed")
    service = WorkflowSpecService(client)
    spec = WorkflowSpec.from_mapping(
        {
            "app_name": "Certified Workflow",
            "validation_query": "Say hello.",
            "graph": {"nodes": [], "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1}},
            "features": {"retriever_resource": {"enabled": False}},
            "publish": True,
            "published_certification_required": True,
        }
    )

    result = service.build_and_validate(spec)

    assert result.run_status == "failed"
    assert result.published is True
    assert result.published_certified is False
    assert result.published_certification_error == "published failed"
