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
        "**主要风险**\n如果仍然走单轮直答，小模型会明显失真。"
    )

    structured_output = result["structured_output"]
    assert structured_output["执行摘要"] == "整体可行，但需要控制外部依赖。"
    assert structured_output["关键结论"] == "需要把长文本分块与聚合固化为工作流。"
    assert structured_output["主要风险"] == "如果仍然走单轮直答，小模型会明显失真。"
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


def test_packager_code_renders_nested_structures_as_readable_text() -> None:
    namespace: dict[str, object] = {}
    exec(_packager_code(["结论", "证据", "运行检查"]), namespace)

    json_input = (
        '{"结论":"可以开放","证据":['
        '{"类型":"时间证据","内容":"北京时间落在工作日窗口"},'
        '{"类型":"HTTP证据","内容":"状态码 200","缺失项":"未提供响应时间"}'
        '],'
        '"运行检查":{"当前时间":"2026-03-30 20:19:05","HTTP检查":{"状态码":"200","探针URL":"http://127.0.0.1:18789/health"}}}'
    )
    result = namespace["main"](json_input)

    assert result["structured_output"]["结论"] == "可以开放"
    assert result["structured_output"]["证据"][0]["类型"] == "时间证据"
    assert result["structured_output"]["运行检查"]["HTTP检查"]["状态码"] == "200"
    assert json_input not in result["text"]
    assert "- 类型：时间证据；内容：北京时间落在工作日窗口" in result["text"]
    assert "HTTP检查：" in result["text"]
    assert "探针URL：http://127.0.0.1:18789/health" in result["text"]


def test_packager_code_normalizes_migration_dependency_tags() -> None:
    namespace: dict[str, object] = {}
    exec(_packager_code(["前置检查", "迁移步骤", "风险与回滚", "人工确认事项"]), namespace)

    result = namespace["main"](
        "**前置检查**\n"
        "- 核对 Dify 登录与模型配置。（依赖Dify）\n"
        "- 核对网关端口 18789 与反向代理可达性。（依赖OpenClaw gateway）\n\n"
        "**迁移步骤**\n"
        "1. 同步 .env 与 docker compose 配置。（依赖Dify/OpenClaw gateway）\n"
        "2. 若文档未写明实际域名，先记录待确认项。（依赖证据不足）\n\n"
        "**风险与回滚**\n"
        "若目标机无法访问 Docker 网络，则恢复旧机器配置。（依赖两者）\n\n"
        "**人工确认事项**\n"
        "确认企业代理、防火墙和 DNS 策略是否变化。"
    )

    structured_output = result["structured_output"]
    assert "[依赖:Dify]" in structured_output["前置检查"]
    assert "[依赖:OpenClaw gateway]" in structured_output["前置检查"]
    assert "[依赖:两者]" in structured_output["迁移步骤"]
    assert "[依赖:文档未提及]" in structured_output["迁移步骤"]
    assert "---" not in structured_output["人工确认事项"]
    assert "（依赖" not in result["text"]
    assert "---" not in result["text"]
    assert "[依赖:两者]" in result["text"]


def test_packager_code_matches_section_headings_when_internal_spaces_are_missing() -> None:
    namespace: dict[str, object] = {}
    exec(_packager_code(["Dify 工作流设计", "风险与边界"]), namespace)

    result = namespace["main"](
        "### Dify工作流设计\n"
        "预置 `POST /api/v1/agent/intake/runs`、`GET /api/v1/agent/runs/{run_id}` 与结果获取节点。\n\n"
        "### 风险与边界\n"
        "若 `updated_at` 长时间不变，则按疑似卡死处理。"
    )

    structured_output = result["structured_output"]
    assert structured_output["Dify 工作流设计"].startswith("预置 `POST /api/v1/agent/intake/runs`")
    assert structured_output["风险与边界"].startswith("若 `updated_at` 长时间不变")
    assert structured_output["_meta"]["missing_sections"] == []


def test_packager_code_normalizes_section_suffixes_for_markdown_headings_and_json_keys() -> None:
    namespace: dict[str, object] = {}
    exec(_packager_code(["风险与边界"]), namespace)

    markdown_result = namespace["main"](
        "### 风险与边界六部分\n"
        "若 `updated_at` 长时间不变，则按疑似卡死处理。"
    )
    json_result = namespace["main"]('{"风险与边界六部分":"若 `updated_at` 长时间不变，则按疑似卡死处理。"}')

    assert markdown_result["structured_output"]["风险与边界"].startswith("若 `updated_at` 长时间不变")
    assert markdown_result["structured_output"]["_meta"]["missing_sections"] == []
    assert json_result["structured_output"]["风险与边界"].startswith("若 `updated_at` 长时间不变")
    assert json_result["structured_output"]["_meta"]["missing_sections"] == []
