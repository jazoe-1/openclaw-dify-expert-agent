from __future__ import annotations

from dataclasses import dataclass

from openclaw_dify_expert_agent.application.services.prompt_utils import merge_prompt_suffix
from openclaw_dify_expert_agent.domain.feasibility import TaskFeasibilityProfile

COMPLEX_OUTPUT_CONTRACT_VERSION = "complex-capability-zh-v2"
DEFAULT_COMPLEX_RESPONSE_SECTIONS = ("结论", "证据", "运行检查", "风险与下一步")


@dataclass(frozen=True, slots=True)
class ComplexCapabilityOutputContract:
    display_sections: list[str]
    packager_sections: list[str]
    synthesis_system_prompt: str
    synthesis_user_prompt_suffix: str
    review_system_prompt: str
    version: str = COMPLEX_OUTPUT_CONTRACT_VERSION


def default_complex_response_sections() -> list[str]:
    return list(DEFAULT_COMPLEX_RESPONSE_SECTIONS)


def normalize_complex_response_sections(response_sections: list[str] | None) -> list[str]:
    normalized: list[str] = []
    seen: set[str] = set()
    for item in response_sections or []:
        section = str(item or "").strip()
        if not section or section in seen:
            continue
        seen.add(section)
        normalized.append(section)
        if len(normalized) >= 6:
            break
    return normalized


def build_complex_capability_output_contract(
    *,
    response_sections: list[str] | None = None,
    quality_prompt_suffix: str = "",
    task_profile: TaskFeasibilityProfile | None = None,
) -> ComplexCapabilityOutputContract:
    normalized_sections = normalize_complex_response_sections(response_sections)
    display_sections = normalized_sections or default_complex_response_sections()
    packager_sections = list(display_sections)
    section_text = "、".join(display_sections)

    synthesis_system_prompt = merge_prompt_suffix(
        "你只能基于提供的材料作答。",
        "默认使用简体中文，保留必要英文术语时要附中文说明。",
        f"请使用“{section_text}”这些段落标题，保持顺序稳定。",
        "每个标题只能出现一次，不要重复段落，也不要新增额外的标题。",
        (
            "无论标题如何命名，最终答案都必须覆盖三类能力结果："
            "1. 对用户任务的直接结论；"
            "2. 至少一条知识库依据，未命中时要明确说明证据不足或 records 为空；"
            "3. 运行检查，包括当前时间结果、HTTP 检查结果，以及可用的响应片段或缺失原因。"
        ),
        "如果知识材料有规则编号或原文句片，请在证据段落中明确引用；如果原文未说明，写“原文未说明”。",
        "不要把多种能力结果压缩成没有依据的笼统结论。",
        "对于 HTTP 检查，优先依据结构化运行证据中的 status_code、response_time_ms 等字段；若字段为空，必须明确说明探针未提供，不能自行猜测。",
        "如果结构化运行证据里有探针 URL、HTTP 响应片段或查询回显，也要在运行检查里显式写出。",
        (
            "输出要保持字段边界清晰，便于后续结构化抽取。"
            if task_profile is not None and task_profile.requires_structured_output
            else ""
        ),
        quality_prompt_suffix,
    )
    synthesis_user_prompt_suffix = (
        "输出要求：\n"
        f"1. 使用“{section_text}”这些标题，保持顺序稳定。\n"
        "2. 各部分必须合起来覆盖任务结论、知识依据和运行检查；若缺失则说明原因。\n"
        "3. 运行检查优先写明当前时间、HTTP 状态码、探针 URL，以及未提供的字段。\n"
        "4. 不要补充材料之外的事实。"
    )
    review_system_prompt = merge_prompt_suffix(
        "请审校草稿答案，删除没有证据支撑的内容。",
        "默认使用简体中文，保持段落标题和顺序稳定。",
        f"最终答案必须保留“{section_text}”这些部分。",
        (
            "无论标题如何命名，都必须保留任务结论、知识依据以及运行检查。"
            "不要删掉时间证据、HTTP 证据或知识库依据；如果某项缺失，要明确写出缺失项与原因。"
        ),
        "最终答案只保留这些标题一次，不要重复，不要输出额外的同名或近似标题。",
        "如果结构化运行证据没有提供 HTTP 状态码或响应时间，必须保留这一缺失事实，不得补写 200、404 等推测值。",
        (
            "最终结果要便于稳定抽取为 JSON 字段，不要把多个部分混成一段。"
            if task_profile is not None and task_profile.requires_structured_output
            else ""
        ),
        quality_prompt_suffix,
    )
    return ComplexCapabilityOutputContract(
        display_sections=display_sections,
        packager_sections=packager_sections,
        synthesis_system_prompt=synthesis_system_prompt,
        synthesis_user_prompt_suffix=synthesis_user_prompt_suffix,
        review_system_prompt=review_system_prompt,
    )
