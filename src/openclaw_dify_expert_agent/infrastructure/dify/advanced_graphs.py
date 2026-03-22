from __future__ import annotations

import json
from typing import Any


def build_http_service_workflow_graph(*, service_url_template: str) -> dict[str, Any]:
    return {
        "nodes": [
            _start_node(position_x=80, position_y=180),
            _http_node(
                node_id="http_1",
                title="HTTP Service",
                description="Call an external service",
                url=service_url_template,
                position_x=380,
                position_y=180,
            ),
            _end_node(
                node_id="end_1",
                title="Final Output",
                description="Return the HTTP response body",
                selector=["http_1", "body"],
                position_x=700,
                position_y=180,
            ),
        ],
        "edges": [
            _edge("start", "http_1", "start", "http-request"),
            _edge("http_1", "end_1", "http-request", "end"),
        ],
        "viewport": {"x": 0, "y": 0, "zoom": 1},
    }


def build_knowledge_answer_workflow_graph(
    *,
    dataset_id: str,
    model_provider: str,
    model_name: str,
    system_prompt: str,
) -> dict[str, Any]:
    return {
        "nodes": [
            _start_node(position_x=80, position_y=180),
            _knowledge_retrieval_node(
                node_id="knowledge_retrieval_1",
                dataset_id=dataset_id,
                position_x=380,
                position_y=180,
            ),
            _llm_node(
                node_id="llm_1",
                title="Answer Generator",
                description="Answer from retrieved context",
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=system_prompt,
                user_prompt_template=(
                    "Question:\n{{#start.query#}}\n\n"
                    "Retrieved context:\n{{#knowledge_retrieval_1.result#}}"
                ),
                position_x=720,
                position_y=180,
            ),
            _end_node(
                node_id="end_1",
                title="Final Output",
                description="Return the generated answer",
                selector=["llm_1", "text"],
                position_x=1040,
                position_y=180,
            ),
        ],
        "edges": [
            _edge("start", "knowledge_retrieval_1", "start", "knowledge-retrieval"),
            _edge("knowledge_retrieval_1", "llm_1", "knowledge-retrieval", "llm"),
            _edge("llm_1", "end_1", "llm", "end"),
        ],
        "viewport": {"x": 0, "y": 0, "zoom": 1},
    }


def build_tool_workflow_graph(
    *,
    provider_id: str,
    provider_type: str,
    provider_name: str,
    tool_name: str,
    tool_label: str,
    tool_description: str,
    tool_parameters: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    return {
        "nodes": [
            _start_node(position_x=80, position_y=180),
            _tool_node(
                node_id="tool_1",
                provider_id=provider_id,
                provider_type=provider_type,
                provider_name=provider_name,
                tool_name=tool_name,
                tool_label=tool_label,
                tool_description=tool_description,
                tool_parameters=tool_parameters,
                position_x=380,
                position_y=180,
            ),
            _end_node(
                node_id="end_1",
                title="Final Output",
                description="Return the tool text output",
                selector=["tool_1", "text"],
                position_x=700,
                position_y=180,
            ),
        ],
        "edges": [
            _edge("start", "tool_1", "start", "tool"),
            _edge("tool_1", "end_1", "tool", "end"),
        ],
        "viewport": {"x": 0, "y": 0, "zoom": 1},
    }


def build_dataset_api_retrieval_workflow_graph(
    *,
    dataset_id: str,
    dataset_api_key: str,
    service_api_base_url: str,
    retrieval_model: dict[str, Any],
    model_provider: str,
    model_name: str,
    system_prompt: str,
) -> dict[str, Any]:
    request_body = json.dumps(
        {
            "query": "{{#start.query#}}",
            "retrieval_model": retrieval_model,
        },
        ensure_ascii=False,
    )
    dataset_url = f"{service_api_base_url.rstrip('/')}/datasets/{dataset_id}/retrieve"

    return {
        "nodes": [
            _start_node(position_x=80, position_y=180),
            _http_node(
                node_id="http_1",
                title="Dataset Retrieve API",
                description="Call Dify dataset retrieve service API",
                url=dataset_url,
                method="post",
                authorization={
                    "type": "api-key",
                    "config": {
                        "type": "bearer",
                        "api_key": dataset_api_key,
                        "header": "",
                    },
                },
                body={
                    "type": "json",
                    "data": [
                        {
                            "key": "",
                            "type": "text",
                            "value": request_body,
                        }
                    ],
                },
                position_x=380,
                position_y=180,
            ),
            _llm_node(
                node_id="llm_1",
                title="Knowledge Answer",
                description="Answer from the dataset retrieval response",
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=system_prompt,
                user_prompt_template=(
                    "Question:\n{{#start.query#}}\n\n"
                    "Dataset retrieve API response:\n{{#http_1.body#}}"
                ),
                position_x=720,
                position_y=180,
            ),
            _end_node(
                node_id="end_1",
                title="Final Output",
                description="Return the generated answer",
                selector=["llm_1", "text"],
                position_x=1040,
                position_y=180,
            ),
        ],
        "edges": [
            _edge("start", "http_1", "start", "http-request"),
            _edge("http_1", "llm_1", "http-request", "llm"),
            _edge("llm_1", "end_1", "llm", "end"),
        ],
        "viewport": {"x": 0, "y": 0, "zoom": 1},
    }


def build_complex_capability_workflow_graph(
    *,
    dataset_id: str,
    dataset_api_key: str,
    service_api_base_url: str,
    retrieval_model: dict[str, Any],
    external_service_url: str,
    model_provider: str,
    model_name: str,
    time_tool_provider_id: str,
    time_tool_provider_type: str,
    time_tool_provider_name: str,
    time_tool_name: str,
    time_tool_label: str,
    time_tool_description: str,
    time_tool_parameters: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    dataset_request_body = json.dumps(
        {
            "query": "{{#rewrite_query_1.text#}}",
            "retrieval_model": retrieval_model,
        },
        ensure_ascii=False,
    )
    dataset_url = f"{service_api_base_url.rstrip('/')}/datasets/{dataset_id}/retrieve"

    return {
        "nodes": [
            _start_node(position_x=80, position_y=220),
            _llm_node(
                node_id="rewrite_query_1",
                title="Rewrite Query",
                description="Rewrite the user question into a compact retrieval query",
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=(
                    "Rewrite the user request into a short retrieval query. "
                    "Preserve key nouns, names, and constraints. "
                    "Return plain text only."
                ),
                user_prompt_template="Original user request:\n{{#start.query#}}",
                position_x=360,
                position_y=60,
            ),
            _http_node(
                node_id="dataset_http_1",
                title="Dataset Retrieve API",
                description="Query Dify dataset retrieve API with the rewritten query",
                url=dataset_url,
                method="post",
                authorization={
                    "type": "api-key",
                    "config": {
                        "type": "bearer",
                        "api_key": dataset_api_key,
                        "header": "",
                    },
                },
                body={
                    "type": "json",
                    "data": [
                        {
                            "key": "",
                            "type": "text",
                            "value": dataset_request_body,
                        }
                    ],
                },
                position_x=700,
                position_y=40,
            ),
            _tool_node(
                node_id="tool_time_1",
                provider_id=time_tool_provider_id,
                provider_type=time_tool_provider_type,
                provider_name=time_tool_provider_name,
                tool_name=time_tool_name,
                tool_label=time_tool_label,
                tool_description=time_tool_description,
                tool_parameters=time_tool_parameters,
                position_x=700,
                position_y=220,
            ),
            _http_node(
                node_id="http_probe_1",
                title="External Echo Probe",
                description="Call an external HTTP service with original and rewritten queries",
                url=external_service_url,
                params=(
                    "original:{{#start.query#}}\n"
                    "rewritten:{{#rewrite_query_1.text#}}"
                ),
                position_x=700,
                position_y=420,
            ),
            _llm_node(
                node_id="llm_synthesis_1",
                title="Synthesize Evidence",
                description="Combine dataset retrieval, time tool, and HTTP probe results",
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=(
                    "Produce an answer grounded only in the provided artifacts. "
                    "Use three sections: Answer, Evidence, Runtime Checks. "
                    "If a source is missing or weak, say so explicitly."
                ),
                user_prompt_template=(
                    "Original request:\n{{#start.query#}}\n\n"
                    "Rewritten retrieval query:\n{{#rewrite_query_1.text#}}\n\n"
                    "Dataset retrieve API response:\n{{#dataset_http_1.body#}}\n\n"
                    "Current time tool output:\n{{#tool_time_1.text#}}\n\n"
                    "External HTTP probe response:\n{{#http_probe_1.body#}}"
                ),
                position_x=1060,
                position_y=140,
            ),
            _llm_node(
                node_id="llm_review_1",
                title="Review Answer",
                description="Tighten the synthesized answer and remove weak claims",
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=(
                    "Review the draft answer for unsupported claims. "
                    "Keep it concise, preserve structure, and remove anything not grounded in the artifacts."
                ),
                user_prompt_template="Draft answer:\n{{#llm_synthesis_1.text#}}",
                position_x=1380,
                position_y=140,
            ),
            _end_node(
                node_id="end_1",
                title="Final Output",
                description="Return the reviewed answer",
                selector=["llm_review_1", "text"],
                position_x=1700,
                position_y=140,
            ),
        ],
        "edges": [
            _edge("start", "rewrite_query_1", "start", "llm"),
            _edge("rewrite_query_1", "dataset_http_1", "llm", "http-request"),
            _edge("start", "tool_time_1", "start", "tool"),
            _edge("rewrite_query_1", "http_probe_1", "llm", "http-request"),
            _edge("rewrite_query_1", "llm_synthesis_1", "llm", "llm"),
            _edge("dataset_http_1", "llm_synthesis_1", "http-request", "llm"),
            _edge("tool_time_1", "llm_synthesis_1", "tool", "llm"),
            _edge("http_probe_1", "llm_synthesis_1", "http-request", "llm"),
            _edge("llm_synthesis_1", "llm_review_1", "llm", "llm"),
            _edge("llm_review_1", "end_1", "llm", "end"),
        ],
        "viewport": {"x": 0, "y": 0, "zoom": 0.75},
    }


def _start_node(*, position_x: int, position_y: int) -> dict[str, Any]:
    return {
        "id": "start",
        "data": {
            "title": "Start",
            "desc": "Receive user input",
            "type": "start",
            "variables": [
                {
                    "label": "Query",
                    "variable": "query",
                    "type": "paragraph",
                    "required": True,
                    "max_length": 256,
                    "options": [],
                }
            ],
            "selected": False,
        },
        **_node_frame(position_x, position_y, width=241, height=95),
    }


def _http_node(
    *,
    node_id: str,
    title: str,
    description: str,
    url: str,
    method: str = "get",
    authorization: dict[str, Any] | None = None,
    headers: str = "",
    params: str = "",
    body: dict[str, Any] | None = None,
    position_x: int,
    position_y: int,
) -> dict[str, Any]:
    return {
        "id": node_id,
        "data": {
            "title": title,
            "desc": description,
            "type": "http-request",
            "variables": [],
            "method": method,
            "url": url,
            "authorization": authorization or {"type": "no-auth", "config": None},
            "headers": headers,
            "params": params,
            "body": body or {"type": "none", "data": []},
            "ssl_verify": True,
            "timeout": {
                "max_connect_timeout": 0,
                "max_read_timeout": 0,
                "max_write_timeout": 0,
            },
            "retry_config": {
                "retry_enabled": True,
                "max_retries": 3,
                "retry_interval": 100,
            },
            "selected": False,
        },
        **_node_frame(position_x, position_y, width=241, height=130),
    }


def _knowledge_retrieval_node(
    *,
    node_id: str,
    dataset_id: str,
    position_x: int,
    position_y: int,
) -> dict[str, Any]:
    return {
        "id": node_id,
        "data": {
            "title": "Knowledge Retrieval",
            "desc": "Retrieve matching dataset content",
            "type": "knowledge-retrieval",
            "query_variable_selector": ["start", "query"],
            "dataset_ids": [dataset_id],
            "retrieval_mode": "multiple",
            "multiple_retrieval_config": {
                "top_k": 3,
                "score_threshold": 0.0,
                "score_threshold_enabled": False,
                "reranking_enable": False,
            },
            "metadata_filtering_mode": "disabled",
            "selected": False,
        },
        **_node_frame(position_x, position_y, width=260, height=130),
    }


def _tool_node(
    *,
    node_id: str,
    provider_id: str,
    provider_type: str,
    provider_name: str,
    tool_name: str,
    tool_label: str,
    tool_description: str,
    tool_parameters: dict[str, dict[str, Any]],
    position_x: int,
    position_y: int,
) -> dict[str, Any]:
    return {
        "id": node_id,
        "data": {
            "title": tool_label,
            "desc": tool_description,
            "type": "tool",
            "provider_id": provider_id,
            "provider_type": provider_type,
            "provider_name": provider_name,
            "tool_name": tool_name,
            "tool_label": tool_label,
            "tool_parameters": tool_parameters,
            "tool_configurations": {},
            "tool_node_version": "2",
            "selected": False,
        },
        **_node_frame(position_x, position_y, width=260, height=120),
    }


def _llm_node(
    *,
    node_id: str,
    title: str,
    description: str,
    model_provider: str,
    model_name: str,
    system_prompt: str,
    user_prompt_template: str,
    position_x: int,
    position_y: int,
) -> dict[str, Any]:
    return {
        "id": node_id,
        "data": {
            "title": title,
            "desc": description,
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
        **_node_frame(position_x, position_y, width=241, height=120),
    }


def _end_node(
    *,
    node_id: str,
    title: str,
    description: str,
    selector: list[str],
    position_x: int,
    position_y: int,
) -> dict[str, Any]:
    return {
        "id": node_id,
        "data": {
            "title": title,
            "desc": description,
            "type": "end",
            "outputs": [
                {
                    "variable": "text",
                    "value_selector": selector,
                    "value_type": "string",
                }
            ],
            "selected": False,
        },
        **_node_frame(position_x, position_y, width=241, height=95),
    }


def _node_frame(position_x: int, position_y: int, *, width: int, height: int) -> dict[str, Any]:
    return {
        "position": {"x": position_x, "y": position_y},
        "positionAbsolute": {"x": position_x, "y": position_y},
        "sourcePosition": "right",
        "targetPosition": "left",
        "type": "custom",
        "width": width,
        "height": height,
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
