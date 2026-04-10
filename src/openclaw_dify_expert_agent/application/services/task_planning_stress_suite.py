from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any

from openclaw_dify_expert_agent.application.services.expert_state import ExpertStateService
from openclaw_dify_expert_agent.application.services.exploration_memory import ExplorationMemoryService
from openclaw_dify_expert_agent.application.services.task_router import TaskRouterService
from openclaw_dify_expert_agent.domain.expert import CapabilityBlueprint, ExpertTaskRequest


@dataclass(slots=True)
class TaskPlanningStressScenario:
    scenario_id: str
    title: str
    request: ExpertTaskRequest
    expected_stage_ids: list[str] = field(default_factory=list)
    expected_execution_mode: str = ""
    allowed_blueprint_ids: list[str] = field(default_factory=list)

    def to_mapping(self) -> dict[str, Any]:
        return {
            "scenario_id": self.scenario_id,
            "title": self.title,
            "request": {
                "task": self.request.task,
                "validation_query": self.request.validation_query,
                "app_name": self.request.app_name,
            },
            "expected_stage_ids": self.expected_stage_ids,
            "expected_execution_mode": self.expected_execution_mode,
            "allowed_blueprint_ids": self.allowed_blueprint_ids,
        }


@dataclass(slots=True)
class TaskPlanningStressScenarioResult:
    scenario_id: str
    title: str
    success: bool
    route_action: str
    blueprint_id: str | None
    execution_mode: str
    stage_ids: list[str] = field(default_factory=list)
    missing_expected_stage_ids: list[str] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)
    task_execution_plan: dict[str, Any] | None = None

    def to_mapping(self) -> dict[str, Any]:
        return {
            "scenario_id": self.scenario_id,
            "title": self.title,
            "success": self.success,
            "route_action": self.route_action,
            "blueprint_id": self.blueprint_id,
            "execution_mode": self.execution_mode,
            "stage_ids": self.stage_ids,
            "missing_expected_stage_ids": self.missing_expected_stage_ids,
            "issues": self.issues,
            "task_execution_plan": self.task_execution_plan,
        }


@dataclass(slots=True)
class TaskPlanningStressSuiteReport:
    results: list[TaskPlanningStressScenarioResult] = field(default_factory=list)

    @property
    def success(self) -> bool:
        return bool(self.results) and all(item.success for item in self.results)

    def to_mapping(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "scenario_count": len(self.results),
            "results": [item.to_mapping() for item in self.results],
        }


class TaskPlanningStressSuiteService:
    def __init__(
        self,
        *,
        router: TaskRouterService,
        blueprints: list[CapabilityBlueprint],
        state: ExpertStateService,
        memory: ExplorationMemoryService,
    ) -> None:
        self._router = router
        self._blueprints = blueprints
        self._state = state
        self._memory = memory

    def list_scenarios(self) -> list[TaskPlanningStressScenario]:
        return [
            TaskPlanningStressScenario(
                scenario_id="business-document-handover",
                title="业务文档交接方案",
                request=ExpertTaskRequest(
                    task="请基于附件文档输出可直接执行的交接与轮询方案，并保留文档证据。",
                    validation_query="请按项目边界与职责、最小状态契约、Dify 工作流设计、轮询退出规则、后端改造清单、风险与边界输出。",
                    app_name="stress-business-document-handover",
                    document_text=(
                        "系统通过 POST /api/v1/agent/intake/runs 创建任务，再通过 "
                        "GET /api/v1/agent/runs/{run_id} 与 updated_at/event_cursor 轮询。"
                    ),
                    preferred_language="zh-CN",
                ),
                expected_stage_ids=["ground_document_evidence", "synthesize_solution", "deliver_result"],
                expected_execution_mode="multi_stage",
                allowed_blueprint_ids=["document-grounded-plan-zh", "long-text-analysis-zh"],
            ),
            TaskPlanningStressScenario(
                scenario_id="business-knowledge-http-audit",
                title="业务知识 + HTTP 审计",
                request=ExpertTaskRequest(
                    task="请结合知识库与 HTTP 探针输出客户风险审计结论、证据和运行检查。",
                    validation_query="请输出结论、证据、运行检查，并说明服务当前是否健康。",
                    app_name="stress-business-knowledge-http-audit",
                    dataset_id="dataset-stress-1",
                    service_url_template="https://example.com/health",
                    preferred_language="zh-CN",
                ),
                expected_stage_ids=[
                    "ground_knowledge_evidence",
                    "execute_http_checks",
                    "synthesize_solution",
                    "verify_solution",
                    "deliver_result",
                ],
                expected_execution_mode="multi_stage",
                allowed_blueprint_ids=["complex-capability-zh", "advanced-node-suite-zh", "knowledge-api-zh"],
            ),
            TaskPlanningStressScenario(
                scenario_id="business-tool-actuation-audit",
                title="业务工具执行审计",
                request=ExpertTaskRequest(
                    task="调用工具同步供应商状态，并输出执行回执与异常说明。",
                    validation_query="返回结构化同步结果，并说明执行是否成功。",
                    app_name="stress-business-tool-actuation",
                    provider_id="builtin",
                    provider_type="builtin",
                    provider_name="builtin",
                    tool_name="supplier_sync",
                    preferred_language="zh-CN",
                ),
                expected_stage_ids=["execute_tool_steps", "synthesize_solution", "verify_solution", "deliver_result"],
                expected_execution_mode="multi_stage",
                allowed_blueprint_ids=["tool-execution", "complex-capability-zh"],
            ),
            TaskPlanningStressScenario(
                scenario_id="dev-code-review-plan",
                title="开发代码审查与改造计划",
                request=ExpertTaskRequest(
                    task="请基于提供的代码片段识别缺陷、给出修复方案和测试策略。",
                    validation_query="请输出问题定位、修复建议、测试补充和风险回退。",
                    app_name="stress-dev-code-review",
                    document_text="def poll():\n    if status == 'done': return result\n    return None\n",
                    preferred_language="zh-CN",
                ),
                expected_stage_ids=[
                    "inspect_supplied_implementation",
                    "synthesize_solution",
                    "verify_solution",
                    "deliver_result",
                ],
                expected_execution_mode="multi_stage",
                allowed_blueprint_ids=["long-text-analysis-zh", "document-grounded-plan-zh"],
            ),
            TaskPlanningStressScenario(
                scenario_id="dev-workflow-upgrade-plan",
                title="开发现有工作流升级规划",
                request=ExpertTaskRequest(
                    task="请升级现有工作流，使其支持更稳定的日志驱动轮询与结构化退出规则。",
                    validation_query="请输出升级边界、修改方案、验证步骤和回滚条件。",
                    app_name="stress-dev-workflow-upgrade",
                    reference_app_id="app-reference-1",
                    document_text="现有工作流使用 HTTP 节点查询 runs/{run_id}，但没有 event_cursor 和 terminal_reason 处理。",
                    preferred_language="zh-CN",
                ),
                expected_stage_ids=[
                    "inspect_reference_workflow",
                    "ground_document_evidence",
                    "synthesize_solution",
                    "verify_solution",
                    "deliver_result",
                ],
                expected_execution_mode="multi_stage",
                allowed_blueprint_ids=["document-grounded-plan-zh", "long-text-analysis-zh"],
            ),
            TaskPlanningStressScenario(
                scenario_id="dev-document-plus-runtime-check",
                title="开发文档方案 + 运行探测",
                request=ExpertTaskRequest(
                    task="请基于设计文档输出接入方案，并同时检查目标服务的连通性。",
                    validation_query="请输出接入方案、运行检查、风险与下一步。",
                    app_name="stress-dev-document-runtime-check",
                    document_text="接入依赖 OAuth 回调、任务轮询与 artifacts 结果读取。",
                    service_url_template="https://example.com/runtime-health",
                    preferred_language="zh-CN",
                ),
                expected_stage_ids=[
                    "ground_document_evidence",
                    "execute_http_checks",
                    "synthesize_solution",
                    "verify_solution",
                    "deliver_result",
                ],
                expected_execution_mode="multi_stage",
                allowed_blueprint_ids=["document-grounded-plan-zh", "long-text-analysis-zh", "complex-capability-zh"],
            ),
        ]

    def run(self, *, scenario_ids: list[str] | None = None) -> TaskPlanningStressSuiteReport:
        memory = self._memory.load()
        artifacts = self._state.list_workflow_artifacts()
        scenario_map = {item.scenario_id: item for item in self.list_scenarios()}
        selected = [
            replace(scenario_map[item])
            for item in (scenario_ids or list(scenario_map))
            if str(item).strip() and str(item).strip() in scenario_map
        ]
        results: list[TaskPlanningStressScenarioResult] = []
        for scenario in selected:
            route = self._router.route(
                request=scenario.request,
                blueprints=self._blueprints,
                workflow_artifacts=artifacts,
                exploration_memory=memory,
            )
            execution_plan = route.task_execution_plan
            stage_ids = [] if execution_plan is None else [item.stage_id for item in execution_plan.stages]
            missing_stage_ids = [item for item in scenario.expected_stage_ids if item not in stage_ids]
            issues: list[str] = []
            if execution_plan is None:
                issues.append("router did not attach a task execution plan")
            elif scenario.expected_execution_mode and execution_plan.execution_mode != scenario.expected_execution_mode:
                issues.append(
                    f"expected execution_mode={scenario.expected_execution_mode}, got {execution_plan.execution_mode}"
                )
            if missing_stage_ids:
                issues.append(f"missing expected stages: {', '.join(missing_stage_ids)}")
            if route.action == "no_match":
                issues.append("route ended in no_match")
            if scenario.allowed_blueprint_ids and route.blueprint_id not in scenario.allowed_blueprint_ids:
                issues.append(
                    f"blueprint {route.blueprint_id} is outside allowed set {', '.join(scenario.allowed_blueprint_ids)}"
                )

            results.append(
                TaskPlanningStressScenarioResult(
                    scenario_id=scenario.scenario_id,
                    title=scenario.title,
                    success=not issues,
                    route_action=route.action,
                    blueprint_id=route.blueprint_id,
                    execution_mode="" if execution_plan is None else execution_plan.execution_mode,
                    stage_ids=stage_ids,
                    missing_expected_stage_ids=missing_stage_ids,
                    issues=issues,
                    task_execution_plan=None if execution_plan is None else execution_plan.to_mapping(),
                )
            )
        return TaskPlanningStressSuiteReport(results=results)
