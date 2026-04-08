from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


MIGRATION_SEVERITY_ERROR = "error"
MIGRATION_SEVERITY_WARN = "warn"
MIGRATION_SEVERITY_INFO = "info"


@dataclass(slots=True)
class MigrationIssue:
    severity: str
    code: str
    message: str
    scope: str = "report"
    details: dict[str, Any] = field(default_factory=dict)

    def to_mapping(self) -> dict[str, Any]:
        return {
            "severity": self.severity,
            "code": self.code,
            "message": self.message,
            "scope": self.scope,
            "details": self.details,
        }


@dataclass(slots=True)
class ArtifactMigrationAudit:
    record_id: str
    app_id: str
    app_name: str
    blueprint_id: str
    scenario: str
    issues: list[MigrationIssue] = field(default_factory=list)
    remediation_steps: list[str] = field(default_factory=list)
    contained_by_quarantine: bool = False

    @property
    def ready(self) -> bool:
        return not any(item.severity == MIGRATION_SEVERITY_ERROR for item in self.issues)

    def to_mapping(self) -> dict[str, Any]:
        return {
            "record_id": self.record_id,
            "app_id": self.app_id,
            "app_name": self.app_name,
            "blueprint_id": self.blueprint_id,
            "scenario": self.scenario,
            "ready": self.ready,
            "contained_by_quarantine": self.contained_by_quarantine,
            "issues": [item.to_mapping() for item in self.issues],
            "remediation_steps": self.remediation_steps,
        }


@dataclass(slots=True)
class MigrationReadinessReport:
    generated_at: str
    source: str
    source_bundle_path: str | None = None
    current_dify_base_url: str = ""
    source_dify_base_url: str | None = None
    workflow_service_api_base_url: str = ""
    workflow_host_alias: str = ""
    install_manifest_path: str | None = None
    artifact_count: int = 0
    issues: list[MigrationIssue] = field(default_factory=list)
    artifacts: list[ArtifactMigrationAudit] = field(default_factory=list)
    recommended_actions: list[str] = field(default_factory=list)

    @property
    def ready(self) -> bool:
        if any(item.severity == MIGRATION_SEVERITY_ERROR for item in self.issues):
            return False
        return all(item.ready for item in self.artifacts)

    @property
    def reuse_routing_ready(self) -> bool:
        if any(item.severity == MIGRATION_SEVERITY_ERROR for item in self.issues):
            return False
        return all(item.ready or item.contained_by_quarantine for item in self.artifacts)

    @property
    def contained_artifact_count(self) -> int:
        return sum(1 for item in self.artifacts if item.contained_by_quarantine)

    @property
    def blocking_artifact_count(self) -> int:
        return sum(
            1
            for item in self.artifacts
            if not item.ready and not item.contained_by_quarantine
        )

    @property
    def severity_counts(self) -> dict[str, int]:
        counts = {
            MIGRATION_SEVERITY_ERROR: 0,
            MIGRATION_SEVERITY_WARN: 0,
            MIGRATION_SEVERITY_INFO: 0,
        }
        for item in self.issues:
            counts[item.severity] = counts.get(item.severity, 0) + 1
        for artifact in self.artifacts:
            for item in artifact.issues:
                counts[item.severity] = counts.get(item.severity, 0) + 1
        return counts

    def to_mapping(self) -> dict[str, Any]:
        return {
            "generated_at": self.generated_at,
            "source": self.source,
            "source_bundle_path": self.source_bundle_path,
            "current_dify_base_url": self.current_dify_base_url,
            "source_dify_base_url": self.source_dify_base_url,
            "workflow_service_api_base_url": self.workflow_service_api_base_url,
            "workflow_host_alias": self.workflow_host_alias,
            "install_manifest_path": self.install_manifest_path,
            "artifact_count": self.artifact_count,
            "ready": self.ready,
            "reuse_routing_ready": self.reuse_routing_ready,
            "contained_artifact_count": self.contained_artifact_count,
            "blocking_artifact_count": self.blocking_artifact_count,
            "severity_counts": self.severity_counts,
            "issues": [item.to_mapping() for item in self.issues],
            "artifacts": [item.to_mapping() for item in self.artifacts],
            "recommended_actions": self.recommended_actions,
        }
