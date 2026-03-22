from __future__ import annotations

from pathlib import Path

from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus
from openclaw_dify_expert_agent.domain.ports import OpenClawPort


class BootstrapService:
    def __init__(self, openclaw: OpenClawPort, project_root: Path) -> None:
        self._openclaw = openclaw
        self._project_root = project_root

    def ensure_runtime_dirs(self) -> list[ProbeResult]:
        results: list[ProbeResult] = []
        for relative in ("logs", "runtime"):
            path = self._project_root / relative
            path.mkdir(parents=True, exist_ok=True)
            results.append(
                ProbeResult(
                    name=f"project.{relative}",
                    status=ProbeStatus.OK,
                    detail=f"Directory ready: {path}",
                )
            )
        return results

    def bootstrap(self, install_skill: bool = False) -> list[ProbeResult]:
        results = self.ensure_runtime_dirs()
        if install_skill:
            results.append(self._openclaw.install_skill())
        return results

