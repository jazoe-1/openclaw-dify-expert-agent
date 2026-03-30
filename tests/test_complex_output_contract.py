from openclaw_dify_expert_agent.application.services.complex_output_contract import (
    build_complex_capability_output_contract,
    default_complex_response_sections,
)
from openclaw_dify_expert_agent.domain.feasibility import TaskFeasibilityProfile


def test_complex_output_contract_uses_default_sections_and_packager() -> None:
    contract = build_complex_capability_output_contract()

    assert contract.display_sections == default_complex_response_sections()
    assert contract.packager_sections == default_complex_response_sections()
    assert "风险与下一步" in contract.synthesis_system_prompt
    assert "无论标题如何命名" in contract.synthesis_system_prompt
    assert "输出要求" in contract.synthesis_user_prompt_suffix


def test_complex_output_contract_supports_custom_section_titles_without_hardwiring_business_labels() -> None:
    contract = build_complex_capability_output_contract(
        response_sections=["解析结果", "关键字段", "运行说明"],
        quality_prompt_suffix="请突出可复用字段。",
        task_profile=TaskFeasibilityProfile(requires_structured_output=True),
    )

    assert contract.display_sections == ["解析结果", "关键字段", "运行说明"]
    assert contract.packager_sections == ["解析结果", "关键字段", "运行说明"]
    assert "解析结果、关键字段、运行说明" in contract.synthesis_system_prompt
    assert "无论标题如何命名" in contract.synthesis_system_prompt
    assert "知识库依据" in contract.synthesis_system_prompt
    assert "HTTP 检查结果" in contract.synthesis_system_prompt
    assert "证据部分必须" not in contract.synthesis_system_prompt
    assert "请突出可复用字段。" in contract.synthesis_system_prompt
    assert "稳定抽取为 JSON 字段" in contract.review_system_prompt
