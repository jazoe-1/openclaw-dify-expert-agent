from __future__ import annotations

import json
from typing import Any


def build_http_service_workflow_graph(*, service_url_template: str) -> dict[str, Any]:
    return {
        "nodes": [
            _start_node(position_x=80, position_y=180),
            _http_node(
                node_id="http_1",
                title="HTTP 服务",
                description="调用外部 HTTP 服务",
                url=service_url_template,
                position_x=380,
                position_y=180,
            ),
            _end_node(
                node_id="end_1",
                title="最终输出",
                description="返回 HTTP 响应内容",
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
            _llm_node(
                node_id="rewrite_query_1",
                title="检索改写",
                description="将用户问题改写为适合知识检索的查询，并保留关键英文术语",
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=(
                    "你负责把用户问题改写为适合知识库检索的中英混合查询。"
                    "默认输出简体中文关键词，并补充必要的英文同义词、字段名和关键实体。"
                    "例如，遇到“项目代号”时，可以补充“project codename”。"
                    "只返回一条检索查询，不要解释。"
                ),
                user_prompt_template="原始用户问题：\n{{#start.query#}}",
                position_x=380,
                position_y=40,
            ),
            _knowledge_retrieval_node(
                node_id="knowledge_retrieval_1",
                dataset_id=dataset_id,
                query_variable_selector=["rewrite_query_1", "text"],
                position_x=720,
                position_y=180,
            ),
            _llm_node(
                node_id="llm_1",
                title="知识回答",
                description="根据检索上下文生成答案",
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=system_prompt,
                user_prompt_template=(
                    "用户问题：\n{{#start.query#}}\n\n"
                    "检索查询：\n{{#rewrite_query_1.text#}}\n\n"
                    "检索上下文：\n{{#knowledge_retrieval_1.result#}}"
                ),
                position_x=1060,
                position_y=180,
            ),
            _end_node(
                node_id="end_1",
                title="最终输出",
                description="返回生成的答案",
                selector=["llm_1", "text"],
                position_x=1400,
                position_y=180,
            ),
        ],
        "edges": [
            _edge("start", "rewrite_query_1", "start", "llm"),
            _edge("rewrite_query_1", "knowledge_retrieval_1", "llm", "knowledge-retrieval"),
            _edge("rewrite_query_1", "llm_1", "llm", "llm"),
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
                title="最终输出",
                description="返回工具文本输出",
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
            "query": "{{#rewrite_query_1.text#}}",
            "retrieval_model": retrieval_model,
        },
        ensure_ascii=False,
    )
    dataset_url = f"{service_api_base_url.rstrip('/')}/datasets/{dataset_id}/retrieve"

    return {
        "nodes": [
            _start_node(position_x=80, position_y=180),
            _llm_node(
                node_id="rewrite_query_1",
                title="检索改写",
                description="将用户问题改写为适合知识检索的查询，并保留关键英文术语",
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=(
                    "你负责把用户问题改写为适合知识库检索的中英混合查询。"
                    "默认输出简体中文关键词，并补充必要的英文同义词、字段名和关键实体。"
                    "例如，遇到“项目代号”时，可以补充“project codename”。"
                    "只返回一条检索查询，不要解释。"
                ),
                user_prompt_template="原始用户问题：\n{{#start.query#}}",
                position_x=380,
                position_y=40,
            ),
            _http_node(
                node_id="http_1",
                title="知识库检索 API",
                description="调用 Dify 知识库检索服务 API",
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
                position_x=720,
                position_y=180,
            ),
            _llm_node(
                node_id="llm_1",
                title="知识回答",
                description="根据知识库检索响应生成答案",
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=system_prompt,
                user_prompt_template=(
                    "用户问题：\n{{#start.query#}}\n\n"
                    "检索查询：\n{{#rewrite_query_1.text#}}\n\n"
                    "知识库检索 API 响应：\n{{#http_1.body#}}"
                ),
                position_x=1060,
                position_y=180,
            ),
            _end_node(
                node_id="end_1",
                title="最终输出",
                description="返回生成的答案",
                selector=["llm_1", "text"],
                position_x=1400,
                position_y=180,
            ),
        ],
        "edges": [
            _edge("start", "rewrite_query_1", "start", "llm"),
            _edge("rewrite_query_1", "http_1", "llm", "http-request"),
            _edge("rewrite_query_1", "llm_1", "llm", "llm"),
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
                title="问题改写",
                description="将用户问题改写为简洁的检索查询",
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=(
                    "你负责把用户请求改写成简洁的检索查询。"
                    "保留关键名词、实体名称和约束条件。"
                    "只返回纯文本检索语句，默认使用简体中文。"
                ),
                user_prompt_template="原始用户请求：\n{{#start.query#}}",
                position_x=360,
                position_y=60,
            ),
            _http_node(
                node_id="dataset_http_1",
                title="知识库检索 API",
                description="使用改写后的查询调用 Dify 知识库检索 API",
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
                title="外部回显探针",
                description="携带原始问题和改写查询调用外部 HTTP 服务",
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
                title="证据整合",
                description="综合知识库检索、时间工具和 HTTP 探针结果",
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=(
                    "你只能基于提供的材料作答。"
                    "默认使用简体中文，并使用“结论、证据、运行检查”三个部分输出。"
                    "如果某个来源缺失、无效或证据不足，必须明确说明。"
                ),
                user_prompt_template=(
                    "原始请求：\n{{#start.query#}}\n\n"
                    "改写后的检索查询：\n{{#rewrite_query_1.text#}}\n\n"
                    "知识库检索 API 响应：\n{{#dataset_http_1.body#}}\n\n"
                    "当前时间工具输出：\n{{#tool_time_1.text#}}\n\n"
                    "外部 HTTP 探针响应：\n{{#http_probe_1.body#}}"
                ),
                position_x=1060,
                position_y=140,
            ),
            _llm_node(
                node_id="llm_review_1",
                title="答案审校",
                description="压缩整合结果并移除缺乏依据的表述",
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=(
                    "请审校草稿答案，删除没有证据支撑的内容。"
                    "默认使用简体中文，保持“结论、证据、运行检查”的结构，并尽量简洁。"
                ),
                user_prompt_template="答案草稿：\n{{#llm_synthesis_1.text#}}",
                position_x=1380,
                position_y=140,
            ),
            _end_node(
                node_id="end_1",
                title="最终输出",
                description="返回审校后的答案",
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


def build_iteration_validation_workflow_graph() -> dict[str, Any]:
    iteration_id = "iteration_1"
    iteration_start_id = f"{iteration_id}start"

    return {
        "nodes": [
            _start_node(position_x=80, position_y=280),
            _code_node(
                node_id="code_1",
                title="代码列表",
                description="生成固定数字数组，用于测试迭代节点",
                code=(
                    "def main() -> dict:\n"
                    "    return {\n"
                    "        'result': [1, 2, 3],\n"
                    "    }\n"
                ),
                outputs={"result": {"type": "array[number]", "children": None}},
                variables=[],
                position_x=380,
                position_y=280,
            ),
            _iteration_node(
                node_id=iteration_id,
                title="迭代",
                description="遍历固定数组并收集格式化结果",
                start_node_id=iteration_start_id,
                iterator_selector=["code_1", "result"],
                iterator_input_type="array[number]",
                output_selector=["template_transform_1", "output"],
                output_type="array[string]",
                position_x=700,
                position_y=220,
                width=420,
                height=210,
            ),
            _iteration_start_node(
                node_id=iteration_start_id,
                parent_id=iteration_id,
                parent_position_x=700,
                parent_position_y=220,
                position_x=24,
                position_y=78,
            ),
            _template_transform_node(
                node_id="template_transform_1",
                title="格式化项目",
                description="将当前迭代项格式化为字符串",
                template="迭代项：{{ arg1 }}",
                variables=[
                    {
                        "variable": "arg1",
                        "value_selector": [iteration_id, "item"],
                        "value_type": "number",
                    }
                ],
                position_x=118,
                position_y=68,
                parent_id=iteration_id,
                parent_position_x=700,
                parent_position_y=220,
                iteration_id=iteration_id,
            ),
            _end_node_with_outputs(
                node_id="end_1",
                title="最终输出",
                description="返回迭代结果",
                outputs=[
                    {
                        "variable": "items",
                        "value_selector": [iteration_id, "output"],
                        "value_type": "array[string]",
                    }
                ],
                position_x=1180,
                position_y=280,
            ),
        ],
        "edges": [
            _edge("start", "code_1", "start", "code"),
            _edge("code_1", iteration_id, "code", "iteration"),
            _edge(
                iteration_start_id,
                "template_transform_1",
                "iteration-start",
                "template-transform",
                is_in_iteration=True,
                iteration_id=iteration_id,
                z_index=1002,
            ),
            _edge(iteration_id, "end_1", "iteration", "end"),
        ],
        "viewport": {"x": 0, "y": 0, "zoom": 0.9},
    }


def build_loop_validation_workflow_graph() -> dict[str, Any]:
    loop_id = "loop_1"
    loop_start_id = f"{loop_id}start"

    return {
        "nodes": [
            _start_node(position_x=80, position_y=280),
            _loop_node(
                node_id=loop_id,
                title="循环",
                description="递增计数器直到达到五",
                start_node_id=loop_start_id,
                loop_count=10,
                break_conditions=[
                    {
                        "id": "break-condition-1",
                        "variable_selector": [loop_id, "num"],
                        "varType": "number",
                        "comparison_operator": "≥",
                        "value": "5",
                    }
                ],
                loop_variables=[
                    {
                        "id": "loop-var-num",
                        "label": "num",
                        "value": "1",
                        "value_type": "constant",
                        "var_type": "number",
                    }
                ],
                position_x=380,
                position_y=220,
                width=540,
                height=220,
            ),
            _loop_start_node(
                node_id=loop_start_id,
                parent_id=loop_id,
                parent_position_x=380,
                parent_position_y=220,
                position_x=60,
                position_y=82,
            ),
            _assigner_node(
                node_id="assigner_1",
                title="变量赋值",
                description="将循环计数器加一",
                items=[
                    {
                        "variable_selector": [loop_id, "num"],
                        "operation": "+=",
                        "input_type": "constant",
                        "value": 1,
                        "write_mode": "over-write",
                    }
                ],
                position_x=204,
                position_y=60,
                parent_id=loop_id,
                parent_position_x=380,
                parent_position_y=220,
                loop_id=loop_id,
            ),
            _end_node_with_outputs(
                node_id="end_1",
                title="最终输出",
                description="返回最终循环计数器",
                outputs=[
                    {
                        "variable": "num",
                        "value_selector": [loop_id, "num"],
                        "value_type": "number",
                    }
                ],
                position_x=1020,
                position_y=280,
            ),
        ],
        "edges": [
            _edge("start", loop_id, "start", "loop"),
            _edge(
                loop_start_id,
                "assigner_1",
                "loop-start",
                "assigner",
                is_in_loop=True,
                loop_id=loop_id,
                z_index=1002,
            ),
            _edge(loop_id, "end_1", "loop", "end"),
        ],
        "viewport": {"x": 0, "y": 0, "zoom": 0.85},
    }


def build_native_knowledge_advanced_workflow_graph(
    *,
    dataset_id: str,
) -> dict[str, Any]:
    iteration_id = "iteration_1"
    iteration_start_id = f"{iteration_id}start"
    loop_id = "loop_1"
    loop_start_id = f"{loop_id}start"

    return {
        "nodes": [
            _start_node(position_x=80, position_y=420),
            _knowledge_retrieval_node(
                node_id="knowledge_retrieval_1",
                dataset_id=dataset_id,
                position_x=380,
                position_y=60,
            ),
            _code_node(
                node_id="code_1",
                title="代码列表",
                description="生成固定数字数组，用于测试迭代节点",
                code=(
                    "def main() -> dict:\n"
                    "    return {\n"
                    "        'result': [1, 2, 3],\n"
                    "    }\n"
                ),
                outputs={"result": {"type": "array[number]", "children": None}},
                variables=[],
                position_x=380,
                position_y=320,
            ),
            _iteration_node(
                node_id=iteration_id,
                title="迭代",
                description="格式化生成数组中的每一项",
                start_node_id=iteration_start_id,
                iterator_selector=["code_1", "result"],
                iterator_input_type="array[number]",
                output_selector=["template_transform_1", "output"],
                output_type="array[string]",
                position_x=700,
                position_y=250,
                width=430,
                height=220,
            ),
            _iteration_start_node(
                node_id=iteration_start_id,
                parent_id=iteration_id,
                parent_position_x=700,
                parent_position_y=250,
                position_x=24,
                position_y=82,
            ),
            _template_transform_node(
                node_id="template_transform_1",
                title="格式化项目",
                description="将当前迭代项格式化为字符串",
                template="迭代项：{{ arg1 }}",
                variables=[
                    {
                        "variable": "arg1",
                        "value_selector": [iteration_id, "item"],
                        "value_type": "number",
                    }
                ],
                position_x=118,
                position_y=72,
                parent_id=iteration_id,
                parent_position_x=700,
                parent_position_y=250,
                iteration_id=iteration_id,
            ),
            _loop_node(
                node_id=loop_id,
                title="循环",
                description="递增计数器直到达到五",
                start_node_id=loop_start_id,
                loop_count=10,
                break_conditions=[
                    {
                        "id": "break-condition-1",
                        "variable_selector": [loop_id, "num"],
                        "varType": "number",
                        "comparison_operator": "≥",
                        "value": "5",
                    }
                ],
                loop_variables=[
                    {
                        "id": "loop-var-num",
                        "label": "num",
                        "value": "1",
                        "value_type": "constant",
                        "var_type": "number",
                    }
                ],
                position_x=700,
                position_y=540,
                width=540,
                height=220,
            ),
            _loop_start_node(
                node_id=loop_start_id,
                parent_id=loop_id,
                parent_position_x=700,
                parent_position_y=540,
                position_x=60,
                position_y=82,
            ),
            _assigner_node(
                node_id="assigner_1",
                title="变量赋值",
                description="将循环计数器加一",
                items=[
                    {
                        "variable_selector": [loop_id, "num"],
                        "operation": "+=",
                        "input_type": "constant",
                        "value": 1,
                        "write_mode": "over-write",
                    }
                ],
                position_x=204,
                position_y=60,
                parent_id=loop_id,
                parent_position_x=700,
                parent_position_y=540,
                loop_id=loop_id,
            ),
            _code_node(
                node_id="code_synthesis_1",
                title="结果汇总",
                description="汇总原生知识检索、迭代和循环输出",
                code=(
                    "def main(query: str, knowledge_result, iteration_output, loop_num) -> dict:\n"
                    "    knowledge_preview = knowledge_result\n"
                    "    if isinstance(knowledge_result, list):\n"
                    "        knowledge_preview = knowledge_result[:2]\n"
                    "    return {\n"
                    "        'summary': {\n"
                    "            'query': query,\n"
                    "            'knowledge_result': knowledge_preview,\n"
                    "            'iteration_output': iteration_output,\n"
                    "            'loop_num': loop_num,\n"
                    "        }\n"
                    "    }\n"
                ),
                outputs={"summary": {"type": "object", "children": None}},
                variables=[
                    {"variable": "query", "value_selector": ["start", "query"]},
                    {"variable": "knowledge_result", "value_selector": ["knowledge_retrieval_1", "result"]},
                    {"variable": "iteration_output", "value_selector": [iteration_id, "output"]},
                    {"variable": "loop_num", "value_selector": [loop_id, "num"]},
                ],
                position_x=1360,
                position_y=340,
            ),
            _end_node_with_outputs(
                node_id="end_1",
                title="最终输出",
                description="返回组合后的高级节点输出",
                outputs=[
                    {
                        "variable": "summary",
                        "value_selector": ["code_synthesis_1", "summary"],
                        "value_type": "object",
                    }
                ],
                position_x=1680,
                position_y=380,
            ),
        ],
        "edges": [
            _edge("start", "knowledge_retrieval_1", "start", "knowledge-retrieval"),
            _edge("start", "code_1", "start", "code"),
            _edge("code_1", iteration_id, "code", "iteration"),
            _edge("start", loop_id, "start", "loop"),
            _edge(
                iteration_start_id,
                "template_transform_1",
                "iteration-start",
                "template-transform",
                is_in_iteration=True,
                iteration_id=iteration_id,
                z_index=1002,
            ),
            _edge(
                loop_start_id,
                "assigner_1",
                "loop-start",
                "assigner",
                is_in_loop=True,
                loop_id=loop_id,
                z_index=1002,
            ),
            _edge("knowledge_retrieval_1", "code_synthesis_1", "knowledge-retrieval", "code"),
            _edge(iteration_id, "code_synthesis_1", "iteration", "code"),
            _edge(loop_id, "code_synthesis_1", "loop", "code"),
            _edge("code_synthesis_1", "end_1", "code", "end"),
        ],
        "viewport": {"x": 0, "y": 0, "zoom": 0.62},
    }


def _start_node(*, position_x: int, position_y: int) -> dict[str, Any]:
    return {
        "id": "start",
        "data": {
            "title": "开始",
            "desc": "接收用户输入",
            "type": "start",
            "variables": [
                {
                    "label": "用户问题",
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
    query_variable_selector: list[str] | None = None,
    position_x: int,
    position_y: int,
) -> dict[str, Any]:
    return {
        "id": node_id,
        "data": {
            "title": "知识检索",
            "desc": "检索匹配的知识库内容",
            "type": "knowledge-retrieval",
            "query_variable_selector": query_variable_selector or ["start", "query"],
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


def _code_node(
    *,
    node_id: str,
    title: str,
    description: str,
    code: str,
    outputs: dict[str, Any],
    variables: list[dict[str, Any]],
    position_x: int,
    position_y: int,
) -> dict[str, Any]:
    return {
        "id": node_id,
        "data": {
            "title": title,
            "desc": description,
            "type": "code",
            "code_language": "python3",
            "code": code,
            "outputs": outputs,
            "variables": variables,
            "selected": False,
        },
        **_node_frame(position_x, position_y, width=244, height=90),
    }


def _template_transform_node(
    *,
    node_id: str,
    title: str,
    description: str,
    template: str,
    variables: list[dict[str, Any]],
    position_x: int,
    position_y: int,
    parent_id: str | None = None,
    parent_position_x: int | None = None,
    parent_position_y: int | None = None,
    iteration_id: str | None = None,
    loop_id: str | None = None,
) -> dict[str, Any]:
    data: dict[str, Any] = {
        "title": title,
        "desc": description,
        "type": "template-transform",
        "template": template,
        "variables": variables,
        "selected": False,
    }
    if iteration_id:
        data["isInIteration"] = True
        data["isInLoop"] = False
        data["iteration_id"] = iteration_id
    if loop_id:
        data["isInIteration"] = False
        data["isInLoop"] = True
        data["loop_id"] = loop_id

    return {
        "id": node_id,
        "data": data,
        **_node_frame(
            position_x,
            position_y,
            width=244,
            height=90,
            parent_id=parent_id,
            parent_position_x=parent_position_x,
            parent_position_y=parent_position_y,
            z_index=1002 if parent_id else None,
        ),
    }


def _iteration_node(
    *,
    node_id: str,
    title: str,
    description: str,
    start_node_id: str,
    iterator_selector: list[str],
    iterator_input_type: str,
    output_selector: list[str],
    output_type: str,
    position_x: int,
    position_y: int,
    width: int,
    height: int,
) -> dict[str, Any]:
    return {
        "id": node_id,
        "data": {
            "title": title,
            "desc": description,
            "type": "iteration",
            "start_node_id": start_node_id,
            "iterator_selector": iterator_selector,
            "iterator_input_type": iterator_input_type,
            "output_selector": output_selector,
            "output_type": output_type,
            "is_parallel": False,
            "parallel_nums": 10,
            "error_handle_mode": "terminated",
            "height": height,
            "width": width,
            "selected": False,
        },
        **_node_frame(position_x, position_y, width=width, height=height, z_index=1),
    }


def _iteration_start_node(
    *,
    node_id: str,
    parent_id: str,
    parent_position_x: int,
    parent_position_y: int,
    position_x: int,
    position_y: int,
) -> dict[str, Any]:
    return {
        "id": node_id,
        "data": {
            "title": "",
            "desc": "",
            "type": "iteration-start",
            "isInIteration": True,
            "selected": False,
        },
        **_node_frame(
            position_x,
            position_y,
            width=44,
            height=48,
            node_type="custom-iteration-start",
            parent_id=parent_id,
            parent_position_x=parent_position_x,
            parent_position_y=parent_position_y,
            draggable=False,
            selectable=False,
            z_index=1002,
        ),
    }


def _loop_node(
    *,
    node_id: str,
    title: str,
    description: str,
    start_node_id: str,
    loop_count: int,
    break_conditions: list[dict[str, Any]],
    loop_variables: list[dict[str, Any]],
    position_x: int,
    position_y: int,
    width: int,
    height: int,
) -> dict[str, Any]:
    return {
        "id": node_id,
        "data": {
            "title": title,
            "desc": description,
            "type": "loop",
            "start_node_id": start_node_id,
            "loop_count": loop_count,
            "break_conditions": break_conditions,
            "loop_variables": loop_variables,
            "logical_operator": "and",
            "height": height,
            "width": width,
            "selected": False,
        },
        **_node_frame(position_x, position_y, width=width, height=height, z_index=1),
    }


def _loop_start_node(
    *,
    node_id: str,
    parent_id: str,
    parent_position_x: int,
    parent_position_y: int,
    position_x: int,
    position_y: int,
) -> dict[str, Any]:
    return {
        "id": node_id,
        "data": {
            "title": "",
            "desc": "",
            "type": "loop-start",
            "isInLoop": True,
            "selected": False,
        },
        **_node_frame(
            position_x,
            position_y,
            width=44,
            height=48,
            node_type="custom-loop-start",
            parent_id=parent_id,
            parent_position_x=parent_position_x,
            parent_position_y=parent_position_y,
            draggable=False,
            selectable=False,
            z_index=1002,
        ),
    }


def _assigner_node(
    *,
    node_id: str,
    title: str,
    description: str,
    items: list[dict[str, Any]],
    position_x: int,
    position_y: int,
    parent_id: str | None = None,
    parent_position_x: int | None = None,
    parent_position_y: int | None = None,
    loop_id: str | None = None,
) -> dict[str, Any]:
    data: dict[str, Any] = {
        "title": title,
        "desc": description,
        "type": "assigner",
        "version": "2",
        "items": items,
        "selected": False,
    }
    if loop_id:
        data["isInIteration"] = False
        data["isInLoop"] = True
        data["loop_id"] = loop_id

    return {
        "id": node_id,
        "data": data,
        **_node_frame(
            position_x,
            position_y,
            width=244,
            height=90,
            parent_id=parent_id,
            parent_position_x=parent_position_x,
            parent_position_y=parent_position_y,
            z_index=1002 if parent_id else None,
        ),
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
    return _end_node_with_outputs(
        node_id=node_id,
        title=title,
        description=description,
        outputs=[
            {
                "variable": "text",
                "value_selector": selector,
                "value_type": "string",
            }
        ],
        position_x=position_x,
        position_y=position_y,
    )


def _end_node_with_outputs(
    *,
    node_id: str,
    title: str,
    description: str,
    outputs: list[dict[str, Any]],
    position_x: int,
    position_y: int,
) -> dict[str, Any]:
    return {
        "id": node_id,
        "data": {
            "title": title,
            "desc": description,
            "type": "end",
            "outputs": outputs,
            "selected": False,
        },
        **_node_frame(position_x, position_y, width=241, height=95),
    }


def _node_frame(
    position_x: int,
    position_y: int,
    *,
    width: int,
    height: int,
    node_type: str = "custom",
    parent_id: str | None = None,
    parent_position_x: int | None = None,
    parent_position_y: int | None = None,
    draggable: bool | None = None,
    selectable: bool | None = None,
    z_index: int | None = None,
) -> dict[str, Any]:
    frame: dict[str, Any] = {
        "position": {"x": position_x, "y": position_y},
        "positionAbsolute": {
            "x": position_x if parent_position_x is None else parent_position_x + position_x,
            "y": position_y if parent_position_y is None else parent_position_y + position_y,
        },
        "sourcePosition": "right",
        "targetPosition": "left",
        "type": node_type,
        "width": width,
        "height": height,
        "selected": False,
    }
    if parent_id is not None:
        frame["parentId"] = parent_id
    if draggable is not None:
        frame["draggable"] = draggable
    if selectable is not None:
        frame["selectable"] = selectable
    if z_index is not None:
        frame["zIndex"] = z_index
    return frame


def _edge(
    source: str,
    target: str,
    source_type: str,
    target_type: str,
    *,
    source_handle: str = "source",
    target_handle: str = "target",
    is_in_iteration: bool = False,
    iteration_id: str | None = None,
    is_in_loop: bool = False,
    loop_id: str | None = None,
    z_index: int = 0,
) -> dict[str, Any]:
    data: dict[str, Any] = {
        "sourceType": source_type,
        "targetType": target_type,
        "isInIteration": is_in_iteration,
        "isInLoop": is_in_loop,
    }
    if iteration_id:
        data["iteration_id"] = iteration_id
    if loop_id:
        data["loop_id"] = loop_id

    return {
        "id": f"{source}-source-{target}-target",
        "type": "custom",
        "source": source,
        "target": target,
        "sourceHandle": source_handle,
        "targetHandle": target_handle,
        "data": data,
        "zIndex": z_index,
    }
