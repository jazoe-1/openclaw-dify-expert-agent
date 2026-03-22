from __future__ import annotations

from typing import Any

from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus
from openclaw_dify_expert_agent.infrastructure.dify.client import DifyClient


class WorkflowBlockCatalogService:
    def __init__(self, dify: DifyClient) -> None:
        self._dify = dify

    def list_block_types(self, app_id: str) -> tuple[ProbeResult, list[str]]:
        login_probe = self._dify.login()
        if login_probe.status == ProbeStatus.ERROR:
            raise RuntimeError(login_probe.detail)

        probe, payload = self._dify.list_default_workflow_block_configs(app_id)
        if probe.status == ProbeStatus.ERROR or payload is None:
            return probe, []

        block_types = sorted(self._extract_block_types(payload))
        probe.metadata["count"] = len(block_types)
        return probe, block_types

    def get_block_config(
        self,
        *,
        app_id: str,
        block_type: str,
        filters: dict[str, Any] | None = None,
    ) -> tuple[ProbeResult, dict[str, Any] | None]:
        login_probe = self._dify.login()
        if login_probe.status == ProbeStatus.ERROR:
            raise RuntimeError(login_probe.detail)

        return self._dify.get_default_workflow_block_config(
            app_id=app_id,
            block_type=block_type,
            filters=filters,
        )

    @staticmethod
    def _extract_block_types(payload: dict[str, Any]) -> set[str]:
        block_types: set[str] = set()

        data = payload.get("data")
        if isinstance(data, list):
            for item in data:
                if isinstance(item, dict):
                    block_type = item.get("type") or item.get("block_type") or item.get("id")
                    if isinstance(block_type, str) and block_type.strip():
                        block_types.add(block_type)

        if isinstance(data, dict):
            for key in data:
                if isinstance(key, str) and key.strip():
                    block_types.add(key)

        for key in payload:
            if key == "data":
                continue
            if isinstance(key, str) and key.strip():
                block_types.add(key)

        return block_types
