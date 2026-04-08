from pathlib import Path

from openclaw_dify_expert_agent.application.services.expert_e2e_validation import (
    ExpertE2EValidationService,
)
from openclaw_dify_expert_agent.domain.expert import (
    ExpertExecutionTrace,
    ExpertTaskResult,
    TaskRouteDecision,
)
from openclaw_dify_expert_agent.domain.models import HealthReport, ProbeResult, ProbeStatus
from openclaw_dify_expert_agent.domain.quality import ExpertQualityEvaluation
from openclaw_dify_expert_agent.domain.workflow_spec import WorkflowSpecResult


class FakeHealthcheck:
    def __init__(self, report: HealthReport) -> None:
        self._report = report

    def run(self) -> HealthReport:
        return self._report


class FakeExecutor:
    def __init__(self, results: list[ExpertTaskResult]) -> None:
        self._results = list(results)
        self.requests = []

    def execute(self, request):
        self.requests.append(request)
        return self._results.pop(0)


def _result(*, action: str, blueprint_id: str, run_status: str = "succeeded", quality_gate_passed: bool = True):
    execution_mode = "build_from_blueprint" if action == "build_from_blueprint" else action
    return ExpertTaskResult(
        route=TaskRouteDecision(
            action=action,
            reason="ok",
            blueprint_id=blueprint_id,
            planning_source="openclaw",
        ),
        workflow_result=WorkflowSpecResult(
            app_id="app-1",
            app_name="app",
            mode="workflow",
            draft_hash="draft-1",
            workflow_run_id="run-1",
            run_status=run_status,
            run_outputs={"text": "ok"},
        ),
        execution_trace=ExpertExecutionTrace(
            execution_mode=execution_mode,
            initial_action=action,
            final_action=action,
            initial_blueprint_id=blueprint_id,
            final_blueprint_id=blueprint_id,
            blueprint_lineage=[blueprint_id],
            upgrade_applied=False,
            upgrade_step_count=0,
            upgrade_summary=f"No automatic blueprint upgrade applied; final blueprint remained {blueprint_id}.",
        ),
        run_status=run_status,
        run_outputs={"text": "ok"},
        evaluation=ExpertQualityEvaluation(
            score=0.91 if quality_gate_passed else 0.41,
            threshold=0.72,
            passed=quality_gate_passed,
            summary="ok" if quality_gate_passed else "failed",
        ),
        quality_gate_passed=quality_gate_passed,
    )


def test_e2e_validation_runs_recommended_scenarios_and_writes_report(tmp_path: Path) -> None:
    service = ExpertE2EValidationService(
        healthcheck=FakeHealthcheck(
            HealthReport(
                probes=[
                    ProbeResult(name="openclaw.runtime", status=ProbeStatus.OK, detail="ok"),
                    ProbeResult(name="dify.login", status=ProbeStatus.OK, detail="ok"),
                ]
            )
        ),
        executor=FakeExecutor(
            [
                _result(action="build_from_blueprint", blueprint_id="knowledge-native-zh"),
                _result(action="build_from_blueprint", blueprint_id="advanced-node-suite-zh"),
                _result(action="build_from_blueprint", blueprint_id="complex-capability-zh"),
            ]
        ),
        report_dir=tmp_path,
    )

    report, report_path = service.validate(
        app_name_prefix="OCDE E2E",
        sample_path=tmp_path / "sample.txt",
    )

    assert report.success is True
    assert report.scenario_ids == ["knowledge-chinese", "advanced-suite", "complex-capability"]
    assert len(report.results) == 3
    assert report_path.exists()


def test_e2e_validation_stops_after_health_errors(tmp_path: Path) -> None:
    executor = FakeExecutor([])
    service = ExpertE2EValidationService(
        healthcheck=FakeHealthcheck(
            HealthReport(
                probes=[
                    ProbeResult(name="openclaw.runtime", status=ProbeStatus.ERROR, detail="missing"),
                ]
            )
        ),
        executor=executor,
        report_dir=tmp_path,
    )

    report, report_path = service.validate(
        app_name_prefix="OCDE E2E",
        sample_path=tmp_path / "sample.txt",
    )

    assert report.success is False
    assert report.results == []
    assert executor.requests == []
    assert report_path.exists()


def test_e2e_validation_applies_scenario_request_overrides(tmp_path: Path) -> None:
    executor = FakeExecutor(
        [
            _result(action="build_from_blueprint", blueprint_id="long-text-analysis-zh"),
        ]
    )
    service = ExpertE2EValidationService(
        healthcheck=FakeHealthcheck(
            HealthReport(
                probes=[
                    ProbeResult(name="openclaw.runtime", status=ProbeStatus.OK, detail="ok"),
                    ProbeResult(name="dify.login", status=ProbeStatus.OK, detail="ok"),
                ]
            )
        ),
        executor=executor,
        report_dir=tmp_path,
    )

    report, _ = service.validate(
        app_name_prefix="OCDE E2E",
        sample_path=tmp_path / "sample.txt",
        scenario_ids=["long-text-analysis"],
    )

    assert report.success is True
    assert len(executor.requests) == 1
    request = executor.requests[0]
    assert request.sample_path is None
    assert request.dataset_id is None
    assert "Codename OCDE" in request.document_text
    assert report.results[0].final_blueprint_id == "long-text-analysis-zh"
