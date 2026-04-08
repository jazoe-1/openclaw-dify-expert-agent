from openclaw_dify_expert_agent.application.services.expert_workflow_tuner import (
    ExpertWorkflowTunerService,
)
from openclaw_dify_expert_agent.domain.expert import (
    TASK_ROUTE_BUILD_BLUEPRINT,
    CapabilityBlueprint,
    ExpertTaskRequest,
    TaskRouteDecision,
)
from openclaw_dify_expert_agent.domain.feasibility import TaskFeasibilityProfile
from openclaw_dify_expert_agent.domain.quality import (
    ExpertQualityEvaluation,
    QualitySignal,
    WorkflowTuningAttempt,
    WorkflowTuningPlan,
)
from openclaw_dify_expert_agent.domain.workflow_spec import WorkflowSpecResult


def _failed_evaluation(*, scenario_failed: bool = False, language_failed: bool = False) -> ExpertQualityEvaluation:
    return ExpertQualityEvaluation(
        score=0.4,
        threshold=0.72,
        passed=False,
        summary="failed",
        signals=[
            QualitySignal("workflow_execution", 1.0, 0.35, True, "ok"),
            QualitySignal("output_presence", 1.0, 0.15, True, "ok"),
            QualitySignal("language_alignment", 0.0 if language_failed else 1.0, 0.15, not language_failed, "lang"),
            QualitySignal("task_alignment", 0.2, 0.15, False, "task"),
            QualitySignal("scenario_alignment", 0.0 if scenario_failed else 1.0, 0.20, not scenario_failed, "scenario"),
        ],
    )


def _model_only_failed_evaluation() -> ExpertQualityEvaluation:
    return ExpertQualityEvaluation(
        score=0.4,
        threshold=0.72,
        passed=False,
        summary="failed",
        signals=[
            QualitySignal("workflow_execution", 0.0, 0.35, False, "exec"),
            QualitySignal("output_presence", 1.0, 0.15, True, "ok"),
            QualitySignal("language_alignment", 1.0, 0.15, True, "lang"),
            QualitySignal("task_alignment", 1.0, 0.15, True, "task"),
            QualitySignal("scenario_alignment", 1.0, 0.20, True, "scenario"),
        ],
    )


def _structured_output_failed_evaluation() -> ExpertQualityEvaluation:
    return ExpertQualityEvaluation(
        score=0.68,
        threshold=0.72,
        passed=False,
        summary="failed",
        signals=[
            QualitySignal("workflow_execution", 1.0, 0.35, True, "ok"),
            QualitySignal("output_presence", 1.0, 0.15, True, "ok"),
            QualitySignal("language_alignment", 1.0, 0.15, True, "lang"),
            QualitySignal("task_alignment", 1.0, 0.15, True, "task"),
            QualitySignal("scenario_alignment", 1.0, 0.20, True, "scenario"),
            QualitySignal("structured_output_contract", 0.0, 0.12, False, "structure"),
        ],
    )


class FakeAdvisor:
    def __init__(self, plan: WorkflowTuningPlan | None) -> None:
        self._plan = plan

    def advise(self, **_: object):
        return None, self._plan


def test_tuner_switches_knowledge_mode_first() -> None:
    tuner = ExpertWorkflowTunerService()

    plan = tuner.plan_next_attempt(
        request=ExpertTaskRequest(
            task="请构建知识库问答工作流",
            app_name="知识工作流",
            workflow_mode="native",
        ),
        blueprint=CapabilityBlueprint(
            blueprint_id="knowledge-native-zh",
            title="知识库",
            summary="knowledge",
            scenario="knowledge-native",
            build_strategy="knowledge-native",
        ),
        evaluation=_failed_evaluation(),
        prior_attempts=[],
    )

    assert plan is not None
    assert plan.strategy == "switch_knowledge_mode"
    assert plan.request_overrides["workflow_mode"] == "api-retrieval"


def test_tuner_enforces_complex_sections_before_model_escalation() -> None:
    tuner = ExpertWorkflowTunerService()

    plan = tuner.plan_next_attempt(
        request=ExpertTaskRequest(
            task="请构建复杂工作流",
            app_name="复杂工作流",
            response_sections=[],
        ),
        blueprint=CapabilityBlueprint(
            blueprint_id="complex-capability-zh",
            title="复杂工作流",
            summary="complex",
            scenario="complex",
            build_strategy="complex",
        ),
        evaluation=_failed_evaluation(scenario_failed=True),
        prior_attempts=[],
    )

    assert plan is not None
    assert plan.strategy == "enforce_complex_sections"
    assert plan.request_overrides["response_sections"] == ["结论", "证据", "运行检查", "风险与下一步"]


def test_tuner_escalates_model_profile_when_no_other_fix_applies() -> None:
    tuner = ExpertWorkflowTunerService()

    plan = tuner.plan_next_attempt(
        request=ExpertTaskRequest(
            task="请回答问题",
            app_name="最小工作流",
            model_profile="small_text",
        ),
        blueprint=CapabilityBlueprint(
            blueprint_id="minimal-chat-zh",
            title="最小工作流",
            summary="minimal",
            scenario="minimal",
            build_strategy="minimal",
        ),
        evaluation=_model_only_failed_evaluation(),
        prior_attempts=[],
    )

    assert plan is not None
    assert plan.strategy == "switch_model_profile:balanced_text"
    assert plan.request_overrides["model_profile"] == "balanced_text"


def test_tuner_fixes_structured_output_before_model_escalation() -> None:
    tuner = ExpertWorkflowTunerService()

    plan = tuner.plan_next_attempt(
        request=ExpertTaskRequest(
            task="Please return stable structured output.",
            app_name="complex",
            model_profile="small_text",
        ),
        blueprint=CapabilityBlueprint(
            blueprint_id="complex-capability-zh",
            title="complex",
            summary="complex",
            scenario="complex",
            build_strategy="complex",
        ),
        evaluation=_structured_output_failed_evaluation(),
        prior_attempts=[],
    )

    assert plan is not None
    assert plan.strategy == "enforce_json_structured_output"
    assert plan.request_overrides["response_sections"] == ["结论", "证据", "运行检查", "风险与下一步"]
    assert "quality_prompt_suffix" in plan.request_overrides


def test_tuner_upgrades_blueprint_when_contract_evidence_fails() -> None:
    tuner = ExpertWorkflowTunerService()

    plan = tuner.plan_next_attempt(
        request=ExpertTaskRequest(
            task="Analyze a grounded verified task.",
            app_name="workflow",
            dataset_id="dataset-1",
            model_profile="balanced_text",
            knowledge_retrieval_model={"top_k": 6},
        ),
        blueprint=CapabilityBlueprint(
            blueprint_id="knowledge-api-zh",
            title="knowledge",
            summary="knowledge",
            scenario="knowledge-api",
            build_strategy="knowledge-api",
            required_inputs=["knowledge_source"],
        ),
        evaluation=ExpertQualityEvaluation(
            score=0.38,
            threshold=0.72,
            passed=False,
            summary="failed",
            signals=[
                QualitySignal("workflow_execution", 1.0, 0.35, True, "ok"),
                QualitySignal("output_presence", 1.0, 0.15, True, "ok"),
                QualitySignal("language_alignment", 1.0, 0.15, True, "lang"),
                QualitySignal("task_alignment", 0.2, 0.15, False, "task"),
                QualitySignal("scenario_alignment", 0.2, 0.2, False, "scenario"),
                QualitySignal("verification_evidence", 0.0, 0.12, False, "verify"),
            ],
        ),
        prior_attempts=[],
        route=TaskRouteDecision(
            action=TASK_ROUTE_BUILD_BLUEPRINT,
            reason="build",
            blueprint_id="knowledge-api-zh",
            required_capabilities=["knowledge-base"],
            recommended_model_profile="balanced_text",
            feasibility_profile=TaskFeasibilityProfile(
                requires_grounding=True,
                requires_verification=True,
            ),
        ),
        workflow_result=WorkflowSpecResult(
            app_id="app-1",
            app_name="workflow",
            mode="workflow",
            draft_hash="draft-1",
            run_status="succeeded",
            run_outputs={"text": "missing verification"},
        ),
        available_blueprints=[
            CapabilityBlueprint(
                blueprint_id="knowledge-api-zh",
                title="knowledge",
                summary="knowledge",
                scenario="knowledge-api",
                build_strategy="knowledge-api",
                required_inputs=["knowledge_source"],
            ),
            CapabilityBlueprint(
                blueprint_id="advanced-node-suite-zh",
                title="advanced",
                summary="advanced",
                scenario="advanced-suite",
                build_strategy="advanced-suite",
                required_inputs=["knowledge_source"],
            ),
        ],
    )

    assert plan is not None
    assert plan.target_blueprint_id == "advanced-node-suite-zh"
    assert plan.strategy == "upgrade_blueprint:advanced-node-suite-zh"


def test_tuner_does_not_downgrade_explicit_advanced_node_tasks() -> None:
    tuner = ExpertWorkflowTunerService()

    plan = tuner.plan_next_attempt(
        request=ExpertTaskRequest(
            task="请构建一个包含知识库、迭代和循环等高级节点的工作流。",
            app_name="workflow",
            sample_path="sample.txt",
            model_profile="small_text",
        ),
        blueprint=CapabilityBlueprint(
            blueprint_id="advanced-node-suite-zh",
            title="advanced",
            summary="advanced",
            scenario="advanced-suite",
            build_strategy="advanced-suite",
            required_inputs=["knowledge_source"],
            required_capabilities=["knowledge-base", "iteration", "loop"],
        ),
        evaluation=ExpertQualityEvaluation(
            score=0.61,
            threshold=0.72,
            passed=False,
            summary="failed",
            signals=[
                QualitySignal("workflow_execution", 1.0, 0.35, True, "ok"),
                QualitySignal("output_presence", 1.0, 0.15, True, "ok"),
                QualitySignal("language_alignment", 1.0, 0.15, True, "lang"),
                QualitySignal("task_alignment", 0.6, 0.15, True, "task"),
                QualitySignal("scenario_alignment", 1.0, 0.2, True, "scenario"),
                QualitySignal("grounding_evidence", 0.0, 0.12, False, "grounding"),
            ],
        ),
        prior_attempts=[],
        route=TaskRouteDecision(
            action=TASK_ROUTE_BUILD_BLUEPRINT,
            reason="build",
            blueprint_id="advanced-node-suite-zh",
            required_capabilities=["knowledge-base", "iteration", "loop"],
            recommended_model_profile="balanced_text",
            feasibility_profile=TaskFeasibilityProfile(
                requires_grounding=True,
                requires_iteration=True,
            ),
        ),
        workflow_result=WorkflowSpecResult(
            app_id="app-1",
            app_name="workflow",
            mode="workflow",
            draft_hash="draft-1",
            run_status="succeeded",
            run_outputs={"text": "insufficient evidence"},
        ),
        available_blueprints=[
            CapabilityBlueprint(
                blueprint_id="knowledge-api-zh",
                title="knowledge",
                summary="knowledge",
                scenario="knowledge-api",
                build_strategy="knowledge-api",
                required_inputs=["knowledge_source"],
            ),
            CapabilityBlueprint(
                blueprint_id="advanced-node-suite-zh",
                title="advanced",
                summary="advanced",
                scenario="advanced-suite",
                build_strategy="advanced-suite",
                required_inputs=["knowledge_source"],
                required_capabilities=["knowledge-base", "iteration", "loop"],
            ),
        ],
    )

    assert plan is not None
    assert plan.target_blueprint_id is None
    assert plan.strategy == "switch_model_profile:balanced_text"


def test_tuner_prefers_sanitized_openclaw_advice_when_available() -> None:
    tuner = ExpertWorkflowTunerService(
        advisor=FakeAdvisor(
            WorkflowTuningPlan(
                strategy="openclaw_adaptive_tuning",
                reason="OpenClaw prefers stronger retrieval and model profile.",
                request_overrides={
                    "model_profile": "default",
                    "quality_prompt_suffix": "Show evidence explicitly.",
                    "forbidden_field": "ignore-me",
                },
                target_blueprint_id="advanced-node-suite-zh",
                planner_source="openclaw",
                confidence=0.9,
            )
        )
    )

    plan = tuner.plan_next_attempt(
        request=ExpertTaskRequest(
            task="Analyze a grounded verified task.",
            app_name="workflow",
            dataset_id="dataset-1",
            model_profile="balanced_text",
            enable_openclaw_tuning=True,
        ),
        blueprint=CapabilityBlueprint(
            blueprint_id="knowledge-api-zh",
            title="knowledge",
            summary="knowledge",
            scenario="knowledge-api",
            build_strategy="knowledge-api",
            required_inputs=["knowledge_source"],
        ),
        evaluation=ExpertQualityEvaluation(
            score=0.38,
            threshold=0.72,
            passed=False,
            summary="failed",
            signals=[
                QualitySignal("workflow_execution", 1.0, 0.35, True, "ok"),
                QualitySignal("output_presence", 1.0, 0.15, True, "ok"),
                QualitySignal("language_alignment", 1.0, 0.15, True, "lang"),
                QualitySignal("task_alignment", 0.2, 0.15, False, "task"),
                QualitySignal("scenario_alignment", 0.2, 0.2, False, "scenario"),
            ],
        ),
        prior_attempts=[],
        route=TaskRouteDecision(
            action=TASK_ROUTE_BUILD_BLUEPRINT,
            reason="build",
            blueprint_id="knowledge-api-zh",
            required_capabilities=["knowledge-base"],
            recommended_model_profile="balanced_text",
            feasibility_profile=TaskFeasibilityProfile(requires_grounding=True),
        ),
        workflow_result=WorkflowSpecResult(
            app_id="app-1",
            app_name="workflow",
            mode="workflow",
            draft_hash="draft-1",
            run_status="succeeded",
            run_outputs={"text": "insufficient"},
        ),
        available_blueprints=[
            CapabilityBlueprint(
                blueprint_id="knowledge-api-zh",
                title="knowledge",
                summary="knowledge",
                scenario="knowledge-api",
                build_strategy="knowledge-api",
                required_inputs=["knowledge_source"],
            ),
            CapabilityBlueprint(
                blueprint_id="advanced-node-suite-zh",
                title="advanced",
                summary="advanced",
                scenario="advanced-suite",
                build_strategy="advanced-suite",
                required_inputs=["knowledge_source"],
            ),
        ],
    )

    assert plan is not None
    assert plan.planner_source == "openclaw"
    assert plan.target_blueprint_id == "advanced-node-suite-zh"
    assert plan.request_overrides["model_profile"] == "default"
    assert "forbidden_field" not in plan.request_overrides


def test_tuner_blocks_openclaw_blueprint_jump_outside_bounded_upgrade_path() -> None:
    tuner = ExpertWorkflowTunerService(
        advisor=FakeAdvisor(
            WorkflowTuningPlan(
                strategy="openclaw_adaptive_tuning",
                reason="Jump to long text analysis.",
                request_overrides={},
                target_blueprint_id="long-text-analysis-zh",
                planner_source="openclaw",
                confidence=0.9,
            )
        )
    )

    plan = tuner.plan_next_attempt(
        request=ExpertTaskRequest(
            task="Analyze a grounded verified task.",
            app_name="workflow",
            dataset_id="dataset-1",
            model_profile="balanced_text",
            enable_openclaw_tuning=True,
        ),
        blueprint=CapabilityBlueprint(
            blueprint_id="knowledge-api-zh",
            title="knowledge",
            summary="knowledge",
            scenario="knowledge-api",
            build_strategy="knowledge-api",
            required_inputs=["knowledge_source"],
        ),
        evaluation=ExpertQualityEvaluation(
            score=0.38,
            threshold=0.72,
            passed=False,
            summary="failed",
            signals=[
                QualitySignal("workflow_execution", 1.0, 0.35, True, "ok"),
                QualitySignal("output_presence", 1.0, 0.15, True, "ok"),
                QualitySignal("language_alignment", 1.0, 0.15, True, "lang"),
                QualitySignal("task_alignment", 0.2, 0.15, False, "task"),
                QualitySignal("scenario_alignment", 0.2, 0.2, False, "scenario"),
                QualitySignal("verification_evidence", 0.0, 0.12, False, "verify"),
            ],
        ),
        prior_attempts=[],
        route=TaskRouteDecision(
            action=TASK_ROUTE_BUILD_BLUEPRINT,
            reason="build",
            blueprint_id="knowledge-api-zh",
            required_capabilities=["knowledge-base"],
            recommended_model_profile="balanced_text",
            feasibility_profile=TaskFeasibilityProfile(
                requires_grounding=True,
                requires_verification=True,
            ),
        ),
        workflow_result=WorkflowSpecResult(
            app_id="app-1",
            app_name="workflow",
            mode="workflow",
            draft_hash="draft-1",
            run_status="succeeded",
            run_outputs={"text": "missing verification"},
        ),
        available_blueprints=[
            CapabilityBlueprint(
                blueprint_id="knowledge-api-zh",
                title="knowledge",
                summary="knowledge",
                scenario="knowledge-api",
                build_strategy="knowledge-api",
                required_inputs=["knowledge_source"],
            ),
            CapabilityBlueprint(
                blueprint_id="advanced-node-suite-zh",
                title="advanced",
                summary="advanced",
                scenario="advanced-suite",
                build_strategy="advanced-suite",
                required_inputs=["knowledge_source"],
            ),
            CapabilityBlueprint(
                blueprint_id="long-text-analysis-zh",
                title="long-text",
                summary="long-text",
                scenario="long-text-analysis",
                build_strategy="long-text-analysis",
                required_inputs=["document_source"],
            ),
        ],
    )

    assert plan is not None
    assert plan.target_blueprint_id is None
    assert plan.strategy == "expand_knowledge_queries"


def test_tuner_allows_only_one_blueprint_upgrade_per_execution() -> None:
    tuner = ExpertWorkflowTunerService()

    plan = tuner.plan_next_attempt(
        request=ExpertTaskRequest(
            task="Analyze a grounded verified task.",
            app_name="workflow",
            dataset_id="dataset-1",
            model_profile="balanced_text",
        ),
        blueprint=CapabilityBlueprint(
            blueprint_id="advanced-node-suite-zh",
            title="advanced",
            summary="advanced",
            scenario="advanced-suite",
            build_strategy="advanced-suite",
            required_inputs=["knowledge_source"],
        ),
        evaluation=ExpertQualityEvaluation(
            score=0.38,
            threshold=0.72,
            passed=False,
            summary="failed",
            signals=[
                QualitySignal("workflow_execution", 1.0, 0.35, True, "ok"),
                QualitySignal("output_presence", 1.0, 0.15, True, "ok"),
                QualitySignal("language_alignment", 1.0, 0.15, True, "lang"),
                QualitySignal("task_alignment", 0.2, 0.15, False, "task"),
                QualitySignal("scenario_alignment", 0.2, 0.2, False, "scenario"),
                QualitySignal("side_effect_evidence", 0.0, 0.12, False, "execute"),
            ],
        ),
        prior_attempts=[
            WorkflowTuningAttempt(
                round_index=1,
                strategy="upgrade_blueprint:advanced-node-suite-zh",
                reason="upgrade once",
                target_blueprint_id="advanced-node-suite-zh",
            )
        ],
        route=TaskRouteDecision(
            action=TASK_ROUTE_BUILD_BLUEPRINT,
            reason="build",
            blueprint_id="advanced-node-suite-zh",
            required_capabilities=["knowledge-base", "iteration", "loop"],
            recommended_model_profile="balanced_text",
            feasibility_profile=TaskFeasibilityProfile(
                requires_grounding=True,
                requires_verification=True,
                requires_side_effect_execution=True,
            ),
        ),
        workflow_result=WorkflowSpecResult(
            app_id="app-1",
            app_name="workflow",
            mode="workflow",
            draft_hash="draft-1",
            run_status="succeeded",
            run_outputs={"text": "missing actuation evidence"},
        ),
        available_blueprints=[
            CapabilityBlueprint(
                blueprint_id="advanced-node-suite-zh",
                title="advanced",
                summary="advanced",
                scenario="advanced-suite",
                build_strategy="advanced-suite",
                required_inputs=["knowledge_source"],
            ),
            CapabilityBlueprint(
                blueprint_id="complex-capability-zh",
                title="complex",
                summary="complex",
                scenario="complex",
                build_strategy="complex",
                required_inputs=["knowledge_source"],
            ),
        ],
    )

    assert plan is not None
    assert plan.target_blueprint_id is None
    assert plan.strategy == "switch_model_profile:default"


def test_tuner_expands_knowledge_queries_before_model_escalation() -> None:
    tuner = ExpertWorkflowTunerService()

    plan = tuner.plan_next_attempt(
        request=ExpertTaskRequest(
            task="Answer with grounded evidence.",
            app_name="knowledge",
            dataset_id="dataset-1",
            knowledge_query_mode="",
        ),
        blueprint=CapabilityBlueprint(
            blueprint_id="knowledge-api-zh",
            title="knowledge",
            summary="knowledge",
            scenario="knowledge-api",
            build_strategy="knowledge-api",
        ),
        evaluation=ExpertQualityEvaluation(
            score=0.44,
            threshold=0.72,
            passed=False,
            summary="failed",
            signals=[
                QualitySignal("workflow_execution", 1.0, 0.35, True, "ok"),
                QualitySignal("output_presence", 1.0, 0.15, True, "ok"),
                QualitySignal("task_alignment", 0.2, 0.15, False, "task"),
                QualitySignal("scenario_alignment", 0.2, 0.20, False, "scenario"),
                QualitySignal("grounding_evidence", 0.0, 0.12, False, "grounding"),
            ],
        ),
        prior_attempts=[],
    )

    assert plan is not None
    assert plan.strategy == "expand_knowledge_queries"
    assert plan.request_overrides["knowledge_query_mode"] == "expanded_query"


def test_tuner_switches_long_text_to_chunked_mode_when_direct_mode_fails() -> None:
    tuner = ExpertWorkflowTunerService()

    plan = tuner.plan_next_attempt(
        request=ExpertTaskRequest(
            task="Analyze the uploaded long document.",
            app_name="long-text",
            long_text_execution_mode="direct",
        ),
        blueprint=CapabilityBlueprint(
            blueprint_id="long-text-analysis-zh",
            title="long-text",
            summary="long-text",
            scenario="long-text-analysis",
            build_strategy="long-text-analysis",
        ),
        evaluation=ExpertQualityEvaluation(
            score=0.40,
            threshold=0.72,
            passed=False,
            summary="failed",
            signals=[
                QualitySignal("workflow_execution", 1.0, 0.35, True, "ok"),
                QualitySignal("output_presence", 1.0, 0.15, True, "ok"),
                QualitySignal("task_alignment", 0.2, 0.15, False, "task"),
                QualitySignal("scenario_alignment", 0.2, 0.20, False, "scenario"),
            ],
        ),
        prior_attempts=[],
    )

    assert plan is not None
    assert plan.strategy == "switch_long_text_execution_mode:chunked_reduce"
    assert plan.request_overrides["long_text_execution_mode"] == "chunked_reduce"


def test_tuner_switches_document_grounded_plan_to_chunked_mode_when_direct_mode_fails() -> None:
    tuner = ExpertWorkflowTunerService()

    plan = tuner.plan_next_attempt(
        request=ExpertTaskRequest(
            task="Generate a document-grounded handover plan.",
            app_name="document-plan",
            long_text_execution_mode="direct",
        ),
        blueprint=CapabilityBlueprint(
            blueprint_id="document-grounded-plan-zh",
            title="document-plan",
            summary="document-plan",
            scenario="document-grounded-plan",
            build_strategy="document-grounded-plan",
        ),
        evaluation=ExpertQualityEvaluation(
            score=0.40,
            threshold=0.72,
            passed=False,
            summary="failed",
            signals=[
                QualitySignal("workflow_execution", 1.0, 0.35, True, "ok"),
                QualitySignal("output_presence", 1.0, 0.15, True, "ok"),
                QualitySignal("task_alignment", 0.2, 0.15, False, "task"),
                QualitySignal("scenario_alignment", 0.2, 0.20, False, "scenario"),
            ],
        ),
        prior_attempts=[],
    )

    assert plan is not None
    assert plan.strategy == "switch_long_text_execution_mode:chunked_reduce"
    assert plan.request_overrides["long_text_execution_mode"] == "chunked_reduce"
