from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from openclaw_dify_expert_agent.application.services.expert_state import ExpertStateService


@dataclass(slots=True)
class ArtifactRegistryPruneReport:
    apply_requested: bool
    lifecycle_statuses: list[str]
    required_tags: list[str]
    matched_artifacts: list[dict[str, object]] = field(default_factory=list)
    removed_artifacts: list[dict[str, object]] = field(default_factory=list)
    backup_path: str | None = None
    artifact_path: str | None = None

    @property
    def matched_count(self) -> int:
        return len(self.matched_artifacts)

    @property
    def removed_count(self) -> int:
        return len(self.removed_artifacts)

    def to_mapping(self) -> dict[str, object]:
        return {
            "apply_requested": self.apply_requested,
            "lifecycle_statuses": self.lifecycle_statuses,
            "required_tags": self.required_tags,
            "matched_count": self.matched_count,
            "removed_count": self.removed_count,
            "backup_path": self.backup_path,
            "artifact_path": self.artifact_path,
            "matched_artifacts": self.matched_artifacts,
            "removed_artifacts": self.removed_artifacts,
        }


class ArtifactRegistryMaintenanceService:
    def __init__(self, *, state: ExpertStateService, backup_root: Path) -> None:
        self._state = state
        self._backup_root = backup_root

    def prune_quarantined_migration_drifts(
        self,
        *,
        apply: bool = False,
        backup_path: Path | None = None,
    ) -> ArtifactRegistryPruneReport:
        lifecycle_statuses = ["quarantined"]
        required_tags = ["migration-drift"]
        matched = self._state.list_workflow_artifacts(
            lifecycle_statuses=lifecycle_statuses,
            required_tags=required_tags,
        )
        report = ArtifactRegistryPruneReport(
            apply_requested=apply,
            lifecycle_statuses=lifecycle_statuses,
            required_tags=required_tags,
            matched_artifacts=[self._artifact_mapping(item) for item in matched],
        )
        if not apply or not matched:
            return report

        resolved_backup_path = backup_path or self._default_backup_path()
        report.backup_path = str(self._state.export_bundle(resolved_backup_path))
        removed, artifact_path = self._state.remove_filtered_workflow_artifacts(
            lifecycle_statuses=lifecycle_statuses,
            required_tags=required_tags,
        )
        report.removed_artifacts = [self._artifact_mapping(item) for item in removed]
        report.artifact_path = str(artifact_path)
        return report

    def _default_backup_path(self) -> Path:
        timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        return self._backup_root / f"migration-drift-artifacts-backup-{timestamp}.json"

    @staticmethod
    def _artifact_mapping(artifact) -> dict[str, object]:
        return {
            "record_id": artifact.record_id,
            "app_id": artifact.app_id,
            "app_name": artifact.app_name,
            "blueprint_id": artifact.blueprint_id,
            "scenario": artifact.scenario,
            "lifecycle_status": artifact.lifecycle_status,
            "lifecycle_reason": artifact.lifecycle_reason,
            "lifecycle_tags": list(artifact.lifecycle_tags),
        }
