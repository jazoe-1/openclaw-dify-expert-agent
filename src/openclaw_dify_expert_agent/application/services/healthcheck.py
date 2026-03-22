from __future__ import annotations

from openclaw_dify_expert_agent.domain.models import HealthReport, ProbeResult
from openclaw_dify_expert_agent.domain.ports import DifyPort, OpenClawPort


class HealthcheckService:
    def __init__(self, openclaw: OpenClawPort, dify: DifyPort) -> None:
        self._openclaw = openclaw
        self._dify = dify

    def run(self) -> HealthReport:
        probes: list[ProbeResult] = [
            self._openclaw.probe_repo(),
            self._openclaw.probe_workspace(),
            self._openclaw.probe_gateway(),
            self._dify.probe_public_surface(),
            self._dify.login(),
        ]

        apps_probe, apps = self._dify.list_apps()
        apps_probe.metadata["count"] = len(apps)
        probes.append(apps_probe)

        datasets_probe, datasets = self._dify.list_datasets()
        datasets_probe.metadata["count"] = len(datasets)
        probes.append(datasets_probe)

        return HealthReport(probes=probes)

