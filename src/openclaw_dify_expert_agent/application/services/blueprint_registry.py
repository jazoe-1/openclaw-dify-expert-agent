from __future__ import annotations

import json
from pathlib import Path

from openclaw_dify_expert_agent.domain.expert import CapabilityBlueprint


class BlueprintRegistryService:
    def __init__(self, blueprint_file: Path) -> None:
        self._blueprint_file = blueprint_file

    def list_blueprints(self) -> list[CapabilityBlueprint]:
        payload = json.loads(self._blueprint_file.read_text(encoding="utf-8"))
        if not isinstance(payload, list):
            raise ValueError("Blueprint registry file must be a JSON array.")
        blueprints = [
            CapabilityBlueprint.from_mapping(item)
            for item in payload
            if isinstance(item, dict)
        ]
        return [item for item in blueprints if item.blueprint_id and item.build_strategy]
