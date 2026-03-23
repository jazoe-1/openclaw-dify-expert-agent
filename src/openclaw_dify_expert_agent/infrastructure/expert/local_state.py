from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from openclaw_dify_expert_agent.domain.expert import ExplorationMemory, WorkflowArtifactRecord


class LocalExpertStateStore:
    EXPLORATION_MEMORY_FILE = "exploration-memory.json"
    WORKFLOW_ARTIFACTS_FILE = "workflow-artifacts.json"

    def __init__(self, root_dir: Path) -> None:
        self._root_dir = root_dir

    @property
    def root_dir(self) -> Path:
        return self._root_dir

    @property
    def exploration_memory_path(self) -> Path:
        return self._root_dir / self.EXPLORATION_MEMORY_FILE

    @property
    def workflow_artifacts_path(self) -> Path:
        return self._root_dir / self.WORKFLOW_ARTIFACTS_FILE

    def load_exploration_memory(self) -> ExplorationMemory | None:
        payload = self._read_json(self.exploration_memory_path)
        if not isinstance(payload, dict):
            return None
        return ExplorationMemory.from_mapping(payload)

    def save_exploration_memory(self, memory: ExplorationMemory) -> Path:
        self._root_dir.mkdir(parents=True, exist_ok=True)
        self.exploration_memory_path.write_text(
            json.dumps(memory.to_mapping(), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return self.exploration_memory_path

    def load_workflow_artifacts(self) -> list[WorkflowArtifactRecord]:
        payload = self._read_json(self.workflow_artifacts_path)
        if not isinstance(payload, list):
            return []
        records: list[WorkflowArtifactRecord] = []
        for item in payload:
            if isinstance(item, dict):
                records.append(WorkflowArtifactRecord.from_mapping(item))
        return records

    def save_workflow_artifacts(self, records: list[WorkflowArtifactRecord]) -> Path:
        self._root_dir.mkdir(parents=True, exist_ok=True)
        self.workflow_artifacts_path.write_text(
            json.dumps([item.to_mapping() for item in records], ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return self.workflow_artifacts_path

    def export_bundle(
        self,
        *,
        target_path: Path,
        memory: ExplorationMemory | None = None,
        workflow_artifacts: list[WorkflowArtifactRecord] | None = None,
    ) -> Path:
        bundle = {
            "version": 1,
            "exploration_memory": None if memory is None else memory.to_mapping(),
            "workflow_artifacts": [item.to_mapping() for item in (workflow_artifacts or [])],
        }
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_text(
            json.dumps(bundle, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return target_path

    def import_bundle(self, bundle_path: Path) -> tuple[Path | None, Path]:
        payload = self._read_json(bundle_path)
        if not isinstance(payload, dict):
            raise ValueError("Expert state bundle must be a JSON object.")

        memory_path: Path | None = None
        memory_payload = payload.get("exploration_memory")
        if isinstance(memory_payload, dict):
            memory_path = self.save_exploration_memory(ExplorationMemory.from_mapping(memory_payload))

        artifacts_payload = payload.get("workflow_artifacts")
        if isinstance(artifacts_payload, list):
            artifacts = [
                WorkflowArtifactRecord.from_mapping(item)
                for item in artifacts_payload
                if isinstance(item, dict)
            ]
        else:
            artifacts = []
        artifacts_path = self.save_workflow_artifacts(artifacts)
        return memory_path, artifacts_path

    @staticmethod
    def _read_json(path: Path) -> Any:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8")
        return json.loads(raw)
