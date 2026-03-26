from __future__ import annotations

from dataclasses import dataclass

from openclaw_dify_expert_agent.application.services.prompt_utils import merge_prompt_suffix
from openclaw_dify_expert_agent.domain.feasibility import TaskFeasibilityProfile

KNOWLEDGE_OUTPUT_CONTRACT_VERSION = "knowledge-grounded-zh-v1"


@dataclass(frozen=True, slots=True)
class KnowledgeAnswerContract:
    system_prompt: str
    prompt_suffix: str
    version: str = KNOWLEDGE_OUTPUT_CONTRACT_VERSION


def build_knowledge_answer_contract(
    *,
    task_profile: TaskFeasibilityProfile | None = None,
) -> KnowledgeAnswerContract:
    system_prompt = (
        "你只能根据检索到的上下文回答。"
        "请默认使用简体中文作答，优先使用自然中文表达，并尽量把英文术语翻译成中文；"
        "如果必须保留英文术语，请同时给出中文解释。"
        "如果上下文不足，请明确说明知识库中没有足够信息。"
    )

    requires_grounding = True
    if task_profile is not None:
        requires_grounding = task_profile.requires_grounding or task_profile.requires_retrieval

    prompt_suffix = (
        "输出契约：\n"
        "1. 先直接回答用户问题，再给出来源追溯，不要只返回一个代号或孤立短句。\n"
        "2. 必须使用“根据知识库[文档名称, segment_id: xxx]检索到的信息”作为证据说明开头；"
        "如果文档名称或 segment_id 未返回，必须明确写出缺失项，禁止臆造。\n"
        "3. 至少引用一段知识库原文，使用引号标注，并说明该原文如何支撑答案。\n"
        "4. 如果检索结果不足以回答，就明确写“知识库未提供足够信息”，不能补充外部常识。\n"
        "5. 保持中文结果简洁、可复用，避免重复表述或把同一个结论重复包装。"
    )
    if not requires_grounding:
        prompt_suffix = (
            "输出契约：\n"
            "1. 保持中文结果简洁、直接、可复用。\n"
            "2. 若使用了知识库内容，优先标注来源和原文引用。\n"
            "3. 如果知识库无法支撑答案，明确说明信息不足，不要臆造。"
        )

    return KnowledgeAnswerContract(
        system_prompt=system_prompt,
        prompt_suffix=prompt_suffix,
    )
