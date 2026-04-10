from openclaw_dify_expert_agent.application.services.openclaw_task_contract_analyzer import (
    OpenClawTaskContractAnalyzerService,
)
from openclaw_dify_expert_agent.domain.expert import ExpertTaskRequest, ExplorationMemory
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
                                '{"summary":"Need grounded verification before any execution.",'
                                '"objective_type":"verification",'
                                '"risk_level":"high",'
                                '"workload_scale":"large",'
                                '"batch_size_hint":4,'
                                '"requires_chunking":true,'
                                '"requires_retrieval":true,'
                                '"requires_iteration":true,'
                                '"requires_grounding":true,'
                                '"requires_verification":true,'
                                '"pure_llm_path_allowed":false,'
                                '"small_model_direct_answer_allowed":false,'
                                '"safe_direct_model_profile":"balanced_text",'
                                '"recommended_build_strategies":["advanced-suite","knowledge-api"],'
                                '"forbidden_build_strategies":["minimal"],'
                                '"intent_markers":["grounded-analysis","verification"],'
                                '"warnings":["Do not route this task to a direct one-shot workflow."],'
                                '"reasoning":["The task combines long context and audit requirements."],'
                                '"confidence":0.93}'
                            )
                        }
                    ]
                },
            },
        )


def test_openclaw_task_contract_analyzer_parses_contract() -> None:
    service = OpenClawTaskContractAnalyzerService(FakeOpenClawClient())

    probe, contract = service.infer(
        request=ExpertTaskRequest(
            task="Review enterprise records and produce an evidence-backed answer.",
            app_name="contract",
            dataset_id="dataset-1",
        ),
        exploration_memory=ExplorationMemory(
            generated_at="now",
            dify_base_url="http://localhost",
            datasets=[{"id": "dataset-1"}],
            block_types=["knowledge-retrieval", "iteration"],
        ),
    )

    assert probe.status == ProbeStatus.OK
    assert contract is not None
    assert contract.objective_type == "verification"
    assert contract.risk_level == "high"
    assert contract.requires_chunking is True
    assert contract.requires_retrieval is True
    assert contract.requires_grounding is True
    assert contract.pure_llm_path_allowed is False
    assert contract.small_model_direct_answer_allowed is False
    assert contract.recommended_build_strategies == ["advanced-suite", "knowledge-api"]


def test_openclaw_task_contract_prompt_includes_workspace_summary() -> None:
    service = OpenClawTaskContractAnalyzerService(FakeOpenClawClient())

    prompt = service._build_prompt(
        request=ExpertTaskRequest(
            task="Sync audit results back to the service.",
            app_name="contract",
            service_url_template="https://example.com/{{query}}",
        ),
        exploration_memory=ExplorationMemory(
            generated_at="now",
            dify_base_url="http://localhost",
            datasets=[{"id": "dataset-1"}],
            block_types=["http-request", "tool"],
            tools_by_kind={"builtin": [{"name": "time"}]},
        ),
    )

    assert "OCDE task contract analyzer" in prompt
    assert '"dataset_count":1' in prompt
    assert '"block_types":[' in prompt
    assert '"service_url_template":"https://example.com/{{query}}"' in prompt
    assert '"tool_highlights"' in prompt


def test_openclaw_task_contract_prompt_distinguishes_pure_document_source() -> None:
    service = OpenClawTaskContractAnalyzerService(FakeOpenClawClient())

    prompt = service._build_prompt(
        request=ExpertTaskRequest(
            task="请基于附件文档输出交接与轮询方案。",
            app_name="contract",
            document_text="文档正文",
        ),
        exploration_memory=None,
    )

    assert '"has_pure_document_source":true' in prompt
    assert '"document_source_mode":"pure_document_source"' in prompt
    assert "do not set `requires_retrieval=true`" in prompt


def test_openclaw_task_contract_analyzer_recovers_from_json_like_payload() -> None:
    service = OpenClawTaskContractAnalyzerService(FakeOpenClawClient())

    contract = service._parse_contract(
        """
        Analysis draft:
        ```json
        {
          "summary": "The task must stay "document_source" grounded and should not call retrieval.",
          "objective_type": "plan_generation",
          "risk_level": "medium",
          "workload_scale": "medium",
          "batch_size_hint": 1,
          "requires_chunking": false,
          "requires_retrieval": false,
          "requires_iteration": false,
          "requires_external_service": false,
          "requires_tooling": false,
          "requires_grounding": true,
          "requires_verification": false,
          "requires_structured_output": true,
          "requires_side_effect_execution": false,
          "pure_llm_path_allowed": false,
          "small_model_direct_answer_allowed": false,
          "safe_direct_model_profile": "balanced_text",
          "recommended_build_strategies": ["document-grounded-plan", "long-text-analysis"],
          "forbidden_build_strategies": ["knowledge-native", "knowledge-api"],
          "intent_markers": ["document-source", "handover-plan"],
          "warnings": ["Keep the answer anchored to the uploaded file."],
          "reasoning": [
            "The task explicitly says "strictly follow" the attached document.",
            "The user does not provide any dataset binding."
          ],
          "confidence": 0.91
        }
        ```
        """
    )

    assert contract is not None
    assert contract.summary == 'The task must stay "document_source" grounded and should not call retrieval.'
    assert contract.requires_retrieval is False
    assert contract.requires_grounding is True
    assert contract.requires_structured_output is True
    assert contract.recommended_build_strategies == ["document-grounded-plan", "long-text-analysis"]
    assert contract.forbidden_build_strategies == ["knowledge-native", "knowledge-api"]
    assert contract.reasoning[0] == 'The task explicitly says "strictly follow" the attached document.'
