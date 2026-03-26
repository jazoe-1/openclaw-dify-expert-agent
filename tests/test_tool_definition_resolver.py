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
