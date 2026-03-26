from openclaw_dify_expert_agent.application.services.openclaw_route_planner import (
    OpenClawRoutePlannerService,
)
from openclaw_dify_expert_agent.domain.expert import CapabilityBlueprint, ExpertTaskRequest
from openclaw_dify_expert_agent.domain.feasibility import TaskFeasibilityProfile
from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus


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
                                '{"summary":"需要先探索知识源和复用机会","task_type":"knowledge_qa",'
                                '"objective_type":"solve_business_problem",'
                                '"preferred_blueprint_id":"knowledge-native-zh",'
                                '"preferred_build_strategy":"knowledge-native",'
                                '"should_reuse_existing":true,'
                                '"required_inputs":["knowledge_source"],'
                                '"required_capabilities":["knowledge-base"],'
                                '"intent_tags":["knowledge-qa","reuse-first"],'
                                '"strategy_hints":["evidence-first"],'
                                '"risks":["dataset_missing"],'
                                '"recommended_model_profile":"small_text",'
                                '"confidence":0.91}'
                            )
                        }
                    ]
                },
            },
        )


def test_openclaw_route_planner_parses_strategy_plan() -> None:
    service = OpenClawRoutePlannerService(FakeOpenClawClient())

    probe, plan = service.plan(
        request=ExpertTaskRequest(task="请用知识库回答项目代号", app_name="route"),
        blueprints=[
            CapabilityBlueprint(
                blueprint_id="knowledge-native-zh",
                title="knowledge",
                summary="knowledge",
                scenario="knowledge",
                build_strategy="knowledge-native",
            )
        ],
        workflow_artifacts=[],
        exploration_memory=None,
    )

    assert probe.status == ProbeStatus.OK
    assert plan is not None
    assert plan.preferred_blueprint_id == "knowledge-native-zh"
    assert plan.preferred_build_strategy == "knowledge-native"
    assert plan.required_capabilities == ["knowledge-base"]
    assert plan.intent_tags == ["knowledge-qa", "reuse-first"]
    assert plan.strategy_hints == ["evidence-first"]
    assert plan.recommended_model_profile == "small_text"


def test_openclaw_route_planner_prompt_includes_feasibility_constraints() -> None:
    service = OpenClawRoutePlannerService(FakeOpenClawClient())

    prompt = service._build_prompt(
        request=ExpertTaskRequest(task="请分析长文档", app_name="route", dataset_id="dataset-1"),
        blueprints=[],
        workflow_artifacts=[],
        exploration_memory=None,
        feasibility_profile=TaskFeasibilityProfile(
            requires_chunking=True,
            requires_retrieval=True,
            direct_prompt_tokens=50000,
            estimated_total_tokens=50000,
        ),
    )

    assert "weak_execution_contract" in prompt
    assert "capability_surface" in prompt
    assert '"requires_chunking":true' in prompt
    assert '"dataset_highlights"' in prompt
