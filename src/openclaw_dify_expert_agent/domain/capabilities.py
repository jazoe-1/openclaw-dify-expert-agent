from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class ToolCapability:
    kind: str
    provider_id: str
    provider_type: str
    provider_name: str
    tool_name: str
    tool_label: str = ""
    description: str = ""
    parameter_names: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    custom: bool = False
    third_party: bool = False

    def to_mapping(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "provider_id": self.provider_id,
            "provider_type": self.provider_type,
            "provider_name": self.provider_name,
            "tool_name": self.tool_name,
            "tool_label": self.tool_label,
            "description": self.description,
            "parameter_names": self.parameter_names,
            "tags": self.tags,
            "custom": self.custom,
            "third_party": self.third_party,
        }

    @classmethod
    def from_mapping(cls, payload: dict[str, Any]) -> "ToolCapability":
        return cls(
            kind=str(payload.get("kind") or "").strip(),
            provider_id=str(payload.get("provider_id") or "").strip(),
            provider_type=str(payload.get("provider_type") or "").strip(),
            provider_name=str(payload.get("provider_name") or "").strip(),
            tool_name=str(payload.get("tool_name") or "").strip(),
            tool_label=str(payload.get("tool_label") or "").strip(),
            description=str(payload.get("description") or "").strip(),
            parameter_names=[
                str(item).strip()
                for item in payload.get("parameter_names") or []
                if str(item).strip()
            ],
            tags=[str(item).strip() for item in payload.get("tags") or [] if str(item).strip()],
            custom=bool(payload.get("custom", False)),
            third_party=bool(payload.get("third_party", False)),
        )


@dataclass(slots=True)
class DatasetCapability:
    dataset_id: str
    dataset_name: str
    document_count: int | None = None
    indexing_status: str | None = None
    provider: str | None = None
    tags: list[str] = field(default_factory=list)

    def to_mapping(self) -> dict[str, Any]:
        return {
            "dataset_id": self.dataset_id,
            "dataset_name": self.dataset_name,
            "document_count": self.document_count,
            "indexing_status": self.indexing_status,
            "provider": self.provider,
            "tags": self.tags,
        }

    @classmethod
    def from_mapping(cls, payload: dict[str, Any]) -> "DatasetCapability":
        document_count = payload.get("document_count")
        try:
            normalized_count = int(document_count) if document_count is not None else None
        except (TypeError, ValueError):
            normalized_count = None
        return cls(
            dataset_id=str(payload.get("dataset_id") or "").strip(),
            dataset_name=str(payload.get("dataset_name") or "").strip(),
            document_count=normalized_count,
            indexing_status=(str(payload.get("indexing_status") or "").strip() or None),
            provider=(str(payload.get("provider") or "").strip() or None),
            tags=[str(item).strip() for item in payload.get("tags") or [] if str(item).strip()],
        )


@dataclass(slots=True)
class DatasourcePluginCapability:
    plugin_id: str
    name: str
    description: str = ""
    supported_file_kinds: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)

    def to_mapping(self) -> dict[str, Any]:
        return {
            "plugin_id": self.plugin_id,
            "name": self.name,
            "description": self.description,
            "supported_file_kinds": self.supported_file_kinds,
            "tags": self.tags,
        }

    @classmethod
    def from_mapping(cls, payload: dict[str, Any]) -> "DatasourcePluginCapability":
        return cls(
            plugin_id=str(payload.get("plugin_id") or "").strip(),
            name=str(payload.get("name") or "").strip(),
            description=str(payload.get("description") or "").strip(),
            supported_file_kinds=[
                str(item).strip()
                for item in payload.get("supported_file_kinds") or []
                if str(item).strip()
            ],
            tags=[str(item).strip() for item in payload.get("tags") or [] if str(item).strip()],
        )


@dataclass(slots=True)
class WorkflowFragmentCapability:
    fragment_id: str
    title: str
    summary: str
    required_block_types: list[str] = field(default_factory=list)
    required_capabilities: list[str] = field(default_factory=list)
    supported_objective_types: list[str] = field(default_factory=list)
    supported_file_kinds: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)

    def to_mapping(self) -> dict[str, Any]:
        return {
            "fragment_id": self.fragment_id,
            "title": self.title,
            "summary": self.summary,
            "required_block_types": self.required_block_types,
            "required_capabilities": self.required_capabilities,
            "supported_objective_types": self.supported_objective_types,
            "supported_file_kinds": self.supported_file_kinds,
            "tags": self.tags,
        }

    @classmethod
    def from_mapping(cls, payload: dict[str, Any]) -> "WorkflowFragmentCapability":
        return cls(
            fragment_id=str(payload.get("fragment_id") or "").strip(),
            title=str(payload.get("title") or "").strip(),
            summary=str(payload.get("summary") or "").strip(),
            required_block_types=[
                str(item).strip()
                for item in payload.get("required_block_types") or []
                if str(item).strip()
            ],
            required_capabilities=[
                str(item).strip()
                for item in payload.get("required_capabilities") or []
                if str(item).strip()
            ],
            supported_objective_types=[
                str(item).strip()
                for item in payload.get("supported_objective_types") or []
                if str(item).strip()
            ],
            supported_file_kinds=[
                str(item).strip()
                for item in payload.get("supported_file_kinds") or []
                if str(item).strip()
            ],
            tags=[str(item).strip() for item in payload.get("tags") or [] if str(item).strip()],
        )


@dataclass(slots=True)
class DifyCapabilitySurface:
    tool_capabilities: list[ToolCapability] = field(default_factory=list)
    datasets: list[DatasetCapability] = field(default_factory=list)
    datasource_plugins: list[DatasourcePluginCapability] = field(default_factory=list)
    workflow_fragments: list[WorkflowFragmentCapability] = field(default_factory=list)
    block_types: list[str] = field(default_factory=list)
    supported_file_kinds: list[str] = field(default_factory=list)
    summary: str = ""

    def to_mapping(self) -> dict[str, Any]:
        return {
            "tool_capabilities": [item.to_mapping() for item in self.tool_capabilities],
            "datasets": [item.to_mapping() for item in self.datasets],
            "datasource_plugins": [item.to_mapping() for item in self.datasource_plugins],
            "workflow_fragments": [item.to_mapping() for item in self.workflow_fragments],
            "block_types": self.block_types,
            "supported_file_kinds": self.supported_file_kinds,
            "summary": self.summary,
        }

    @classmethod
    def from_mapping(cls, payload: dict[str, Any] | None) -> "DifyCapabilitySurface":
        if not isinstance(payload, dict):
            return cls()
        return cls(
            tool_capabilities=[
                ToolCapability.from_mapping(item)
                for item in payload.get("tool_capabilities") or []
                if isinstance(item, dict)
            ],
            datasets=[
                DatasetCapability.from_mapping(item)
                for item in payload.get("datasets") or []
                if isinstance(item, dict)
            ],
            datasource_plugins=[
                DatasourcePluginCapability.from_mapping(item)
                for item in payload.get("datasource_plugins") or []
                if isinstance(item, dict)
            ],
            workflow_fragments=[
                WorkflowFragmentCapability.from_mapping(item)
                for item in payload.get("workflow_fragments") or []
                if isinstance(item, dict)
            ],
            block_types=[str(item).strip() for item in payload.get("block_types") or [] if str(item).strip()],
            supported_file_kinds=[
                str(item).strip()
                for item in payload.get("supported_file_kinds") or []
                if str(item).strip()
            ],
            summary=str(payload.get("summary") or "").strip(),
        )
