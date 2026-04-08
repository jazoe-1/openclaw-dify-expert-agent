from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from openclaw_dify_expert_agent.domain.expert import ExplorationMemory, WorkflowArtifactRecord
from openclaw_dify_expert_agent.infrastructure.expert.local_state import LocalExpertStateStore


class ExpertStateService:
    def __init__(self, store: LocalExpertStateStore) -> None:
        self._store = store

    def load_exploration_memory(self) -> ExplorationMemory | None:
        return self._store.load_exploration_memory()

    def save_exploration_memory(self, memory: ExplorationMemory) -> Path:
        return self._store.save_exploration_memory(memory)

    def list_workflow_artifacts(
        self,
        *,
        lifecycle_statuses: list[str] | None = None,
        required_tags: list[str] | None = None,
    ) -> list[WorkflowArtifactRecord]:
        items = self._store.load_workflow_artifacts()
        return [
            item
            for item in items
            if self._matches_artifact_filters(
                item,
                lifecycle_statuses=lifecycle_statuses,
                required_tags=required_tags,
            )
        ]

    def upsert_workflow_artifact(self, record: WorkflowArtifactRecord) -> tuple[list[WorkflowArtifactRecord], Path]:
        items = self._store.load_workflow_artifacts()
        updated = False
        now = datetime.now(UTC).isoformat()
        record.updated_at = now
        if not record.created_at:
            record.created_at = now

        for index, item in enumerate(items):
            if item.record_id == record.record_id or item.app_id == record.app_id:
                record.created_at = item.created_at or record.created_at
                if record.reuse_count <= 0:
                    record.reuse_count = item.reuse_count
                if record.last_quality_score is None:
                    record.last_quality_score = item.last_quality_score
                if record.last_quality_gate_passed is None:
                    record.last_quality_gate_passed = item.last_quality_gate_passed
                if not record.last_quality_summary:
                    record.last_quality_summary = item.last_quality_summary
                if not record.last_quality_checked_at:
                    record.last_quality_checked_at = item.last_quality_checked_at
                items[index] = record
                updated = True
                break

        if not updated:
            items.append(record)
        path = self._store.save_workflow_artifacts(items)
        return items, path

    def increment_reuse(self, record_id: str) -> WorkflowArtifactRecord | None:
        items = self._store.load_workflow_artifacts()
        now = datetime.now(UTC).isoformat()
        for item in items:
            if item.record_id == record_id:
                item.reuse_count += 1
                item.updated_at = now
                self._store.save_workflow_artifacts(items)
                return item
        return None

    def remove_workflow_artifacts(
        self,
        *,
        app_ids: list[str] | None = None,
        name_prefixes: list[str] | None = None,
    ) -> tuple[list[WorkflowArtifactRecord], Path]:
        normalized_app_ids = {str(item).strip() for item in (app_ids or []) if str(item).strip()}
        normalized_prefixes = [str(item).strip() for item in (name_prefixes or []) if str(item).strip()]
        remaining: list[WorkflowArtifactRecord] = []
        removed: list[WorkflowArtifactRecord] = []

        for item in self._store.load_workflow_artifacts():
            matches_app_id = item.app_id in normalized_app_ids if normalized_app_ids else False
            matches_prefix = any(item.app_name.startswith(prefix) for prefix in normalized_prefixes)
            if matches_app_id or matches_prefix:
                removed.append(item)
                continue
            remaining.append(item)

        path = self._store.save_workflow_artifacts(remaining)
        return removed, path

    def remove_filtered_workflow_artifacts(
        self,
        *,
        lifecycle_statuses: list[str] | None = None,
        required_tags: list[str] | None = None,
    ) -> tuple[list[WorkflowArtifactRecord], Path]:
        remaining: list[WorkflowArtifactRecord] = []
        removed: list[WorkflowArtifactRecord] = []

        for item in self._store.load_workflow_artifacts():
            if self._matches_artifact_filters(
                item,
                lifecycle_statuses=lifecycle_statuses,
                required_tags=required_tags,
            ):
                removed.append(item)
                continue
            remaining.append(item)

        path = self._store.save_workflow_artifacts(remaining)
        return removed, path

    def export_bundle(self, target_path: Path) -> Path:
        return self._store.export_bundle(
            target_path=target_path,
            memory=self._store.load_exploration_memory(),
            workflow_artifacts=self._store.load_workflow_artifacts(),
        )

    def import_bundle(self, bundle_path: Path) -> tuple[Path | None, Path]:
        return self._store.import_bundle(bundle_path)

    @staticmethod
    def _matches_artifact_filters(
        artifact: WorkflowArtifactRecord,
        *,
        lifecycle_statuses: list[str] | None = None,
        required_tags: list[str] | None = None,
    ) -> bool:
        normalized_statuses = {
            str(item).strip().lower()
            for item in (lifecycle_statuses or [])
            if str(item).strip()
        }
        normalized_tags = {
            str(item).strip().lower()
            for item in (required_tags or [])
            if str(item).strip()
        }
        artifact_status = (artifact.lifecycle_status or "").strip().lower()
        artifact_tags = {
            str(item).strip().lower()
            for item in artifact.lifecycle_tags
            if str(item).strip()
        }
        if normalized_statuses and artifact_status not in normalized_statuses:
            return False
        if normalized_tags and not normalized_tags.issubset(artifact_tags):
            return False
        return True
