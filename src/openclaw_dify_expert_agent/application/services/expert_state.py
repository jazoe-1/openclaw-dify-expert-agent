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

    def list_workflow_artifacts(self) -> list[WorkflowArtifactRecord]:
        return self._store.load_workflow_artifacts()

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

    def export_bundle(self, target_path: Path) -> Path:
        return self._store.export_bundle(
            target_path=target_path,
            memory=self._store.load_exploration_memory(),
            workflow_artifacts=self._store.load_workflow_artifacts(),
        )

    def import_bundle(self, bundle_path: Path) -> tuple[Path | None, Path]:
        return self._store.import_bundle(bundle_path)
