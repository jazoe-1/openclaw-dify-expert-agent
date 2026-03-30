from openclaw_dify_expert_agent.infrastructure.dify.structured_response_packager import _packager_code


def test_packager_code_parses_double_encoded_json_string() -> None:
    namespace: dict[str, object] = {}
    exec(_packager_code(["结论", "证据", "运行检查"]), namespace)

    result = namespace["main"](
        '"{\\"结论\\":\\"项目代号是 OCDE\\",\\"证据\\":\\"知识库命中\\",\\"运行检查\\":{\\"当前时间原文\\":\\"2026-03-25 17:20:16\\"}}"'
    )

    structured_output = result["structured_output"]
    assert structured_output["结论"] == "项目代号是 OCDE"
    assert structured_output["证据"] == "知识库命中"
    assert structured_output["运行检查"]["当前时间原文"] == "2026-03-25 17:20:16"
    assert structured_output["_meta"]["missing_sections"] == []
    assert result["text"].startswith("**结论**")
    assert "**运行检查**" in result["text"]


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
    assert result["text"].count("**执行摘要**") == 1


def test_packager_code_deduplicates_repeated_sections_into_single_rendered_output() -> None:
    namespace: dict[str, object] = {}
    exec(_packager_code(["结论", "证据", "运行检查", "风险与下一步"]), namespace)

    result = namespace["main"](
        "**结论**\n可以开放。\n\n"
        "**证据**\n规则 4 说明时间窗口和网关探针都通过即可开放。\n\n"
        "**运行检查**\n北京时间为 2026-03-30 18:57:16，HTTP 状态码 200。\n\n"
        "**风险与下一步**\n继续观察控制台登录页稳定性。\n\n"
        "**结论**\n可以开放。\n\n"
        "**证据**\n规则 4 说明时间窗口和网关探针都通过即可开放。\n\n"
        "**运行检查**\n北京时间为 2026-03-30 18:57:16，HTTP 状态码 200。\n\n"
        "**风险与下一步**\n继续观察控制台登录页稳定性。"
    )

    assert result["text"].count("**结论**") == 1
    assert result["text"].count("**证据**") == 1
    assert result["text"].count("**运行检查**") == 1
    assert result["text"].count("**风险与下一步**") == 1


def test_packager_code_excludes_unrecognized_extra_heading_from_last_section() -> None:
    namespace: dict[str, object] = {}
    exec(_packager_code(["结论", "证据", "运行检查", "风险与下一步"]), namespace)

    result = namespace["main"](
        "**结论**\n可以开放。\n\n"
        "**证据**\n规则 4 说明满足条件即可开放。\n\n"
        "**运行检查**\n北京时间为 2026-03-30 18:57:16，HTTP 状态码 200。\n\n"
        "**风险与下一步**\n继续观察控制台登录页稳定性。\n\n"
        "**验证说明**\n这里是额外标题，不应被并入风险与下一步。"
    )

    assert "验证说明" not in result["structured_output"]["风险与下一步"]
    assert "验证说明" not in result["text"]
