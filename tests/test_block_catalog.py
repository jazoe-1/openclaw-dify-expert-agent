from pathlib import Path

from openclaw_dify_expert_agent.infrastructure.dify.block_catalog import (
    KNOWN_DIFY_WORKFLOW_BLOCK_TYPES,
    load_block_catalog,
    normalize_block_types,
    parse_extra_block_types,
)


def test_load_block_catalog_merges_builtin_file_and_extra_types(tmp_path: Path) -> None:
    catalog_path = tmp_path / "workflow-blocks.json"
    catalog_path.write_text(
        '["llm", "custom-node", "knowledge-retrieval"]',
        encoding="utf-8",
    )

    block_types = load_block_catalog(
        catalog_path=catalog_path,
        extra_block_types=["extra-node", "llm"],
    )

    assert "llm" in block_types
    assert "custom-node" in block_types
    assert "extra-node" in block_types
    assert "knowledge-retrieval" in block_types
    assert len(block_types) >= len(KNOWN_DIFY_WORKFLOW_BLOCK_TYPES) + 2


def test_parse_extra_block_types_ignores_empty_entries() -> None:
    assert parse_extra_block_types(" llm, , tool ,custom ") == ["custom", "llm", "tool"]


def test_normalize_block_types_maps_frontend_aliases_to_backend_types() -> None:
    assert normalize_block_types(
        ["http", "knowledge-base", "data-source", "data-source-empty", "assigner"]
    ) == ["assigner", "datasource", "http-request", "knowledge-index"]
