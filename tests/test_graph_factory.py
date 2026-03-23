from openclaw_dify_expert_agent.domain.workflow import DEFAULT_MINIMAL_SYSTEM_PROMPT
from openclaw_dify_expert_agent.infrastructure.dify.graph_factory import (
    DEFAULT_WORKFLOW_FEATURES,
    build_minimal_workflow_graph,
)


def test_build_minimal_workflow_graph_shapes() -> None:
    graph = build_minimal_workflow_graph(
        model_provider="provider-x",
        model_name="model-y",
        system_prompt="system",
        user_prompt_template="{{#start.query#}}",
    )

    assert len(graph["nodes"]) == 3
    assert len(graph["edges"]) == 2
    assert graph["nodes"][0]["data"]["type"] == "start"
    assert graph["nodes"][1]["data"]["type"] == "llm"
    assert graph["nodes"][2]["data"]["type"] == "end"
    assert graph["nodes"][1]["data"]["model"]["provider"] == "provider-x"
    assert graph["nodes"][1]["data"]["model"]["name"] == "model-y"
    assert graph["nodes"][0]["data"]["title"] == "开始"
    assert graph["nodes"][2]["data"]["title"] == "结束"


def test_default_features_disable_optional_surfaces() -> None:
    assert DEFAULT_WORKFLOW_FEATURES["retriever_resource"]["enabled"] is False
    assert DEFAULT_WORKFLOW_FEATURES["speech_to_text"]["enabled"] is False


def test_default_minimal_system_prompt_prefers_simplified_chinese() -> None:
    assert "简体中文" in DEFAULT_MINIMAL_SYSTEM_PROMPT
