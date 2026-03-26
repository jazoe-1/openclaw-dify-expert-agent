from openclaw_dify_expert_agent.application.services.dify_capability_surface import (
    DifyCapabilitySurfaceService,
)


def test_capability_surface_extracts_tools_plugins_and_fragments() -> None:
    service = DifyCapabilitySurfaceService()

    surface = service.build(
        tools_by_kind={
            "builtin": [
                {
                    "id": "time",
                    "name": "time",
                    "type": "builtin",
                    "tools": [
                        {"name": "current_time", "label": "Current Time", "description": "Return current time"}
                    ],
                }
            ],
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
            ],
        },
        datasource_plugins=[
            {"id": "pdf-loader", "name": "PDF Loader", "description": "Parse PDF document files"}
        ],
        datasets=[
            {"id": "dataset-1", "name": "Enterprise KB", "document_count": 3}
        ],
        block_types=["knowledge-retrieval", "llm", "http-request", "code", "tool"],
    )

    assert len(surface.tool_capabilities) == 2
    assert len(surface.datasets) == 1
    assert len(surface.datasource_plugins) == 1
    assert "document" in surface.supported_file_kinds
    assert "image" in surface.supported_file_kinds
    assert any(item.fragment_id == "knowledge-grounding" for item in surface.workflow_fragments)
    assert surface.summary


def test_capability_surface_prompt_context_truncates_large_catalogs() -> None:
    service = DifyCapabilitySurfaceService()
    surface = service.build(
        tools_by_kind={
            "builtin": [
                {
                    "id": "provider-a",
                    "name": "Provider A",
                    "type": "builtin",
                    "tools": [
                        {"name": f"tool_{index}", "label": f"Tool {index}", "parameters": {"text": {"type": "string"}}}
                        for index in range(15)
                    ],
                }
            ]
        },
        datasource_plugins=[],
        datasets=[
            {"id": f"dataset-{index}", "name": f"Dataset {index}", "document_count": index}
            for index in range(12)
        ],
        block_types=["knowledge-retrieval", "llm", "tool"],
    )

    prompt_context = service.to_prompt_context(surface, max_tools=5, max_datasets=4)

    assert prompt_context["tool_count"] == 15
    assert len(prompt_context["tool_highlights"]) == 5
    assert prompt_context["remaining_tool_count"] == 10
    assert prompt_context["dataset_count"] == 12
    assert len(prompt_context["dataset_highlights"]) == 4
    assert prompt_context["remaining_dataset_count"] == 8
