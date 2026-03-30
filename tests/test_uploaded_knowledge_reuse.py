from pathlib import Path

from openclaw_dify_expert_agent.application.services.expert_task_executor import (
    ExpertTaskExecutorService,
)
from openclaw_dify_expert_agent.domain.advanced_validation import KnowledgeValidationResult
from openclaw_dify_expert_agent.domain.expert import (
    TASK_ROUTE_BUILD_BLUEPRINT,
    TASK_ROUTE_REUSE_PUBLISHED,
    CapabilityBlueprint,
    ExpertTaskRequest,
    ExplorationMemory,
    TaskRouteDecision,
    WorkflowArtifactRecord,
)
from openclaw_dify_expert_agent.domain.quality import (
    ExpertQualityEvaluation,
    QualitySignal,
)
from openclaw_dify_expert_agent.domain.runtime_inputs import (
    RUNTIME_FILE_MODE_DATASET_BOUND,
    WorkflowInputContract,
)
from openclaw_dify_expert_agent.domain.workflow import MinimalWorkflowResult
from openclaw_dify_expert_agent.domain.workflow_spec import WorkflowSpecResult


class FakeState:
    def __init__(self) -> None:
        self.artifacts: list[WorkflowArtifactRecord] = []

    def list_workflow_artifacts(self) -> list[WorkflowArtifactRecord]:
        return list(self.artifacts)

    def upsert_workflow_artifact(self, record: WorkflowArtifactRecord):
        for index, item in enumerate(self.artifacts):
            if item.record_id == record.record_id:
                self.artifacts[index] = record
                return self.artifacts, Path("artifacts.json")
        self.artifacts.append(record)
        return self.artifacts, Path("artifacts.json")

    def increment_reuse(self, record_id: str) -> WorkflowArtifactRecord | None:
        for item in self.artifacts:
            if item.record_id == record_id:
                item.reuse_count += 1
                return item
        return None


class FakeMemoryService:
    def load(self) -> ExplorationMemory:
        return ExplorationMemory(generated_at="now", dify_base_url="http://localhost")


class FakeBlueprintRegistry:
    def __init__(self, blueprints: list[CapabilityBlueprint]) -> None:
        self._blueprints = blueprints

    def list_blueprints(self) -> list[CapabilityBlueprint]:
        return self._blueprints


class FakeRouter:
    def __init__(self, route: TaskRouteDecision) -> None:
        self._route = route

    def route(self, **_: object) -> TaskRouteDecision:
        return self._route


class FakePublishedWorkflows:
    def run(self, **_: object):
        raise AssertionError("dataset-bound sample reuse should rebuild instead of running the old published app")


class FakePublisher:
    def publish(self, *, result, marked_name: str = "v1", marked_comment: str = ""):
        result.published = True
        result.published_at = "now"
        return None, result


class FakeEvaluator:
    def evaluate(self, **_: object) -> ExpertQualityEvaluation:
        return ExpertQualityEvaluation(
            score=0.93,
            threshold=0.72,
            passed=True,
            summary="passed",
            signals=[
                QualitySignal("workflow_execution", 1.0, 0.35, True, "ok"),
                QualitySignal("output_presence", 1.0, 0.15, True, "ok"),
                QualitySignal("language_alignment", 1.0, 0.15, True, "ok"),
                QualitySignal("task_alignment", 1.0, 0.15, True, "ok"),
                QualitySignal("scenario_alignment", 1.0, 0.20, True, "ok"),
            ],
        )


class FakeTuner:
    def plan_next_attempt(self, **_: object):
        return None


class FakeKnowledgeValidation:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def create_sample_dataset_and_validate(self, **kwargs):
        self.calls.append(kwargs)
        return KnowledgeValidationResult(
            dataset_id="dataset-from-sample",
            dataset_name="sample",
            document_id="doc-1",
            document_name="sample.txt",
            indexing_status="completed",
            query=str(kwargs.get("validation_query") or ""),
            workflow_result=_to_spec_result(
                MinimalWorkflowResult(
                    app_id="rebuilt-sample-app",
                    app_name="Rebuilt Sample Knowledge",
                    mode="workflow",
                    model_provider="provider",
                    model_name="model",
                    draft_hash="draft-sample-rebuild",
                    run_status="succeeded",
                    run_outputs={"text": "OCDE"},
                )
            ),
        )


class DummyService:
    def __getattr__(self, name: str):
        raise AssertionError(f"Unexpected service call: {name}")


def _to_spec_result(result: MinimalWorkflowResult) -> WorkflowSpecResult:
    return WorkflowSpecResult(
        app_id=result.app_id,
        app_name=result.app_name,
        mode=result.mode,
        draft_hash=result.draft_hash,
        run_status=result.run_status,
        run_outputs=result.run_outputs,
        run_error=result.run_error,
        published=result.published,
        published_at=result.published_at,
    )


def test_executor_reuses_dataset_bound_knowledge_artifact_as_template_for_new_sample() -> None:
    blueprint = CapabilityBlueprint(
        blueprint_id="knowledge-api-zh",
        title="knowledge api",
        summary="knowledge",
        scenario="knowledge-api",
        build_strategy="knowledge-api",
        required_inputs=["knowledge_source"],
        required_capabilities=["knowledge-base", "http-service"],
    )
    route = TaskRouteDecision(
        action=TASK_ROUTE_REUSE_PUBLISHED,
        reason="reuse",
        artifact_record_id="artifact-1",
        required_capabilities=["knowledge-base", "http-service"],
        recommended_model_profile="balanced_text",
        confidence=1.0,
    )
    state = FakeState()
    state.artifacts = [
        WorkflowArtifactRecord(
            record_id="artifact-1",
            blueprint_id="knowledge-api-zh",
            scenario="knowledge-api",
            app_id="reused-app",
            app_name="Published Knowledge Template",
            mode="workflow",
            validation_query="query",
            capabilities=["knowledge-base", "http-service"],
            route_keywords=["knowledge", "dataset"],
            published=True,
            created_at="now",
            updated_at="now",
            bound_dataset_ids=["dataset-from-artifact"],
            input_contract=WorkflowInputContract(
                accepted_inputs=["query"],
                runtime_file_mode=RUNTIME_FILE_MODE_DATASET_BOUND,
                reusable_with_new_file_inputs=False,
            ),
        )
    ]
    knowledge_validation = FakeKnowledgeValidation()
    executor = ExpertTaskExecutorService(
        state=state,
        memory=FakeMemoryService(),
        blueprints=FakeBlueprintRegistry([blueprint]),
        router=FakeRouter(route),
        published_workflows=FakePublishedWorkflows(),
        publisher=FakePublisher(),
        evaluator=FakeEvaluator(),
        tuner=FakeTuner(),
        minimal_workflow=DummyService(),
        http_workflow=DummyService(),
        tool_workflow=DummyService(),
        knowledge_validation=knowledge_validation,
        complex_workflow=DummyService(),
        advanced_nodes=DummyService(),
    )

    result = executor.execute(
        ExpertTaskRequest(
            task="Reuse the existing knowledge workflow for this uploaded knowledge sample.",
            app_name="knowledge",
            sample_path="sample.txt",
            validation_query="Answer the project code with evidence.",
            publish_workflow=False,
            prefer_reuse=True,
            workflow_mode="api-retrieval",
        )
    )

    assert result.run_status == "succeeded"
    assert result.quality_gate_passed is True
    assert result.route.action == TASK_ROUTE_BUILD_BLUEPRINT
    assert result.route.blueprint_id == "knowledge-api-zh"
    assert result.reused_artifact is not None
    assert result.reused_artifact.record_id == "artifact-1"
    assert state.artifacts[0].reuse_count == 1
    assert knowledge_validation.calls
    assert str(knowledge_validation.calls[0]["sample_path"]) == "sample.txt"
