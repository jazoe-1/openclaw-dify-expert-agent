from __future__ import annotations

import re
from typing import Any

from openclaw_dify_expert_agent.application.services.workflow_fragment_catalog import (
    WorkflowFragmentCatalogService,
)
from openclaw_dify_expert_agent.domain.capabilities import (
    DatasetCapability,
    DatasourcePluginCapability,
    DifyCapabilitySurface,
    ToolCapability,
)
from openclaw_dify_expert_agent.domain.runtime_inputs import (
    FILE_KIND_AUDIO,
    FILE_KIND_DOCUMENT,
    FILE_KIND_IMAGE,
    FILE_KIND_SPREADSHEET,
    FILE_KIND_TEXT,
)


class DifyCapabilitySurfaceService:
    TOKEN_RE = re.compile(r"[\u4e00-\u9fff]{2,12}|[a-zA-Z][a-zA-Z0-9_-]{1,}")
    FILE_KIND_HINTS = {
        FILE_KIND_IMAGE: ("ocr", "image", "vision", "图像", "图片", "截图"),
        FILE_KIND_AUDIO: ("asr", "audio", "speech", "语音", "音频"),
        FILE_KIND_TEXT: ("tts", "rewrite", "summary", "text", "文本", "改写"),
        FILE_KIND_DOCUMENT: ("document", "pdf", "doc", "文档", "合同", "报告"),
        FILE_KIND_SPREADSHEET: ("table", "excel", "spreadsheet", "csv", "表格", "表单"),
    }

    def __init__(self, fragments: WorkflowFragmentCatalogService | None = None) -> None:
        self._fragments = fragments or WorkflowFragmentCatalogService()

    def build(
        self,
        *,
        tools_by_kind: dict[str, list[dict[str, Any]]],
        datasource_plugins: list[dict[str, Any]],
        datasets: list[dict[str, Any]],
        block_types: list[str],
    ) -> DifyCapabilitySurface:
        tool_capabilities: list[ToolCapability] = []
        for kind, providers in tools_by_kind.items():
            tool_capabilities.extend(self._extract_tools(kind=kind, providers=providers))

        dataset_capabilities = [self._dataset_capability(item) for item in datasets if isinstance(item, dict)]
        plugin_capabilities = [
            self._datasource_plugin_capability(item)
            for item in datasource_plugins
            if isinstance(item, dict)
        ]
        fragments = self._fragments.list_fragments(block_types=block_types)
        supported_file_kinds = self._supported_file_kinds(
            tool_capabilities=tool_capabilities,
            datasource_plugins=plugin_capabilities,
            fragments=fragments,
        )

        surface = DifyCapabilitySurface(
            tool_capabilities=tool_capabilities,
            datasets=dataset_capabilities,
            datasource_plugins=plugin_capabilities,
            workflow_fragments=fragments,
            block_types=[str(item).strip() for item in block_types if str(item).strip()],
            supported_file_kinds=supported_file_kinds,
        )
        surface.summary = self._summary(surface)
        return surface

    @staticmethod
    def from_memory(memory) -> DifyCapabilitySurface:
        return DifyCapabilitySurface.from_mapping(getattr(memory, "capability_surface", None))

    def to_prompt_context(
        self,
        surface: DifyCapabilitySurface,
        *,
        max_tools: int = 12,
        max_datasets: int = 10,
        max_fragments: int = 8,
    ) -> dict[str, Any]:
        tool_kind_counts = self._tool_kind_counts(surface)
        tool_highlights = [
            {
                "kind": item.kind,
                "provider_id": item.provider_id,
                "tool_name": item.tool_name,
                "parameter_names": item.parameter_names[:6],
                "custom": item.custom,
                "third_party": item.third_party,
            }
            for item in sorted(
                surface.tool_capabilities,
                key=lambda item: (item.kind, item.provider_id, item.tool_name),
            )[:max_tools]
        ]
        dataset_highlights = [
            {
                "dataset_id": item.dataset_id,
                "dataset_name": item.dataset_name,
                "document_count": item.document_count,
            }
            for item in sorted(
                surface.datasets,
                key=lambda item: (
                    -(item.document_count or 0),
                    item.dataset_name,
                    item.dataset_id,
                ),
            )[:max_datasets]
        ]
        datasource_plugins = [
            {
                "plugin_id": item.plugin_id,
                "supported_file_kinds": item.supported_file_kinds,
            }
            for item in surface.datasource_plugins
        ]
        workflow_fragments = [
            {
                "fragment_id": item.fragment_id,
                "required_capabilities": item.required_capabilities,
                "supported_file_kinds": item.supported_file_kinds,
                "supported_objective_types": item.supported_objective_types,
            }
            for item in surface.workflow_fragments[:max_fragments]
        ]
        return {
            "summary": surface.summary,
            "tool_count": len(surface.tool_capabilities),
            "tool_kind_counts": tool_kind_counts,
            "tool_highlights": tool_highlights,
            "remaining_tool_count": max(0, len(surface.tool_capabilities) - len(tool_highlights)),
            "dataset_count": len(surface.datasets),
            "dataset_highlights": dataset_highlights,
            "remaining_dataset_count": max(0, len(surface.datasets) - len(dataset_highlights)),
            "datasource_plugins": datasource_plugins,
            "workflow_fragments": workflow_fragments,
            "remaining_fragment_count": max(0, len(surface.workflow_fragments) - len(workflow_fragments)),
            "block_types": surface.block_types,
            "supported_file_kinds": surface.supported_file_kinds,
        }

    def _extract_tools(self, *, kind: str, providers: list[dict[str, Any]]) -> list[ToolCapability]:
        items: list[ToolCapability] = []
        for provider in providers:
            if not isinstance(provider, dict):
                continue
            provider_id = self._text(
                provider.get("id"),
                provider.get("provider"),
                provider.get("name"),
                fallback=kind,
            )
            provider_name = self._text(
                provider.get("label"),
                provider.get("name"),
                provider.get("id"),
                fallback=provider_id,
            )
            provider_type = self._text(provider.get("type"), fallback=kind)
            tools = provider.get("tools")
            if not isinstance(tools, list) or not tools:
                tools = [provider]
            for tool in tools:
                if not isinstance(tool, dict):
                    continue
                tool_name = self._text(tool.get("name"), tool.get("tool_name"), fallback=provider_id)
                if not tool_name:
                    continue
                tool_label = self._text(tool.get("label"), tool.get("title"), fallback=tool_name)
                description = self._text(tool.get("description"), provider.get("description"))
                parameter_names = self._parameter_names(tool)
                items.append(
                    ToolCapability(
                        kind=kind,
                        provider_id=provider_id,
                        provider_type=provider_type,
                        provider_name=provider_name,
                        tool_name=tool_name,
                        tool_label=tool_label,
                        description=description,
                        parameter_names=parameter_names,
                        tags=self._tags(
                            kind,
                            provider_id,
                            provider_name,
                            tool_name,
                            tool_label,
                            description,
                            parameter_names,
                        ),
                        custom=kind in {"api", "workflow", "mcp"},
                        third_party=kind in {"api", "mcp"},
                    )
                )
        return items

    def _dataset_capability(self, payload: dict[str, Any]) -> DatasetCapability:
        document_count = payload.get("document_count") or payload.get("documents_count") or payload.get("doc_count")
        try:
            normalized_count = int(document_count) if document_count is not None else None
        except (TypeError, ValueError):
            normalized_count = None
        dataset_name = self._text(payload.get("name"), payload.get("dataset_name"), fallback="")
        return DatasetCapability(
            dataset_id=self._text(payload.get("id"), fallback=""),
            dataset_name=dataset_name,
            document_count=normalized_count,
            indexing_status=self._text(payload.get("indexing_status")) or None,
            provider=self._text(payload.get("provider"), payload.get("data_source_type")) or None,
            tags=self._tags("dataset", self._text(payload.get("id")), dataset_name, self._text(payload.get("description"))),
        )

    def _datasource_plugin_capability(self, payload: dict[str, Any]) -> DatasourcePluginCapability:
        name = self._text(payload.get("name"), payload.get("label"), fallback="")
        description = self._text(payload.get("description"))
        tags = self._tags("datasource", self._text(payload.get("id")), name, description)
        return DatasourcePluginCapability(
            plugin_id=self._text(payload.get("id"), payload.get("plugin_id"), fallback=name),
            name=name,
            description=description,
            supported_file_kinds=self._hinted_file_kinds(" ".join(tags)),
            tags=tags,
        )

    def _supported_file_kinds(self, *, tool_capabilities, datasource_plugins, fragments) -> list[str]:
        kinds: set[str] = set()
        for item in tool_capabilities:
            kinds.update(self._hinted_file_kinds(" ".join([item.tool_name, item.tool_label, item.description, *item.tags])))
        for item in datasource_plugins:
            kinds.update(item.supported_file_kinds)
        for item in fragments:
            kinds.update(item.supported_file_kinds)
        return sorted(kinds)

    def _hinted_file_kinds(self, text: str) -> list[str]:
        lowered = text.lower()
        return sorted(
            {
                file_kind
                for file_kind, markers in self.FILE_KIND_HINTS.items()
                if any(marker.lower() in lowered for marker in markers)
            }
        )

    @staticmethod
    def _tool_kind_counts(surface: DifyCapabilitySurface) -> dict[str, int]:
        counts: dict[str, int] = {}
        for item in surface.tool_capabilities:
            counts[item.kind] = counts.get(item.kind, 0) + 1
        return counts

    def _summary(self, surface: DifyCapabilitySurface) -> str:
        tool_kind_counts = self._tool_kind_counts(surface)
        tool_summary = ",".join(f"{kind}:{count}" for kind, count in sorted(tool_kind_counts.items())) or "none"
        notable_tools = "、".join(item.tool_label or item.tool_name for item in surface.tool_capabilities[:5]) or "无"
        file_kinds = ",".join(surface.supported_file_kinds) or "none"
        return (
            f"工具{len(surface.tool_capabilities)}个[{tool_summary}]；"
            f"知识库{len(surface.datasets)}个；"
            f"数据源插件{len(surface.datasource_plugins)}个；"
            f"工作流片段{len(surface.workflow_fragments)}个；"
            f"可处理文件={file_kinds}；"
            f"代表工具={notable_tools}"
        )

    def _parameter_names(self, tool: dict[str, Any]) -> list[str]:
        candidates = (
            tool.get("parameters"),
            tool.get("parameter_schema"),
            tool.get("schema"),
            tool.get("inputs"),
            tool.get("tool_parameters"),
        )
        names: list[str] = []
        for candidate in candidates:
            if isinstance(candidate, dict):
                for key in candidate:
                    normalized = str(key).strip()
                    if normalized and normalized not in names:
                        names.append(normalized)
            elif isinstance(candidate, list):
                for item in candidate:
                    if not isinstance(item, dict):
                        continue
                    normalized = self._text(item.get("name"), item.get("parameter"), fallback="")
                    if normalized and normalized not in names:
                        names.append(normalized)
        return names

    def _tags(self, *values: Any) -> list[str]:
        tags: list[str] = []
        for value in values:
            if value is None:
                continue
            if isinstance(value, list):
                for item in value:
                    if isinstance(item, str) and item.strip():
                        tags.extend(self._tags(item))
                continue
            for match in self.TOKEN_RE.findall(str(value)):
                normalized = match.strip().lower()
                if len(normalized) < 2:
                    continue
                if normalized not in tags:
                    tags.append(normalized)
        return tags

    @staticmethod
    def _text(*values: Any, fallback: str = "") -> str:
        for value in values:
            if isinstance(value, str) and value.strip():
                return value.strip()
        return fallback.strip()
