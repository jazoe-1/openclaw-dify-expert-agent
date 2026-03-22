from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from openclaw_dify_expert_agent.application.services.workflow_blocks import WorkflowBlockCatalogService
from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus


class WorkflowBlockSnapshotService:
    def __init__(self, blocks: WorkflowBlockCatalogService) -> None:
        self._blocks = blocks

    def snapshot(self, *, app_id: str, output_dir: Path) -> list[ProbeResult]:
        results: list[ProbeResult] = []
        output_dir.mkdir(parents=True, exist_ok=True)
        blocks_dir = output_dir / "blocks"
        blocks_dir.mkdir(parents=True, exist_ok=True)

        list_probe, block_types = self._blocks.list_block_types(app_id)
        results.append(list_probe)
        if list_probe.status == ProbeStatus.ERROR:
            return results

        failures: list[dict[str, Any]] = []
        success_count = 0

        index_payload: dict[str, Any] = {
            "app_id": app_id,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "catalog_source": list_probe.metadata.get("source"),
            "block_types": block_types,
        }

        for block_type in block_types:
            probe, payload = self._blocks.get_block_config(
                app_id=app_id,
                block_type=block_type,
            )
            results.append(probe)
            if probe.status == ProbeStatus.ERROR or payload is None:
                failures.append(
                    {
                        "block_type": block_type,
                        "detail": probe.detail,
                        "metadata": probe.metadata,
                    }
                )
                continue

            success_count += 1
            target = blocks_dir / f"{self._safe_filename(block_type)}.json"
            target.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )

        index_payload["success_count"] = success_count
        index_payload["failure_count"] = len(failures)
        (output_dir / "index.json").write_text(
            json.dumps(index_payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        (output_dir / "failures.json").write_text(
            json.dumps(failures, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

        results.append(
            ProbeResult(
                name="dify.block_snapshot",
                status=ProbeStatus.OK,
                detail=f"Workflow block snapshot written to {output_dir}",
                metadata={
                    "app_id": app_id,
                    "count": len(block_types),
                    "success_count": success_count,
                    "failure_count": len(failures),
                },
            )
        )
        return results

    @staticmethod
    def _safe_filename(block_type: str) -> str:
        return block_type.replace("/", "_").replace("\\", "_")
