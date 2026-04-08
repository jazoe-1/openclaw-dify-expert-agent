from openclaw_dify_expert_agent.application.services.minimal_workflow import MinimalWorkflowService
from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus
from openclaw_dify_expert_agent.domain.workflow import MinimalWorkflowRequest


class FakeDifyClient:
    def __init__(self) -> None:
        self.draft_hashes = iter(["draft-hash-1", "draft-hash-2"])
        self.sync_hashes: list[str | None] = []
        self.create_calls = 0
        self.app_summary_calls: list[str] = []

    def login(self) -> ProbeResult:
        return ProbeResult(name="login", status=ProbeStatus.OK, detail="ok")

    def get_ranked_llm_models(self) -> tuple[ProbeResult, list[dict[str, str]]]:
        return (
            ProbeResult(name="models", status=ProbeStatus.OK, detail="ok"),
            [{"provider": "provider-a", "model": "model-a"}],
        )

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
            {"hash": next(self.draft_hashes)},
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
        self.sync_hashes.append(draft_hash)
        if len(self.sync_hashes) == 1:
            return (
                ProbeResult(
                    name="sync",
                    status=ProbeStatus.ERROR,
                    detail="Draft sync failed with 400: draft_workflow_not_sync",
                ),
                None,
            )
        return (
            ProbeResult(name="sync", status=ProbeStatus.OK, detail="ok"),
            {"hash": "draft-hash-3"},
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
                    "data": {
                        "status": "succeeded",
                        "outputs": {"text": "hello"},
                    },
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


def test_build_and_validate_refreshes_draft_hash_on_conflict() -> None:
    service = MinimalWorkflowService(FakeDifyClient())

    result = service.build_and_validate(
        MinimalWorkflowRequest(
            app_name="Test Workflow",
            validation_query="Say hello.",
        )
    )

    assert result.run_status == "succeeded"
    assert result.draft_hash == "draft-hash-3"
    assert service._dify.sync_hashes == ["draft-hash-1", "draft-hash-2"]


def test_build_and_validate_syncs_existing_target_app_without_creating_new_app() -> None:
    client = FakeDifyClient()
    service = MinimalWorkflowService(client)

    result = service.build_and_validate(
        MinimalWorkflowRequest(
            app_name="Ignored Name",
            validation_query="Say hello.",
            target_app_id="existing-app-1",
        )
    )

    assert result.run_status == "succeeded"
    assert result.app_id == "existing-app-1"
    assert result.app_name == "Existing existing-app-1"
    assert client.create_calls == 0
    assert client.app_summary_calls == ["existing-app-1"]


def test_build_and_validate_rejects_non_workflow_target_app() -> None:
    class NonWorkflowTargetClient(FakeDifyClient):
        def get_app_summary(self, app_id: str) -> tuple[ProbeResult, dict[str, str] | None]:
            self.app_summary_calls.append(app_id)
            return (
                ProbeResult(name="app_summary", status=ProbeStatus.OK, detail="ok"),
                {"id": app_id, "name": f"Existing {app_id}", "mode": "chat"},
            )

    client = NonWorkflowTargetClient()
    service = MinimalWorkflowService(client)

    try:
        service.build_and_validate(
            MinimalWorkflowRequest(
                app_name="Ignored Name",
                validation_query="Say hello.",
                target_app_id="existing-app-1",
            )
        )
    except RuntimeError as exc:
        assert "not a workflow app" in str(exc)
    else:  # pragma: no cover - defensive
        raise AssertionError("Expected target app mode mismatch to raise RuntimeError.")
