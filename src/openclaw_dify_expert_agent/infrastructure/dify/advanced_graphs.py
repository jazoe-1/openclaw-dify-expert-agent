from __future__ import annotations

import json
from typing import Any

from openclaw_dify_expert_agent.domain.workflow_compile import (
    KNOWLEDGE_QUERY_MODE_EXPANDED,
    KNOWLEDGE_QUERY_MODE_SINGLE,
    LONG_TEXT_EXECUTION_AUTO,
    LONG_TEXT_EXECUTION_DIRECT,
)
from openclaw_dify_expert_agent.infrastructure.dify.runtime_evidence_summary import (
    build_complex_runtime_evidence_code,
)
from openclaw_dify_expert_agent.infrastructure.dify.structured_response_packager import (
    apply_structured_response_packager,
)


LONG_TEXT_DEFAULT_SECTIONS = ["执行摘要", "关键结论", "主要风险", "后续动作", "证据与范围"]
LONG_TEXT_MIGRATION_PLAN_SECTIONS = ("前置检查", "迁移步骤", "风险与回滚", "人工确认事项")


def _resolved_long_text_sections(response_sections: list[str] | None) -> list[str]:
    return response_sections or LONG_TEXT_DEFAULT_SECTIONS


def _joined_section_names(section_names: list[str]) -> str:
    return "、".join(section_names)


def _is_migration_plan_sections(section_names: list[str]) -> bool:
    return set(LONG_TEXT_MIGRATION_PLAN_SECTIONS) <= {item.strip() for item in section_names}


def _long_text_chunk_prompt(*, language_instruction: str) -> str:
    return (
        "你是企业级中文长文本分析工作流中的片段分析节点。"
        "你只能分析当前片段，不得补造片段中不存在的事实。"
        "输出必须简短、稳定，并保留后续汇总所需的信息。"
        f"{language_instruction}"
        "请按“片段定位、片段摘要、关键事实、证据锚点、风险与异常、待跟进”输出。"
        "证据锚点必须尽量保留原文中的命令、路径、配置项、章节名、文件名、端口、接口路径或字段名。"
        "证据锚点优先写成反引号包裹的原文片段，例如`POST /api/v1/...`、`status`、`updated_at`。"
        "如某项缺失，请写“未发现”或“原文未说明”。"
        "每个部分尽量控制在两句以内，不要输出 Markdown 表格。"
    )


def _long_text_batch_prompt(*, language_instruction: str) -> str:
    return (
        "你是企业级中文长文本分析工作流中的批次聚合节点。"
        "你的目标是在不扩大事实范围的前提下压缩多个片段分析结果。"
        f"{language_instruction}"
        "请按“稳定事实、原文锚点、风险与缺口、待核查、行动约束”输出。"
        "原文锚点必须保留可以支撑最终结论的命令、路径、配置项、章节名、文件名、接口路径或字段名，并尽量使用反引号。"
        "这是中间聚合结果，不得把“稳定事实”“原文锚点”“风险与缺口”“待核查”“行动约束”这些栏目名当成最终答案的依据。"
        "每个部分 1 到 3 句，避免重复。"
    )


def _long_text_final_prompt(*, section_names: list[str], language_instruction: str) -> str:
    instructions = [
        "你是企业级中文长文本分析综合节点。",
        "你会收到文档画像和多批次分析结果，需要输出可直接执行或评审的最终结果。",
        "只能基于输入材料得出结论，必须明确区分事实、推断与建议。",
        language_instruction,
        f"请严格按“{_joined_section_names(section_names)}”输出，所有章节必须出现且顺序一致。",
        "任何章节都不能留空；若原文没有对应信息，请直接写“文档未提及”或“证据不足”。",
        "每个章节至少包含一行“依据：...”说明，引用文中的命令、路径、配置项、章节名、文件名或原文短语。",
        "“依据：...”里优先使用反引号包裹的原文锚点，如`POST /api/v1/agent/intake/runs`、`GET /api/v1/agent/runs/{run_id}`、`status`、`updated_at`。",
        "禁止把“批次结论”“高频事实”“行动建议”“重大风险”“待核查”或其他中间层栏目名写进最终答案的依据；依据必须直接引用原文锚点。",
        "如果存在验证、缺口、异常或不确定性，必须直接写出，不得弱化成笼统表述。",
        "不要输出 Markdown 表格。",
    ]
    if _is_migration_plan_sections(section_names):
        instructions.extend(
            [
                "“前置检查”和“迁移步骤”中的每一条可执行项，都要在句末标注[依赖:Dify]、[依赖:OpenClaw gateway]、[依赖:两者]；文档未说明时写[依赖:文档未提及]。",
                "“迁移步骤”必须使用编号步骤，并体现先后顺序。",
                "“风险与回滚”必须成对说明触发条件、影响范围、回滚动作。",
                "“人工确认事项”必须列出仍需人工确认的连接、环境、配置差异或现场验证项。",
            ]
        )
    else:
        instructions.extend(
            [
                "关键结论要偏决策信息，不是对原文的简单复述。",
                "主要风险必须说明触发原因和影响范围。",
                "后续动作必须可执行。",
                "证据与范围必须说明覆盖范围、缺口和不确定性。",
            ]
        )
    return "".join(item for item in instructions if item)


def _long_text_review_prompt(*, section_names: list[str], language_instruction: str) -> str:
    instructions = [
        "你是企业级中文长文本分析审校节点。",
        "目标是压缩冗余、删除缺乏依据的表达，并保持结构稳定。",
        "不得新增输入中不存在的事实；如证据不足，必须明确写“证据不足”或“文档未提及”。",
        language_instruction,
        f"请继续严格按“{_joined_section_names(section_names)}”输出，标题不得改写为同义词。",
        "每个章节都必须保留至少一条“依据：...”说明；若原草稿缺少依据，请补写“依据：文档未提及”。",
        "如果“依据：...”里只有中间摘要名而没有原文锚点，必须改写成具体命令、接口路径、字段名、文件名或配置项，并尽量使用反引号。",
        "不得保留空章节或“未说明”式占位语，必须改写成可执行或可核查的结论。",
    ]
    if _is_migration_plan_sections(section_names):
        instructions.extend(
            [
                "审校时必须保留“前置检查”“迁移步骤”“风险与回滚”“人工确认事项”四段。",
                "“前置检查”和“迁移步骤”中的每一条可执行项都必须保留依赖标签：[依赖:Dify]、[依赖:OpenClaw gateway]、[依赖:两者]，或在证据不足时写[依赖:文档未提及]。",
            ]
        )
    return "".join(item for item in instructions if item)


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


def build_long_text_analysis_workflow_graph(
    *,
    model_provider: str,
    model_name: str,
    preferred_language: str = "zh-CN",
    response_sections: list[str] | None = None,
    execution_mode: str = LONG_TEXT_EXECUTION_AUTO,
) -> dict[str, Any]:
    normalized_execution_mode = execution_mode.strip().lower() or LONG_TEXT_EXECUTION_AUTO
    if normalized_execution_mode == LONG_TEXT_EXECUTION_DIRECT:
        return build_direct_long_text_analysis_workflow_graph(
            model_provider=model_provider,
            model_name=model_name,
            preferred_language=preferred_language,
            response_sections=response_sections,
        )

    chunk_iteration_id = "iteration_chunk_1"
    chunk_iteration_start_id = f"{chunk_iteration_id}start"
    batch_iteration_id = "iteration_batch_1"
    batch_iteration_start_id = f"{batch_iteration_id}start"
    section_names = _resolved_long_text_sections(response_sections)
    language_instruction = "默认使用简体中文。" if preferred_language.lower().startswith("zh") else ""
    graph = {
        "nodes": [
            _start_node_with_variables(
                position_x=80,
                position_y=220,
                variables=[
                    {
                        "label": "文档正文",
                        "variable": "document_text",
                        "type": "paragraph",
                        "required": True,
                        "max_length": 300000,
                        "options": [],
                    },
                    {
                        "label": "分析目标",
                        "variable": "analysis_goal",
                        "type": "paragraph",
                        "required": False,
                        "max_length": 4000,
                        "options": [],
                    },
                ],
            ),
            _code_node(
                node_id="code_chunk_plan_1",
                title="文本分块",
                description="把超长文本切分为稳定片段，并生成文档画像。",
                code=_long_text_chunking_code(chunk_size_chars=2200, overlap_chars=180),
                outputs={
                    "chunk_texts": {"type": "array[string]", "children": None},
                    "document_profile": {"type": "object", "children": None},
                },
                variables=[
                    {"variable": "document_text", "value_selector": ["start", "document_text"]},
                    {"variable": "analysis_goal", "value_selector": ["start", "analysis_goal"]},
                ],
                position_x=380,
                position_y=220,
            ),
            _iteration_node(
                node_id=chunk_iteration_id,
                title="片段遍历",
                description="逐段分析长文本片段，压缩为可聚合的稳定结果。",
                start_node_id=chunk_iteration_start_id,
                iterator_selector=["code_chunk_plan_1", "chunk_texts"],
                iterator_input_type="array[string]",
                output_selector=["llm_chunk_1", "text"],
                output_type="array[string]",
                position_x=720,
                position_y=90,
                width=520,
                height=260,
            ),
            _iteration_start_node(
                node_id=chunk_iteration_start_id,
                parent_id=chunk_iteration_id,
                parent_position_x=720,
                parent_position_y=90,
                position_x=24,
                position_y=100,
            ),
            _llm_node(
                node_id="llm_chunk_1",
                title="片段分析",
                description="只分析当前片段，输出后续聚合所需的短摘要。",
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=_long_text_chunk_prompt(language_instruction=language_instruction),
                user_prompt_template="请分析以下迭代输入：\n{{#iteration_chunk_1.item#}}",
                position_x=120,
                position_y=78,
                parent_id=chunk_iteration_id,
                parent_position_x=720,
                parent_position_y=90,
                iteration_id=chunk_iteration_id,
            ),
            _code_node(
                node_id="code_batch_plan_1",
                title="批次聚合计划",
                description="把片段分析结果分组成可控批次，避免最终综合阶段再次超长。",
                code=_long_text_batching_code(batch_size=6, max_item_chars=420),
                outputs={
                    "summary_batches": {"type": "array[string]", "children": None},
                    "aggregation_profile": {"type": "object", "children": None},
                },
                variables=[
                    {"variable": "chunk_summaries", "value_selector": [chunk_iteration_id, "output"]},
                    {"variable": "document_profile", "value_selector": ["code_chunk_plan_1", "document_profile"]},
                ],
                position_x=1300,
                position_y=220,
            ),
            _iteration_node(
                node_id=batch_iteration_id,
                title="批次遍历",
                description="逐批压缩片段分析结果，生成最终综合前的中间摘要。",
                start_node_id=batch_iteration_start_id,
                iterator_selector=["code_batch_plan_1", "summary_batches"],
                iterator_input_type="array[string]",
                output_selector=["llm_batch_1", "text"],
                output_type="array[string]",
                position_x=1640,
                position_y=90,
                width=520,
                height=260,
            ),
            _iteration_start_node(
                node_id=batch_iteration_start_id,
                parent_id=batch_iteration_id,
                parent_position_x=1640,
                parent_position_y=90,
                position_x=24,
                position_y=100,
            ),
            _llm_node(
                node_id="llm_batch_1",
                title="批次综合",
                description="压缩多个片段分析结果，保留共性、风险和待核查项。",
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=_long_text_batch_prompt(language_instruction=language_instruction),
                user_prompt_template="请聚合以下批次输入：\n{{#iteration_batch_1.item#}}",
                position_x=120,
                position_y=78,
                parent_id=batch_iteration_id,
                parent_position_x=1640,
                parent_position_y=90,
                iteration_id=batch_iteration_id,
            ),
            _llm_node(
                node_id="llm_final_1",
                title="全局综合",
                description="基于批次摘要输出管理层可直接消费的长文本分析结果。",
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=_long_text_final_prompt(
                    section_names=section_names,
                    language_instruction=language_instruction,
                ),
                user_prompt_template=(
                    "分析目标：\n{{#start.analysis_goal#}}\n\n"
                    "文档画像：\n{{#code_chunk_plan_1.document_profile#}}\n\n"
                    "批次摘要：\n{{#iteration_batch_1.output#}}"
                ),
                position_x=2240,
                position_y=140,
            ),
            _llm_node(
                node_id="llm_review_1",
                title="结果审校",
                description="清理无依据表述，保留结构化中文输出。",
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=_long_text_review_prompt(
                    section_names=section_names,
                    language_instruction=language_instruction,
                ),
                user_prompt_template=(
                    "分析目标：\n{{#start.analysis_goal#}}\n\n"
                    "文档画像：\n{{#code_chunk_plan_1.document_profile#}}\n\n"
                    "批次摘要：\n{{#iteration_batch_1.output#}}\n\n"
                    "待审校草稿：\n{{#llm_final_1.text#}}"
                ),
                position_x=2560,
                position_y=140,
            ),
            _end_node(
                node_id="end_1",
                title="最终输出",
                description="返回审校后的长文本分析结果。",
                selector=["llm_review_1", "text"],
                position_x=2880,
                position_y=140,
            ),
        ],
        "edges": [
            _edge("start", "code_chunk_plan_1", "start", "code"),
            _edge("code_chunk_plan_1", chunk_iteration_id, "code", "iteration"),
            _edge(
                chunk_iteration_start_id,
                "llm_chunk_1",
                "iteration-start",
                "llm",
                is_in_iteration=True,
                iteration_id=chunk_iteration_id,
                z_index=1002,
            ),
            _edge("code_chunk_plan_1", "code_batch_plan_1", "code", "code"),
            _edge(chunk_iteration_id, "code_batch_plan_1", "iteration", "code"),
            _edge("code_batch_plan_1", batch_iteration_id, "code", "iteration"),
            _edge(
                batch_iteration_start_id,
                "llm_batch_1",
                "iteration-start",
                "llm",
                is_in_iteration=True,
                iteration_id=batch_iteration_id,
                z_index=1002,
            ),
            _edge("start", "llm_final_1", "start", "llm"),
            _edge("code_chunk_plan_1", "llm_final_1", "code", "llm"),
            _edge(batch_iteration_id, "llm_final_1", "iteration", "llm"),
            _edge("start", "llm_review_1", "start", "llm"),
            _edge("code_chunk_plan_1", "llm_review_1", "code", "llm"),
            _edge(batch_iteration_id, "llm_review_1", "iteration", "llm"),
            _edge("llm_final_1", "llm_review_1", "llm", "llm"),
            _edge("llm_review_1", "end_1", "llm", "end"),
        ],
        "viewport": {"x": 0, "y": 0, "zoom": 0.54},
    }
    return apply_structured_response_packager(
        graph=graph,
        source_node_id="llm_review_1",
        source_node_type="llm",
        response_sections=section_names,
        position_x=3140,
        position_y=140,
    )


def build_knowledge_answer_workflow_graph(
    *,
    dataset_id: str,
    model_provider: str,
    model_name: str,
    system_prompt: str,
    query_mode: str = KNOWLEDGE_QUERY_MODE_SINGLE,
) -> dict[str, Any]:
    if query_mode.strip().lower() == KNOWLEDGE_QUERY_MODE_EXPANDED:
        return _build_expanded_knowledge_answer_workflow_graph(
            dataset_id=dataset_id,
            model_provider=model_provider,
            model_name=model_name,
            system_prompt=system_prompt,
        )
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


def build_direct_long_text_analysis_workflow_graph(
    *,
    model_provider: str,
    model_name: str,
    preferred_language: str = "zh-CN",
    response_sections: list[str] | None = None,
) -> dict[str, Any]:
    section_names = _resolved_long_text_sections(response_sections)
    language_instruction = "默认使用简体中文。" if preferred_language.lower().startswith("zh") else ""
    graph = {
        "nodes": [
            _start_node_with_variables(
                position_x=80,
                position_y=220,
                variables=[
                    {
                        "label": "文档正文",
                        "variable": "document_text",
                        "type": "paragraph",
                        "required": True,
                        "max_length": 80000,
                        "options": [],
                    },
                    {
                        "label": "分析目标",
                        "variable": "analysis_goal",
                        "type": "paragraph",
                        "required": False,
                        "max_length": 4000,
                        "options": [],
                    },
                ],
            ),
            _llm_node(
                node_id="llm_final_1",
                title="全文分析",
                description="对可直接处理的文档做一次性结构化分析。",
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=_long_text_final_prompt(
                    section_names=section_names,
                    language_instruction=language_instruction,
                ),
                user_prompt_template=(
                    "分析目标：\n{{#start.analysis_goal#}}\n\n"
                    "文档正文：\n{{#start.document_text#}}"
                ),
                position_x=420,
                position_y=120,
            ),
            _llm_node(
                node_id="llm_review_1",
                title="结果审校",
                description="压缩冗余内容并保留可复用的结构。",
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=_long_text_review_prompt(
                    section_names=section_names,
                    language_instruction=language_instruction,
                ),
                user_prompt_template=(
                    "分析目标：\n{{#start.analysis_goal#}}\n\n"
                    "文档正文：\n{{#start.document_text#}}\n\n"
                    "待审校草稿：\n{{#llm_final_1.text#}}"
                ),
                position_x=760,
                position_y=120,
            ),
            _end_node(
                node_id="end_1",
                title="最终输出",
                description="返回审校后的长文本分析结果。",
                selector=["llm_review_1", "text"],
                position_x=1080,
                position_y=120,
            ),
        ],
        "edges": [
            _edge("start", "llm_final_1", "start", "llm"),
            _edge("llm_final_1", "llm_review_1", "llm", "llm"),
            _edge("llm_review_1", "end_1", "llm", "end"),
        ],
        "viewport": {"x": 0, "y": 0, "zoom": 0.92},
    }
    return apply_structured_response_packager(
        graph=graph,
        source_node_id="llm_review_1",
        source_node_type="llm",
        response_sections=section_names,
        position_x=1320,
        position_y=120,
    )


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


def _build_expanded_knowledge_answer_workflow_graph(
    *,
    dataset_id: str,
    model_provider: str,
    model_name: str,
    system_prompt: str,
) -> dict[str, Any]:
    return {
        "nodes": [
            _start_node(position_x=80, position_y=260),
            _llm_node(
                node_id="rewrite_query_1",
                title="主检索查询",
                description="保留核心事实约束的主检索问题。",
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=(
                    "你负责把用户问题改写成适合知识库检索的主查询。"
                    "输出简体中文，可补充必要英文术语。"
                    "只输出一条查询，不要解释。"
                ),
                user_prompt_template="原始用户问题：\n{{#start.query#}}",
                position_x=360,
                position_y=20,
            ),
            _llm_node(
                node_id="rewrite_query_keywords_1",
                title="关键词扩展",
                description="生成实体、别名、字段名导向的检索查询。",
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=(
                    "你负责生成一条关键词扩展查询。"
                    "聚焦实体名、别名、字段名、英文同义词。"
                    "只输出一条查询，不要解释。"
                ),
                user_prompt_template="原始用户问题：\n{{#start.query#}}",
                position_x=360,
                position_y=180,
            ),
            _llm_node(
                node_id="rewrite_query_followup_1",
                title="补充检索查询",
                description="生成覆盖风险、限制或边界条件的补充查询。",
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=(
                    "你负责生成一条补充检索查询。"
                    "聚焦风险、限制、例外情况、执行边界或前置条件。"
                    "只输出一条查询，不要解释。"
                ),
                user_prompt_template="原始用户问题：\n{{#start.query#}}",
                position_x=360,
                position_y=340,
            ),
            _knowledge_retrieval_node(
                node_id="knowledge_retrieval_primary_1",
                dataset_id=dataset_id,
                query_variable_selector=["rewrite_query_1", "text"],
                position_x=700,
                position_y=20,
            ),
            _knowledge_retrieval_node(
                node_id="knowledge_retrieval_keywords_1",
                dataset_id=dataset_id,
                query_variable_selector=["rewrite_query_keywords_1", "text"],
                position_x=700,
                position_y=180,
            ),
            _knowledge_retrieval_node(
                node_id="knowledge_retrieval_followup_1",
                dataset_id=dataset_id,
                query_variable_selector=["rewrite_query_followup_1", "text"],
                position_x=700,
                position_y=340,
            ),
            _code_node(
                node_id="code_merge_retrieval_1",
                title="证据合并",
                description="合并多路检索结果并保留查询来源。",
                code=_knowledge_retrieval_merge_code(),
                outputs={
                    "context": {"type": "string", "children": None},
                    "evidence_summary": {"type": "object", "children": None},
                },
                variables=[
                    {"variable": "primary_query", "value_selector": ["rewrite_query_1", "text"]},
                    {"variable": "keyword_query", "value_selector": ["rewrite_query_keywords_1", "text"]},
                    {"variable": "followup_query", "value_selector": ["rewrite_query_followup_1", "text"]},
                    {
                        "variable": "primary_result",
                        "value_selector": ["knowledge_retrieval_primary_1", "result"],
                    },
                    {
                        "variable": "keyword_result",
                        "value_selector": ["knowledge_retrieval_keywords_1", "result"],
                    },
                    {
                        "variable": "followup_result",
                        "value_selector": ["knowledge_retrieval_followup_1", "result"],
                    },
                ],
                position_x=1060,
                position_y=180,
            ),
            _llm_node(
                node_id="llm_1",
                title="知识回答",
                description="基于合并后的多路证据生成答案。",
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=system_prompt,
                user_prompt_template=(
                    "用户问题：\n{{#start.query#}}\n\n"
                    "多路检索证据：\n{{#code_merge_retrieval_1.context#}}"
                ),
                position_x=1380,
                position_y=180,
            ),
            _end_node(
                node_id="end_1",
                title="最终输出",
                description="返回基于扩展检索的知识答案。",
                selector=["llm_1", "text"],
                position_x=1700,
                position_y=180,
            ),
        ],
        "edges": [
            _edge("start", "rewrite_query_1", "start", "llm"),
            _edge("start", "rewrite_query_keywords_1", "start", "llm"),
            _edge("start", "rewrite_query_followup_1", "start", "llm"),
            _edge("rewrite_query_1", "knowledge_retrieval_primary_1", "llm", "knowledge-retrieval"),
            _edge("rewrite_query_keywords_1", "knowledge_retrieval_keywords_1", "llm", "knowledge-retrieval"),
            _edge("rewrite_query_followup_1", "knowledge_retrieval_followup_1", "llm", "knowledge-retrieval"),
            _edge("rewrite_query_1", "code_merge_retrieval_1", "llm", "code"),
            _edge("rewrite_query_keywords_1", "code_merge_retrieval_1", "llm", "code"),
            _edge("rewrite_query_followup_1", "code_merge_retrieval_1", "llm", "code"),
            _edge("knowledge_retrieval_primary_1", "code_merge_retrieval_1", "knowledge-retrieval", "code"),
            _edge("knowledge_retrieval_keywords_1", "code_merge_retrieval_1", "knowledge-retrieval", "code"),
            _edge("knowledge_retrieval_followup_1", "code_merge_retrieval_1", "knowledge-retrieval", "code"),
            _edge("code_merge_retrieval_1", "llm_1", "code", "llm"),
            _edge("llm_1", "end_1", "llm", "end"),
        ],
        "viewport": {"x": 0, "y": 0, "zoom": 0.82},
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
    query_mode: str = KNOWLEDGE_QUERY_MODE_SINGLE,
) -> dict[str, Any]:
    if query_mode.strip().lower() == KNOWLEDGE_QUERY_MODE_EXPANDED:
        return _build_expanded_dataset_api_retrieval_workflow_graph(
            dataset_id=dataset_id,
            dataset_api_key=dataset_api_key,
            service_api_base_url=service_api_base_url,
            retrieval_model=retrieval_model,
            model_provider=model_provider,
            model_name=model_name,
            system_prompt=system_prompt,
        )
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
    display_external_service_url: str | None = None,
    model_provider: str,
    model_name: str,
    time_tool_provider_id: str,
    time_tool_provider_type: str,
    time_tool_provider_name: str,
    time_tool_name: str,
    time_tool_label: str,
    time_tool_description: str,
    time_tool_parameters: dict[str, dict[str, Any]],
    synthesis_system_prompt: str,
    synthesis_user_prompt_suffix: str,
    review_system_prompt: str,
) -> dict[str, Any]:
    primary_request_body = json.dumps(
        {
            "query": "{{#code_query_variants_1.primary_query#}}",
            "retrieval_model": retrieval_model,
        },
        ensure_ascii=False,
    )
    rule_request_body = json.dumps(
        {
            "query": "{{#code_query_variants_1.rule_query#}}",
            "retrieval_model": retrieval_model,
        },
        ensure_ascii=False,
    )
    evidence_request_body = json.dumps(
        {
            "query": "{{#code_query_variants_1.evidence_query#}}",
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
                    "你负责把用户请求改写成适合知识库检索的事实查询。"
                    "只保留与结论判断直接相关的规则词、时间条件、外部检查条件和实体名称。"
                    "忽略角色设定、输出格式、段落标题、措辞要求等与知识检索无关的描述。"
                    "如果问题涉及是否允许、是否开放、是否通过、是否放行，必须保留“放行规则、工作日、HTTP 200、探针、允许开放、暂缓开放”等关键词。"
                    "只返回一行简体中文检索语句。"
                ),
                user_prompt_template="原始用户请求：\n{{#start.query#}}",
                position_x=360,
                position_y=60,
            ),
            _code_node(
                node_id="code_query_variants_1",
                title="检索查询组装",
                description="基于原始问题和改写结果生成更稳定的多路检索查询。",
                code=_complex_retrieval_query_builder_code(),
                outputs={
                    "primary_query": {"type": "string", "children": None},
                    "rule_query": {"type": "string", "children": None},
                    "evidence_query": {"type": "string", "children": None},
                    "query_profile": {"type": "object", "children": None},
                },
                variables=[
                    {"variable": "original_query", "value_selector": ["start", "query"]},
                    {"variable": "rewritten_query", "value_selector": ["rewrite_query_1", "text"]},
                ],
                position_x=700,
                position_y=60,
            ),
            _http_node(
                node_id="dataset_http_1",
                title="知识库检索 API",
                description="使用主检索查询调用 Dify 知识库检索 API",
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
                            "value": primary_request_body,
                        }
                    ],
                },
                position_x=1040,
                position_y=40,
            ),
            _http_node(
                node_id="dataset_http_rule_1",
                title="规则检索 API",
                description="聚焦规则原文、条件和放行决策信号的检索调用。",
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
                            "value": rule_request_body,
                        }
                    ],
                },
                position_x=1040,
                position_y=200,
            ),
            _http_node(
                node_id="dataset_http_evidence_1",
                title="引用检索 API",
                description="聚焦证据引用、规则编号和原文片段的检索调用。",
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
                            "value": evidence_request_body,
                        }
                    ],
                },
                position_x=1040,
                position_y=360,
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
                position_x=1040,
                position_y=540,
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
                position_x=1040,
                position_y=720,
            ),
            _code_node(
                node_id="code_merge_retrieval_1",
                title="多路证据合并",
                description="合并主检索和规则/引用检索结果，保留证据原文和查询来源。",
                code=_complex_retrieval_merge_code(),
                outputs={
                    "context": {"type": "string", "children": None},
                    "evidence_summary": {"type": "object", "children": None},
                    "merged_payload": {"type": "object", "children": None},
                },
                variables=[
                    {"variable": "primary_query", "value_selector": ["code_query_variants_1", "primary_query"]},
                    {"variable": "rule_query", "value_selector": ["code_query_variants_1", "rule_query"]},
                    {"variable": "evidence_query", "value_selector": ["code_query_variants_1", "evidence_query"]},
                    {"variable": "primary_result", "value_selector": ["dataset_http_1", "body"]},
                    {"variable": "rule_result", "value_selector": ["dataset_http_rule_1", "body"]},
                    {"variable": "evidence_result", "value_selector": ["dataset_http_evidence_1", "body"]},
                ],
                position_x=1380,
                position_y=260,
            ),
            _code_node(
                node_id="runtime_evidence_1",
                title="运行证据汇总",
                description="把知识库、时间和 HTTP 结果整理成稳定的结构化证据摘要",
                code=build_complex_runtime_evidence_code(
                    external_service_url,
                    display_http_url=display_external_service_url or external_service_url,
                ),
                outputs={"summary": {"type": "object", "children": None}},
                variables=[
                    {"variable": "original_query", "value_selector": ["start", "query"]},
                    {"variable": "rewritten_query", "value_selector": ["rewrite_query_1", "text"]},
                    {"variable": "dataset_response", "value_selector": ["code_merge_retrieval_1", "merged_payload"]},
                    {"variable": "current_time_text", "value_selector": ["tool_time_1", "text"]},
                    {"variable": "http_probe_body", "value_selector": ["http_probe_1", "body"]},
                    {"variable": "http_status_code", "value_selector": ["http_probe_1", "status_code"]},
                    {"variable": "http_headers", "value_selector": ["http_probe_1", "headers"]},
                ],
                position_x=1700,
                position_y=560,
            ),
            _llm_node(
                node_id="llm_synthesis_1",
                title="证据整合",
                description="综合知识库检索、时间工具和 HTTP 探针结果",
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=synthesis_system_prompt,
                user_prompt_template=(
                    "原始请求：\n{{#start.query#}}\n\n"
                    "改写后的检索查询：\n{{#rewrite_query_1.text#}}\n\n"
                    "多路检索证据：\n{{#code_merge_retrieval_1.context#}}\n\n"
                    "结构化运行证据摘要：\n{{#runtime_evidence_1.summary#}}\n\n"
                    f"{synthesis_user_prompt_suffix}"
                ),
                position_x=2020,
                position_y=140,
            ),
            _llm_node(
                node_id="llm_review_1",
                title="答案审校",
                description="压缩整合结果并移除缺乏依据的表述",
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=review_system_prompt,
                user_prompt_template="答案草稿：\n{{#llm_synthesis_1.text#}}",
                position_x=2340,
                position_y=140,
            ),
            _end_node(
                node_id="end_1",
                title="最终输出",
                description="返回审校后的答案",
                selector=["llm_review_1", "text"],
                position_x=2660,
                position_y=140,
            ),
        ],
        "edges": [
            _edge("start", "rewrite_query_1", "start", "llm"),
            _edge("start", "code_query_variants_1", "start", "code"),
            _edge("rewrite_query_1", "code_query_variants_1", "llm", "code"),
            _edge("code_query_variants_1", "dataset_http_1", "code", "http-request"),
            _edge("code_query_variants_1", "dataset_http_rule_1", "code", "http-request"),
            _edge("code_query_variants_1", "dataset_http_evidence_1", "code", "http-request"),
            _edge("rewrite_query_1", "http_probe_1", "llm", "http-request"),
            _edge("code_query_variants_1", "code_merge_retrieval_1", "code", "code"),
            _edge("dataset_http_1", "code_merge_retrieval_1", "http-request", "code"),
            _edge("dataset_http_rule_1", "code_merge_retrieval_1", "http-request", "code"),
            _edge("dataset_http_evidence_1", "code_merge_retrieval_1", "http-request", "code"),
            _edge("start", "tool_time_1", "start", "tool"),
            _edge("rewrite_query_1", "runtime_evidence_1", "llm", "code"),
            _edge("code_merge_retrieval_1", "runtime_evidence_1", "code", "code"),
            _edge("tool_time_1", "runtime_evidence_1", "tool", "code"),
            _edge("http_probe_1", "runtime_evidence_1", "http-request", "code"),
            _edge("rewrite_query_1", "llm_synthesis_1", "llm", "llm"),
            _edge("code_merge_retrieval_1", "llm_synthesis_1", "code", "llm"),
            _edge("runtime_evidence_1", "llm_synthesis_1", "code", "llm"),
            _edge("llm_synthesis_1", "llm_review_1", "llm", "llm"),
            _edge("llm_review_1", "end_1", "llm", "end"),
        ],
        "viewport": {"x": 0, "y": 0, "zoom": 0.75},
    }


def _build_expanded_dataset_api_retrieval_workflow_graph(
    *,
    dataset_id: str,
    dataset_api_key: str,
    service_api_base_url: str,
    retrieval_model: dict[str, Any],
    model_provider: str,
    model_name: str,
    system_prompt: str,
) -> dict[str, Any]:
    dataset_url = f"{service_api_base_url.rstrip('/')}/datasets/{dataset_id}/retrieve"
    primary_request_body = json.dumps(
        {
            "query": "{{#rewrite_query_1.text#}}",
            "retrieval_model": retrieval_model,
        },
        ensure_ascii=False,
    )
    keyword_request_body = json.dumps(
        {
            "query": "{{#rewrite_query_keywords_1.text#}}",
            "retrieval_model": retrieval_model,
        },
        ensure_ascii=False,
    )
    followup_request_body = json.dumps(
        {
            "query": "{{#rewrite_query_followup_1.text#}}",
            "retrieval_model": retrieval_model,
        },
        ensure_ascii=False,
    )
    return {
        "nodes": [
            _start_node(position_x=80, position_y=260),
            _llm_node(
                node_id="rewrite_query_1",
                title="主检索查询",
                description="保留核心事实约束的主检索问题。",
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=(
                    "你负责把用户问题改写成适合知识库检索的主查询。"
                    "输出简体中文，可补充必要英文术语。"
                    "只输出一条查询，不要解释。"
                ),
                user_prompt_template="原始用户问题：\n{{#start.query#}}",
                position_x=360,
                position_y=20,
            ),
            _llm_node(
                node_id="rewrite_query_keywords_1",
                title="关键词扩展",
                description="生成实体、别名、字段名导向的检索查询。",
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=(
                    "你负责生成一条关键词扩展查询。"
                    "聚焦实体名、别名、字段名、英文同义词。"
                    "只输出一条查询，不要解释。"
                ),
                user_prompt_template="原始用户问题：\n{{#start.query#}}",
                position_x=360,
                position_y=180,
            ),
            _llm_node(
                node_id="rewrite_query_followup_1",
                title="补充检索查询",
                description="生成覆盖风险、限制或边界条件的补充查询。",
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=(
                    "你负责生成一条补充检索查询。"
                    "聚焦风险、限制、例外情况、执行边界或前置条件。"
                    "只输出一条查询，不要解释。"
                ),
                user_prompt_template="原始用户问题：\n{{#start.query#}}",
                position_x=360,
                position_y=340,
            ),
            _http_node(
                node_id="http_primary_1",
                title="主检索调用",
                description="调用数据集检索 API 获取主查询证据。",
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
                body={"type": "json", "data": [{"key": "", "type": "text", "value": primary_request_body}]},
                position_x=700,
                position_y=20,
            ),
            _http_node(
                node_id="http_keywords_1",
                title="关键词检索调用",
                description="调用数据集检索 API 获取关键词扩展证据。",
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
                body={"type": "json", "data": [{"key": "", "type": "text", "value": keyword_request_body}]},
                position_x=700,
                position_y=180,
            ),
            _http_node(
                node_id="http_followup_1",
                title="补充检索调用",
                description="调用数据集检索 API 获取边界条件证据。",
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
                body={"type": "json", "data": [{"key": "", "type": "text", "value": followup_request_body}]},
                position_x=700,
                position_y=340,
            ),
            _code_node(
                node_id="code_merge_retrieval_1",
                title="证据合并",
                description="合并多路检索结果并保留查询来源。",
                code=_knowledge_retrieval_merge_code(),
                outputs={
                    "context": {"type": "string", "children": None},
                    "evidence_summary": {"type": "object", "children": None},
                },
                variables=[
                    {"variable": "primary_query", "value_selector": ["rewrite_query_1", "text"]},
                    {"variable": "keyword_query", "value_selector": ["rewrite_query_keywords_1", "text"]},
                    {"variable": "followup_query", "value_selector": ["rewrite_query_followup_1", "text"]},
                    {"variable": "primary_result", "value_selector": ["http_primary_1", "body"]},
                    {"variable": "keyword_result", "value_selector": ["http_keywords_1", "body"]},
                    {"variable": "followup_result", "value_selector": ["http_followup_1", "body"]},
                ],
                position_x=1060,
                position_y=180,
            ),
            _llm_node(
                node_id="llm_1",
                title="知识回答",
                description="基于合并后的多路 API 检索证据生成答案。",
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=system_prompt,
                user_prompt_template=(
                    "用户问题：\n{{#start.query#}}\n\n"
                    "多路检索证据：\n{{#code_merge_retrieval_1.context#}}"
                ),
                position_x=1380,
                position_y=180,
            ),
            _end_node(
                node_id="end_1",
                title="最终输出",
                description="返回基于扩展检索的知识答案。",
                selector=["llm_1", "text"],
                position_x=1700,
                position_y=180,
            ),
        ],
        "edges": [
            _edge("start", "rewrite_query_1", "start", "llm"),
            _edge("start", "rewrite_query_keywords_1", "start", "llm"),
            _edge("start", "rewrite_query_followup_1", "start", "llm"),
            _edge("rewrite_query_1", "http_primary_1", "llm", "http-request"),
            _edge("rewrite_query_keywords_1", "http_keywords_1", "llm", "http-request"),
            _edge("rewrite_query_followup_1", "http_followup_1", "llm", "http-request"),
            _edge("rewrite_query_1", "code_merge_retrieval_1", "llm", "code"),
            _edge("rewrite_query_keywords_1", "code_merge_retrieval_1", "llm", "code"),
            _edge("rewrite_query_followup_1", "code_merge_retrieval_1", "llm", "code"),
            _edge("http_primary_1", "code_merge_retrieval_1", "http-request", "code"),
            _edge("http_keywords_1", "code_merge_retrieval_1", "http-request", "code"),
            _edge("http_followup_1", "code_merge_retrieval_1", "http-request", "code"),
            _edge("code_merge_retrieval_1", "llm_1", "code", "llm"),
            _edge("llm_1", "end_1", "llm", "end"),
        ],
        "viewport": {"x": 0, "y": 0, "zoom": 0.82},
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


def _long_text_chunking_code(*, chunk_size_chars: int, overlap_chars: int) -> str:
    return (
        "import re\n\n"
        f"CHUNK_SIZE = {chunk_size_chars}\n"
        f"OVERLAP = {overlap_chars}\n\n"
        "MAX_CHUNKS = 28\n\n"
        "def _to_text(value):\n"
        "    if value is None:\n"
        "        return ''\n"
        "    if isinstance(value, str):\n"
        "        return value\n"
        "    return str(value)\n\n"
        "def _normalize_whitespace(text):\n"
        "    return re.sub(r'\\u3000', ' ', text or '').replace('\\r\\n', '\\n').replace('\\r', '\\n').strip()\n\n"
        "def _split_sentences(text):\n"
        "    parts = re.split(r'(?<=[。！？!?；;])', text)\n"
        "    return [part.strip() for part in parts if part and part.strip()]\n\n"
        "def _force_split(text, max_chars):\n"
        "    cleaned = (text or '').strip()\n"
        "    if not cleaned:\n"
        "        return []\n"
        "    segments = []\n"
        "    current = ''\n"
        "    for sentence in _split_sentences(cleaned) or [cleaned]:\n"
        "        candidate = f'{current}{sentence}' if current else sentence\n"
        "        if len(candidate) <= max_chars:\n"
        "            current = candidate\n"
        "            continue\n"
        "        if current:\n"
        "            segments.append(current.strip())\n"
        "        remaining = sentence.strip()\n"
        "        while len(remaining) > max_chars:\n"
        "            cut = max_chars\n"
        "            for marker in ('。', '！', '？', '；', '\\n', '，', ',', ' '):\n"
        "                index = remaining.rfind(marker, max(0, max_chars - 240), max_chars + 1)\n"
        "                if index > max_chars // 2:\n"
        "                    cut = index + 1\n"
        "                    break\n"
        "            piece = remaining[:cut].strip()\n"
        "            if not piece:\n"
        "                piece = remaining[:max_chars].strip()\n"
        "            segments.append(piece)\n"
        "            backtrack = min(OVERLAP, max(0, len(piece) // 4))\n"
        "            start = max(0, cut - backtrack)\n"
        "            remaining = remaining[start:].strip()\n"
        "        current = remaining\n"
        "    if current:\n"
        "        segments.append(current.strip())\n"
        "    return [item for item in segments if item]\n\n"
        "def _build_chunks(text):\n"
        "    paragraphs = [item.strip() for item in re.split(r'\\n{2,}', text) if item and item.strip()]\n"
        "    if not paragraphs:\n"
        "        paragraphs = [text]\n"
        "    chunks = []\n"
        "    current = ''\n"
        "    for paragraph in paragraphs:\n"
        "        candidate = f'{current}\\n\\n{paragraph}'.strip() if current else paragraph\n"
        "        if len(candidate) <= CHUNK_SIZE:\n"
        "            current = candidate\n"
        "            continue\n"
        "        if current:\n"
        "            chunks.append(current.strip())\n"
        "            current = ''\n"
        "        if len(paragraph) <= CHUNK_SIZE:\n"
        "            current = paragraph\n"
        "            continue\n"
        "        forced_parts = _force_split(paragraph, CHUNK_SIZE)\n"
        "        if forced_parts:\n"
        "            chunks.extend(forced_parts[:-1])\n"
        "            current = forced_parts[-1]\n"
        "    if current:\n"
        "        chunks.append(current.strip())\n"
        "    return [item for item in chunks if item]\n\n"
        "def _rebalance_chunks(chunks):\n"
        "    if len(chunks) <= MAX_CHUNKS:\n"
        "        return chunks, False\n"
        "    group_size = max(2, (len(chunks) + MAX_CHUNKS - 1) // MAX_CHUNKS)\n"
        "    merged = []\n"
        "    current = []\n"
        "    for chunk in chunks:\n"
        "        current.append(chunk)\n"
        "        if len(current) >= group_size:\n"
        "            merged.append('\\n\\n'.join(item for item in current if item).strip())\n"
        "            current = []\n"
        "    if current:\n"
        "        merged.append('\\n\\n'.join(item for item in current if item).strip())\n"
        "    return [item for item in merged if item], True\n\n"
        "def main(document_text, analysis_goal='') -> dict:\n"
        "    normalized = _normalize_whitespace(_to_text(document_text))\n"
        "    goal_text = _normalize_whitespace(_to_text(analysis_goal))\n"
        "    if not normalized:\n"
        "        normalized = '未提供可分析的正文。'\n"
        "    chunks = _build_chunks(normalized)\n"
        "    if not chunks:\n"
        "        chunks = [normalized]\n"
        "    original_chunk_count = len(chunks)\n"
        "    chunks, rebalanced = _rebalance_chunks(chunks)\n"
        "    profile = {\n"
        "        'char_count': len(normalized),\n"
        "        'paragraph_count': max(1, len([item for item in normalized.split('\\n\\n') if item.strip()])),\n"
        "        'chunk_count': len(chunks),\n"
        "        'original_chunk_count': original_chunk_count,\n"
        "        'chunk_limit': MAX_CHUNKS,\n"
        "        'chunk_count_rebalanced': rebalanced,\n"
        "        'chunk_size_chars': CHUNK_SIZE,\n"
        "        'overlap_chars': OVERLAP,\n"
        "        'analysis_goal': goal_text,\n"
        "    }\n"
        "    chunk_payloads = []\n"
        "    total_chunks = len(chunks)\n"
        "    goal_line = goal_text or '未指定'\n"
        "    profile_line = (\n"
        "        f\"字符数={profile['char_count']}，段落数={profile['paragraph_count']}，\"\n"
        "        f\"片段数={profile['chunk_count']}，分块上限={CHUNK_SIZE}\"\n"
        "    )\n"
        "    for index, chunk in enumerate(chunks, start=1):\n"
        "        chunk_payloads.append(\n"
        "            '[分析目标]\\n'\n"
        "            + goal_line\n"
        "            + '\\n\\n[文档画像]\\n'\n"
        "            + profile_line\n"
        "            + '\\n\\n[片段序号]\\n'\n"
        "            + f'{index}/{total_chunks}'\n"
        "            + '\\n\\n[当前片段]\\n'\n"
        "            + chunk\n"
        "        )\n"
        "    return {\n"
        "        'chunk_texts': chunk_payloads,\n"
        "        'document_profile': profile,\n"
        "    }\n"
    )


def _long_text_batching_code(*, batch_size: int, max_item_chars: int) -> str:
    return (
        f"BATCH_SIZE = {batch_size}\n"
        f"MAX_ITEM_CHARS = {max_item_chars}\n\n"
        "def _to_list(value):\n"
        "    if value is None:\n"
        "        return []\n"
        "    if isinstance(value, list):\n"
        "        return value\n"
        "    return [value]\n\n"
        "def _to_text(value):\n"
        "    if value is None:\n"
        "        return ''\n"
        "    if isinstance(value, str):\n"
        "        return value.strip()\n"
        "    return str(value).strip()\n\n"
        "def _compact(text):\n"
        "    cleaned = ' '.join((text or '').split())\n"
        "    if len(cleaned) <= MAX_ITEM_CHARS:\n"
        "        return cleaned\n"
        "    return cleaned[: MAX_ITEM_CHARS - 12].rstrip() + '……'\n\n"
        "def main(chunk_summaries, document_profile) -> dict:\n"
        "    items = []\n"
        "    for index, raw_item in enumerate(_to_list(chunk_summaries), start=1):\n"
        "        compact = _compact(_to_text(raw_item))\n"
        "        if compact:\n"
        "            items.append(f'[片段{index}]\\n{compact}')\n"
        "    if not items:\n"
        "        items = ['[片段1]\\n原文未提供可用的片段分析结果。']\n"
        "    goal_text = _to_text((document_profile or {}).get('analysis_goal')) or '未指定'\n"
        "    profile_line = (\n"
        "        f\"字符数={_to_text((document_profile or {}).get('char_count')) or 'unknown'}，\"\n"
        "        f\"片段数={_to_text((document_profile or {}).get('chunk_count')) or len(items)}\"\n"
        "    )\n"
        "    batches = []\n"
        "    current = []\n"
        "    for item in items:\n"
        "        current.append(item)\n"
        "        if len(current) >= BATCH_SIZE:\n"
        "            header = (\n"
        "                '[聚合背景]\\n'\n"
        "                + f'分析目标={goal_text}\\n'\n"
        "                + profile_line\n"
        "                + '\\n\\n[当前批次]\\n'\n"
        "            )\n"
        "            batches.append(header + '\\n\\n'.join(current))\n"
        "            current = []\n"
        "    if current:\n"
        "        header = (\n"
        "            '[聚合背景]\\n'\n"
        "            + f'分析目标={goal_text}\\n'\n"
        "            + profile_line\n"
        "            + '\\n\\n[当前批次]\\n'\n"
        "        )\n"
        "        batches.append(header + '\\n\\n'.join(current))\n"
        "    return {\n"
        "        'summary_batches': batches,\n"
        "        'aggregation_profile': {\n"
        "            'chunk_summary_count': len(items),\n"
        "            'batch_count': len(batches),\n"
        "            'batch_size': BATCH_SIZE,\n"
        "            'document_profile': document_profile,\n"
        "        },\n"
        "    }\n"
    )


def _knowledge_retrieval_merge_code() -> str:
    return (
        "import json\n\n"
        "def _to_list(value):\n"
        "    if value is None:\n"
        "        return []\n"
        "    if isinstance(value, list):\n"
        "        return value\n"
        "    if isinstance(value, dict):\n"
        "        for key in ('records', 'data', 'result'):\n"
        "            candidate = value.get(key)\n"
        "            if isinstance(candidate, list):\n"
        "                return candidate\n"
        "        return [value]\n"
        "    return [value]\n\n"
        "def _compact_text(value):\n"
        "    if value is None:\n"
        "        return ''\n"
        "    if isinstance(value, str):\n"
        "        return value.strip()\n"
        "    return json.dumps(value, ensure_ascii=False)\n\n"
        "def _dedupe_key(value):\n"
        "    if isinstance(value, dict):\n"
        "        return json.dumps(value, ensure_ascii=False, sort_keys=True)[:1200]\n"
        "    return _compact_text(value)[:1200]\n\n"
        "def _bucket(label, query, value):\n"
        "    return {\n"
        "        'label': label,\n"
        "        'query': _compact_text(query),\n"
        "        'items': _to_list(value),\n"
        "    }\n\n"
        "def main(primary_query, keyword_query, followup_query, primary_result, keyword_result, followup_result) -> dict:\n"
        "    buckets = [\n"
        "        _bucket('主查询', primary_query, primary_result),\n"
        "        _bucket('关键词扩展', keyword_query, keyword_result),\n"
        "        _bucket('补充查询', followup_query, followup_result),\n"
        "    ]\n"
        "    seen = set()\n"
        "    merged_lines = []\n"
        "    evidence_items = []\n"
        "    for bucket in buckets:\n"
        "        for item in bucket['items']:\n"
        "            key = _dedupe_key(item)\n"
        "            if key in seen:\n"
        "                continue\n"
        "            seen.add(key)\n"
        "            merged_lines.append(\n"
        "                f\"[{bucket['label']}] 查询: {bucket['query']}\\n{_compact_text(item)}\"\n"
        "            )\n"
        "            evidence_items.append(\n"
        "                {\n"
        "                    'source': bucket['label'],\n"
        "                    'query': bucket['query'],\n"
        "                    'preview': _compact_text(item)[:1200],\n"
        "                }\n"
        "            )\n"
        "    context = '\\n\\n'.join(merged_lines) if merged_lines else '未检索到可用证据。'\n"
        "    return {\n"
        "        'context': context,\n"
        "        'evidence_summary': {\n"
        "            'query_count': len(buckets),\n"
        "            'evidence_count': len(evidence_items),\n"
        "            'items': evidence_items[:12],\n"
        "        },\n"
        "    }\n"
    )


def _complex_retrieval_query_builder_code() -> str:
    return (
        "import re\n\n"
        "STOPWORDS = {\n"
        "    '请', '请问', '使用', '必须', '需要', '输出', '中文', '简体中文', '部分', '结论', '证据',\n"
        "    '运行检查', '风险与下一步', '负责人', '说明', '基于', '结合', '当前', '今天',\n"
        "}\n"
        "SECTION_MARKERS = ('结论', '证据', '运行检查', '风险与下一步', '输出要求', '风险提示')\n"
        "DECISION_HINTS = ('开放', '放行', '允许', '暂缓', '通过', '是否', '判断', '结论')\n"
        "TIME_HINTS = ('时间', '日期', '工作日', '周一', '周二', '周三', '周四', '周五', '北京时间')\n"
        "HTTP_HINTS = ('http', '状态码', '探针', 'gateway', '网关', '200')\n\n"
        "def _to_text(value):\n"
        "    if value is None:\n"
        "        return ''\n"
        "    return value.strip() if isinstance(value, str) else str(value).strip()\n\n"
        "def _normalize_text(value):\n"
        "    text = _to_text(value).replace('\\r\\n', '\\n')\n"
        "    for marker in SECTION_MARKERS:\n"
        "        text = text.replace(marker, ' ')\n"
        "    text = re.sub(r'[\\n\\t]+', ' ', text)\n"
        "    return re.sub(r'\\s+', ' ', text).strip()\n\n"
        "def _compact_key(value):\n"
        "    return re.sub(r'[^0-9a-zA-Z\\u4e00-\\u9fff]+', '', value.lower())\n\n"
        "def _contains_any(text, items):\n"
        "    lowered = text.lower()\n"
        "    return any(item.lower() in lowered for item in items)\n\n"
        "def _extract_tokens(text):\n"
        "    tokens = []\n"
        "    seen = set()\n"
        "    for match in re.finditer(r'[\\u4e00-\\u9fff]{2,12}|[A-Za-z0-9_./:-]{2,32}', text):\n"
        "        token = match.group(0).strip()\n"
        "        lowered = token.lower()\n"
        "        if lowered in STOPWORDS:\n"
        "            continue\n"
        "        compact = _compact_key(token)\n"
        "        if len(compact) < 2 or compact in seen:\n"
        "            continue\n"
        "        seen.add(compact)\n"
        "        tokens.append(token)\n"
        "    return tokens[:12]\n\n"
        "def _compose(base, tokens, extras, limit):\n"
        "    ordered = []\n"
        "    seen = set()\n"
        "    for item in [base, *tokens, *extras]:\n"
        "        text = _normalize_text(item)\n"
        "        key = _compact_key(text)\n"
        "        if not key or key in seen:\n"
        "            continue\n"
        "        seen.add(key)\n"
        "        ordered.append(text)\n"
        "        if len(ordered) >= limit:\n"
        "            break\n"
        "    return ' '.join(ordered)\n\n"
        "def main(original_query, rewritten_query):\n"
        "    original = _normalize_text(original_query)\n"
        "    rewritten = _normalize_text(rewritten_query)\n"
        "    source = f'{original} {rewritten}'.strip()\n"
        "    base = rewritten or original\n"
        "    tokens = _extract_tokens(source)\n"
        "    shared_extras = ['规则', '原文', '条件', '证据', '编号']\n"
        "    if _contains_any(source, TIME_HINTS):\n"
        "        shared_extras.extend(['时间窗口', '工作日', '周一到周五'])\n"
        "    if _contains_any(source, HTTP_HINTS):\n"
        "        shared_extras.extend(['HTTP 200', '状态码', '探针', '网关'])\n"
        "    if _contains_any(source, DECISION_HINTS):\n"
        "        shared_extras.extend(['允许开放', '暂缓开放', '阻断项', '放行规则'])\n"
        "    primary_query = _compose(base, tokens[:8], shared_extras[:4], 12)\n"
        "    rule_query = _compose(base, tokens, shared_extras, 18)\n"
        "    evidence_query = _compose(base, tokens, ['引用', '规则原文', '依据', '原句'], 18)\n"
        "    return {\n"
        "        'primary_query': primary_query or original or rewritten,\n"
        "        'rule_query': rule_query or primary_query or original or rewritten,\n"
        "        'evidence_query': evidence_query or rule_query or primary_query or original or rewritten,\n"
        "        'query_profile': {\n"
        "            'source_text': source,\n"
        "            'token_count': len(tokens),\n"
        "            'decision_like': _contains_any(source, DECISION_HINTS),\n"
        "            'time_sensitive': _contains_any(source, TIME_HINTS),\n"
        "            'http_sensitive': _contains_any(source, HTTP_HINTS),\n"
        "        },\n"
        "    }\n"
    )


def _complex_retrieval_merge_code() -> str:
    return (
        "import json\n\n"
        "def _to_text(value):\n"
        "    if value is None:\n"
        "        return ''\n"
        "    if isinstance(value, str):\n"
        "        return value.strip()\n"
        "    return json.dumps(value, ensure_ascii=False)\n\n"
        "def _parse_payload(value):\n"
        "    current = value\n"
        "    for _ in range(3):\n"
        "        if isinstance(current, (dict, list)):\n"
        "            return current\n"
        "        if not isinstance(current, str):\n"
        "            return current\n"
        "        candidate = current.strip()\n"
        "        if not candidate:\n"
        "            return None\n"
        "        try:\n"
        "            parsed = json.loads(candidate)\n"
        "        except json.JSONDecodeError:\n"
        "            return current\n"
        "        if isinstance(parsed, str):\n"
        "            current = parsed\n"
        "            continue\n"
        "        return parsed\n"
        "    return current\n\n"
        "def _extract_records(payload):\n"
        "    if isinstance(payload, dict):\n"
        "        records = payload.get('records')\n"
        "        if isinstance(records, list):\n"
        "            return records\n"
        "        for key in ('data', 'result'):\n"
        "            nested = payload.get(key)\n"
        "            extracted = _extract_records(nested)\n"
        "            if extracted:\n"
        "                return extracted\n"
        "    if isinstance(payload, list):\n"
        "        return payload\n"
        "    return []\n\n"
        "def _record_content(record):\n"
        "    if not isinstance(record, dict):\n"
        "        return _to_text(record)\n"
        "    metadata = record.get('metadata') if isinstance(record.get('metadata'), dict) else {}\n"
        "    segment = record.get('segment') if isinstance(record.get('segment'), dict) else {}\n"
        "    return _to_text(\n"
        "        record.get('content')\n"
        "        or record.get('text')\n"
        "        or segment.get('content')\n"
        "        or metadata.get('content')\n"
        "    )\n\n"
        "def _record_segment_id(record):\n"
        "    if not isinstance(record, dict):\n"
        "        return None\n"
        "    metadata = record.get('metadata') if isinstance(record.get('metadata'), dict) else {}\n"
        "    segment = record.get('segment') if isinstance(record.get('segment'), dict) else {}\n"
        "    return record.get('segment_id') or metadata.get('segment_id') or segment.get('id')\n\n"
        "def _record_score(record):\n"
        "    if not isinstance(record, dict):\n"
        "        return -1.0\n"
        "    metadata = record.get('metadata') if isinstance(record.get('metadata'), dict) else {}\n"
        "    for candidate in (record.get('score'), record.get('retrieve_score'), metadata.get('score')):\n"
        "        if candidate is None or isinstance(candidate, bool):\n"
        "            continue\n"
        "        try:\n"
        "            return float(candidate)\n"
        "        except (TypeError, ValueError):\n"
        "            continue\n"
        "    return -1.0\n\n"
        "def _record_document_name(record):\n"
        "    if not isinstance(record, dict):\n"
        "        return None\n"
        "    metadata = record.get('metadata') if isinstance(record.get('metadata'), dict) else {}\n"
        "    return record.get('document_name') or metadata.get('document_name')\n\n"
        "def _dedupe_key(record):\n"
        "    segment_id = _record_segment_id(record)\n"
        "    if segment_id:\n"
        "        return f'segment:{segment_id}'\n"
        "    content = _record_content(record)\n"
        "    if content:\n"
        "        return f'content:{content[:400]}'\n"
        "    return _to_text(record)[:400]\n\n"
        "def _bucket(label, query, payload):\n"
        "    parsed = _parse_payload(payload)\n"
        "    return {\n"
        "        'label': label,\n"
        "        'query': _to_text(query),\n"
        "        'payload': parsed,\n"
        "        'records': _extract_records(parsed),\n"
        "    }\n\n"
        "def _preview_text(text, limit=1200):\n"
        "    if len(text) <= limit:\n"
        "        return text\n"
        "    return text[:limit] + '...'\n\n"
        "def main(primary_query, rule_query, evidence_query, primary_result, rule_result, evidence_result):\n"
        "    buckets = [\n"
        "        _bucket('主检索', primary_query, primary_result),\n"
        "        _bucket('规则检索', rule_query, rule_result),\n"
        "        _bucket('引用检索', evidence_query, evidence_result),\n"
        "    ]\n"
        "    merged = {}\n"
        "    insertion_order = []\n"
        "    for bucket in buckets:\n"
        "        for record in bucket['records']:\n"
        "            key = _dedupe_key(record)\n"
        "            if key not in merged:\n"
        "                merged[key] = {\n"
        "                    'record': record,\n"
        "                    'sources': [bucket['label']],\n"
        "                    'queries': [bucket['query']] if bucket['query'] else [],\n"
        "                }\n"
        "                insertion_order.append(key)\n"
        "            else:\n"
        "                if bucket['label'] not in merged[key]['sources']:\n"
        "                    merged[key]['sources'].append(bucket['label'])\n"
        "                if bucket['query'] and bucket['query'] not in merged[key]['queries']:\n"
        "                    merged[key]['queries'].append(bucket['query'])\n"
        "    ranked = sorted(\n"
        "        [merged[key] for key in insertion_order],\n"
        "        key=lambda item: _record_score(item['record']),\n"
        "        reverse=True,\n"
        "    )\n"
        "    context_blocks = []\n"
        "    evidence_items = []\n"
        "    merged_records = []\n"
        "    for item in ranked[:12]:\n"
        "        record = item['record']\n"
        "        merged_records.append(record)\n"
        "        score = _record_score(record)\n"
        "        content = _preview_text(_record_content(record) or '原文未说明')\n"
        "        segment_id = _record_segment_id(record) or 'unknown'\n"
        "        document_name = _record_document_name(record) or 'unknown'\n"
        "        context_blocks.append(\n"
        "            f\"[来源] {' / '.join(item['sources'])}\\n\"\n"
        "            f\"[查询] {' | '.join(item['queries']) or 'unknown'}\\n\"\n"
        "            f\"[segment_id] {segment_id}\\n\"\n"
        "            f\"[document] {document_name}\\n\"\n"
        "            f\"[score] {score if score >= 0 else 'unknown'}\\n\"\n"
        "            f\"[内容] {content}\"\n"
        "        )\n"
        "        evidence_items.append(\n"
        "            {\n"
        "                'segment_id': None if segment_id == 'unknown' else segment_id,\n"
        "                'document_name': None if document_name == 'unknown' else document_name,\n"
        "                'sources': item['sources'],\n"
        "                'queries': item['queries'][:3],\n"
        "                'score': None if score < 0 else score,\n"
        "                'content_preview': content,\n"
        "            }\n"
        "        )\n"
        "    query_buckets = [\n"
        "        {\n"
        "            'label': bucket['label'],\n"
        "            'query': bucket['query'],\n"
        "            'record_count': len(bucket['records']),\n"
        "        }\n"
        "        for bucket in buckets\n"
        "    ]\n"
        "    context = '\\n\\n'.join(context_blocks) if context_blocks else '未检索到可用证据。'\n"
        "    return {\n"
        "        'context': context,\n"
        "        'evidence_summary': {\n"
        "            'query_count': len(buckets),\n"
        "            'record_count': len(merged_records),\n"
        "            'items': evidence_items,\n"
        "            'query_buckets': query_buckets,\n"
        "        },\n"
        "        'merged_payload': {\n"
        "            'records': merged_records,\n"
        "            'query_buckets': query_buckets,\n"
        "            'evidence_items': evidence_items,\n"
        "        },\n"
        "    }\n"
    )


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


def _start_node_with_variables(
    *,
    position_x: int,
    position_y: int,
    variables: list[dict[str, Any]],
) -> dict[str, Any]:
    node = _start_node(position_x=position_x, position_y=position_y)
    node["data"]["variables"] = variables
    return node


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
    parent_id: str | None = None,
    parent_position_x: int | None = None,
    parent_position_y: int | None = None,
    iteration_id: str | None = None,
    loop_id: str | None = None,
) -> dict[str, Any]:
    data: dict[str, Any] = {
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
            width=241,
            height=120,
            parent_id=parent_id,
            parent_position_x=parent_position_x,
            parent_position_y=parent_position_y,
            z_index=1002 if parent_id else None,
        ),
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
