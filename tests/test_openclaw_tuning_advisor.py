from openclaw_dify_expert_agent.application.services.openclaw_tuning_advisor import (
    OpenClawTuningAdvisorService,
)
from openclaw_dify_expert_agent.domain.expert import (
    TASK_ROUTE_BUILD_BLUEPRINT,
    CapabilityBlueprint,
    ExpertTaskRequest,
    TaskRouteDecision,
)
from openclaw_dify_expert_agent.domain.feasibility import TaskFeasibilityProfile
from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus
from openclaw_dify_expert_agent.domain.quality import ExpertQualityEvaluation, QualitySignal
from openclaw_dify_expert_agent.domain.workflow_spec import WorkflowSpecResult


class FakeOpenClawClient:
    def run_agent_json(self, **_: object):
        return (
            ProbeResult(name="openclaw.agent", status=ProbeStatus.OK, detail="ok"),
            {
                "status": "completed",
                "result": {
                    "payloads": [
                        {
                            "text": (
                                '{"should_retry":true,'
                                '"strategy":"upgrade_blueprint:advanced-node-suite-zh",'
                                '"reason":"Current workflow lacks iterative evidence handling.",'
                                '"target_blueprint_id":"advanced-node-suite-zh",'
                                '"request_overrides":{"model_profile":"default"},'
                                '"confidence":0.92,'
                                '"notes":["Need iterative grounding."]}'
                            )
                        }
                    ]
                },
            },
        )


def _evaluation() -> ExpertQualityEvaluation:
    return ExpertQualityEvaluation(
        score=0.41,
        threshold=0.72,
        passed=False,
        summary="needs tuning",
        signals=[
            QualitySignal("workflow_execution", 1.0, 0.35, True, "ok"),
            QualitySignal("output_presence", 1.0, 0.15, True, "ok"),
            QualitySignal("task_alignment", 0.2, 0.15, False, "task"),
            QualitySignal("scenario_alignment", 0.2, 0.2, False, "scenario"),
            QualitySignal("grounding_evidence", 0.0, 0.12, False, "grounding"),
        ],
    )


def test_openclaw_tuning_advisor_parses_structured_plan() -> None:
    service = OpenClawTuningAdvisorService(FakeOpenClawClient())

    probe, plan = service.advise(
        request=ExpertTaskRequest(
            task="Analyze a long audited knowledge workflow.",
            app_name="advisor",
        ),
        route=TaskRouteDecision(
            action=TASK_ROUTE_BUILD_BLUEPRINT,
            reason="build",
            blueprint_id="knowledge-api-zh",
            required_capabilities=["knowledge-base"],
            recommended_model_profile="balanced_text",
            feasibility_profile=TaskFeasibilityProfile(
                requires_grounding=True,
                requires_iteration=True,
                requires_verification=True,
            ),
        ),
        blueprint=CapabilityBlueprint(
            blueprint_id="knowledge-api-zh",
            title="knowledge",
            summary="knowledge",
            scenario="knowledge-api",
            build_strategy="knowledge-api",
        ),
        evaluation=_evaluation(),
        workflow_result=WorkflowSpecResult(
            app_id="app-1",
            app_name="advisor",
            mode="workflow",
            draft_hash="draft-1",
            run_status="succeeded",
            run_outputs={"text": "insufficient"},
        ),
        prior_attempts=[],
        candidate_blueprints=[
            CapabilityBlueprint(
                blueprint_id="advanced-node-suite-zh",
                title="advanced",
                summary="advanced",
                scenario="advanced-suite",
                build_strategy="advanced-suite",
            )
        ],
    )

    assert probe.status == ProbeStatus.OK
    assert plan is not None
    assert plan.target_blueprint_id == "advanced-node-suite-zh"
    assert plan.request_overrides["model_profile"] == "default"
    assert plan.confidence == 0.92
    assert plan.metadata["notes"] == ["Need iterative grounding."]
