from openclaw_dify_expert_agent.infrastructure.dify.structured_response_packager import _packager_code


def test_packager_code_parses_double_encoded_json_string() -> None:
    namespace: dict[str, object] = {}
    exec(_packager_code(["结论", "证据", "运行检查"]), namespace)

    result = namespace["main"](
        '"{\\"结论\\":\\"项目代号是OCDE\\",\\"证据\\":\\"知识库命中\\",\\"运行检查\\":{\\"当前时间原文\\":\\"2026-03-25 17:20:16\\"}}"'
    )

    structured_output = result["structured_output"]
    assert structured_output["结论"] == "项目代号是OCDE"
    assert structured_output["证据"] == "知识库命中"
    assert structured_output["运行检查"]["当前时间原文"] == "2026-03-25 17:20:16"
    assert structured_output["_meta"]["missing_sections"] == []


def test_packager_code_parses_markdown_headings_without_colon() -> None:
    namespace: dict[str, object] = {}
    exec(_packager_code(["执行摘要", "关键结论", "主要风险"]), namespace)

    result = namespace["main"](
        "**执行摘要**\n整体可行，但需要控制外部依赖。\n\n"
        "**关键结论**\n需要把长文本分块与聚合固化为工作流。\n\n"
        "**主要风险**\n如果仍走单轮直答，小模型会明显失真。"
    )

    structured_output = result["structured_output"]
    assert structured_output["执行摘要"] == "整体可行，但需要控制外部依赖。"
    assert structured_output["关键结论"] == "需要把长文本分块与聚合固化为工作流。"
    assert structured_output["主要风险"] == "如果仍走单轮直答，小模型会明显失真。"
    assert structured_output["_meta"]["missing_sections"] == []
