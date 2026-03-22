from __future__ import annotations

from typing import Any


DEFAULT_WORKFLOW_FEATURES: dict[str, Any] = {
    "opening_statement": "",
    "suggested_questions": [],
    "suggested_questions_after_answer": {"enabled": False},
    "text_to_speech": {"enabled": False, "voice": "", "language": ""},
    "speech_to_text": {"enabled": False},
    "retriever_resource": {"enabled": False},
    "sensitive_word_avoidance": {"enabled": False},
    "file_upload": {
        "image": {
            "enabled": False,
            "number_limits": 3,
            "transfer_methods": ["local_file", "remote_url"],
        },
        "enabled": False,
        "allowed_file_types": ["image"],
        "allowed_file_extensions": [".JPG", ".JPEG", ".PNG", ".GIF", ".WEBP", ".SVG"],
        "allowed_file_upload_methods": ["local_file", "remote_url"],
        "number_limits": 3,
        "fileUploadConfig": {
            "file_size_limit": 15,
            "batch_count_limit": 5,
            "image_file_size_limit": 10,
            "video_file_size_limit": 100,
            "audio_file_size_limit": 50,
            "workflow_file_upload_limit": 10,
        },
    },
}


def build_minimal_workflow_graph(
    *,
    model_provider: str,
    model_name: str,
    system_prompt: str,
    user_prompt_template: str,
) -> dict[str, Any]:
    return {
        "nodes": [
            _start_node(),
            _llm_node(
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=system_prompt,
                user_prompt_template=user_prompt_template,
            ),
            _end_node(),
        ],
        "edges": [
            _edge("start", "llm_1", "start", "llm"),
            _edge("llm_1", "end_1", "llm", "end"),
        ],
        "viewport": {"x": 0, "y": 0, "zoom": 1},
    }


def _start_node() -> dict[str, Any]:
    return {
        "id": "start",
        "data": {
            "title": "开始",
            "desc": "接收用户输入",
            "type": "start",
            "variables": [
                {
                    "label": "用户输入",
                    "variable": "query",
                    "type": "paragraph",
                    "required": True,
                    "max_length": 256,
                    "options": [],
                }
            ],
            "selected": False,
        },
        "position": {"x": 80, "y": 160},
        "positionAbsolute": {"x": 80, "y": 160},
        "sourcePosition": "right",
        "targetPosition": "left",
        "type": "custom",
        "width": 241,
        "height": 95,
        "selected": False,
    }


def _llm_node(
    *,
    model_provider: str,
    model_name: str,
    system_prompt: str,
    user_prompt_template: str,
) -> dict[str, Any]:
    return {
        "id": "llm_1",
        "data": {
            "title": "LLM 回复",
            "desc": "生成答案",
            "type": "llm",
            "selected": False,
            "model": {
                "provider": model_provider,
                "name": model_name,
                "mode": "chat",
                "completion_params": {"temperature": 0.2},
            },
            "prompt_template": [
                {
                    "role": "system",
                    "text": system_prompt,
                    "jinja2_text": None,
                },
                {
                    "role": "user",
                    "text": user_prompt_template,
                    "jinja2_text": None,
                },
            ],
            "prompt_config": {"jinja2_variables": []},
            "context": {"enabled": False, "variable_selector": None},
            "memory": None,
            "vision": {
                "enabled": False,
                "configs": {"variable_selector": ["sys", "files"], "detail": "high"},
            },
            "structured_output": None,
            "structured_output_enabled": False,
            "reasoning_format": "tagged",
        },
        "position": {"x": 380, "y": 160},
        "positionAbsolute": {"x": 380, "y": 160},
        "sourcePosition": "right",
        "targetPosition": "left",
        "type": "custom",
        "width": 241,
        "height": 105,
        "selected": False,
    }


def _end_node() -> dict[str, Any]:
    return {
        "id": "end_1",
        "data": {
            "title": "结束",
            "desc": "输出最终答案",
            "type": "end",
            "outputs": [
                {
                    "variable": "text",
                    "value_selector": ["llm_1", "text"],
                    "value_type": "string",
                }
            ],
            "selected": False,
        },
        "position": {"x": 680, "y": 160},
        "positionAbsolute": {"x": 680, "y": 160},
        "sourcePosition": "right",
        "targetPosition": "left",
        "type": "custom",
        "width": 241,
        "height": 95,
        "selected": False,
    }


def _edge(source: str, target: str, source_type: str, target_type: str) -> dict[str, Any]:
    return {
        "id": f"{source}-source-{target}-target",
        "type": "custom",
        "source": source,
        "target": target,
        "sourceHandle": "source",
        "targetHandle": "target",
        "data": {
            "sourceType": source_type,
            "targetType": target_type,
            "isInLoop": False,
        },
        "zIndex": 0,
    }

