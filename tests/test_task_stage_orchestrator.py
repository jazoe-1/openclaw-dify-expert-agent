from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading

from openclaw_dify_expert_agent.application.services.task_stage_orchestrator import (
    TaskStageOrchestratorService,
)
from openclaw_dify_expert_agent.domain.expert import (
    TASK_ROUTE_BUILD_BLUEPRINT,
    CapabilityBlueprint,
    ExpertTaskRequest,
    ExplorationMemory,
    TaskRouteDecision,
)
from openclaw_dify_expert_agent.domain.feasibility import TaskFeasibilityProfile
from openclaw_dify_expert_agent.domain.quality import ExpertQualityEvaluation, QualitySignal
from openclaw_dify_expert_agent.domain.task_execution import TaskExecutionPlan, TaskExecutionStage
from openclaw_dify_expert_agent.domain.workflow_spec import WorkflowSpecResult


class _OkHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        payload = b'{"status":"ok","service":"stage-orchestrator"}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format: str, *args) -> None:  # noqa: A003
        return None


def _start_http_server() -> tuple[ThreadingHTTPServer, str, threading.Thread]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _OkHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    return server, f"http://{host}:{port}/health", thread


def _evaluation(*, passed: bool, score: float) -> ExpertQualityEvaluation:
    return ExpertQualityEvaluation(
        score=score,
        threshold=0.72,
        passed=passed,
        summary="ok" if passed else "needs attention",
        signals=[
            QualitySignal("workflow_execution", 1.0, 0.35, True, "ok"),
            QualitySignal("output_presence", 1.0, 0.15, True, "ok"),
            QualitySignal("language_alignment", 1.0, 0.15, True, "ok"),
            QualitySignal("task_alignment", 1.0 if passed else 0.2, 0.15, passed, "task"),
            QualitySignal("scenario_alignment", 1.0 if passed else 0.2, 0.20, passed, "scenario"),
        ],
    )


def test_stage_orchestrator_executes_document_http_and_verification_receipts() -> None:
    server, url, thread = _start_http_server()
    try:
        orchestrator = TaskStageOrchestratorService(http_timeout_seconds=5.0)
        route = TaskRouteDecision(
            action=TASK_ROUTE_BUILD_BLUEPRINT,
            reason="build",
            blueprint_id="document-grounded-plan-zh",
            task_execution_plan=TaskExecutionPlan(
                summary="multi stage",
                execution_mode="multi_stage",
                primary_stage_id="synthesize_solution",
                stages=[
                    TaskExecutionStage(
                        stage_id="ground_document_evidence",
                        title="Ground Document Evidence",
                        objective="ground docs",
                        stage_type="grounding",
                    ),
                    TaskExecutionStage(
                        stage_id="execute_http_checks",
                        title="Execute HTTP Checks",
                        objective="probe http",
                        stage_type="execution",
                    ),
                    TaskExecutionStage(
                        stage_id="synthesize_solution",
                        title="Synthesize Solution",
                        objective="answer",
                        stage_type="synthesis",
                    ),
                    TaskExecutionStage(
                        stage_id="verify_solution",
                        title="Verify Solution",
                        objective="verify",
                        stage_type="verification",
                    ),
                    TaskExecutionStage(
                        stage_id="deliver_result",
                        title="Deliver Result",
                        objective="deliver",
                        stage_type="delivery",
                    ),
                ],
            ),
            feasibility_profile=TaskFeasibilityProfile(
                requires_grounding=True,
                requires_verification=True,
                requires_side_effect_execution=True,
                pure_llm_path_allowed=False,
            ),
        )
        request = ExpertTaskRequest(
            task="请基于附件方案输出上线设计并检查服务连通性。",
            app_name="stage-orchestrator",
            validation_query="请输出方案、证据和验证结论。",
            document_text=(
                "系统通过 POST /api/v1/agent/intake/runs 创建任务。\n"
                "随后通过 GET /api/v1/agent/runs/{run_id} 轮询状态，并使用 event_cursor 处理日志增量。"
            ),
            service_url_template=url,
            preferred_language="zh-CN",
            publish_workflow=False,
        )

        execution_run = orchestrator.prepare(
            request=request,
            route=route,
            exploration_memory=None,
        )

        assert execution_run is not None
        assert execution_run.status == "partial"
        assert any(item.stage_id == "ground_document_evidence" and item.status == "succeeded" for item in execution_run.stage_records)
        assert any(item.stage_id == "execute_http_checks" and item.status == "succeeded" for item in execution_run.stage_records)

        workflow_result = WorkflowSpecResult(
            app_id="app-1",
            app_name="Stage Orchestrator",
            mode="workflow",
            draft_hash="draft-1",
            run_status="succeeded",
            run_outputs={"text": "中文方案输出，证据引用了 /api/v1/agent/runs/{run_id}。"},
        )
        execution_run = orchestrator.enrich_workflow_result(
            execution_run=execution_run,
            request=request,
            route=route,
            workflow_result=workflow_result,
        )
        execution_run = orchestrator.apply_quality_evaluation(
            execution_run=execution_run,
            workflow_result=workflow_result,
            evaluation=_evaluation(passed=True, score=0.91),
        )

        assert execution_run is not None
        assert execution_run.status == "succeeded"
        assert workflow_result.run_outputs["http"]["status_code"] == 200
        assert workflow_result.run_outputs["documents"]
        assert workflow_result.run_outputs["verification"]["quality_gate_passed"] is True
        assert workflow_result.run_outputs["task_execution"]["status"] == "succeeded"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_stage_orchestrator_preflights_knowledge_and_tool_handoffs() -> None:
    orchestrator = TaskStageOrchestratorService(http_timeout_seconds=5.0)
    route = TaskRouteDecision(
        action=TASK_ROUTE_BUILD_BLUEPRINT,
        reason="build",
        blueprint_id="document-grounded-plan-zh",
        task_execution_plan=TaskExecutionPlan(
            summary="multi stage",
            execution_mode="multi_stage",
            primary_stage_id="synthesize_solution",
            stages=[
                TaskExecutionStage(
                    stage_id="ground_knowledge_evidence",
                    title="Ground Knowledge Evidence",
                    objective="ground knowledge",
                    stage_type="grounding",
                    required_capabilities=["knowledge-base"],
                    preferred_blueprint_ids=["knowledge-native-zh", "knowledge-api-zh"],
                ),
                TaskExecutionStage(
                    stage_id="execute_tool_steps",
                    title="Execute Tool Steps",
                    objective="execute tool",
                    stage_type="execution",
                    required_capabilities=["tool"],
                    preferred_blueprint_ids=["tool-execution", "complex-capability-zh"],
                ),
                TaskExecutionStage(
                    stage_id="synthesize_solution",
                    title="Synthesize Solution",
                    objective="answer",
                    stage_type="synthesis",
                    preferred_blueprint_ids=["document-grounded-plan-zh"],
                ),
                TaskExecutionStage(
                    stage_id="deliver_result",
                    title="Deliver Result",
                    objective="deliver",
                    stage_type="delivery",
                    depends_on=["synthesize_solution"],
                ),
            ],
        ),
    )
    request = ExpertTaskRequest(
        task="Use the attached design as the primary source, but also use the operations dataset and tool receipt.",
        app_name="stage-handoff",
        dataset_id="dataset-1",
        provider_id="builtin",
        provider_name="builtin",
        tool_name="supplier_sync",
        preferred_language="zh-CN",
        publish_workflow=False,
    )
    memory = ExplorationMemory(
        generated_at="now",
        dify_base_url="http://localhost",
        datasets=[{"id": "dataset-1", "name": "Operations KB"}],
        tools_by_kind={
            "builtin": [
                {
                    "provider_id": "builtin",
                    "provider_name": "builtin",
                    "tool_name": "supplier_sync",
                    "tool_label": "Supplier Sync",
                }
            ]
        },
    )
    blueprints = [
        CapabilityBlueprint(
            blueprint_id="document-grounded-plan-zh",
            title="doc",
            summary="doc",
            scenario="document-grounded-plan",
            build_strategy="document-grounded-plan",
            required_capabilities=["iteration", "llm"],
        ),
        CapabilityBlueprint(
            blueprint_id="knowledge-native-zh",
            title="knowledge",
            summary="knowledge",
            scenario="knowledge-native",
            build_strategy="knowledge-native",
            required_capabilities=["knowledge-base"],
        ),
        CapabilityBlueprint(
            blueprint_id="tool-execution",
            title="tool",
            summary="tool",
            scenario="tool",
            build_strategy="tool",
            required_capabilities=["tool"],
        ),
    ]

    execution_run = orchestrator.prepare(
        request=request,
        route=route,
        exploration_memory=memory,
        available_blueprints=blueprints,
    )

    assert execution_run is not None
    assert execution_run.status == "partial"
    knowledge = next(item for item in execution_run.stage_records if item.stage_id == "ground_knowledge_evidence")
    tool = next(item for item in execution_run.stage_records if item.stage_id == "execute_tool_steps")
    assert knowledge.status == "succeeded"
    assert knowledge.details["dataset_name"] == "Operations KB"
    assert knowledge.details["execution_binding"]["execution_mode"] == "workflow_handoff"
    assert knowledge.details["execution_binding"]["selected_blueprint_id"] == "knowledge-native-zh"
    assert tool.status == "pending"
    assert tool.details["resolved_tool_kind"] == "builtin"
    assert tool.details["execution_binding"]["execution_mode"] == "workflow_handoff"
    assert tool.details["execution_binding"]["selected_blueprint_id"] == "tool-execution"
    assert any("ground_knowledge_evidence" in item for item in execution_run.warnings)
    assert any("execute_tool_steps" in item for item in execution_run.warnings)
