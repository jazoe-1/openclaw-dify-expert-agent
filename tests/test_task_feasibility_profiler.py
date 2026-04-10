from openclaw_dify_expert_agent.application.services.task_feasibility_profiler import (
    TaskFeasibilityProfilerService,
)
from openclaw_dify_expert_agent.domain.expert import ExpertTaskRequest, ExplorationMemory
from openclaw_dify_expert_agent.domain.feasibility import TaskContractInference


def test_profiler_marks_long_dataset_task_as_chunking_and_retrieval() -> None:
    profile = TaskFeasibilityProfilerService().profile(
        request=ExpertTaskRequest(
            task="请分析几十万token的企业长文档，并基于知识库给出证据和结论。",
            app_name="route",
            dataset_id="dataset-1",
        ),
        exploration_memory=ExplorationMemory(
            generated_at="now",
            dify_base_url="http://localhost",
            datasets=[{"id": "dataset-1"}],
        ),
    )

    assert profile.requires_retrieval is True
    assert profile.requires_chunking is True
    assert profile.small_model_direct_answer_allowed is False
    assert "knowledge-api" in profile.recommended_build_strategies
    assert "minimal" in profile.forbidden_build_strategies


def test_profiler_detects_verification_extraction_and_actuation_constraints() -> None:
    profile = TaskFeasibilityProfilerService().profile(
        request=ExpertTaskRequest(
            task=(
                "Verify a batch of records, extract fields into JSON, and call an API "
                "to update status with evidence."
            ),
            app_name="route",
            service_url_template="https://example.com/{{query}}",
        ),
        exploration_memory=None,
    )

    assert profile.objective_type == "actuation"
    assert profile.requires_verification is True
    assert profile.requires_structured_output is True
    assert profile.requires_side_effect_execution is True
    assert profile.pure_llm_path_allowed is False


def test_profiler_applies_openclaw_contract_conservatively() -> None:
    service = TaskFeasibilityProfilerService()
    heuristic = service.profile(
        request=ExpertTaskRequest(
            task="Write a short greeting for the user.",
            app_name="route",
        ),
        exploration_memory=None,
    )

    merged = service.apply_contract(
        profile=heuristic,
        contract=TaskContractInference(
            summary="Need evidence-backed validation instead of a direct answer.",
            objective_type="verification",
            risk_level="high",
            requires_grounding=True,
            requires_verification=True,
            pure_llm_path_allowed=False,
            small_model_direct_answer_allowed=False,
            safe_direct_model_profile="balanced_text",
            recommended_build_strategies=["knowledge-api", "complex"],
            forbidden_build_strategies=["minimal"],
            confidence=0.82,
        ),
    )

    assert merged.objective_type == "verification"
    assert merged.risk_level == "high"
    assert merged.requires_grounding is True
    assert merged.requires_verification is True
    assert merged.pure_llm_path_allowed is False
    assert merged.small_model_direct_answer_allowed is False
    assert merged.safe_direct_model_profile == "balanced_text"
    assert "knowledge-api" in merged.recommended_build_strategies
    assert "minimal" in merged.forbidden_build_strategies
    assert any("OpenClaw contract summary" in item for item in merged.reasoning)


def test_profiler_marks_uploaded_document_as_attached_without_forcing_retrieval() -> None:
    profile = TaskFeasibilityProfilerService().profile(
        request=ExpertTaskRequest(
            task="请分析上传文档并给出风险和后续动作。",
            app_name="route",
            document_text="项目进入切换窗口，库存映射完成92%，但财务脚本联调尚未完成。",
        ),
        exploration_memory=None,
    )

    assert profile.knowledge_source_attached is False
    assert profile.requires_retrieval is False


def test_profiler_respects_negated_knowledge_request_for_document_source_tasks() -> None:
    profile = TaskFeasibilityProfilerService().profile(
        request=ExpertTaskRequest(
            task=(
                "\u8bf7\u4e25\u683c\u57fa\u4e8e\u9644\u4ef6\u6587\u6863\u8f93\u51fa\u4ea4\u63a5\u65b9\u6848\uff0c"
                "\u4e0d\u8981\u628a\u4e0a\u4f20\u6587\u6863\u5f53\u6210\u77e5\u8bc6\u5e93\u68c0\u7d22\u4efb\u52a1\u3002"
            ),
            app_name="route",
            document_text="\u670d\u52a1\u7ea6\u5b9a\u4e86 intake/runs \u4e0e runs/{run_id} \u8f6e\u8be2\u5b57\u6bb5\u3002",
        ),
        exploration_memory=None,
    )

    assert profile.knowledge_source_attached is False
    assert profile.requires_retrieval is False


def test_profiler_treats_document_handover_plan_as_grounded_analysis_not_http_actuation() -> None:
    profile = TaskFeasibilityProfilerService().profile(
        request=ExpertTaskRequest(
            task=(
                "请基于附件文档，为项目接手人输出一份可直接执行的 Dify 集成方案。"
                "必须写清最小状态契约、轮询规则和后端改造清单，不得引入文档未提及的新接口。"
            ),
            app_name="route",
            document_text=(
                "服务提供 intake/runs、runs/{run_id}、result 和 artifacts 接口，"
                "并说明 updated_at、progress、event_cursor 的轮询锚点。"
            ),
        ),
        exploration_memory=None,
    )

    assert profile.objective_type == "grounded_analysis"
    assert profile.requires_external_service is False
    assert profile.requires_side_effect_execution is False
    assert profile.requires_grounding is True
