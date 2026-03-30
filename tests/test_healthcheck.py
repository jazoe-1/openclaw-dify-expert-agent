from openclaw_dify_expert_agent.application.services.healthcheck import HealthcheckService
from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus


class FakeOpenClaw:
    def probe_repo(self) -> ProbeResult:
        return ProbeResult(name="openclaw.runtime", status=ProbeStatus.OK, detail="repo ok")

    def probe_workspace(self) -> ProbeResult:
        return ProbeResult(name="openclaw.workspace", status=ProbeStatus.OK, detail="workspace ok")

    def probe_gateway(self) -> ProbeResult:
        return ProbeResult(name="openclaw.gateway", status=ProbeStatus.OK, detail="gateway ok")


class FakeDify:
    def probe_public_surface(self) -> ProbeResult:
        return ProbeResult(name="dify.public_surface", status=ProbeStatus.OK, detail="surface ok")

    def login(self) -> ProbeResult:
        return ProbeResult(name="dify.login", status=ProbeStatus.OK, detail="login ok")

    def list_apps(self) -> tuple[ProbeResult, list[dict[str, object]]]:
        return ProbeResult(name="dify.apps", status=ProbeStatus.OK, detail="apps ok"), [{"id": "app-1"}]

    def list_datasets(self) -> tuple[ProbeResult, list[dict[str, object]]]:
        return ProbeResult(name="dify.datasets", status=ProbeStatus.OK, detail="datasets ok"), [{"id": "dataset-1"}]


class FakeRuntimeSmoke:
    def run(self) -> list[ProbeResult]:
        return [
            ProbeResult(
                name="dify.workflow_runtime_host",
                status=ProbeStatus.OK,
                detail="runtime host ok",
            )
        ]


def test_healthcheck_appends_runtime_smoke_probes() -> None:
    report = HealthcheckService(
        FakeOpenClaw(),
        FakeDify(),
        runtime_smoke=FakeRuntimeSmoke(),
    ).run()

    names = [probe.name for probe in report.probes]
    assert names == [
        "openclaw.runtime",
        "openclaw.workspace",
        "openclaw.gateway",
        "dify.public_surface",
        "dify.login",
        "dify.apps",
        "dify.datasets",
        "dify.workflow_runtime_host",
    ]
    assert report.probes[5].metadata["count"] == 1
    assert report.probes[6].metadata["count"] == 1
