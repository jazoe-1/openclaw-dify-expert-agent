from openclaw_dify_expert_agent.application.services.expert_quality_evaluator import (
    ExpertQualityEvaluatorService,
)
from openclaw_dify_expert_agent.domain.expert import (
    TASK_ROUTE_BUILD_BLUEPRINT,
    CapabilityBlueprint,
    ExpertTaskRequest,
    TaskRouteDecision,
)
from openclaw_dify_expert_agent.domain.feasibility import TaskFeasibilityProfile
from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus
from openclaw_dify_expert_agent.domain.workflow_spec import WorkflowSpecResult


class FakeOpenClawClient:
    def run_agent_json(self, **_: object) -> tuple[ProbeResult, dict[str, object]]:
        return (
            ProbeResult(name="openclaw.agent", status=ProbeStatus.OK, detail="ok"),
            {
                "status": "ok",
                "result": {
                    "payloads": [
                        {
                            "text": (
                                '{"score": 0.95, "passed": true, "summary": "OpenClaw reviewer approved.", '
                                '"issues": [], "recommended_actions": []}'
                            )
                        }
                    ]
                },
            },
        )


class CapturingOpenClawClient(FakeOpenClawClient):
    def __init__(self) -> None:
        self.last_message = ""

    def run_agent_json(self, **kwargs: object) -> tuple[ProbeResult, dict[str, object]]:
        self.last_message = str(kwargs.get("message") or "")
        return super().run_agent_json(**kwargs)


class FakeTimeoutOpenClawClient:
    def run_agent_json(self, **_: object) -> tuple[ProbeResult, dict[str, object] | None]:
        return (
            ProbeResult(name="openclaw.agent", status=ProbeStatus.ERROR, detail="OpenClaw agent call timed out after 90 seconds."),
            None,
        )


class FakePlannerLikeOpenClawClient:
    def run_agent_json(self, **_: object) -> tuple[ProbeResult, dict[str, object]]:
        return (
            ProbeResult(name="openclaw.agent", status=ProbeStatus.OK, detail="ok"),
            {
                "status": "ok",
                "result": {
                    "payloads": [
                        {
                            "text": (
                                '{'
                                '"summary":"This is a complex orchestration task.",'
                                '"preferred_blueprint_id":"complex-capability-zh",'
                                '"preferred_build_strategy":"complex",'
                                '"required_capabilities":["knowledge-base","http-service","builtin-tool"],'
                                '"strategy_hints":["reuse workflow"]'
                                '}'
                            )
                        }
                    ]
                },
            },
        )


class FakeRebindFalseNegativeOpenClawClient:
    def run_agent_json(self, **_: object) -> tuple[ProbeResult, dict[str, object]]:
        return (
            ProbeResult(name="openclaw.agent", status=ProbeStatus.OK, detail="ok"),
            {
                "status": "ok",
                "result": {
                    "payloads": [
                        {
                            "text": (
                                '{"score": 0.70, "passed": false, '
                                '"summary": "route_reason indicates dataset rebinding before execution, so reuse is unsafe.", '
                                '"issues": ['
                                '"route_reason mentions dataset rebinding before execution.", '
                                '"知识库绑定需要重新绑定。", '
                                '"知识源选择不一致。"], '
                                '"recommended_actions": ['
                                '"Repair the dataset binding before reuse.", '
                                '"Validate the knowledge source selection."]}'
                            )
                        }
                    ]
                },
            },
        )


def _knowledge_blueprint() -> CapabilityBlueprint:
    return CapabilityBlueprint(
        blueprint_id="knowledge-native-zh",
        title="知识库工作流",
        summary="知识库问答",
        scenario="knowledge-native",
        build_strategy="knowledge-native",
        required_capabilities=["knowledge-base"],
    )


def _complex_blueprint() -> CapabilityBlueprint:
    return CapabilityBlueprint(
        blueprint_id="complex-capability-zh",
        title="复杂能力工作流",
        summary="复杂工作流",
        scenario="complex",
        build_strategy="complex",
        required_capabilities=["knowledge-base", "builtin-tool", "http-service"],
    )


def _document_grounded_plan_blueprint() -> CapabilityBlueprint:
    return CapabilityBlueprint(
        blueprint_id="document-grounded-plan-zh",
        title="文档落地方案工作流",
        summary="基于附件文档输出可执行方案",
        scenario="document-grounded-plan",
        build_strategy="document-grounded-plan",
        required_capabilities=["document-analysis"],
    )


def _route() -> TaskRouteDecision:
    return TaskRouteDecision(
        action=TASK_ROUTE_BUILD_BLUEPRINT,
        reason="build",
        blueprint_id="knowledge-native-zh",
        required_capabilities=["knowledge-base"],
        recommended_model_profile="small_text",
        confidence=1.0,
    )


def _route_with_profile(**profile_overrides: object) -> TaskRouteDecision:
    return TaskRouteDecision(
        action=TASK_ROUTE_BUILD_BLUEPRINT,
        reason="build",
        blueprint_id="knowledge-native-zh",
        required_capabilities=["knowledge-base"],
        recommended_model_profile="small_text",
        confidence=1.0,
        feasibility_profile=TaskFeasibilityProfile(**profile_overrides),
    )


def test_quality_evaluator_passes_chinese_knowledge_answer() -> None:
    service = ExpertQualityEvaluatorService()

    evaluation = service.evaluate(
        request=ExpertTaskRequest(
            task="请用简体中文回答项目代号",
            app_name="知识工作流",
            validation_query="请用简体中文回答：这个项目的代号是什么？",
        ),
        route=_route(),
        blueprint=_knowledge_blueprint(),
        workflow_result=WorkflowSpecResult(
            app_id="app-1",
            app_name="知识工作流",
            mode="workflow",
            draft_hash="draft-1",
            run_status="succeeded",
            run_outputs={"text": "项目代号是 OCDE。"},
        ),
    )

    assert evaluation.passed is True
    assert evaluation.score >= 0.72
    assert evaluation.evaluation_source == "heuristic"


def test_quality_evaluator_matches_chinese_keywords_after_normalization() -> None:
    service = ExpertQualityEvaluatorService()

    evaluation = service.evaluate(
        request=ExpertTaskRequest(
            task="请基于知识库用简体中文回答项目代号，并保证结果对中文用户友好。",
            app_name="知识工作流",
            validation_query="请用简体中文回答：这个项目的代号是什么？",
        ),
        route=_route(),
        blueprint=_knowledge_blueprint(),
        workflow_result=WorkflowSpecResult(
            app_id="app-1",
            app_name="知识工作流",
            mode="workflow",
            draft_hash="draft-1",
            run_status="succeeded",
            run_outputs={"text": "这个项目的代号是 OCDE。"},
        ),
    )

    signal_map = {item.name: item for item in evaluation.signals}
    assert signal_map["task_alignment"].passed is True
    assert "项目代号" in signal_map["task_alignment"].metadata["matched_keywords"]


def test_quality_evaluator_does_not_treat_partial_gap_analysis_as_refusal() -> None:
    service = ExpertQualityEvaluatorService()

    evaluation = service.evaluate(
        request=ExpertTaskRequest(
            task="请结合知识库、当前时间和 HTTP 检查结果回答项目代号。",
            app_name="复杂工作流",
            validation_query="请结合知识库、当前时间和 HTTP 检查结果回答项目代号。",
            enable_openclaw_evaluation=False,
        ),
        route=_route(),
        blueprint=_complex_blueprint(),
        workflow_result=WorkflowSpecResult(
            app_id="app-1",
            app_name="复杂工作流",
            mode="workflow",
            draft_hash="draft-1",
            run_status="succeeded",
            run_outputs={
                "text": (
                    "结论：项目代号是 OCDE。\n\n"
                    "证据：知识库明确写有“项目代号：OCDE”。\n\n"
                    "运行检查：当前时间为 2026-03-25 13:53:55。"
                    "HTTP 检查存在缺失项与原因：未提供实际接口响应内容，暂时无法确认状态码是否符合预期。"
                )
            },
        ),
    )

    signal_map = {item.name: item for item in evaluation.signals}
    assert signal_map["task_alignment"].passed is True


def test_quality_evaluator_blends_openclaw_review_when_enabled() -> None:
    service = ExpertQualityEvaluatorService(FakeOpenClawClient())

    evaluation = service.evaluate(
        request=ExpertTaskRequest(
            task="请用简体中文回答项目代号",
            app_name="知识工作流",
            validation_query="请用简体中文回答：这个项目的代号是什么？",
            enable_openclaw_evaluation=True,
        ),
        route=_route(),
        blueprint=_knowledge_blueprint(),
        workflow_result=WorkflowSpecResult(
            app_id="app-1",
            app_name="知识工作流",
            mode="workflow",
            draft_hash="draft-1",
            run_status="succeeded",
            run_outputs={"text": "OCDE"},
        ),
    )

    assert evaluation.openclaw_review is not None
    assert evaluation.openclaw_review.used is True
    assert evaluation.evaluation_source == "heuristic+openclaw"
    assert evaluation.score > 0.8


def test_quality_evaluator_openclaw_prompt_contains_full_output_and_structured_contract() -> None:
    client = CapturingOpenClawClient()
    service = ExpertQualityEvaluatorService(client)
    tail_marker = "人工确认事项：确认迁移后 gateway 仍可从 host.docker.internal:18789 访问。"
    long_output = ("前置检查：已核对 README 与 MIGRATION 文档。依据：README.zh-CN.md。\n" * 40) + tail_marker

    assert tail_marker not in long_output[:1200]

    evaluation = service.evaluate(
        request=ExpertTaskRequest(
            task="请输出迁移到另一台电脑的执行方案，并保留人工确认事项。",
            app_name="迁移方案工作流",
            validation_query="请输出前置检查、迁移步骤、风险与回滚、人工确认事项。",
            response_sections=["前置检查", "迁移步骤", "风险与回滚", "人工确认事项"],
            enable_openclaw_evaluation=True,
        ),
        route=_route_with_profile(
            objective_type="verification",
            requires_structured_output=True,
            pure_llm_path_allowed=False,
        ),
        blueprint=_complex_blueprint(),
        workflow_result=WorkflowSpecResult(
            app_id="app-1",
            app_name="迁移方案工作流",
            mode="workflow",
            draft_hash="draft-1",
            run_status="succeeded",
            run_outputs={
                "text": long_output,
                "structured_output": {
                    "前置检查": "核对 Dify 的 BASE_URL。[依赖:Dify]",
                    "迁移步骤": "1. 更新 OpenClaw gateway 地址。[依赖:OpenClaw gateway]",
                    "风险与回滚": "若目标机无法访问 Docker 网络则回滚到旧机器。[依赖:两者]",
                    "人工确认事项": tail_marker,
                    "_meta": {
                        "section_names": ["前置检查", "迁移步骤", "风险与回滚", "人工确认事项"],
                        "missing_sections": [],
                        "raw_answer": long_output,
                    },
                },
            },
        ),
    )

    assert evaluation.openclaw_review is not None
    assert '"outputs_text":' in client.last_message
    assert tail_marker in client.last_message
    assert '"structured_output_section_names": [' in client.last_message
    assert '"structured_output_missing_sections": []' in client.last_message
    assert '"raw_answer_omitted": true' in client.last_message
    assert '"raw_answer":' not in client.last_message


def test_quality_evaluator_marks_planner_like_openclaw_review_as_off_task() -> None:
    service = ExpertQualityEvaluatorService(FakePlannerLikeOpenClawClient())

    evaluation = service.evaluate(
        request=ExpertTaskRequest(
            task="请构建复杂工作流并给出结论、证据、运行检查和验证结果。",
            app_name="复杂工作流",
            validation_query="请结合知识库、当前时间和 HTTP 检查结果，用简体中文输出结论、证据、运行检查和验证结果。",
            response_sections=["结论", "证据", "运行检查", "验证结果"],
            enable_openclaw_evaluation=True,
        ),
        route=_route_with_profile(
            objective_type="verification",
            requires_grounding=True,
            requires_verification=True,
            pure_llm_path_allowed=False,
        ),
        blueprint=_complex_blueprint(),
        workflow_result=WorkflowSpecResult(
            app_id="app-1",
            app_name="复杂工作流",
            mode="workflow",
            draft_hash="draft-1",
            run_status="succeeded",
            run_outputs={
                "text": (
                    "结论：项目代号是 OCDE。\n"
                    "证据：知识库记录明确写有“项目代号：OCDE”，来源 segment_id: seg-1。\n"
                    "运行检查：当前时间 2026-03-25 16:08:09，HTTP 探针返回状态码 200。\n"
                    "验证结果：完整性检查通过，一致性校验通过，缺失项：无。"
                )
            },
        ),
    )

    assert evaluation.passed is True
    assert evaluation.openclaw_review is not None
    assert evaluation.openclaw_review.review_status == "off_task"
    assert evaluation.openclaw_review.error is not None
    assert evaluation.failure_attribution is not None
    assert evaluation.failure_attribution.review_status == "off_task"
    assert evaluation.failure_attribution.primary_category == "review_unreliable"


def test_quality_evaluator_blocks_complex_build_without_capability_evidence() -> None:
    service = ExpertQualityEvaluatorService()

    evaluation = service.evaluate(
        request=ExpertTaskRequest(
            task="请构建一个复杂工作流，结合知识库、HTTP 探针和时间工具输出结论、证据和运行检查。",
            app_name="复杂工作流",
            validation_query="请结合知识库、当前时间和 HTTP 检查结果回答项目代号。",
            enable_openclaw_evaluation=False,
        ),
        route=_route(),
        blueprint=_complex_blueprint(),
        workflow_result=WorkflowSpecResult(
            app_id="app-1",
            app_name="复杂工作流",
            mode="workflow",
            draft_hash="draft-1",
            run_status="succeeded",
            run_outputs={"text": "结论：项目代号是 OCDE。\n\n证据：知识库记录写明项目代号为 OCDE。\n\n运行检查：已完成。"},
        ),
    )

    signal_map = {item.name: item for item in evaluation.signals}
    assert evaluation.passed is False
    assert signal_map["scenario_alignment"].passed is False
    assert signal_map["complex_capability_evidence"].passed is False
    assert "HTTP 检查" in signal_map["complex_capability_evidence"].detail


def test_quality_evaluator_blocks_complex_build_when_openclaw_review_times_out() -> None:
    service = ExpertQualityEvaluatorService(FakeTimeoutOpenClawClient())

    evaluation = service.evaluate(
        request=ExpertTaskRequest(
            task="请构建一个复杂工作流，结合知识库、HTTP 探针和时间工具输出结论、证据和运行检查。",
            app_name="复杂工作流",
            validation_query="请结合知识库、当前时间和 HTTP 检查结果回答项目代号。",
            enable_openclaw_evaluation=True,
        ),
        route=_route(),
        blueprint=_complex_blueprint(),
        workflow_result=WorkflowSpecResult(
            app_id="app-1",
            app_name="复杂工作流",
            mode="workflow",
            draft_hash="draft-1",
            run_status="succeeded",
            run_outputs={
                "text": (
                    "结论：项目代号是 OCDE。\n\n"
                    "证据：知识库记录写明项目代号为 OCDE。\n\n"
                    "运行检查：当前时间 2026-03-24 10:08:09；HTTP 探针回显 original 与 rewritten，状态码 200。"
                )
            },
        ),
    )

    assert evaluation.passed is False
    assert evaluation.openclaw_review is not None
    assert evaluation.openclaw_review.error is not None
    assert any("OpenClaw 评审不可用" in issue for issue in evaluation.issues)


def test_quality_evaluator_allows_strong_complex_build_when_openclaw_review_is_unavailable() -> None:
    service = ExpertQualityEvaluatorService(FakeTimeoutOpenClawClient())

    evaluation = service.evaluate(
        request=ExpertTaskRequest(
            task="请构建一个复杂工作流，结合知识库、HTTP 探针和时间工具输出结论、证据、运行检查和验证结果。",
            app_name="复杂工作流",
            validation_query="请结合知识库、当前时间和 HTTP 检查结果回答项目代号，并给出验证结果。",
            response_sections=["结论", "证据", "运行检查", "验证结果"],
            enable_openclaw_evaluation=True,
        ),
        route=_route_with_profile(
            objective_type="verification",
            requires_grounding=True,
            requires_verification=True,
            requires_structured_output=True,
            requires_side_effect_execution=True,
            pure_llm_path_allowed=False,
        ),
        blueprint=_complex_blueprint(),
        workflow_result=WorkflowSpecResult(
            app_id="app-1",
            app_name="复杂工作流",
            mode="workflow",
            draft_hash="draft-1",
            run_status="succeeded",
            run_outputs={
                "text": (
                    "```json\n"
                    '{'
                    '"project_code":"OCDE",'
                    '"knowledge_source":"ocde-sample-zh.txt",'
                    '"timestamp":"2026-03-25 13:43:44",'
                    '"http_status":200,'
                    '"verification_status":"通过"'
                    "}\n"
                    "```\n\n"
                    "结论：项目代号是 OCDE。\n\n"
                    "证据：知识库记录写明“项目代号：OCDE”，来源 segment_id: seg-1。\n\n"
                    "运行检查：当前时间 2026-03-25 13:43:44；HTTP 探针返回状态码 200，响应体包含 original 与 rewritten。\n\n"
                    "验证结果：数据完整性检查通过；一致性验证通过；缺失项与原因：无。"
                )
            },
        ),
        evaluation_mode="build",
    )

    assert evaluation.passed is True
    assert evaluation.openclaw_review is not None
    assert evaluation.openclaw_review.error is not None


def test_quality_evaluator_allows_complex_reuse_without_openclaw_review_when_heuristic_is_strong() -> None:
    service = ExpertQualityEvaluatorService(FakeTimeoutOpenClawClient())

    evaluation = service.evaluate(
        request=ExpertTaskRequest(
            task="请优先复用复杂工作流，并回答项目代号。",
            app_name="复杂工作流",
            validation_query="请结合知识库、当前时间和 HTTP 检查结果回答项目代号。",
            enable_openclaw_evaluation=True,
        ),
        route=_route(),
        blueprint=_complex_blueprint(),
        workflow_result=WorkflowSpecResult(
            app_id="app-1",
            app_name="复杂工作流",
            mode="workflow",
            draft_hash="draft-1",
            run_status="succeeded",
            run_outputs={
                "text": (
                    "结论：项目代号是 OCDE。\n\n"
                    "证据：知识库记录写明项目代号为 OCDE。\n\n"
                    "运行检查：当前时间 2026-03-24 10:08:09；HTTP 探针回显 original 与 rewritten，状态码 200。"
                )
            },
        ),
        evaluation_mode="reuse",
    )

    assert evaluation.passed is True
    assert evaluation.openclaw_review is None


def test_quality_evaluator_prefers_result_quality_over_default_complex_sections() -> None:
    service = ExpertQualityEvaluatorService()

    evaluation = service.evaluate(
        request=ExpertTaskRequest(
            task="请结合知识库、当前时间和 HTTP 检查结果回答项目代号。",
            app_name="复杂工作流",
            validation_query="请结合知识库、当前时间和 HTTP 检查结果回答项目代号。",
            enable_openclaw_evaluation=False,
        ),
        route=_route(),
        blueprint=_complex_blueprint(),
        workflow_result=WorkflowSpecResult(
            app_id="app-1",
            app_name="复杂工作流",
            mode="workflow",
            draft_hash="draft-1",
            run_status="succeeded",
            run_outputs={
                "text": (
                    "项目代号是 OCDE。知识库记录明确提到项目代号为 OCDE。"
                    "当前时间为 2026-03-24 10:08:09。HTTP 探针返回状态码 200，并回显 rewritten 参数。"
                )
            },
        ),
    )

    signal_map = {item.name: item for item in evaluation.signals}
    assert signal_map["task_alignment"].passed is True
    assert signal_map["scenario_alignment"].passed is False
    assert signal_map["complex_capability_evidence"].passed is True
    assert evaluation.passed is True


def test_quality_evaluator_requires_sections_when_user_explicitly_requests_them() -> None:
    service = ExpertQualityEvaluatorService()

    evaluation = service.evaluate(
        request=ExpertTaskRequest(
            task="请结合知识库、当前时间和 HTTP 检查结果回答项目代号。",
            app_name="复杂工作流",
            validation_query="请结合知识库、当前时间和 HTTP 检查结果回答项目代号。",
            response_sections=["结论", "证据", "运行检查"],
            enable_openclaw_evaluation=False,
        ),
        route=_route(),
        blueprint=_complex_blueprint(),
        workflow_result=WorkflowSpecResult(
            app_id="app-1",
            app_name="复杂工作流",
            mode="workflow",
            draft_hash="draft-1",
            run_status="succeeded",
            run_outputs={
                "text": (
                    "项目代号是 OCDE。知识库记录明确提到项目代号为 OCDE。"
                    "当前时间为 2026-03-24 10:08:09。HTTP 探针返回状态码 200，并回显 rewritten 参数。"
                )
            },
        ),
    )

    signal_map = {item.name: item for item in evaluation.signals}
    assert signal_map["task_alignment"].passed is True
    assert signal_map["scenario_alignment"].passed is False
    assert evaluation.passed is False


def test_quality_evaluator_infers_explicit_sections_from_validation_query_for_document_plan() -> None:
    service = ExpertQualityEvaluatorService()

    evaluation = service.evaluate(
        request=ExpertTaskRequest(
            task="请严格基于附件文档，为项目接手人与实施工程师输出一份可直接执行的交接与日志驱动轮询方案。不要把上传文档当成知识库检索任务。",
            app_name="handover",
            validation_query=(
                "请严格按项目边界与职责、最小状态契约、Dify 工作流设计、轮询退出规则、"
                "后端改造清单、风险与边界六部分输出交接与日志驱动轮询方案。"
            ),
            enable_openclaw_evaluation=False,
        ),
        route=_route_with_profile(
            objective_type="grounded_analysis",
            requires_grounding=True,
            requires_structured_output=True,
            pure_llm_path_allowed=False,
        ),
        blueprint=_document_grounded_plan_blueprint(),
        workflow_result=WorkflowSpecResult(
            app_id="app-1",
            app_name="handover",
            mode="workflow",
            draft_hash="draft-1",
            run_status="succeeded",
            run_outputs={
                "text": (
                    "**项目边界与职责**\n"
                    "Dify 只负责编排与展示，后端负责任务执行链路。依据：POST /api/v1/agent/intake/runs。\n\n"
                    "**最小状态契约**\n"
                    "轮询至少需要 status、stage、updated_at、progress、event_cursor。\n\n"
                    "**Dify 工作流设计**\n"
                    "先提交任务，再轮询 GET /api/v1/agent/runs/{run_id}，最后读取 terminal 结果。\n\n"
                    "**轮询退出规则**\n"
                    "依据 continue_wait、next_poll_after_s、terminal_reason 判断继续等待还是退出。\n\n"
                    "**后端改造清单**\n"
                    "补充 run_id 持久化、event_cursor 增量推进与异常态落库。\n\n"
                    "**风险与边界**\n"
                    "若 updated_at 长时间不变，则应判定为疑似卡死并停止继续轮询。"
                ),
                "structured_output": {
                    "项目边界与职责": "依据：POST /api/v1/agent/intake/runs。",
                    "最小状态契约": "依据：status、stage、updated_at、progress、event_cursor。",
                    "Dify 工作流设计": "依据：GET /api/v1/agent/runs/{run_id}。",
                    "轮询退出规则": "依据：continue_wait、next_poll_after_s、terminal_reason。",
                    "后端改造清单": "依据：run_id、event_cursor。",
                    "风险与边界": "依据：updated_at。",
                },
            },
        ),
    )

    signal_map = {item.name: item for item in evaluation.signals}
    assert signal_map["task_alignment"].passed is True
    assert signal_map["scenario_alignment"].passed is True
    assert signal_map["task_alignment"].metadata["requested_sections"][-1] == "风险与边界"
    assert "风险与边界" in signal_map["scenario_alignment"].metadata["matched_sections"]
    assert evaluation.passed is True


def test_quality_evaluator_blocks_grounded_task_without_evidence() -> None:
    service = ExpertQualityEvaluatorService()

    evaluation = service.evaluate(
        request=ExpertTaskRequest(
            task="Please answer with evidence from the knowledge source.",
            app_name="knowledge",
            validation_query="What is the project code?",
            preferred_language="en-US",
            enable_openclaw_evaluation=False,
        ),
        route=_route_with_profile(
            objective_type="grounded_analysis",
            requires_grounding=True,
            requires_retrieval=True,
            pure_llm_path_allowed=False,
        ),
        blueprint=_knowledge_blueprint(),
        workflow_result=WorkflowSpecResult(
            app_id="app-1",
            app_name="knowledge",
            mode="workflow",
            draft_hash="draft-1",
            run_status="succeeded",
            run_outputs={"text": "The project code is OCDE."},
        ),
    )

    signal_map = {item.name: item for item in evaluation.signals}
    assert signal_map["grounding_evidence"].passed is False
    assert evaluation.passed is False
    assert any("retrieval evidence" in item for item in evaluation.recommended_actions)
    assert evaluation.failure_attribution is not None
    assert evaluation.failure_attribution.primary_category == "missing_grounding_evidence"
    assert "grounding_evidence" in evaluation.failure_attribution.blocker_signals
    assert "strengthen_grounding_evidence" in evaluation.failure_attribution.tuning_focus


def test_quality_evaluator_accepts_document_anchor_evidence_for_structured_migration_output() -> None:
    service = ExpertQualityEvaluatorService()

    evaluation = service.evaluate(
        request=ExpertTaskRequest(
            task="请基于迁移文档输出迁移方案，并保留可追溯的文档锚点。",
            app_name="long-text",
            validation_query="请输出前置检查、迁移步骤、风险与回滚、人工确认事项。",
            response_sections=["前置检查", "迁移步骤", "风险与回滚", "人工确认事项"],
            enable_openclaw_evaluation=False,
        ),
        route=_route_with_profile(
            objective_type="verification",
            requires_grounding=True,
            requires_verification=True,
            pure_llm_path_allowed=False,
        ),
        blueprint=_complex_blueprint(),
        workflow_result=WorkflowSpecResult(
            app_id="app-1",
            app_name="long-text",
            mode="workflow",
            draft_hash="draft-1",
            run_status="succeeded",
            run_outputs={
                "text": (
                    "**前置检查**\n"
                    "1. 校验`DIFY_WORKFLOW_SERVICE_API_BASE_URL`与`OPENCLAW_REPO_PATH`配置。[依赖:两者]\n\n"
                    "**迁移步骤**\n"
                    "1. 执行`ocde health`确认服务健康；随后执行`ocde audit-migration-readiness`检查依赖漂移。[依赖:两者]\n\n"
                    "**风险与回滚**\n"
                    "1. 若迁移后配置不兼容，则恢复旧机器上的`.env`与快照目录。[依赖:两者]\n\n"
                    "**人工确认事项**\n"
                    "1. 人工核对`docs/MIGRATION.md`中的环境差异与回滚窗口。[依赖:文档未提及]"
                ),
                "structured_output": {
                    "前置检查": "校验`DIFY_WORKFLOW_SERVICE_API_BASE_URL`与`OPENCLAW_REPO_PATH`配置。[依赖:两者]",
                    "迁移步骤": "执行`ocde health`与`ocde audit-migration-readiness`。[依赖:两者]",
                    "风险与回滚": "恢复旧机器上的`.env`与快照目录。[依赖:两者]",
                    "人工确认事项": "人工核对`docs/MIGRATION.md`中的环境差异。[依赖:文档未提及]",
                },
            },
        ),
    )

    signal_map = {item.name: item for item in evaluation.signals}
    assert signal_map["grounding_evidence"].passed is True
    assert "`ocde health`" in signal_map["grounding_evidence"].metadata["matched_document_anchors"]
    assert "`DIFY_WORKFLOW_SERVICE_API_BASE_URL`" in signal_map["grounding_evidence"].metadata["matched_document_anchors"]


def test_quality_evaluator_accepts_http_contract_and_state_field_anchors_for_handover_output() -> None:
    service = ExpertQualityEvaluatorService()

    evaluation = service.evaluate(
        request=ExpertTaskRequest(
            task="请基于交接文档输出 Dify 集成方案，并保留接口与状态字段锚点。",
            app_name="handover",
            validation_query="请输出项目边界与职责、最小状态契约、Dify 工作流设计、轮询退出规则、后端改造清单、风险与边界。",
            response_sections=["项目边界与职责", "最小状态契约", "Dify 工作流设计", "轮询退出规则", "后端改造清单", "风险与边界"],
            enable_openclaw_evaluation=False,
        ),
        route=_route_with_profile(
            objective_type="grounded_analysis",
            requires_grounding=True,
            pure_llm_path_allowed=False,
        ),
        blueprint=_complex_blueprint(),
        workflow_result=WorkflowSpecResult(
            app_id="app-1",
            app_name="handover",
            mode="workflow",
            draft_hash="draft-1",
            run_status="succeeded",
            run_outputs={
                "text": (
                    "**项目边界与职责**\n"
                    "Dify 只负责编排与展示，后端继续负责实际执行链路。依据：POST /api/v1/agent/intake/runs 用于创建任务。\n\n"
                    "**最小状态契约**\n"
                    "轮询最少需要 status、stage、updated_at、progress、event_cursor。依据：这些字段决定是否继续等待。\n\n"
                    "**Dify 工作流设计**\n"
                    "先提交任务，再轮询 GET /api/v1/agent/runs/{run_id}，最后按 terminal 输出结果。依据：接口路径与字段约束来自原文。\n\n"
                    "**轮询退出规则**\n"
                    "继续等待看 continue_wait 与 next_poll_after_s；成功/失败/疑似卡死取决于 terminal 与 terminal_reason。依据：字段契约已在文档列明。\n\n"
                    "**后端改造清单**\n"
                    "补充 run_id 持久化与 event_cursor 增量推进。依据：轮询链路依赖这些状态字段。\n\n"
                    "**风险与边界**\n"
                    "如果 updated_at 长时间不变，需判定为疑似卡死。依据：状态字段与轮询退出规则。"
                ),
                "structured_output": {
                    "项目边界与职责": "依据：POST /api/v1/agent/intake/runs。",
                    "最小状态契约": "依据：status、stage、updated_at、progress、event_cursor。",
                    "Dify 工作流设计": "依据：GET /api/v1/agent/runs/{run_id} 与 terminal。",
                    "轮询退出规则": "依据：continue_wait、next_poll_after_s、terminal_reason。",
                    "后端改造清单": "依据：run_id 与 event_cursor。",
                    "风险与边界": "依据：updated_at。",
                },
            },
        ),
    )

    signal_map = {item.name: item for item in evaluation.signals}
    anchors = signal_map["grounding_evidence"].metadata["matched_document_anchors"]
    assert signal_map["grounding_evidence"].passed is True
    assert "POST /api/v1/agent/intake/runs" in anchors
    assert "GET /api/v1/agent/runs/{run_id}" in anchors
    assert "updated_at" in anchors


def test_quality_evaluator_accepts_structured_side_effect_result_when_contract_is_satisfied() -> None:
    service = ExpertQualityEvaluatorService()

    evaluation = service.evaluate(
        request=ExpertTaskRequest(
            task="Extract supplier status as JSON and sync it to the service.",
            app_name="tool",
            validation_query="Return the synced supplier status as JSON.",
            preferred_language="en-US",
            enable_openclaw_evaluation=False,
        ),
        route=_route_with_profile(
            objective_type="actuation",
            requires_structured_output=True,
            requires_side_effect_execution=True,
            requires_tooling=True,
            pure_llm_path_allowed=False,
        ),
        blueprint=CapabilityBlueprint(
            blueprint_id="tool",
            title="tool",
            summary="tool",
            scenario="tool",
            build_strategy="tool",
            required_capabilities=["tool"],
        ),
        workflow_result=WorkflowSpecResult(
            app_id="app-1",
            app_name="tool",
            mode="workflow",
            draft_hash="draft-1",
            run_status="succeeded",
            run_outputs={
                "text": '{"supplier":"A-1","status":"synced","status_code":200}',
                "tool_result": {"status_code": 200, "request_id": "req-1"},
            },
        ),
    )

    signal_map = {item.name: item for item in evaluation.signals}
    assert signal_map["structured_output_contract"].passed is True
    assert signal_map["side_effect_evidence"].passed is True
    assert evaluation.passed is True


def test_quality_evaluator_accepts_markdown_json_block_with_following_prose() -> None:
    service = ExpertQualityEvaluatorService()

    evaluation = service.evaluate(
        request=ExpertTaskRequest(
            task="Return the project status as JSON and explain the result.",
            app_name="tool",
            validation_query="Return project status as JSON.",
            preferred_language="en-US",
            enable_openclaw_evaluation=False,
        ),
        route=_route_with_profile(
            objective_type="analysis",
            requires_structured_output=True,
            pure_llm_path_allowed=False,
        ),
        blueprint=CapabilityBlueprint(
            blueprint_id="tool",
            title="tool",
            summary="tool",
            scenario="tool",
            build_strategy="tool",
            required_capabilities=["tool"],
        ),
        workflow_result=WorkflowSpecResult(
            app_id="app-1",
            app_name="tool",
            mode="workflow",
            draft_hash="draft-1",
            run_status="succeeded",
            run_outputs={
                "text": (
                    "```json\n"
                    '{"project_code":"OCDE","verification_status":"passed"}\n'
                    "```\n\n"
                    "Conclusion: the project status is verified."
                )
            },
        ),
    )

    signal_map = {item.name: item for item in evaluation.signals}
    assert signal_map["structured_output_contract"].passed is True


def test_quality_evaluator_accepts_integrity_and_validation_sections_as_verification_evidence() -> None:
    service = ExpertQualityEvaluatorService()

    evaluation = service.evaluate(
        request=ExpertTaskRequest(
            task="Verify the result and return a structured report.",
            app_name="complex",
            validation_query="Return validation evidence for the workflow result.",
            preferred_language="en-US",
            enable_openclaw_evaluation=False,
        ),
        route=_route_with_profile(
            objective_type="verification",
            requires_verification=True,
            pure_llm_path_allowed=False,
        ),
        blueprint=_complex_blueprint(),
        workflow_result=WorkflowSpecResult(
            app_id="app-1",
            app_name="complex",
            mode="workflow",
            draft_hash="draft-1",
            run_status="succeeded",
            run_outputs={
                "text": (
                    "Validation result:\n"
                    "- Data integrity check: passed\n"
                    "- Consistency verification: passed\n"
                    "- Missing items: none"
                )
            },
        ),
    )

    signal_map = {item.name: item for item in evaluation.signals}
    assert signal_map["verification_evidence"].passed is True


def test_quality_evaluator_recovers_malformed_openclaw_review_payload() -> None:
    service = ExpertQualityEvaluatorService()

    review = service._parse_openclaw_review(
        """```json
{
  "score": 0.96,
  "passed": true,
  "summary": "Workflow output meets the release bar.",
  "issues": [],
  "recommended_actions": [
    "Publish this workflow as a reusable asset",
建议立即发布此版本作为可复用产物",
    "Add complete reusable metadata"
  ]
}
```"""
    )

    assert review.error is None
    assert review.score == 0.96
    assert review.passed is True
    assert review.summary == "Workflow output meets the release bar."
    assert "Publish this workflow as a reusable asset" in review.recommended_actions
    assert "Add complete reusable metadata" in review.recommended_actions


def test_quality_evaluator_flags_planner_payload_as_off_task_review() -> None:
    service = ExpertQualityEvaluatorService()

    review = service._parse_openclaw_review(
        """```json
{
  "summary": "This is a complex orchestration task.",
  "preferred_blueprint_id": "complex-capability-zh",
  "preferred_build_strategy": "complex",
  "required_capabilities": ["knowledge-base", "http-service"],
  "strategy_hints": ["reuse workflow"]
}
```"""
    )

    assert review.review_status == "off_task"
    assert review.error is not None
    assert "planner-style fields" in review.error


def test_quality_evaluator_ignores_expected_dataset_rebinding_for_uploaded_sample_reuse() -> None:
    service = ExpertQualityEvaluatorService(openclaw=FakeRebindFalseNegativeOpenClawClient())

    evaluation = service.evaluate(
        request=ExpertTaskRequest(
            task="请基于知识库用简体中文回答项目代号，并保证结果对中文用户友好。",
            app_name="knowledge",
            validation_query="请用简体中文回答：这个项目的代号是什么？",
            sample_path="runtime/samples/reuse-sample-zh.txt",
        ),
        route=TaskRouteDecision(
            action=TASK_ROUTE_BUILD_BLUEPRINT,
            reason=(
                "Reusable workflow matched the task, but the uploaded knowledge source "
                "requires dataset rebinding before execution."
            ),
            blueprint_id="knowledge-api-zh",
            artifact_record_id="artifact-1",
            required_capabilities=["knowledge-base", "http-service"],
            recommended_model_profile="small_text",
            confidence=1.0,
            feasibility_profile=TaskFeasibilityProfile(
                requires_grounding=True,
                pure_llm_path_allowed=False,
            ),
        ),
        blueprint=CapabilityBlueprint(
            blueprint_id="knowledge-api-zh",
            title="knowledge",
            summary="knowledge",
            scenario="knowledge-api",
            build_strategy="knowledge-api",
            required_capabilities=["knowledge-base", "http-service"],
        ),
        workflow_result=WorkflowSpecResult(
            app_id="app-1",
            app_name="knowledge",
            mode="workflow",
            draft_hash="draft-1",
            run_status="succeeded",
            run_outputs={
                "text": (
                    "根据知识库[reuse-sample-zh.txt, segment_id: 123]检索到的信息，"
                    "该项目的代号为“FALCON”。"
                )
            },
        ),
    )

    assert evaluation.passed is True
    assert evaluation.openclaw_review is not None
    assert evaluation.openclaw_review.passed is True
    assert evaluation.openclaw_review.metadata["normalized_rebind_reuse"] is True


def test_quality_evaluator_deduplicates_structured_payload_when_text_matches_json() -> None:
    service = ExpertQualityEvaluatorService()
    output_text = service._extract_output_text(
        {
            "text": '{"结论":"OCDE","证据":"知识库命中","运行检查":"状态码 200","_meta":{"packaged":true}}',
            "structured_output": {
                "结论": "OCDE",
                "证据": "知识库命中",
                "运行检查": "状态码 200",
                "_meta": {"packaged": True},
            },
        }
    )

    assert output_text.count("知识库命中") == 1
    assert output_text.count("状态码 200") == 1


def test_quality_evaluator_prefers_canonical_text_over_structured_output_mirror() -> None:
    service = ExpertQualityEvaluatorService()
    output_text = service._extract_output_text(
        {
            "text": (
                "**结论**\n可以开放。\n\n"
                "**证据**\n规则 4 说明时间窗口和 HTTP 200 都通过即可开放。\n\n"
                "**运行检查**\n北京时间为 2026-03-30 19:28:00，HTTP 状态码 200。"
            ),
            "structured_output": {
                "结论": "可以开放。",
                "证据": "规则 4 说明时间窗口和 HTTP 200 都通过即可开放。",
                "运行检查": "北京时间为 2026-03-30 19:28:00，HTTP 状态码 200。",
            },
        }
    )

    assert output_text.count("**结论**") == 1
    assert output_text.count("规则 4") == 1
    assert output_text.count("HTTP 状态码 200") == 1
