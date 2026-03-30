from __future__ import annotations

from openclaw_dify_expert_agent.domain.models import HealthReport, ProbeResult
from openclaw_dify_expert_agent.domain.ports import DifyPort, OpenClawPort


class HealthcheckService:
    def __init__(
        self,
        openclaw: OpenClawPort,
        dify: DifyPort,
        *,
        runtime_smoke: object | None = None,
    ) -> None:
        self._openclaw = openclaw
        self._dify = dify
        self._runtime_smoke = runtime_smoke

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

        smoke_runner = getattr(self._runtime_smoke, "run", None)
        if callable(smoke_runner):
            smoke_probes = smoke_runner()
            if isinstance(smoke_probes, list):
                probes.extend(item for item in smoke_probes if isinstance(item, ProbeResult))

        return HealthReport(probes=probes)
