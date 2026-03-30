from __future__ import annotations

import json
from typing import Any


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
    sections = [str(item).strip() for item in response_sections if str(item).strip()]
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
            title="结构化打包",
            description="把最终答案整理成稳定 JSON 与结构化对象，便于复用和验收。",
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
    return (
        "import json\n"
        "import re\n\n"
        f"SECTION_NAMES = {sections_literal}\n\n"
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
        "def _compact_key(value):\n"
        "    return re.sub(r'[^0-9a-zA-Z\\u4e00-\\u9fff]+', '', value or '').lower()\n\n"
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
        "def _section_pattern(section):\n"
        "    return re.compile(\n"
        "        r'(?im)^(?:[-*#>\\d\\.\\s]*)?(?:\\*\\*)?'\n"
        "        + re.escape(section)\n"
        "        + r'(?:\\*\\*)?(?:\\s*[:：]\\s*|\\s*$)'\n"
        "    )\n\n"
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
        "        structured[section] = re.sub(r'^[-*\\s]+', '', content).strip()\n"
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
        "        if any(structured.values()):\n"
        "            return structured\n"
        "    if isinstance(parsed, list):\n"
        "        structured[SECTION_NAMES[0]] = parsed\n"
        "        return structured\n"
        "    return _extract_sections(raw_text)\n\n"
        "def _render_text(structured):\n"
        "    blocks = []\n"
        "    for section in SECTION_NAMES:\n"
        "        value = structured.get(section)\n"
        "        content = _to_text(value)\n"
        "        if not content:\n"
        "            content = '未说明'\n"
        "        blocks.append(f'**{section}**\\n{content}')\n"
        "    return '\\n\\n'.join(blocks)\n\n"
        "def main(raw_answer: str) -> dict:\n"
        "    raw_text = _to_text(raw_answer)\n"
        "    structured = _normalize_structured_payload(raw_text)\n"
        "    missing_sections = [section for section, value in structured.items() if not _to_text(value)]\n"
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
