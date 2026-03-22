from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus
from openclaw_dify_expert_agent.infrastructure.dify.client import DifyClient
from openclaw_dify_expert_agent.infrastructure.dify.block_catalog import (
    KNOWN_DIFY_WORKFLOW_BLOCK_TYPES,
    normalize_block_types,
)


class WorkflowBlockCatalogService:
    def __init__(
        self,
        dify: DifyClient,
        fallback_block_types: Iterable[str] | None = None,
    ) -> None:
        self._dify = dify
        self._fallback_block_types = normalize_block_types(
            fallback_block_types or KNOWN_DIFY_WORKFLOW_BLOCK_TYPES
        )

    def list_block_types(self, app_id: str) -> tuple[ProbeResult, list[str]]:
        login_probe = self._dify.login()
        if login_probe.status == ProbeStatus.ERROR:
            raise RuntimeError(login_probe.detail)

        probe, payload = self._dify.list_default_workflow_block_configs(app_id)
        extracted = self._extract_block_types(payload or {})

        if extracted:
            block_types = normalize_block_types(extracted)
            probe.metadata["count"] = len(block_types)
            probe.metadata["source"] = "dify_api"
            return probe, block_types

        if not self._fallback_block_types:
            return probe, []

        detail = (
            f"{probe.detail} Falling back to the built-in workflow block catalog."
            if probe.detail
            else "Falling back to the built-in workflow block catalog."
        )
        fallback_probe = ProbeResult(
            name=probe.name,
            status=ProbeStatus.WARN,
            detail=detail,
            metadata={
                **probe.metadata,
                "count": len(self._fallback_block_types),
                "source": "fallback_catalog",
                "fallback_reason": "empty_api_payload"
                if probe.status != ProbeStatus.ERROR
                else "api_error",
            },
        )
        return fallback_probe, self._fallback_block_types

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
