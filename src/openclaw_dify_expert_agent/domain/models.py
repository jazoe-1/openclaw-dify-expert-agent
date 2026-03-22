from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class ProbeStatus(str, Enum):
    OK = "ok"
    WARN = "warn"
    ERROR = "error"


@dataclass(slots=True)
class ProbeResult:
    name: str
    status: ProbeStatus
    detail: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class HealthReport:
    probes: list[ProbeResult]

    @property
    def has_errors(self) -> bool:
        return any(probe.status == ProbeStatus.ERROR for probe in self.probes)

