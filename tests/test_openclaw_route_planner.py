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


def test_openclaw_route_planner_prompt_distinguishes_pure_document_source() -> None:
    service = OpenClawRoutePlannerService(FakeOpenClawClient())

    prompt = service._build_prompt(
        request=ExpertTaskRequest(
            task="请基于附件文档输出项目交接方案。",
            app_name="route",
            document_text="交接文档正文",
        ),
        blueprints=[
            CapabilityBlueprint(
                blueprint_id="document-grounded-plan-zh",
                title="document plan",
                summary="document plan",
                scenario="document-grounded-plan",
                build_strategy="document-grounded-plan",
                required_inputs=["document_source"],
            )
        ],
        workflow_artifacts=[],
        exploration_memory=None,
        feasibility_profile=TaskFeasibilityProfile(
            requires_grounding=True,
            requires_structured_output=True,
        ),
    )

    assert '"has_pure_document_source":true' in prompt
    assert '"document_source_mode":"pure_document_source"' in prompt
    assert "do not set `required_inputs` to `knowledge_source`" in prompt


def test_openclaw_route_planner_recovers_from_json_like_payload() -> None:
    service = OpenClawRoutePlannerService(FakeOpenClawClient())

    plan = service._parse_plan(
        """
        Planner output:
        ```json
        {
          "summary": "Prefer the "document-grounded-plan-zh" workflow for this attached handover document.",
          "task_type": "document_grounded_plan",
          "objective_type": "plan_generation",
          "preferred_blueprint_id": "document-grounded-plan-zh",
          "preferred_build_strategy": "document-grounded-plan",
          "should_reuse_existing": true,
          "required_inputs": ["document_source"],
          "required_capabilities": ["llm", "iteration"],
          "intent_tags": ["document-source", "handover-plan"],
          "strategy_hints": [
            "Treat uploaded files as "document_source" instead of knowledge retrieval.",
            "Keep the output anchored to the file."
          ],
          "risks": ["Large documents can still require chunking later."],
          "recommended_model_profile": "balanced_text",
          "confidence": 0.88
        }
        ```
        """
    )

    assert plan is not None
    assert plan.summary == 'Prefer the "document-grounded-plan-zh" workflow for this attached handover document.'
    assert plan.preferred_blueprint_id == "document-grounded-plan-zh"
    assert plan.preferred_build_strategy == "document-grounded-plan"
    assert plan.required_inputs == ["document_source"]
    assert plan.required_capabilities == ["llm", "iteration"]
    assert plan.strategy_hints[0] == 'Treat uploaded files as "document_source" instead of knowledge retrieval.'
    assert plan.recommended_model_profile == "balanced_text"
