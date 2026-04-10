from __future__ import annotations

import json
from typing import Any

from openclaw_dify_expert_agent.domain.response_sections import normalize_response_sections

def apply_structured_response_packager(
    *,
    graph: dict[str, Any],
    source_node_id: str,
    source_node_type: str,
    response_sections: list[str],
    source_field: str = "text",
    end_node_id: str = "end_1",
    packager_node_id: str = "code_packager_1",
    position_x: int = 0,
    position_y: int = 0,
) -> dict[str, Any]:
    sections = normalize_response_sections(response_sections)
    if not sections:
        return graph

    nodes = [
        node
        for node in list(graph.get("nodes") or [])
        if not (isinstance(node, dict) and node.get("id") == packager_node_id)
    ]
    edges = [
        edge
        for edge in list(graph.get("edges") or [])
        if not (
            isinstance(edge, dict)
            and (
                edge.get("source") == packager_node_id
                or edge.get("target") == packager_node_id
                or (edge.get("source") == source_node_id and edge.get("target") == end_node_id)
            )
        )
    ]

    end_node = next(
        (node for node in nodes if isinstance(node, dict) and node.get("id") == end_node_id),
        None,
    )
    if end_node is None:
        return graph

    _shift_end_node(end_node, minimum_x=position_x + 320)
    end_data = end_node.get("data")
    if isinstance(end_data, dict):
        end_data["outputs"] = [
            {
                "variable": "text",
                "value_selector": [packager_node_id, "text"],
                "value_type": "string",
            },
            {
                "variable": "structured_output",
                "value_selector": [packager_node_id, "structured_output"],
                "value_type": "object",
            },
        ]

    nodes.append(
        _code_node(
            node_id=packager_node_id,
            title="Structured Packager",
            description="Stabilize the final answer as human-readable text plus structured output.",
            code=_packager_code(sections),
            outputs={
                "text": {"type": "string", "children": None},
                "structured_output": {"type": "object", "children": None},
            },
            variables=[
                {
                    "variable": "raw_answer",
                    "value_selector": [source_node_id, source_field],
                }
            ],
            position_x=position_x,
            position_y=position_y,
        )
    )
    edges.append(_edge(source_node_id, packager_node_id, source_node_type, "code"))
    edges.append(_edge(packager_node_id, end_node_id, "code", "end"))
    return {**graph, "nodes": nodes, "edges": edges}


def _packager_code(response_sections: list[str]) -> str:
    sections_literal = json.dumps(response_sections, ensure_ascii=False)
    migration_sections_literal = json.dumps(
        ["前置检查", "迁移步骤", "风险与回滚", "人工确认事项"],
        ensure_ascii=False,
    )
    return (
        "import json\n"
        "import re\n\n"
        f"SECTION_NAMES = {sections_literal}\n\n"
        f"MIGRATION_PLAN_SECTIONS = {migration_sections_literal}\n\n"
        "def _to_text(value):\n"
        "    if value is None:\n"
        "        return ''\n"
        "    if isinstance(value, str):\n"
        "        return value.strip()\n"
        "    if isinstance(value, (dict, list)):\n"
        "        return json.dumps(value, ensure_ascii=False)\n"
        "    return str(value).strip()\n\n"
        "def _normalize_value(value):\n"
        "    if isinstance(value, (dict, list)):\n"
        "        return value\n"
        "    return _to_text(value)\n\n"
        "def _strip_section_count_suffix(value):\n"
        "    text = _to_text(value)\n"
        "    if not text:\n"
        "        return ''\n"
        "    text = re.sub(r'\\s+', ' ', text).strip()\n"
        "    text = re.sub(\n"
        "        r'\\s*(?:第?\\s*)?[一二三四五六七八九十百零两0-9]+\\s*(?:段|部分)\\s*'\n"
        "        r'(?:输出|展开|组织|撰写|回答)?\\s*$',\n"
        "        '',\n"
        "        text,\n"
        "    )\n"
        "    text = re.sub(r'\\s*(?:输出|展开|组织|撰写|回答)\\s*$', '', text)\n"
        "    return text.strip()\n\n"
        "def _compact_key(value):\n"
        "    return re.sub(r'[^0-9a-zA-Z\\u4e00-\\u9fff]+', '', _strip_section_count_suffix(value)).lower()\n\n"
        "def _from_json(raw_text):\n"
        "    candidate = (raw_text or '').strip()\n"
        "    if not candidate:\n"
        "        return None\n"
        "    if candidate.startswith('```'):\n"
        "        candidate = re.sub(r'^```[a-zA-Z0-9_-]*\\s*', '', candidate)\n"
        "        candidate = re.sub(r'\\s*```$', '', candidate)\n"
        "    current = candidate\n"
        "    for _ in range(3):\n"
        "        attempts = [current]\n"
        "        if isinstance(current, str) and '\\\\\"' in current:\n"
        "            attempts.append(current.replace('\\\\\"', '\"'))\n"
        "        parsed = None\n"
        "        for attempt in attempts:\n"
        "            try:\n"
        "                parsed = json.loads(attempt)\n"
        "                break\n"
        "            except json.JSONDecodeError:\n"
        "                continue\n"
        "        if parsed is None:\n"
        "            return None\n"
        "        if isinstance(parsed, str):\n"
        "            current = parsed.strip()\n"
        "            if not current:\n"
        "                return None\n"
        "            continue\n"
        "        return parsed\n"
        "    return None\n\n"
        "def _flexible_section_name(section):\n"
        "    tokens = [re.escape(item) for item in re.split(r'\\s+', (section or '').strip()) if item]\n"
        "    return r'\\s*'.join(tokens) if tokens else re.escape((section or '').strip())\n\n"
        "def _section_pattern(section):\n"
        "    return re.compile(\n"
        "        r'(?im)^(?:[-*#>\\d\\.\\s]*)?(?:\\*\\*)?'\n"
        "        + _flexible_section_name(section)\n"
        "        + r'(?:\\s*(?:第?\\s*)?[一二三四五六七八九十百零两0-9]+\\s*(?:段|部分))?'\n"
        "        + r'(?:\\*\\*)?(?:\\s*[:：]\\s*|\\s*$)'\n"
        "    )\n\n"
        "def _strip_trailing_separators(text):\n"
        "    return re.sub(r'(?:\\n\\s*[-*_]{3,}\\s*)+$', '', text or '').strip()\n\n"
        "GENERIC_HEADING_PATTERN = re.compile(r'(?im)^(?:\\*\\*[^*\\n]{1,40}\\*\\*|#{1,6}\\s*[^\\n]{1,40})(?:\\s*[:：]\\s*|\\s*$)')\n\n"
        "def _extract_sections(raw_text):\n"
        "    text = (raw_text or '').replace('\\r\\n', '\\n').strip()\n"
        "    if not text:\n"
        "        return {section: '' for section in SECTION_NAMES}\n"
        "    matches = []\n"
        "    for section in SECTION_NAMES:\n"
        "        for match in _section_pattern(section).finditer(text):\n"
        "            matches.append((match.start(), match.end(), section))\n"
        "    if not matches:\n"
        "        structured = {section: '' for section in SECTION_NAMES}\n"
        "        structured[SECTION_NAMES[0]] = text\n"
        "        return structured\n"
        "    generic_heading_starts = [match.start() for match in GENERIC_HEADING_PATTERN.finditer(text)]\n"
        "    matches.sort(key=lambda item: item[0])\n"
        "    structured = {section: '' for section in SECTION_NAMES}\n"
        "    for index, (_, end_index, section) in enumerate(matches):\n"
        "        next_start = matches[index + 1][0] if index + 1 < len(matches) else len(text)\n"
        "        for heading_start in generic_heading_starts:\n"
        "            if heading_start > end_index:\n"
        "                next_start = min(next_start, heading_start)\n"
        "                break\n"
        "        content = text[end_index:next_start].strip()\n"
        "        structured[section] = _strip_trailing_separators(re.sub(r'^[-*\\s]+', '', content).strip())\n"
        "    return structured\n\n"
        "def _normalize_structured_payload(raw_text):\n"
        "    parsed = _from_json(raw_text)\n"
        "    compact_section_map = {_compact_key(section): section for section in SECTION_NAMES}\n"
        "    structured = {section: '' for section in SECTION_NAMES}\n"
        "    if isinstance(parsed, dict):\n"
        "        for key, value in parsed.items():\n"
        "            target = compact_section_map.get(_compact_key(str(key)))\n"
        "            if target is not None:\n"
        "                structured[target] = _normalize_value(value)\n"
        "        if any(_has_content(value) for value in structured.values()):\n"
        "            return structured\n"
        "    if isinstance(parsed, list):\n"
        "        structured[SECTION_NAMES[0]] = parsed\n"
        "        return structured\n"
        "    return _extract_sections(raw_text)\n\n"
        "def _is_migration_plan_mode():\n"
        "    return set(MIGRATION_PLAN_SECTIONS).issubset({str(item).strip() for item in SECTION_NAMES})\n\n"
        "def _normalize_dependency_target(raw_value):\n"
        "    text = _to_text(raw_value)\n"
        "    compact = re.sub(r'[^0-9a-zA-Z\\u4e00-\\u9fff]+', '', text).lower()\n"
        "    if not compact:\n"
        "        return ''\n"
        "    if '未提及' in text or '未说明' in text or '证据不足' in text or 'unknown' in compact:\n"
        "        return '文档未提及'\n"
        "    if '两者' in text or '二者' in text or ('dify' in compact and 'openclawgateway' in compact):\n"
        "        return '两者'\n"
        "    if 'openclawgateway' in compact or ('openclaw' in compact and 'gateway' in compact):\n"
        "        return 'OpenClaw gateway'\n"
        "    if 'dify' in compact:\n"
        "        return 'Dify'\n"
        "    return text.strip()\n\n"
        "BRACKETED_DEPENDENCY_RE = re.compile(r'[\\[\\(（【]\\s*依赖\\s*[:：]?\\s*([^\\]\\)）】\\n]+?)\\s*[\\]\\)）】]')\n"
        "PLAIN_DEPENDENCY_RE = re.compile(\n"
        "    r'(?<!\\[)依赖\\s*[:：]?\\s*(文档未提及|证据不足|两者|二者|Dify\\s*/\\s*OpenClaw gateway|OpenClaw gateway\\s*/\\s*Dify|Dify|OpenClaw gateway)',\n"
        "    re.IGNORECASE,\n"
        ")\n\n"
        "def _normalize_dependency_tags_in_text(text):\n"
        "    if not isinstance(text, str):\n"
        "        return _to_text(text)\n"
        "    normalized_text = text.strip()\n"
        "    if not normalized_text:\n"
        "        return ''\n"
        "    def _replace(match):\n"
        "        normalized = _normalize_dependency_target(match.group(1))\n"
        "        return f'[依赖:{normalized}]' if normalized else match.group(0)\n"
        "    normalized_text = BRACKETED_DEPENDENCY_RE.sub(_replace, normalized_text)\n"
        "    return PLAIN_DEPENDENCY_RE.sub(_replace, normalized_text)\n\n"
        "def _normalize_migration_content(value):\n"
        "    if isinstance(value, dict):\n"
        "        return {key: _normalize_migration_content(item) for key, item in value.items()}\n"
        "    if isinstance(value, list):\n"
        "        return [_normalize_migration_content(item) for item in value]\n"
        "    if isinstance(value, str):\n"
        "        return _normalize_dependency_tags_in_text(value)\n"
        "    return value\n\n"
        "def _has_content(value):\n"
        "    if value is None:\n"
        "        return False\n"
        "    if isinstance(value, str):\n"
        "        return bool(value.strip())\n"
        "    if isinstance(value, dict):\n"
        "        return any(_has_content(item) for item in value.values())\n"
        "    if isinstance(value, list):\n"
        "        return any(_has_content(item) for item in value)\n"
        "    return bool(str(value).strip())\n\n"
        "def _inline_mapping(value):\n"
        "    parts = []\n"
        "    for key, item in value.items():\n"
        "        if isinstance(item, (dict, list)) or not _has_content(item):\n"
        "            continue\n"
        "        parts.append(f'{key}：{_to_text(item)}')\n"
        "    return '；'.join(parts)\n\n"
        "def _render_lines(value, level=0):\n"
        "    indent = '  ' * level\n"
        "    if isinstance(value, dict):\n"
        "        if not _has_content(value):\n"
        "            return [indent + '未说明']\n"
        "        scalar_items = {\n"
        "            key: item\n"
        "            for key, item in value.items()\n"
        "            if not isinstance(item, (dict, list)) and _has_content(item)\n"
        "        }\n"
        "        compound_items = [\n"
        "            (key, item)\n"
        "            for key, item in value.items()\n"
        "            if isinstance(item, (dict, list)) and _has_content(item)\n"
        "        ]\n"
        "        if scalar_items and not compound_items:\n"
        "            return [indent + _inline_mapping(scalar_items)]\n"
        "        lines = []\n"
        "        for key, item in value.items():\n"
        "            if not _has_content(item):\n"
        "                continue\n"
        "            if isinstance(item, (dict, list)):\n"
        "                lines.append(f'{indent}{key}：')\n"
        "                lines.extend(_render_lines(item, level + 1))\n"
        "            else:\n"
        "                lines.append(f'{indent}{key}：{_to_text(item)}')\n"
        "        return lines or [indent + '未说明']\n"
        "    if isinstance(value, list):\n"
        "        if not _has_content(value):\n"
        "            return [indent + '未说明']\n"
        "        lines = []\n"
        "        for item in value:\n"
        "            if not _has_content(item):\n"
        "                continue\n"
        "            bullet_prefix = indent + '- '\n"
        "            if isinstance(item, dict):\n"
        "                inline = _inline_mapping(item)\n"
        "                compound_items = [\n"
        "                    (key, nested)\n"
        "                    for key, nested in item.items()\n"
        "                    if isinstance(nested, (dict, list)) and _has_content(nested)\n"
        "                ]\n"
        "                if inline:\n"
        "                    lines.append(bullet_prefix + inline)\n"
        "                elif compound_items:\n"
        "                    lines.append((indent + '-') if level else '-')\n"
        "                else:\n"
        "                    lines.append(bullet_prefix + '未说明')\n"
        "                for key, nested in compound_items:\n"
        "                    lines.append(f'{indent}  {key}：')\n"
        "                    lines.extend(_render_lines(nested, level + 2))\n"
        "                continue\n"
        "            if isinstance(item, list):\n"
        "                lines.append((indent + '-') if level else '-')\n"
        "                lines.extend(_render_lines(item, level + 1))\n"
        "                continue\n"
        "            lines.append(bullet_prefix + _to_text(item))\n"
        "        return lines or [indent + '未说明']\n"
        "    text = _to_text(value)\n"
        "    return [indent + (text or '未说明')]\n\n"
        "def _render_content(value):\n"
        "    return '\\n'.join(_render_lines(value))\n\n"
        "def _render_text(structured):\n"
        "    blocks = []\n"
        "    for section in SECTION_NAMES:\n"
        "        value = structured.get(section)\n"
        "        content = _render_content(value)\n"
        "        blocks.append(f'**{section}**\\n{content}')\n"
        "    return '\\n\\n'.join(blocks)\n\n"
        "def main(raw_answer: str) -> dict:\n"
        "    raw_text = _to_text(raw_answer)\n"
        "    structured = _normalize_structured_payload(raw_text)\n"
        "    if _is_migration_plan_mode():\n"
        "        structured = _normalize_migration_content(structured)\n"
        "    missing_sections = [section for section, value in structured.items() if not _has_content(value)]\n"
        "    payload = dict(structured)\n"
        "    payload['_meta'] = {\n"
        "        'packaged': True,\n"
        "        'section_names': SECTION_NAMES,\n"
        "        'missing_sections': missing_sections,\n"
        "        'raw_answer': raw_text,\n"
        "    }\n"
        "    return {\n"
        "        'text': _render_text(structured),\n"
        "        'structured_output': payload,\n"
        "    }\n"
    )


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
        "position": {"x": position_x, "y": position_y},
        "positionAbsolute": {"x": position_x, "y": position_y},
        "sourcePosition": "right",
        "targetPosition": "left",
        "type": "custom",
        "width": 244,
        "height": 90,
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
            "isInIteration": False,
            "isInLoop": False,
        },
        "zIndex": 0,
    }


def _shift_end_node(node: dict[str, Any], *, minimum_x: int) -> None:
    position = node.get("position")
    if isinstance(position, dict) and isinstance(position.get("x"), (int, float)) and position["x"] < minimum_x:
        position["x"] = minimum_x
    position_absolute = node.get("positionAbsolute")
    if (
        isinstance(position_absolute, dict)
        and isinstance(position_absolute.get("x"), (int, float))
        and position_absolute["x"] < minimum_x
    ):
        position_absolute["x"] = minimum_x
