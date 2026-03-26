from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from openclaw_dify_expert_agent.domain.observability import ObservabilityEvent


class ExecutionObservabilityService:
    def __init__(self, output_path: Path) -> None:
        self._output_path = output_path

    def record_event(self, *, event_type: str, payload: dict[str, Any]) -> Path:
        event = ObservabilityEvent(
            event_type=event_type,
            timestamp=datetime.now(UTC).isoformat(),
            payload=self._json_safe(payload),
        )
        self._output_path.parent.mkdir(parents=True, exist_ok=True)
        with self._output_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event.to_mapping(), ensure_ascii=False) + "\n")
        return self._output_path

    def try_record_event(self, *, event_type: str, payload: dict[str, Any]) -> Path | None:
        try:
            return self.record_event(event_type=event_type, payload=payload)
        except OSError:
            return None

    def _json_safe(self, value: Any) -> Any:
        if value is None or isinstance(value, (str, int, float, bool)):
            return value
        if isinstance(value, dict):
            return {str(key): self._json_safe(item) for key, item in value.items()}
        if isinstance(value, list):
            return [self._json_safe(item) for item in value]
        if hasattr(value, "to_mapping"):
            return self._json_safe(value.to_mapping())
        return str(value)
