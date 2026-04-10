from pathlib import Path

from openclaw_dify_expert_agent.application.services.blueprint_registry import BlueprintRegistryService
from openclaw_dify_expert_agent.application.services.task_execution_planner import (
    TaskExecutionPlannerService,
)
from openclaw_dify_expert_agent.application.services.task_planning_stress_suite import (
    TaskPlanningStressSuiteService,
)
from openclaw_dify_expert_agent.application.services.task_router import TaskRouterService
from openclaw_dify_expert_agent.domain.expert import ExpertTaskRequest, ExplorationMemory
from openclaw_dify_expert_agent.domain.feasibility import TaskFeasibilityProfile


class FakeState:
    def list_workflow_artifacts(self) -> list[object]:
        return []


class FakeMemoryService:
    def load(self) -> ExplorationMemory:
        return ExplorationMemory(generated_at="now", dify_base_url="http://localhost")


def _blueprints():
    return BlueprintRegistryService(
        Path("src/openclaw_dify_expert_agent/infrastructure/expert/default_blueprints.json")
    ).list_blueprints()


def test_execution_planner_prefers_document_grounding_for_negated_knowledge_tasks() -> None:
    planner = TaskExecutionPlannerService()

    plan = planner.plan(
        request=ExpertTaskRequest(
            task="请严格基于附件文档输出交接方案，不要把上传文档当成知识库检索任务。",
            validation_query="请按项目边界与职责、最小状态契约、风险与边界输出。",
            app_name="handover",
            document_text="系统通过 POST /api/v1/agent/intake/runs 与 GET /api/v1/agent/runs/{run_id} 执行任务。",
        ),
        feasibility_profile=TaskFeasibilityProfile(
            requires_grounding=True,
            requires_structured_output=True,
            pure_llm_path_allowed=False,
        ),
    )

    stage_ids = [item.stage_id for item in plan.stages]
    assert plan.execution_mode == "multi_stage"
    assert "ground_document_evidence" in stage_ids
    assert "ground_knowledge_evidence" not in stage_ids
    assert plan.primary_stage_id == "synthesize_solution"


def test_execution_planner_creates_parallel_knowledge_and_http_branches() -> None:
    planner = TaskExecutionPlannerService()

    plan = planner.plan(
        request=ExpertTaskRequest(
            task="请结合知识库和 HTTP 探针输出服务审计结论。",
            validation_query="请输出结论、证据、运行检查。",
            app_name="audit",
            dataset_id="dataset-1",
            service_url_template="https://example.com/health",
        ),
        feasibility_profile=TaskFeasibilityProfile(
            requires_grounding=True,
            requires_external_service=True,
            requires_verification=True,
            pure_llm_path_allowed=False,
        ),
    )

    stage_ids = [item.stage_id for item in plan.stages]
    assert "ground_knowledge_evidence" in stage_ids
    assert "execute_http_checks" in stage_ids
    assert "verify_solution" in stage_ids
    assert any(
        set(group) == {"ground_knowledge_evidence", "execute_http_checks"}
        for group in plan.parallel_stage_groups
    )


def test_execution_planner_keeps_document_synthesis_primary_when_http_is_supporting() -> None:
    planner = TaskExecutionPlannerService()

    plan = planner.plan(
        request=ExpertTaskRequest(
            task="Analyze the attached handover document and also confirm the callback HTTP endpoint is reachable.",
            validation_query="Produce the rollout plan, constraints, and the HTTP probe receipt.",
            app_name="doc-http",
            document_text=(
                "The service creates tasks through POST /api/v1/agent/intake/runs and polls "
                "GET /api/v1/agent/runs/{run_id}."
            ),
            service_url_template="https://example.com/health",
        ),
        feasibility_profile=TaskFeasibilityProfile(
            requires_grounding=True,
            requires_external_service=True,
            requires_verification=True,
            pure_llm_path_allowed=False,
        ),
    )

    synthesize = next(item for item in plan.stages if item.stage_id == "synthesize_solution")
    assert synthesize.preferred_blueprint_ids[:2] == ["document-grounded-plan-zh", "long-text-analysis-zh"]
    assert "complex-capability-zh" in synthesize.preferred_blueprint_ids
    assert any(item.stage_id == "execute_http_checks" for item in plan.stages)


def test_execution_planner_adds_reference_workflow_inspection_for_upgrade_tasks() -> None:
    planner = TaskExecutionPlannerService()

    plan = planner.plan(
        request=ExpertTaskRequest(
            task="请升级现有工作流，支持更稳定的轮询和退出规则。",
            validation_query="请输出升级边界、验证步骤和回滚方案。",
            app_name="upgrade",
            reference_app_id="app-1",
            document_text="当前工作流只处理 run_id，没有 event_cursor 和 terminal_reason。",
        ),
        feasibility_profile=TaskFeasibilityProfile(
            requires_grounding=True,
            requires_verification=True,
            pure_llm_path_allowed=False,
        ),
    )

    stage_ids = [item.stage_id for item in plan.stages]
    assert "inspect_reference_workflow" in stage_ids
    assert "synthesize_solution" in stage_ids
    assert "verify_solution" in stage_ids


def test_task_planning_stress_suite_passes_default_scenarios() -> None:
    service = TaskPlanningStressSuiteService(
        router=TaskRouterService(),
        blueprints=_blueprints(),
        state=FakeState(),
        memory=FakeMemoryService(),
    )

    report = service.run()

    assert report.success is True
    assert len(report.results) >= 6
    assert all(item.execution_mode == "multi_stage" for item in report.results)
