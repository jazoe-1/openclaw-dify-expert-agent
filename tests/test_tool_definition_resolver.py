from openclaw_dify_expert_agent.application.services.dify_capability_surface import (
    DifyCapabilitySurfaceService,
)
from openclaw_dify_expert_agent.application.services.tool_definition_resolver import (
    ToolDefinitionResolverService,
)
from openclaw_dify_expert_agent.domain.expert import ExpertTaskRequest, ExplorationMemory
from openclaw_dify_expert_agent.domain.runtime_inputs import RuntimeFileReference


def test_tool_definition_resolver_fills_custom_tool_from_capability_surface() -> None:
    surface = DifyCapabilitySurfaceService().build(
        tools_by_kind={
            "mcp": [
                {
                    "id": "ocr-suite",
                    "name": "OCR Suite",
                    "type": "mcp",
                    "tools": [
                        {
                            "name": "ocr_extract",
                            "label": "OCR Extract",
                            "description": "Extract text from image documents",
                            "parameters": {"image": {"type": "file"}},
                        }
                    ],
                }
            ]
        },
        datasource_plugins=[],
        datasets=[],
        block_types=["tool"],
    )
    memory = ExplorationMemory(
        generated_at="now",
        dify_base_url="http://localhost",
        capability_surface=surface.to_mapping(),
    )

    request = ExpertTaskRequest(
        task="请用 OCR 提取这张图片里的文字。",
        app_name="tool-test",
        runtime_files=[RuntimeFileReference(path="C:/tmp/demo.png", file_kind="image")],
    )

    resolved = ToolDefinitionResolverService().resolve_request(
        request=request,
        exploration_memory=memory,
    )

    assert resolved.provider_id == "ocr-suite"
    assert resolved.provider_type == "mcp"
    assert resolved.tool_name == "ocr_extract"
    assert resolved.tool_label == "OCR Extract"


def test_tool_definition_resolver_does_not_autofill_tool_for_plain_code_review() -> None:
    surface = DifyCapabilitySurfaceService().build(
        tools_by_kind={
            "builtin": [
                {
                    "id": "code",
                    "name": "Code",
                    "type": "builtin",
                    "tools": [
                        {
                            "name": "simple_code",
                            "label": "Simple Code",
                            "description": "Execute a simple code snippet",
                            "parameters": {"code": {"type": "string"}},
                        }
                    ],
                }
            ]
        },
        datasource_plugins=[],
        datasets=[],
        block_types=["tool"],
    )
    memory = ExplorationMemory(
        generated_at="now",
        dify_base_url="http://localhost",
        capability_surface=surface.to_mapping(),
    )

    request = ExpertTaskRequest(
        task="Review the attached code file and explain the defects.",
        validation_query="Summarize the risks and test hooks.",
        app_name="code-review",
        runtime_files=[RuntimeFileReference(path="C:/tmp/service.py", file_kind="code")],
    )

    resolved = ToolDefinitionResolverService().resolve_request(
        request=request,
        exploration_memory=memory,
    )

    assert resolved.provider_id is None
    assert resolved.tool_name is None
