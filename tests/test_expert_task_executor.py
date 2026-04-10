from pathlib import Path

from openclaw_dify_expert_agent.application.services.expert_task_executor import (
    ExpertTaskExecutorService,
)
from openclaw_dify_expert_agent.domain.expert import (
    TASK_ROUTE_BUILD_BLUEPRINT,
    TASK_ROUTE_REUSE_PUBLISHED,
    CapabilityBlueprint,
    ExpertTaskRequest,
    ExplorationMemory,
    TaskRouteDecision,
    WorkflowArtifactRecord,
)
from openclaw_dify_expert_agent.domain.feasibility import RISK_LEVEL_HIGH, TaskFeasibilityProfile
from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus
from openclaw_dify_expert_agent.domain.quality import (
    ExpertQualityEvaluation,
    QualitySignal,
    WorkflowTuningPlan,
)
from openclaw_dify_expert_agent.domain.advanced_validation import (
    AdvancedNodeValidationSuiteResult,
    KnowledgeValidationResult,
    NamedWorkflowValidationResult,
)
from openclaw_dify_expert_agent.domain.runtime_inputs import (
    RUNTIME_FILE_MODE_DATASET_BOUND,
    RuntimeFileReference,
    WorkflowInputContract,
)
from openclaw_dify_expert_agent.domain.task_execution import TaskExecutionPlan, TaskExecutionStage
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
        self.requests = []

    def route(self, **kwargs: object) -> TaskRouteDecision:
        self.requests.append(kwargs.get("request"))
        return self._route


class FakePublishedWorkflows:
    def run(self, **_: object):
        raise AssertionError("published workflows should not be used in this test")


class FakeReusePublishedWorkflows:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def run(self, **kwargs: object):
        self.calls.append(kwargs)
        return WorkflowSpecResult(
            app_id="reused-app",
            app_name="Published Reuse",
            mode="workflow",
            draft_hash="draft-reuse",
            run_source="published",
            run_status="succeeded",
            run_outputs={"text": "无法确认。"},
        )


class FakeCertificationPublishedWorkflows:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def run(self, **kwargs: object):
        self.calls.append(kwargs)
        return WorkflowSpecResult(
            app_id=str(kwargs.get("app_id") or "published-app"),
            app_name=str(kwargs.get("app_name") or "Published App"),
            mode=str(kwargs.get("mode") or "workflow"),
            draft_hash="",
            run_source="published",
            run_status="succeeded",
            run_outputs={"text": "certified"},
        )


class FakePublisher:
    def __init__(self) -> None:
        self.calls = 0

    def publish(self, *, result, marked_name: str = "v1", marked_comment: str = ""):
        self.calls += 1
        result.published = True
        result.published_at = "now"
        return ProbeResult(name="publish", status=ProbeStatus.OK, detail="ok"), result


class FakeEvaluator:
    def __init__(self, evaluations: list[ExpertQualityEvaluation]) -> None:
        self._evaluations = list(evaluations)

    def evaluate(self, **_: object) -> ExpertQualityEvaluation:
        return self._evaluations.pop(0)


class FakeTuner:
    def __init__(self, plans: list[WorkflowTuningPlan | None]) -> None:
        self._plans = list(plans)

    def plan_next_attempt(self, **_: object) -> WorkflowTuningPlan | None:
        return self._plans.pop(0)


class FakeMinimalWorkflow:
    def __init__(self, results: list[MinimalWorkflowResult]) -> None:
        self._results = list(results)
        self.requests = []

    def build_and_validate(self, request):
        self.requests.append(request)
        return self._results.pop(0)


class FakeLongTextWorkflow:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def build_and_validate(self, **kwargs):
        self.calls.append(kwargs)
        return WorkflowSpecResult(
            app_id="long-text-app",
            app_name="Long Text App",
            mode="workflow",
            draft_hash="draft-long-text",
            run_source="draft",
            run_status="succeeded",
            run_outputs={"text": "中文长文本分析结果"},
        )


class DummyService:
    def __getattr__(self, name: str):
        raise AssertionError(f"Unexpected service call: {name}")


class FakeKnowledgeValidation:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def build_existing_dataset_workflow(self, **kwargs):
        self.calls.append(kwargs)
        return _to_spec_result(
            MinimalWorkflowResult(
                app_id=str(kwargs.get("target_app_id") or "rebuilt-app"),
                app_name=str(kwargs.get("target_app_id") or "Rebuilt Knowledge"),
                mode="workflow",
                model_provider="provider",
                model_name="model",
                draft_hash="draft-rebuild",
                run_status="succeeded",
                run_outputs={"text": "项目代号是 OCDE。"},
            )
        )


    def create_sample_dataset_and_validate(self, **kwargs):
        self.calls.append(kwargs)
        workflow_result = _to_spec_result(
            MinimalWorkflowResult(
                app_id=str(kwargs.get("target_app_id") or "rebuilt-sample-app"),
                app_name=str(kwargs.get("target_app_id") or "Rebuilt Sample Knowledge"),
                mode="workflow",
                model_provider="provider",
                model_name="model",
                draft_hash="draft-sample-rebuild",
                run_status="succeeded",
                run_outputs={"text": "OCDE"},
            )
        )
        return KnowledgeValidationResult(
            dataset_id="dataset-from-sample",
            dataset_name="sample",
            document_id="document-from-sample",
            document_name="sample.txt",
            indexing_status="completed",
            query=str(kwargs.get("validation_query") or ""),
            workflow_result=workflow_result,
        )


def _evaluation(*, passed: bool, score: float) -> ExpertQualityEvaluation:
    return ExpertQualityEvaluation(
        score=score,
        threshold=0.72,
        passed=passed,
        summary="ok" if passed else "needs tuning",
        signals=[
            QualitySignal("workflow_execution", 1.0, 0.35, True, "ok"),
            QualitySignal("output_presence", 1.0, 0.15, True, "ok"),
            QualitySignal("language_alignment", 1.0 if passed else 0.0, 0.15, passed, "lang"),
            QualitySignal("task_alignment", 1.0 if passed else 0.2, 0.15, passed, "task"),
            QualitySignal("scenario_alignment", 1.0 if passed else 0.2, 0.20, passed, "scenario"),
        ],
    )


def _minimal_result(*, app_id: str, text: str) -> MinimalWorkflowResult:
    return MinimalWorkflowResult(
        app_id=app_id,
        app_name=f"App {app_id}",
        mode="workflow",
        model_provider="provider",
        model_name="model",
        draft_hash=f"draft-{app_id}",
        run_status="succeeded",
        run_outputs={"text": text},
    )


def _to_spec_result(result: MinimalWorkflowResult):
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


def _executor(*, minimal_results, evaluations, plans):
    blueprint = CapabilityBlueprint(
        blueprint_id="minimal-chat-zh",
        title="最小工作流",
        summary="minimal",
        scenario="minimal",
        build_strategy="minimal",
        required_capabilities=["llm"],
    )
    route = TaskRouteDecision(
        action=TASK_ROUTE_BUILD_BLUEPRINT,
        reason="build",
        blueprint_id="minimal-chat-zh",
        required_capabilities=["llm"],
        recommended_model_profile="small_text",
        confidence=1.0,
    )
    state = FakeState()
    publisher = FakePublisher()
    router = FakeRouter(route)
    minimal_workflow = FakeMinimalWorkflow(minimal_results)
    executor = ExpertTaskExecutorService(
        state=state,
        memory=FakeMemoryService(),
        blueprints=FakeBlueprintRegistry([blueprint]),
        router=router,
        published_workflows=FakePublishedWorkflows(),
        publisher=publisher,
        evaluator=FakeEvaluator(evaluations),
        tuner=FakeTuner(plans),
        minimal_workflow=minimal_workflow,
        http_workflow=DummyService(),
        tool_workflow=DummyService(),
        knowledge_validation=DummyService(),
        complex_workflow=DummyService(),
        advanced_nodes=DummyService(),
    )
    return executor, state, publisher, router, minimal_workflow


def test_executor_auto_tunes_before_publish_and_register() -> None:
    executor, state, publisher, _, _ = _executor(
        minimal_results=[
            _minimal_result(app_id="app-1", text="OCDE"),
            _minimal_result(app_id="app-2", text="项目代号是 OCDE。"),
        ],
        evaluations=[_evaluation(passed=False, score=0.45), _evaluation(passed=True, score=0.91)],
        plans=[
            WorkflowTuningPlan(
                strategy="strengthen_chinese_output",
                reason="need chinese",
                request_overrides={"model_profile": "balanced_text"},
            )
        ],
    )

    result = executor.execute(
        ExpertTaskRequest(
            task="请用简体中文回答项目代号",
            app_name="最小工作流",
            publish_workflow=True,
            auto_tune=True,
            max_tuning_rounds=1,
        )
    )

    assert result.run_status == "succeeded"
    assert result.quality_gate_passed is True
    assert result.registered_artifact is not None
    assert result.workflow_result is not None
    assert result.workflow_result.published is True
    assert len(result.tuning_attempts) == 1
    assert publisher.calls == 1
    assert len(state.artifacts) == 1


def test_executor_blocks_publish_when_quality_gate_fails() -> None:
    executor, state, publisher, _, _ = _executor(
        minimal_results=[_minimal_result(app_id="app-1", text="OCDE")],
        evaluations=[_evaluation(passed=False, score=0.40)],
        plans=[],
    )

    result = executor.execute(
        ExpertTaskRequest(
            task="请用简体中文回答项目代号",
            app_name="最小工作流",
            publish_workflow=True,
            auto_tune=False,
        )
    )

    assert result.run_status == "failed"
    assert result.quality_gate_passed is False
    assert result.registered_artifact is None
    assert result.run_error is not None and "Quality gate failed" in result.run_error
    assert publisher.calls == 0
    assert state.artifacts == []


def test_executor_rebuilds_reuse_failure_with_artifact_dataset_context() -> None:
    blueprint = CapabilityBlueprint(
        blueprint_id="knowledge-native-zh",
        title="知识工作流",
        summary="knowledge",
        scenario="knowledge-native",
        build_strategy="knowledge-native",
        required_inputs=["knowledge_source"],
        required_capabilities=["knowledge-base"],
    )
    route = TaskRouteDecision(
        action=TASK_ROUTE_REUSE_PUBLISHED,
        reason="reuse",
        artifact_record_id="artifact-1",
        required_capabilities=["knowledge-base"],
        recommended_model_profile="small_text",
        confidence=1.0,
    )
    state = FakeState()
    state.artifacts = [
        WorkflowArtifactRecord(
            record_id="artifact-1",
            blueprint_id="knowledge-native-zh",
            scenario="knowledge-native",
            app_id="reused-app",
            app_name="已发布知识工作流",
            mode="workflow",
            validation_query="请回答项目代号",
            capabilities=["knowledge-base"],
            route_keywords=["知识库"],
            node_types=["start", "knowledge-retrieval", "llm", "end"],
            bound_dataset_ids=["dataset-from-artifact"],
            published=True,
            created_at="now",
            updated_at="now",
        )
    ]
    knowledge_validation = FakeKnowledgeValidation()
    executor = ExpertTaskExecutorService(
        state=state,
        memory=FakeMemoryService(),
        blueprints=FakeBlueprintRegistry([blueprint]),
        router=FakeRouter(route),
        published_workflows=FakeReusePublishedWorkflows(),
        publisher=FakePublisher(),
        evaluator=FakeEvaluator([_evaluation(passed=False, score=0.30), _evaluation(passed=True, score=0.92)]),
        tuner=FakeTuner([]),
        minimal_workflow=DummyService(),
        http_workflow=DummyService(),
        tool_workflow=DummyService(),
        knowledge_validation=knowledge_validation,
        complex_workflow=DummyService(),
        advanced_nodes=DummyService(),
    )

    result = executor.execute(
        ExpertTaskRequest(
            task="请优先复用已有知识工作流，并回答项目代号。",
            app_name="知识工作流",
            validation_query="请回答项目代号",
            publish_workflow=False,
        )
    )

    assert result.run_status == "succeeded"
    assert result.quality_gate_passed is True
    assert knowledge_validation.calls
    assert knowledge_validation.calls[0]["dataset_id"] == "dataset-from-artifact"
    assert result.execution_trace is not None
    assert result.execution_trace.execution_mode == "rebuild_from_reusable_artifact"
    assert result.execution_trace.initial_action == TASK_ROUTE_REUSE_PUBLISHED
    assert result.execution_trace.final_action == TASK_ROUTE_BUILD_BLUEPRINT
    assert result.execution_trace.artifact_usage == "rebuilt_from_template"


def test_executor_can_upgrade_blueprint_during_auto_tuning() -> None:
    knowledge_native = CapabilityBlueprint(
        blueprint_id="knowledge-native-zh",
        title="knowledge native",
        summary="knowledge",
        scenario="knowledge-native",
        build_strategy="knowledge-native",
        required_inputs=["knowledge_source"],
        required_capabilities=["knowledge-base"],
    )
    knowledge_api = CapabilityBlueprint(
        blueprint_id="knowledge-api-zh",
        title="knowledge api",
        summary="knowledge",
        scenario="knowledge-api",
        build_strategy="knowledge-api",
        required_inputs=["knowledge_source"],
        required_capabilities=["knowledge-base", "http-service"],
    )
    route = TaskRouteDecision(
        action=TASK_ROUTE_BUILD_BLUEPRINT,
        reason="build",
        blueprint_id="knowledge-native-zh",
        required_capabilities=["knowledge-base"],
        recommended_model_profile="small_text",
        confidence=1.0,
    )
    knowledge_validation = FakeKnowledgeValidation()
    executor = ExpertTaskExecutorService(
        state=FakeState(),
        memory=FakeMemoryService(),
        blueprints=FakeBlueprintRegistry([knowledge_native, knowledge_api]),
        router=FakeRouter(route),
        published_workflows=FakePublishedWorkflows(),
        publisher=FakePublisher(),
        evaluator=FakeEvaluator([_evaluation(passed=False, score=0.30), _evaluation(passed=True, score=0.91)]),
        tuner=FakeTuner(
            [
                WorkflowTuningPlan(
                    strategy="upgrade_blueprint:knowledge-api-zh",
                    reason="upgrade to api retrieval",
                    target_blueprint_id="knowledge-api-zh",
                )
            ]
        ),
        minimal_workflow=DummyService(),
        http_workflow=DummyService(),
        tool_workflow=DummyService(),
        knowledge_validation=knowledge_validation,
        complex_workflow=DummyService(),
        advanced_nodes=DummyService(),
    )

    result = executor.execute(
        ExpertTaskRequest(
            task="Use the knowledge source to answer the project code.",
            app_name="knowledge",
            dataset_id="dataset-1",
            publish_workflow=False,
            auto_tune=True,
            max_tuning_rounds=1,
        )
    )

    assert result.run_status == "succeeded"
    assert result.quality_gate_passed is True
    assert result.route.blueprint_id == "knowledge-api-zh"
    assert len(knowledge_validation.calls) == 2
    assert knowledge_validation.calls[0]["workflow_mode"] == "native"
    assert knowledge_validation.calls[1]["workflow_mode"] == "api-retrieval"
    assert result.tuning_attempts[0].target_blueprint_id == "knowledge-api-zh"
    assert result.execution_trace is not None
    assert result.execution_trace.initial_blueprint_id == "knowledge-native-zh"
    assert result.execution_trace.final_blueprint_id == "knowledge-api-zh"
    assert result.execution_trace.upgrade_applied is True
    assert result.execution_trace.blueprint_lineage == ["knowledge-native-zh", "knowledge-api-zh"]


def test_executor_skips_tuning_blueprint_that_introduces_missing_inputs() -> None:
    long_text = CapabilityBlueprint(
        blueprint_id="long-text-analysis-zh",
        title="long text",
        summary="long text",
        scenario="long-text-analysis",
        build_strategy="long-text-analysis",
        required_inputs=["document_source"],
        required_capabilities=["iteration", "llm"],
    )
    knowledge_api = CapabilityBlueprint(
        blueprint_id="knowledge-api-zh",
        title="knowledge api",
        summary="knowledge",
        scenario="knowledge-api",
        build_strategy="knowledge-api",
        required_inputs=["knowledge_source"],
        required_capabilities=["knowledge-base", "http-service"],
    )
    route = TaskRouteDecision(
        action=TASK_ROUTE_BUILD_BLUEPRINT,
        reason="build",
        blueprint_id="long-text-analysis-zh",
        required_capabilities=["iteration", "llm"],
        recommended_model_profile="balanced_text",
        confidence=1.0,
    )
    executor = ExpertTaskExecutorService(
        state=FakeState(),
        memory=FakeMemoryService(),
        blueprints=FakeBlueprintRegistry([long_text, knowledge_api]),
        router=FakeRouter(route),
        published_workflows=FakePublishedWorkflows(),
        publisher=FakePublisher(),
        evaluator=FakeEvaluator([_evaluation(passed=False, score=0.40)]),
        tuner=FakeTuner(
            [
                WorkflowTuningPlan(
                    strategy="upgrade_blueprint:knowledge-api-zh",
                    reason="upgrade to a stronger blueprint",
                    target_blueprint_id="knowledge-api-zh",
                )
            ]
        ),
        minimal_workflow=DummyService(),
        http_workflow=DummyService(),
        tool_workflow=DummyService(),
        knowledge_validation=DummyService(),
        complex_workflow=DummyService(),
        advanced_nodes=DummyService(),
        long_text_workflow=FakeLongTextWorkflow(),
    )

    result = executor.execute(
        ExpertTaskRequest(
            task="Review the supplied implementation and summarize the defects.",
            app_name="long-text-review",
            document_text="def poll_run(run_id):\n    return None\n",
            publish_workflow=False,
            auto_tune=True,
            max_tuning_rounds=1,
        )
    )

    assert result.run_status == "failed"
    assert result.route.blueprint_id == "long-text-analysis-zh"
    assert result.quality_gate_passed is False
    assert len(result.tuning_attempts) == 1
    assert result.tuning_attempts[0].target_blueprint_id == "knowledge-api-zh"
    assert result.tuning_attempts[0].run_status == "skipped"
    assert result.tuning_attempts[0].run_error is not None
    assert "missing inputs" in result.tuning_attempts[0].run_error
    assert result.execution_trace is not None
    assert result.execution_trace.final_blueprint_id == "long-text-analysis-zh"
    assert result.execution_trace.upgrade_applied is False


def test_executor_blocks_infeasible_minimal_build_before_runtime() -> None:
    blueprint = CapabilityBlueprint(
        blueprint_id="minimal-chat-zh",
        title="minimal",
        summary="minimal",
        scenario="minimal",
        build_strategy="minimal",
        required_capabilities=["llm"],
    )
    route = TaskRouteDecision(
        action=TASK_ROUTE_BUILD_BLUEPRINT,
        reason="build",
        blueprint_id="minimal-chat-zh",
        required_capabilities=["llm"],
        recommended_model_profile="small_text",
        confidence=1.0,
    )
    minimal_workflow = FakeMinimalWorkflow([_minimal_result(app_id="app-1", text="unused")])
    executor = ExpertTaskExecutorService(
        state=FakeState(),
        memory=FakeMemoryService(),
        blueprints=FakeBlueprintRegistry([blueprint]),
        router=FakeRouter(route),
        published_workflows=FakePublishedWorkflows(),
        publisher=FakePublisher(),
        evaluator=FakeEvaluator([]),
        tuner=FakeTuner([]),
        minimal_workflow=minimal_workflow,
        http_workflow=DummyService(),
        tool_workflow=DummyService(),
        knowledge_validation=DummyService(),
        complex_workflow=DummyService(),
        advanced_nodes=DummyService(),
    )

    result = executor.execute(
        ExpertTaskRequest(
            task="请分析几十万token的企业长文档并输出结论。",
            app_name="minimal",
            dataset_id="dataset-1",
            publish_workflow=False,
            auto_tune=False,
        )
    )

    assert result.run_status == "failed"
    assert result.run_error is not None and "Infeasible workflow strategy" in result.run_error
    assert minimal_workflow.requests == []


def test_executor_normalizes_uploaded_text_file_for_long_text_workflow(tmp_path: Path) -> None:
    sample = tmp_path / "report.txt"
    sample.write_text("第一段\n第二段\n第三段", encoding="utf-8")
    blueprint = CapabilityBlueprint(
        blueprint_id="long-text-analysis-zh",
        title="long text",
        summary="long text",
        scenario="long-text-analysis",
        build_strategy="long-text-analysis",
        required_inputs=["document_source"],
        required_capabilities=["iteration", "llm"],
    )
    route = TaskRouteDecision(
        action=TASK_ROUTE_BUILD_BLUEPRINT,
        reason="build",
        blueprint_id="long-text-analysis-zh",
        required_capabilities=["iteration", "llm"],
        recommended_model_profile="balanced_text",
        confidence=1.0,
    )
    long_text_workflow = FakeLongTextWorkflow()
    executor = ExpertTaskExecutorService(
        state=FakeState(),
        memory=FakeMemoryService(),
        blueprints=FakeBlueprintRegistry([blueprint]),
        router=FakeRouter(route),
        published_workflows=FakePublishedWorkflows(),
        publisher=FakePublisher(),
        evaluator=FakeEvaluator([_evaluation(passed=True, score=0.92)]),
        tuner=FakeTuner([]),
        minimal_workflow=FakeMinimalWorkflow([_minimal_result(app_id="unused", text="unused")]),
        http_workflow=DummyService(),
        tool_workflow=DummyService(),
        knowledge_validation=DummyService(),
        complex_workflow=DummyService(),
        advanced_nodes=DummyService(),
        long_text_workflow=long_text_workflow,
    )

    result = executor.execute(
        ExpertTaskRequest(
            task="请分析这个上传文档并总结。",
            app_name="long-text",
            runtime_files=[RuntimeFileReference(path=str(sample))],
            publish_workflow=False,
        )
    )

    assert result.run_status == "succeeded"
    assert long_text_workflow.calls
    assert long_text_workflow.calls[0]["execution_mode"] == "direct"
    assert "第一段" in long_text_workflow.calls[0]["validation_inputs"]["document_text"]
    assert "请分析这个上传文档并总结。" in long_text_workflow.calls[0]["validation_inputs"]["analysis_goal"]


def test_executor_uses_document_grounded_plan_blueprint_with_long_text_engine(tmp_path: Path) -> None:
    sample = tmp_path / "handover.md"
    sample.write_text("第一段\n第二段\n第三段", encoding="utf-8")
    blueprint = CapabilityBlueprint(
        blueprint_id="document-grounded-plan-zh",
        title="document plan",
        summary="document plan",
        scenario="document-grounded-plan",
        build_strategy="document-grounded-plan",
        required_inputs=["document_source"],
        required_capabilities=["iteration", "llm"],
    )
    route = TaskRouteDecision(
        action=TASK_ROUTE_BUILD_BLUEPRINT,
        reason="build",
        blueprint_id="document-grounded-plan-zh",
        required_capabilities=["iteration", "llm"],
        recommended_model_profile="balanced_text",
        confidence=1.0,
    )
    long_text_workflow = FakeLongTextWorkflow()
    executor = ExpertTaskExecutorService(
        state=FakeState(),
        memory=FakeMemoryService(),
        blueprints=FakeBlueprintRegistry([blueprint]),
        router=FakeRouter(route),
        published_workflows=FakePublishedWorkflows(),
        publisher=FakePublisher(),
        evaluator=FakeEvaluator([_evaluation(passed=True, score=0.92)]),
        tuner=FakeTuner([]),
        minimal_workflow=FakeMinimalWorkflow([_minimal_result(app_id="unused", text="unused")]),
        http_workflow=DummyService(),
        tool_workflow=DummyService(),
        knowledge_validation=DummyService(),
        complex_workflow=DummyService(),
        advanced_nodes=DummyService(),
        long_text_workflow=long_text_workflow,
    )

    result = executor.execute(
        ExpertTaskRequest(
            task="请基于上传文档输出交接方案和运行手册。",
            app_name="document-plan",
            runtime_files=[RuntimeFileReference(path=str(sample))],
            publish_workflow=False,
        )
    )

    assert result.run_status == "succeeded"
    assert long_text_workflow.calls
    assert long_text_workflow.calls[0]["execution_mode"] == "chunked_reduce"
    assert "第一段" in long_text_workflow.calls[0]["validation_inputs"]["document_text"]
    assert "交接方案" in long_text_workflow.calls[0]["validation_inputs"]["analysis_goal"]


def test_executor_passes_expanded_knowledge_query_mode_to_builder() -> None:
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
        action=TASK_ROUTE_BUILD_BLUEPRINT,
        reason="build",
        blueprint_id="knowledge-api-zh",
        required_capabilities=["knowledge-base", "http-service"],
        recommended_model_profile="balanced_text",
        confidence=1.0,
        feasibility_profile=TaskFeasibilityProfile(
            risk_level=RISK_LEVEL_HIGH,
            requires_grounding=True,
        ),
    )
    knowledge_validation = FakeKnowledgeValidation()
    executor = ExpertTaskExecutorService(
        state=FakeState(),
        memory=FakeMemoryService(),
        blueprints=FakeBlueprintRegistry([blueprint]),
        router=FakeRouter(route),
        published_workflows=FakePublishedWorkflows(),
        publisher=FakePublisher(),
        evaluator=FakeEvaluator([_evaluation(passed=True, score=0.92)]),
        tuner=FakeTuner([]),
        minimal_workflow=DummyService(),
        http_workflow=DummyService(),
        tool_workflow=DummyService(),
        knowledge_validation=knowledge_validation,
        complex_workflow=DummyService(),
        advanced_nodes=DummyService(),
    )

    result = executor.execute(
        ExpertTaskRequest(
            task="Answer with grounded evidence.",
            app_name="knowledge",
            dataset_id="dataset-1",
            publish_workflow=False,
        )
    )

    assert result.run_status == "succeeded"
    assert knowledge_validation.calls
    assert knowledge_validation.calls[0]["query_mode"] == "expanded_query"


def test_executor_certifies_published_workflow_before_registering_artifact() -> None:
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
        action=TASK_ROUTE_BUILD_BLUEPRINT,
        reason="build",
        blueprint_id="knowledge-api-zh",
        required_capabilities=["knowledge-base", "http-service"],
        recommended_model_profile="balanced_text",
        confidence=1.0,
        feasibility_profile=TaskFeasibilityProfile(
            risk_level=RISK_LEVEL_HIGH,
        ),
    )
    state = FakeState()
    knowledge_validation = FakeKnowledgeValidation()
    published_workflows = FakeCertificationPublishedWorkflows()
    executor = ExpertTaskExecutorService(
        state=state,
        memory=FakeMemoryService(),
        blueprints=FakeBlueprintRegistry([blueprint]),
        router=FakeRouter(route),
        published_workflows=published_workflows,
        publisher=FakePublisher(),
        evaluator=FakeEvaluator([_evaluation(passed=True, score=0.92)]),
        tuner=FakeTuner([]),
        minimal_workflow=DummyService(),
        http_workflow=DummyService(),
        tool_workflow=DummyService(),
        knowledge_validation=knowledge_validation,
        complex_workflow=DummyService(),
        advanced_nodes=DummyService(),
    )

    result = executor.execute(
        ExpertTaskRequest(
            task="Answer with evidence and keep it stable for reuse.",
            app_name="knowledge",
            dataset_id="dataset-1",
            publish_workflow=True,
        )
    )

    assert result.run_status == "succeeded"
    assert result.workflow_result is not None
    assert result.workflow_result.published is True
    assert result.workflow_result.published_certified is True
    assert published_workflows.calls
    assert state.artifacts[0].published_certified is True


def test_executor_reuses_long_text_artifact_with_document_text_input() -> None:
    blueprint = CapabilityBlueprint(
        blueprint_id="long-text-analysis-zh",
        title="long text",
        summary="long text",
        scenario="long-text-analysis",
        build_strategy="long-text-analysis",
        required_inputs=["document_source"],
        required_capabilities=["iteration", "llm"],
    )
    route = TaskRouteDecision(
        action=TASK_ROUTE_REUSE_PUBLISHED,
        reason="reuse",
        artifact_record_id="artifact-1",
        required_capabilities=["iteration", "llm"],
        recommended_model_profile="balanced_text",
        confidence=1.0,
    )
    state = FakeState()
    state.artifacts = [
        WorkflowArtifactRecord(
            record_id="artifact-1",
            blueprint_id="long-text-analysis-zh",
            scenario="long-text-analysis",
            app_id="reused-app",
            app_name="已发布长文本工作流",
            mode="workflow",
            validation_query="请总结文档",
            capabilities=["iteration", "llm"],
            route_keywords=["长文本", "文档分析"],
            published=True,
            created_at="now",
            updated_at="now",
            input_contract=WorkflowInputContract(accepted_inputs=["document_text", "analysis_goal"]),
        )
    ]
    published_workflows = FakeReusePublishedWorkflows()
    executor = ExpertTaskExecutorService(
        state=state,
        memory=FakeMemoryService(),
        blueprints=FakeBlueprintRegistry([blueprint]),
        router=FakeRouter(route),
        published_workflows=published_workflows,
        publisher=FakePublisher(),
        evaluator=FakeEvaluator([_evaluation(passed=True, score=0.92)]),
        tuner=FakeTuner([]),
        minimal_workflow=FakeMinimalWorkflow([_minimal_result(app_id="unused", text="unused")]),
        http_workflow=DummyService(),
        tool_workflow=DummyService(),
        knowledge_validation=DummyService(),
        complex_workflow=DummyService(),
        advanced_nodes=DummyService(),
    )

    result = executor.execute(
        ExpertTaskRequest(
            task="请复用已有能力分析这份文档。",
            app_name="long-text",
            document_text="这是新的文档正文。",
            validation_query="请总结关键结论",
            publish_workflow=False,
        )
    )

    assert result.run_status == "succeeded"
    assert published_workflows.calls
    assert published_workflows.calls[0]["inputs"]["document_text"] == "这是新的文档正文。"
    assert "请复用已有能力分析这份文档。" in published_workflows.calls[0]["inputs"]["analysis_goal"]
    assert "请总结关键结论" in published_workflows.calls[0]["inputs"]["analysis_goal"]


def test_executor_syncs_into_existing_target_app_for_minimal_blueprint() -> None:
    executor, _, _, router, minimal_workflow = _executor(
        minimal_results=[_minimal_result(app_id="existing-app-1", text="OCDE")],
        evaluations=[_evaluation(passed=True, score=0.91)],
        plans=[],
    )

    result = executor.execute(
        ExpertTaskRequest(
            task="Answer in Chinese.",
            app_name="minimal",
            target_app_id="existing-app-1",
            prefer_reuse=True,
            publish_workflow=False,
        )
    )

    assert result.run_status == "succeeded"
    assert router.requests
    assert router.requests[0].prefer_reuse is False
    assert minimal_workflow.requests
    assert minimal_workflow.requests[0].target_app_id == "existing-app-1"
    assert result.execution_trace is not None
    assert result.execution_trace.requested_target_app_id == "existing-app-1"
    assert result.execution_trace.target_app_usage == "sync_existing_draft"


def test_executor_passes_target_app_id_to_knowledge_builder() -> None:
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
        action=TASK_ROUTE_BUILD_BLUEPRINT,
        reason="build",
        blueprint_id="knowledge-api-zh",
        required_capabilities=["knowledge-base", "http-service"],
        recommended_model_profile="balanced_text",
        confidence=1.0,
    )
    knowledge_validation = FakeKnowledgeValidation()
    executor = ExpertTaskExecutorService(
        state=FakeState(),
        memory=FakeMemoryService(),
        blueprints=FakeBlueprintRegistry([blueprint]),
        router=FakeRouter(route),
        published_workflows=FakePublishedWorkflows(),
        publisher=FakePublisher(),
        evaluator=FakeEvaluator([_evaluation(passed=True, score=0.92)]),
        tuner=FakeTuner([]),
        minimal_workflow=DummyService(),
        http_workflow=DummyService(),
        tool_workflow=DummyService(),
        knowledge_validation=knowledge_validation,
        complex_workflow=DummyService(),
        advanced_nodes=DummyService(),
    )

    result = executor.execute(
        ExpertTaskRequest(
            task="Answer with grounded evidence.",
            app_name="knowledge",
            dataset_id="dataset-1",
            target_app_id="existing-app-1",
            publish_workflow=False,
        )
    )

    assert result.run_status == "succeeded"
    assert knowledge_validation.calls
    assert knowledge_validation.calls[0]["target_app_id"] == "existing-app-1"
    assert result.workflow_result is not None
    assert result.workflow_result.app_id == "existing-app-1"
    assert result.execution_trace is not None
    assert result.execution_trace.target_app_usage == "sync_existing_draft"


def test_executor_rejects_target_app_for_advanced_suite() -> None:
    blueprint = CapabilityBlueprint(
        blueprint_id="advanced-node-suite-zh",
        title="advanced suite",
        summary="advanced",
        scenario="advanced-suite",
        build_strategy="advanced-suite",
        required_inputs=["knowledge_source"],
        required_capabilities=["knowledge-base", "iteration", "loop"],
    )
    route = TaskRouteDecision(
        action=TASK_ROUTE_BUILD_BLUEPRINT,
        reason="build",
        blueprint_id="advanced-node-suite-zh",
        required_capabilities=["knowledge-base", "iteration", "loop"],
        recommended_model_profile="balanced_text",
        confidence=1.0,
    )
    executor = ExpertTaskExecutorService(
        state=FakeState(),
        memory=FakeMemoryService(),
        blueprints=FakeBlueprintRegistry([blueprint]),
        router=FakeRouter(route),
        published_workflows=FakePublishedWorkflows(),
        publisher=FakePublisher(),
        evaluator=FakeEvaluator([]),
        tuner=FakeTuner([]),
        minimal_workflow=DummyService(),
        http_workflow=DummyService(),
        tool_workflow=DummyService(),
        knowledge_validation=DummyService(),
        complex_workflow=DummyService(),
        advanced_nodes=DummyService(),
    )

    result = executor.execute(
        ExpertTaskRequest(
            task="Build the advanced suite.",
            app_name="advanced-suite",
            dataset_id="dataset-1",
            target_app_id="existing-app-1",
            publish_workflow=False,
        )
    )

    assert result.run_status == "failed"
    assert result.run_error is not None
    assert "target_app_id only supports bounded sync" in result.run_error
    assert result.execution_trace is not None
    assert result.execution_trace.requested_target_app_id == "existing-app-1"
    assert result.execution_trace.target_app_usage == "requested_existing_app_not_reached"


def test_executor_carries_route_task_execution_plan_into_trace() -> None:
    blueprint = CapabilityBlueprint(
        blueprint_id="minimal-chat-zh",
        title="minimal",
        summary="minimal",
        scenario="minimal",
        build_strategy="minimal",
        required_capabilities=["llm"],
    )
    route = TaskRouteDecision(
        action=TASK_ROUTE_BUILD_BLUEPRINT,
        reason="build",
        blueprint_id="minimal-chat-zh",
        required_capabilities=["llm"],
        recommended_model_profile="small_text",
        confidence=1.0,
        task_execution_plan=TaskExecutionPlan(
            summary="先综合，再交付。",
            execution_mode="multi_stage",
            primary_stage_id="synthesize_solution",
            stages=[
                TaskExecutionStage(
                    stage_id="synthesize_solution",
                    title="Synthesize Solution",
                    objective="Combine evidence into the final answer.",
                ),
                TaskExecutionStage(
                    stage_id="deliver_result",
                    title="Deliver Result",
                    objective="Package the final answer.",
                    depends_on=["synthesize_solution"],
                ),
            ],
        ),
    )
    executor = ExpertTaskExecutorService(
        state=FakeState(),
        memory=FakeMemoryService(),
        blueprints=FakeBlueprintRegistry([blueprint]),
        router=FakeRouter(route),
        published_workflows=FakePublishedWorkflows(),
        publisher=FakePublisher(),
        evaluator=FakeEvaluator([_evaluation(passed=True, score=0.92)]),
        tuner=FakeTuner([]),
        minimal_workflow=FakeMinimalWorkflow([_minimal_result(app_id="app-1", text="项目代号是 OCDE。")]),
        http_workflow=DummyService(),
        tool_workflow=DummyService(),
        knowledge_validation=DummyService(),
        complex_workflow=DummyService(),
        advanced_nodes=DummyService(),
    )

    result = executor.execute(
        ExpertTaskRequest(
            task="请输出一个简短结论。",
            app_name="minimal",
            publish_workflow=False,
        )
    )

    assert result.execution_trace is not None
    assert result.execution_trace.task_execution_plan is not None
    assert result.execution_trace.task_execution_plan.execution_mode == "multi_stage"
    assert result.execution_trace.task_execution_plan.stages[0].stage_id == "synthesize_solution"
    assert result.execution_trace.task_execution_run is not None
    assert result.execution_trace.task_execution_run.status == "succeeded"
    assert result.run_outputs["task_execution"]["status"] == "succeeded"
    stage_records = result.run_outputs["task_execution"]["stage_records"]
    assert stage_records[0]["details"]["execution_binding"]["execution_mode"] == "primary_workflow"
    assert stage_records[0]["details"]["execution_binding"]["selected_blueprint_id"] == "minimal-chat-zh"


def test_combine_suite_result_produces_clean_advanced_node_summary() -> None:
    suite = AdvancedNodeValidationSuiteResult(
        iteration_workflow=NamedWorkflowValidationResult(
            scenario="iteration",
            workflow_result=WorkflowSpecResult(
                app_id="iter-app",
                app_name="iter",
                mode="workflow",
                draft_hash="draft-iter",
                run_status="succeeded",
                run_outputs={"items": ["迭代项：1", "迭代项：2", "迭代项：3"]},
            ),
        ),
        loop_workflow=NamedWorkflowValidationResult(
            scenario="loop",
            workflow_result=WorkflowSpecResult(
                app_id="loop-app",
                app_name="loop",
                mode="workflow",
                draft_hash="draft-loop",
                run_status="succeeded",
                run_outputs={"num": 5},
            ),
        ),
        native_knowledge_workflow=NamedWorkflowValidationResult(
            scenario="native-knowledge",
            workflow_result=WorkflowSpecResult(
                app_id="native-app",
                app_name="native",
                mode="workflow",
                draft_hash="draft-native",
                run_status="succeeded",
                run_outputs={
                    "summary": {
                        "knowledge_result": [
                            {
                                "document_name": "ocde-sample-zh.txt",
                                "segment_id": "segment-1",
                                "content": "项目代号：OCDE。主要目标是把 OpenClaw 打造成可复用的 Dify 工作流构建专家。",
                            }
                        ]
                    }
                },
            ),
        ),
    )

    result = ExpertTaskExecutorService._combine_suite_result(suite)

    assert result.run_status == "succeeded"
    assert result.run_outputs["structured_output"]["project_codename"] == "OCDE"
    assert result.run_outputs["iteration"]["items"] == ["迭代项：1", "迭代项：2", "迭代项：3"]
    assert result.run_outputs["loop"]["num"] == 5
    assert "项目代号：OCDE" in result.run_outputs["text"]
    assert "迭代节点输出说明" in result.run_outputs["text"]
    assert "循环节点输出说明" in result.run_outputs["text"]
    assert "引用证据" in result.run_outputs["text"]
