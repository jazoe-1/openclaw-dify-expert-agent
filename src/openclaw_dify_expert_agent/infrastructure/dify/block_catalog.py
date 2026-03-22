from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path


# Frontend folder names and older labels do not always match the backend enum.
BLOCK_TYPE_ALIASES: dict[str, str] = {
    "data-source": "datasource",
    "http": "http-request",
    "knowledge-base": "knowledge-index",
}

UNSUPPORTED_BLOCK_TYPES: set[str] = {
    "data-source-empty",
    "datasource-empty",
}

# Portable fallback catalog seeded from Dify's built-in workflow node surface.
# It keeps discovery working when the backend list endpoint is empty or absent.
KNOWN_DIFY_WORKFLOW_BLOCK_TYPES: tuple[str, ...] = (
    "agent",
    "answer",
    "assigner",
    "variable-aggregator",
    "variable-assigner",
    "code",
    "datasource",
    "document-extractor",
    "end",
    "http-request",
    "if-else",
    "iteration",
    "iteration-start",
    "knowledge-index",
    "knowledge-retrieval",
    "list-operator",
    "llm",
    "loop",
    "loop-end",
    "loop-start",
    "parameter-extractor",
    "question-classifier",
    "start",
    "template-transform",
    "tool",
)


def normalize_block_types(values: Iterable[str]) -> list[str]:
    normalized: set[str] = set()
    for value in values:
        item = value.strip()
        if item:
            item = BLOCK_TYPE_ALIASES.get(item, item)
        if item and item not in UNSUPPORTED_BLOCK_TYPES:
            normalized.add(item)
    return sorted(normalized)


def load_block_catalog(
    *,
    catalog_path: Path | None = None,
    extra_block_types: Iterable[str] | None = None,
) -> list[str]:
    values = list(KNOWN_DIFY_WORKFLOW_BLOCK_TYPES)
    if catalog_path is not None:
        values.extend(_load_block_types_file(catalog_path))
    if extra_block_types is not None:
        values.extend(extra_block_types)
    return normalize_block_types(values)


def parse_extra_block_types(raw: str | None) -> list[str]:
    if raw is None:
        return []
    return normalize_block_types(raw.split(","))


def _load_block_types_file(path: Path) -> list[str]:
    payload = json.loads(path.read_text(encoding="utf-8"))

    if isinstance(payload, list):
        values = payload
    elif isinstance(payload, dict):
        values = payload.get("block_types")
    else:
        values = None

    if not isinstance(values, list):
        raise ValueError("Workflow block catalog file must be a JSON array or an object with block_types.")

    if not all(isinstance(item, str) for item in values):
        raise ValueError("Workflow block catalog file must only contain string block types.")

    return normalize_block_types(values)
