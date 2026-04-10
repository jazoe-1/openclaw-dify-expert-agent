from __future__ import annotations

import json
from pathlib import Path
import sys

import yaml

import typer

from openclaw_dify_expert_agent.application.services.blueprint_registry import (
    BlueprintRegistryService,
)
from openclaw_dify_expert_agent.application.services.blueprint_constraint_registry import (
    BlueprintConstraintRegistryService,
)
from openclaw_dify_expert_agent.application.services.bootstrap import BootstrapService
from openclaw_dify_expert_agent.application.services.advanced_node_validation import (
    AdvancedNodeValidationService,
)
from openclaw_dify_expert_agent.application.services.artifact_lifecycle_governor import (
    ArtifactLifecycleGovernorService,
)
from openclaw_dify_expert_agent.application.services.artifact_registry_maintenance import (
    ArtifactRegistryMaintenanceService,
)
from openclaw_dify_expert_agent.application.services.component_library import (
    ComponentLibraryService,
)
from openclaw_dify_expert_agent.application.services.execution_observability import (
    ExecutionObservabilityService,
)
from openclaw_dify_expert_agent.application.services.complex_capability_workflow import (
    ComplexCapabilityWorkflowService,
)
from openclaw_dify_expert_agent.application.services.expert_quality_evaluator import (
    ExpertQualityEvaluatorService,
)
from openclaw_dify_expert_agent.application.services.expert_e2e_validation import (
    ExpertE2EValidationService,
)
from openclaw_dify_expert_agent.application.services.dify_capability_surface import (
    DifyCapabilitySurfaceService,
)
from openclaw_dify_expert_agent.application.services.expert_state import ExpertStateService
from openclaw_dify_expert_agent.application.services.expert_task_executor import (
    ExpertTaskExecutorService,
)
from openclaw_dify_expert_agent.application.services.expert_workflow_tuner import (
    ExpertWorkflowTunerService,
)
from openclaw_dify_expert_agent.application.services.exploration_memory import (
    ExplorationMemoryService,
)
from openclaw_dify_expert_agent.application.services.healthcheck import HealthcheckService
from openclaw_dify_expert_agent.application.services.http_service_workflow import HttpServiceWorkflowService
from openclaw_dify_expert_agent.application.services.knowledge_validation import KnowledgeValidationService
from openclaw_dify_expert_agent.application.services.long_text_analysis_workflow import (
    LongTextAnalysisWorkflowService,
)
from openclaw_dify_expert_agent.application.services.minimal_workflow import MinimalWorkflowService
from openclaw_dify_expert_agent.application.services.migration_readiness import (
    MigrationReadinessService,
)
from openclaw_dify_expert_agent.application.services.openclaw_route_planner import (
    OpenClawRoutePlannerService,
)
from openclaw_dify_expert_agent.application.services.openclaw_tuning_advisor import (
    OpenClawTuningAdvisorService,
)
from openclaw_dify_expert_agent.application.services.openclaw_task_contract_analyzer import (
    OpenClawTaskContractAnalyzerService,
)
from openclaw_dify_expert_agent.application.services.published_workflow import (
    PublishedWorkflowService,
)
from openclaw_dify_expert_agent.application.services.runtime_file_ingestion import (
    RuntimeFileIngestionService,
)
from openclaw_dify_expert_agent.application.services.task_router import TaskRouterService
from openclaw_dify_expert_agent.application.services.task_planning_stress_suite import (
    TaskPlanningStressSuiteService,
)
from openclaw_dify_expert_agent.application.services.test_workflow_cleanup import WorkflowCleanupService
from openclaw_dify_expert_agent.application.services.tool_workflow import ToolWorkflowService
from openclaw_dify_expert_agent.application.services.workflow_runtime_smoke import WorkflowRuntimeSmokeService
from openclaw_dify_expert_agent.application.services.workflow_fragment_catalog import (
    WorkflowFragmentCatalogService,
)
from openclaw_dify_expert_agent.application.services.workflow_publication import (
    WorkflowPublicationService,
)
from openclaw_dify_expert_agent.application.services.workspace_resources import WorkspaceResourceCatalogService
from openclaw_dify_expert_agent.application.services.workflow_blocks import WorkflowBlockCatalogService
from openclaw_dify_expert_agent.application.services.workflow_snapshots import WorkflowBlockSnapshotService
from openclaw_dify_expert_agent.application.services.workflow_spec import WorkflowSpecService
from openclaw_dify_expert_agent.domain.expert import ExpertTaskRequest
from openclaw_dify_expert_agent.domain.migration import (
    ArtifactMigrationAudit,
    MigrationReadinessReport,
)
from openclaw_dify_expert_agent.domain.models import ProbeResult
from openclaw_dify_expert_agent.domain.runtime_inputs import RuntimeFileReference
from openclaw_dify_expert_agent.domain.workflow import (
    DEFAULT_MINIMAL_SYSTEM_PROMPT,
    MinimalWorkflowRequest,
)
from openclaw_dify_expert_agent.domain.workflow_spec import WorkflowSpec
from openclaw_dify_expert_agent.infrastructure.config.settings import Settings
from openclaw_dify_expert_agent.infrastructure.dify.block_catalog import load_block_catalog
from openclaw_dify_expert_agent.infrastructure.dify.client import DifyClient
from openclaw_dify_expert_agent.infrastructure.dify.graph_factory import DEFAULT_WORKFLOW_FEATURES
from openclaw_dify_expert_agent.infrastructure.expert.local_state import LocalExpertStateStore
from openclaw_dify_expert_agent.infrastructure.openclaw.client import OpenClawClient


app = typer.Typer(no_args_is_help=True)


def _settings() -> Settings:
    return Settings()


def _openclaw(settings: Settings) -> OpenClawClient:
    return OpenClawClient(settings)


def _dify(settings: Settings) -> DifyClient:
    return DifyClient(settings)


def _workflow_blocks(settings: Settings) -> WorkflowBlockCatalogService:
    return WorkflowBlockCatalogService(
        _dify(settings),
        fallback_block_types=load_block_catalog(
            catalog_path=settings.dify_workflow_block_catalog_path,
            extra_block_types=settings.extra_workflow_block_types,
        ),
    )


def _workflow_block_snapshots(settings: Settings) -> WorkflowBlockSnapshotService:
    return WorkflowBlockSnapshotService(_workflow_blocks(settings))


def _workflow_spec(settings: Settings) -> WorkflowSpecService:
    return WorkflowSpecService(_dify(settings))


def _workspace_resources(settings: Settings) -> WorkspaceResourceCatalogService:
    return WorkspaceResourceCatalogService(_dify(settings))


def _healthcheck(settings: Settings) -> HealthcheckService:
    dify = _dify(settings)
    return HealthcheckService(
        _openclaw(settings),
        dify,
        runtime_smoke=WorkflowRuntimeSmokeService(settings, dify),
    )


def _http_service_workflow(settings: Settings) -> HttpServiceWorkflowService:
    return HttpServiceWorkflowService(_dify(settings))


def _knowledge_validation(settings: Settings) -> KnowledgeValidationService:
    return KnowledgeValidationService(_dify(settings))


def _advanced_node_validation(settings: Settings) -> AdvancedNodeValidationService:
    return AdvancedNodeValidationService(_dify(settings))


def _complex_workflow(settings: Settings) -> ComplexCapabilityWorkflowService:
    return ComplexCapabilityWorkflowService(_dify(settings))


def _tool_workflow(settings: Settings) -> ToolWorkflowService:
    return ToolWorkflowService(_dify(settings))


def _expert_state(settings: Settings) -> ExpertStateService:
    return ExpertStateService(LocalExpertStateStore(settings.expert_state_dir))


def _blueprint_registry() -> BlueprintRegistryService:
    blueprint_file = Path(__file__).resolve().parents[1] / "infrastructure" / "expert" / "default_blueprints.json"
    return BlueprintRegistryService(blueprint_file)


def _blueprint_constraints() -> BlueprintConstraintRegistryService:
    return BlueprintConstraintRegistryService()


def _exploration_memory(settings: Settings) -> ExplorationMemoryService:
    return ExplorationMemoryService(
        settings,
        state=_expert_state(settings),
        workspace_resources=_workspace_resources(settings),
        workflow_blocks=_workflow_blocks(settings),
        workflow_snapshots=_workflow_block_snapshots(settings),
    )


def _published_workflows(settings: Settings) -> PublishedWorkflowService:
    return PublishedWorkflowService(_dify(settings))


def _observability(settings: Settings) -> ExecutionObservabilityService:
    return ExecutionObservabilityService(settings.runtime_dir / "observability" / "expert-events.jsonl")


def _task_router() -> TaskRouterService:
    settings = _settings()
    openclaw = _openclaw(settings)
    return TaskRouterService(
        planner=OpenClawRoutePlannerService(openclaw),
        task_contract_analyzer=OpenClawTaskContractAnalyzerService(openclaw),
    )


def _workflow_publisher(settings: Settings) -> WorkflowPublicationService:
    return WorkflowPublicationService(_dify(settings))


def _expert_evaluator(settings: Settings) -> ExpertQualityEvaluatorService:
    acceptance_rules_path = (
        settings.project_root
        / "skills"
        / settings.openclaw_skill_name
        / "references"
        / "workflow-acceptance-rules.md"
    )
    return ExpertQualityEvaluatorService(
        _openclaw(settings),
        acceptance_rules_path=acceptance_rules_path,
    )


def _expert_tuner(settings: Settings) -> ExpertWorkflowTunerService:
    return ExpertWorkflowTunerService(
        advisor=OpenClawTuningAdvisorService(_openclaw(settings)),
    )


def _expert_executor(settings: Settings) -> ExpertTaskExecutorService:
    return ExpertTaskExecutorService(
        state=_expert_state(settings),
        memory=_exploration_memory(settings),
        blueprints=_blueprint_registry(),
        router=_task_router(),
        published_workflows=_published_workflows(settings),
        publisher=_workflow_publisher(settings),
        evaluator=_expert_evaluator(settings),
        tuner=_expert_tuner(settings),
        minimal_workflow=MinimalWorkflowService(_dify(settings)),
        http_workflow=_http_service_workflow(settings),
        tool_workflow=_tool_workflow(settings),
        knowledge_validation=_knowledge_validation(settings),
        complex_workflow=_complex_workflow(settings),
        advanced_nodes=_advanced_node_validation(settings),
        long_text_workflow=LongTextAnalysisWorkflowService(_dify(settings)),
        runtime_file_ingestion=RuntimeFileIngestionService(),
        observability=_observability(settings),
    )


def _expert_e2e_validation(settings: Settings) -> ExpertE2EValidationService:
    return ExpertE2EValidationService(
        healthcheck=_healthcheck(settings),
        executor=_expert_executor(settings),
        report_dir=settings.runtime_dir / "e2e-reports",
    )


def _task_planning_stress_suite(
    settings: Settings,
    *,
    heuristic_only: bool = False,
) -> TaskPlanningStressSuiteService:
    return TaskPlanningStressSuiteService(
        router=TaskRouterService() if heuristic_only else _task_router(),
        blueprints=_blueprint_registry().list_blueprints(),
        state=_expert_state(settings),
        memory=_exploration_memory(settings),
    )


def _migration_readiness(settings: Settings) -> MigrationReadinessService:
    return MigrationReadinessService(
        settings,
        dify=_dify(settings),
        state=_expert_state(settings),
    )


def _component_library(settings: Settings) -> ComponentLibraryService:
    return ComponentLibraryService(
        minimal_workflow=MinimalWorkflowService(_dify(settings)),
        http_workflow=_http_service_workflow(settings),
        long_text_workflow=LongTextAnalysisWorkflowService(_dify(settings)),
        service_template_path=settings.project_root / "examples" / "services" / "component_hub.py",
    )


def _test_workflow_cleanup(settings: Settings) -> WorkflowCleanupService:
    return WorkflowCleanupService(
        dify=_dify(settings),
        state=_expert_state(settings),
    )


def _artifact_registry_maintenance(settings: Settings) -> ArtifactRegistryMaintenanceService:
    return ArtifactRegistryMaintenanceService(
        state=_expert_state(settings),
        backup_root=settings.runtime_dir / "artifact-cleanups",
    )


def _print_probe(probe: ProbeResult) -> None:
    metadata = f" | metadata={probe.metadata}" if probe.metadata else ""
    typer.echo(f"[{probe.status.value.upper()}] {probe.name}: {probe.detail}{metadata}")


def _safe_terminal_text(text: str) -> str:
    encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
    try:
        text.encode(encoding)
        return text
    except UnicodeEncodeError:
        return text.encode(encoding, errors="replace").decode(encoding, errors="replace")


def _echo_json(payload: object, *, ensure_ascii: bool = False) -> None:
    typer.echo(_safe_terminal_text(json.dumps(payload, ensure_ascii=ensure_ascii, indent=2)))


def _echo_migration_issue(issue, *, indent: str = "") -> None:
    typer.echo(f"{indent}[{issue.severity}] {issue.code}: {issue.message}")


def _echo_migration_artifact(audit: ArtifactMigrationAudit) -> None:
    typer.echo(
        "artifact="
        f"{audit.app_name} | record_id={audit.record_id} | ready={audit.ready} | "
        f"contained_by_quarantine={audit.contained_by_quarantine} | "
        f"blueprint_id={audit.blueprint_id} | scenario={audit.scenario} | app_id={audit.app_id}"
    )
    for issue in audit.issues:
        _echo_migration_issue(issue, indent="  ")
    for step in audit.remediation_steps:
        typer.echo(f"  remediation: {step}")


def _echo_migration_report_text(report: MigrationReadinessReport) -> None:
    typer.echo(f"ready={report.ready}")
    typer.echo(f"reuse_routing_ready={report.reuse_routing_ready}")
    typer.echo(f"source={report.source}")
    if report.source_bundle_path:
        typer.echo(f"source_bundle_path={report.source_bundle_path}")
    typer.echo(f"artifact_count={report.artifact_count}")
    typer.echo(f"blocking_artifact_count={report.blocking_artifact_count}")
    typer.echo(f"contained_artifact_count={report.contained_artifact_count}")
    typer.echo(f"severity_counts={report.severity_counts}")
    typer.echo(f"current_dify_base_url={report.current_dify_base_url}")
    if report.source_dify_base_url:
        typer.echo(f"source_dify_base_url={report.source_dify_base_url}")
    typer.echo(f"workflow_service_api_base_url={report.workflow_service_api_base_url}")
    typer.echo(f"workflow_host_alias={report.workflow_host_alias}")
    if report.install_manifest_path:
        typer.echo(f"install_manifest_path={report.install_manifest_path}")

    if report.recommended_actions:
        typer.echo("recommended_actions:")
        for action in report.recommended_actions:
            typer.echo(f"- {action}")

    if report.issues:
        typer.echo("report_issues:")
        for issue in report.issues:
            _echo_migration_issue(issue, indent="  ")

    blocking_artifacts = [
        item for item in report.artifacts
        if item.issues and not item.contained_by_quarantine and not item.ready
    ]
    contained_artifacts = [item for item in report.artifacts if item.contained_by_quarantine]
    warned_artifacts = [
        item for item in report.artifacts
        if item.issues and not item.contained_by_quarantine and item.ready
    ]
    healthy_artifact_count = max(
        0,
        len(report.artifacts) - len(blocking_artifacts) - len(contained_artifacts) - len(warned_artifacts),
    )
    if healthy_artifact_count:
        typer.echo(f"healthy_artifacts={healthy_artifact_count}")

    if blocking_artifacts:
        typer.echo("blocking_artifacts:")
        for audit in blocking_artifacts:
            _echo_migration_artifact(audit)

    if contained_artifacts:
        typer.echo("contained_artifacts:")
        for audit in contained_artifacts:
            _echo_migration_artifact(audit)

    if warned_artifacts:
        typer.echo("warning_artifacts:")
        for audit in warned_artifacts:
            _echo_migration_artifact(audit)


def _load_spec_file(spec_path: Path) -> WorkflowSpec:
    raw = spec_path.read_text(encoding="utf-8")
    suffix = spec_path.suffix.lower()

    if suffix in {".yaml", ".yml"}:
        payload = yaml.safe_load(raw)
    else:
        payload = json.loads(raw)

    if not isinstance(payload, dict):
        raise typer.BadParameter("Workflow spec must decode to a JSON/YAML object.")

    if "features" not in payload:
        payload["features"] = DEFAULT_WORKFLOW_FEATURES

    return WorkflowSpec.from_mapping(payload)


def _load_json_object(source: str, *, option_name: str) -> dict[str, object]:
    try:
        payload = json.loads(source)
    except json.JSONDecodeError as exc:
        raise typer.BadParameter(f"Invalid {option_name}: {exc}") from exc
    if not isinstance(payload, dict):
        raise typer.BadParameter(f"{option_name} must decode to a JSON object.")
    return payload


def _load_tool_parameters(tool_parameters_json: str, tool_parameters_file: Path | None) -> dict[str, dict[str, object]]:
    raw = tool_parameters_file.read_text(encoding="utf-8") if tool_parameters_file is not None else tool_parameters_json
    payload = _load_json_object(
        raw,
        option_name="--tool-parameters-file" if tool_parameters_file is not None else "--tool-parameters-json",
    )
    return {str(key): value for key, value in payload.items() if isinstance(value, dict)}


def _workflow_result_payload(result) -> dict[str, object]:
    return {
        "app_id": result.app_id,
        "app_name": result.app_name,
        "mode": result.mode,
        "draft_hash": result.draft_hash,
        "workflow_run_id": result.workflow_run_id,
        "task_id": result.task_id,
        "run_source": result.run_source,
        "run_status": result.run_status,
        "run_outputs": result.run_outputs,
        "run_error": result.run_error,
        "published": result.published,
        "published_at": result.published_at,
        "published_certified": result.published_certified,
        "published_certified_at": result.published_certified_at,
        "published_certification_error": result.published_certification_error,
    }


def _execution_trace_payload(trace) -> dict[str, object] | None:
    return None if trace is None else trace.to_mapping()


def _runtime_files_from_paths(paths: list[Path] | None) -> list[RuntimeFileReference]:
    items: list[RuntimeFileReference] = []
    for path in paths or []:
        items.append(RuntimeFileReference(path=str(path)))
    return items


def _published_certification_flag(mode: str) -> bool | None:
    normalized = mode.strip().lower()
    if not normalized or normalized == "auto":
        return None
    if normalized in {"required", "true", "enabled", "on"}:
        return True
    if normalized in {"disabled", "false", "off"}:
        return False
    raise typer.BadParameter("published certification mode must be one of: auto, required, disabled.")


@app.command()
def bootstrap(install_skill: bool = typer.Option(False, help="Install the skill into the real OpenClaw workspace.")) -> None:
    settings = _settings()
    service = BootstrapService(_openclaw(settings), settings.project_root)
    for result in service.bootstrap(install_skill=install_skill):
        _print_probe(result)


@app.command()
def health(as_json: bool = typer.Option(False, "--json", help="Print JSON instead of text.")) -> None:
    settings = _settings()
    service = _healthcheck(settings)
    report = service.run()

    if as_json:
        payload = [
            {
                "name": probe.name,
                "status": probe.status.value,
                "detail": probe.detail,
                "metadata": probe.metadata,
            }
            for probe in report.probes
        ]
        _echo_json(payload)
        raise typer.Exit(code=1 if report.has_errors else 0)

    for probe in report.probes:
        _print_probe(probe)

    raise typer.Exit(code=1 if report.has_errors else 0)


@app.command("install-skill")
def install_skill() -> None:
    settings = _settings()
    _print_probe(_openclaw(settings).install_skill())


@app.command("inspect-workspace-resources")
def inspect_workspace_resources(
    as_json: bool = typer.Option(False, "--json", help="Print JSON instead of text."),
) -> None:
    settings = _settings()
    catalog = _workspace_resources(settings).inspect()

    payload = {
        "probes": [
            {
                "name": probe.name,
                "status": probe.status.value,
                "detail": probe.detail,
                "metadata": probe.metadata,
            }
            for probe in catalog.probes
        ],
        "tool_counts": {kind: len(items) for kind, items in catalog.tools_by_kind.items()},
        "datasource_plugin_count": len(catalog.datasource_plugins),
        "dataset_count": len(catalog.datasets),
        "tools_by_kind": catalog.tools_by_kind,
        "datasource_plugins": catalog.datasource_plugins,
        "datasets": catalog.datasets,
    }

    if as_json:
        _echo_json(payload, ensure_ascii=True)
        raise typer.Exit(code=0)

    for probe in catalog.probes:
        _print_probe(probe)
    typer.echo(f"tool_counts={payload['tool_counts']}")
    typer.echo(f"datasource_plugin_count={payload['datasource_plugin_count']}")
    typer.echo(f"dataset_count={payload['dataset_count']}")
    raise typer.Exit(code=0)


@app.command("refresh-exploration-memory")
def refresh_exploration_memory(
    reference_app_id: str = typer.Option(
        "",
        help="Optional Dify app id used to inspect real block configs and snapshots. It does not patch that app in place.",
    ),
    snapshot_blocks: bool = typer.Option(False, help="Snapshot real block configs when --reference-app-id is provided."),
    as_json: bool = typer.Option(False, "--json", help="Print JSON instead of text."),
) -> None:
    settings = _settings()
    memory, path = _exploration_memory(settings).refresh(
        reference_app_id=reference_app_id.strip() or None,
        snapshot_blocks=snapshot_blocks,
    )
    payload = {
        "path": str(path),
        "generated_at": memory.generated_at,
        "dify_base_url": memory.dify_base_url,
        "block_catalog_source": memory.block_catalog_source,
        "block_snapshot_index_path": memory.block_snapshot_index_path,
        "tool_counts": {kind: len(items) for kind, items in memory.tools_by_kind.items()},
        "datasource_plugin_count": len(memory.datasource_plugins),
        "dataset_count": len(memory.datasets),
        "block_type_count": len(memory.block_types),
    }

    if as_json:
        _echo_json(payload)
        raise typer.Exit(code=0)

    typer.echo(f"path={payload['path']}")
    typer.echo(f"generated_at={payload['generated_at']}")
    typer.echo(f"block_catalog_source={payload['block_catalog_source']}")
    typer.echo(f"tool_counts={payload['tool_counts']}")
    typer.echo(f"dataset_count={payload['dataset_count']}")
    typer.echo(f"block_type_count={payload['block_type_count']}")
    if payload["block_snapshot_index_path"]:
        typer.echo(f"block_snapshot_index_path={payload['block_snapshot_index_path']}")
    raise typer.Exit(code=0)


@app.command("list-blueprints")
def list_blueprints(
    as_json: bool = typer.Option(False, "--json", help="Print JSON instead of text."),
) -> None:
    items = _blueprint_registry().list_blueprints()
    payload = [
        {
            "blueprint_id": item.blueprint_id,
            "title": item.title,
            "summary": item.summary,
            "scenario": item.scenario,
            "build_strategy": item.build_strategy,
            "required_inputs": item.required_inputs,
            "required_capabilities": item.required_capabilities,
            "route_keywords": item.route_keywords,
        }
        for item in items
    ]

    if as_json:
        _echo_json(payload)
        raise typer.Exit(code=0)

    for item in payload:
        typer.echo(f"{item['blueprint_id']} | {item['build_strategy']} | {item['title']}")
    raise typer.Exit(code=0)


@app.command("list-registered-workflows")
def list_registered_workflows(
    lifecycle_status: list[str] = typer.Option(
        [],
        "--lifecycle-status",
        help="Repeat this option to keep only artifacts in the selected lifecycle states.",
    ),
    required_tag: list[str] = typer.Option(
        [],
        "--required-tag",
        help="Repeat this option to keep only artifacts that contain all selected lifecycle tags.",
    ),
    as_json: bool = typer.Option(False, "--json", help="Print JSON instead of text."),
) -> None:
    settings = _settings()
    items = _expert_state(settings).list_workflow_artifacts(
        lifecycle_statuses=lifecycle_status,
        required_tags=required_tag,
    )
    payload = [item.to_mapping() for item in items]

    if as_json:
        _echo_json(payload)
        raise typer.Exit(code=0)

    for item in items:
        typer.echo(
            f"{item.record_id} | app={item.app_name} | published={item.published} | "
            f"reuse_count={item.reuse_count} | scenario={item.scenario} | "
            f"lifecycle={item.lifecycle_status} | tags={','.join(item.lifecycle_tags)}"
        )
    raise typer.Exit(code=0)


@app.command("inspect-capability-surface")
def inspect_capability_surface(
    refresh: bool = typer.Option(False, help="Refresh exploration memory before inspecting the capability surface."),
    as_json: bool = typer.Option(False, "--json", help="Print JSON instead of text."),
) -> None:
    settings = _settings()
    memory_service = _exploration_memory(settings)
    memory = memory_service.load()
    if refresh or memory is None:
        memory, _ = memory_service.refresh()
    surface = DifyCapabilitySurfaceService.from_memory(memory)
    payload = surface.to_mapping()

    if as_json:
        _echo_json(payload)
        raise typer.Exit(code=0)

    typer.echo(surface.summary or "capability surface unavailable")
    typer.echo(f"tool_count={len(surface.tool_capabilities)}")
    typer.echo(f"dataset_count={len(surface.datasets)}")
    typer.echo(f"datasource_plugin_count={len(surface.datasource_plugins)}")
    typer.echo(f"fragment_count={len(surface.workflow_fragments)}")
    raise typer.Exit(code=0)


@app.command("list-workflow-fragments")
def list_workflow_fragments(
    as_json: bool = typer.Option(False, "--json", help="Print JSON instead of text."),
) -> None:
    items = WorkflowFragmentCatalogService().list_fragments()
    payload = [item.to_mapping() for item in items]

    if as_json:
        _echo_json(payload)
        raise typer.Exit(code=0)

    for item in items:
        typer.echo(f"{item.fragment_id} | {item.title} | capabilities={','.join(item.required_capabilities)}")
    raise typer.Exit(code=0)


@app.command("govern-workflow-artifacts")
def govern_workflow_artifacts(
    as_json: bool = typer.Option(False, "--json", help="Print JSON instead of text."),
) -> None:
    settings = _settings()
    state = _expert_state(settings)
    governor = ArtifactLifecycleGovernorService()
    items = [governor.apply(item) for item in state.list_workflow_artifacts()]
    for item in items:
        state.upsert_workflow_artifact(item)
    payload = [item.to_mapping() for item in items]

    if as_json:
        _echo_json(payload)
        raise typer.Exit(code=0)

    for item in items:
        typer.echo(
            f"{item.record_id} | lifecycle={item.lifecycle_status} | "
            f"quality={item.last_quality_score} | reason={item.lifecycle_reason}"
        )
    raise typer.Exit(code=0)


@app.command("cleanup-test-workflows")
def cleanup_test_workflows(
    prefix: list[str] = typer.Option(
        ["OCDE E2E"],
        "--prefix",
        help="Repeat this option to delete Dify apps and local workflow artifacts whose names start with the prefix.",
    ),
    as_json: bool = typer.Option(False, "--json", help="Print JSON instead of text."),
) -> None:
    settings = _settings()
    report = _test_workflow_cleanup(settings).cleanup_by_prefixes(prefixes=prefix)
    payload = report.to_mapping()
    success = report.login_probe.status.value != "error" and report.failed_delete_count == 0

    if as_json:
        _echo_json(payload)
        raise typer.Exit(code=0 if success else 1)

    _print_probe(report.login_probe)
    _print_probe(report.list_probe)
    typer.echo(f"matched_apps={len(report.matched_apps)}")
    typer.echo(f"deleted_apps={report.deleted_count}")
    typer.echo(f"failed_deletes={report.failed_delete_count}")
    typer.echo(f"removed_artifacts={len(report.removed_artifacts)}")
    if report.artifact_path:
        typer.echo(f"artifact_path={report.artifact_path}")
    for item in report.matched_apps:
        typer.echo(f"app={item['app_name']} | id={item['app_id']} | mode={item['mode']}")
    for probe in report.delete_probes:
        _print_probe(probe)
    raise typer.Exit(code=0 if success else 1)


@app.command("prune-migration-drift-artifacts")
def prune_migration_drift_artifacts(
    apply: bool = typer.Option(
        False,
        help="Actually back up and remove quarantined migration-drift artifacts from the local registry. Dry-run by default.",
    ),
    backup_path: Path | None = typer.Option(
        None,
        help="Optional JSON bundle backup path written before removal when --apply is set.",
    ),
    as_json: bool = typer.Option(False, "--json", help="Print JSON instead of text."),
) -> None:
    settings = _settings()
    report = _artifact_registry_maintenance(settings).prune_quarantined_migration_drifts(
        apply=apply,
        backup_path=backup_path,
    )
    payload = report.to_mapping()

    if as_json:
        _echo_json(payload)
        raise typer.Exit(code=0)

    typer.echo(f"apply_requested={report.apply_requested}")
    typer.echo(f"matched_count={report.matched_count}")
    typer.echo(f"removed_count={report.removed_count}")
    if report.backup_path:
        typer.echo(f"backup_path={report.backup_path}")
    if report.artifact_path:
        typer.echo(f"artifact_path={report.artifact_path}")
    if report.matched_artifacts:
        typer.echo("matched_artifacts:")
        for item in report.matched_artifacts:
            typer.echo(
                f"- {item['record_id']} | app={item['app_name']} | "
                f"lifecycle={item['lifecycle_status']} | tags={','.join(item['lifecycle_tags'])}"
            )
    if not report.apply_requested and report.matched_count:
        typer.echo("dry_run_only=true")
        typer.echo("next_step=rerun with --apply to export a backup bundle and prune these local records")
    raise typer.Exit(code=0)


@app.command("start-openclaw-gateway")
def start_openclaw_gateway() -> None:
    settings = _settings()
    _print_probe(_openclaw(settings).start_gateway())


@app.command("list-workflow-block-types")
def list_workflow_block_types(
    app_id: str = typer.Option(..., help="Dify app id to inspect."),
    as_json: bool = typer.Option(False, "--json", help="Print JSON instead of text."),
) -> None:
    settings = _settings()
    probe, block_types = _workflow_blocks(settings).list_block_types(app_id)

    if as_json:
        typer.echo(
            json.dumps(
                {
                    "probe": {
                        "name": probe.name,
                        "status": probe.status.value,
                        "detail": probe.detail,
                        "metadata": probe.metadata,
                    },
                    "block_types": block_types,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        raise typer.Exit(code=0 if probe.status.value != "error" else 1)

    _print_probe(probe)
    for block_type in block_types:
        typer.echo(block_type)
    raise typer.Exit(code=0 if probe.status.value != "error" else 1)


@app.command("get-workflow-block-config")
def get_workflow_block_config(
    app_id: str = typer.Option(..., help="Dify app id to inspect."),
    block_type: str = typer.Option(..., help="Workflow block type."),
    filters_json: str = typer.Option("", help="Optional JSON string passed as the q filter."),
    as_json: bool = typer.Option(False, "--json", help="Print JSON instead of text."),
) -> None:
    settings = _settings()
    filters = {}
    if filters_json.strip():
        try:
            parsed = json.loads(filters_json)
        except json.JSONDecodeError as exc:
            raise typer.BadParameter(f"Invalid filters JSON: {exc}") from exc
        if not isinstance(parsed, dict):
            raise typer.BadParameter("filters-json must decode to a JSON object.")
        filters = parsed

    probe, payload = _workflow_blocks(settings).get_block_config(
        app_id=app_id,
        block_type=block_type,
        filters=filters or None,
    )

    if as_json:
        typer.echo(
            json.dumps(
                {
                    "probe": {
                        "name": probe.name,
                        "status": probe.status.value,
                        "detail": probe.detail,
                        "metadata": probe.metadata,
                    },
                    "payload": payload,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        raise typer.Exit(code=0 if probe.status.value != "error" else 1)

    _print_probe(probe)
    if payload:
        _echo_json(payload)
    raise typer.Exit(code=0 if probe.status.value != "error" else 1)


@app.command("snapshot-workflow-blocks")
def snapshot_workflow_blocks(
    app_id: str = typer.Option(..., help="Dify app id to inspect."),
    output_dir: Path | None = typer.Option(None, help="Directory to store block snapshots."),
) -> None:
    settings = _settings()
    target_dir = output_dir or settings.project_root / "snapshots" / "workflow-blocks" / app_id
    results = _workflow_block_snapshots(settings).snapshot(app_id=app_id, output_dir=target_dir)

    exit_code = 0
    for probe in results:
        _print_probe(probe)
        if probe.status.value == "error":
            exit_code = 1
    raise typer.Exit(code=exit_code)


@app.command("export-expert-state")
def export_expert_state(
    output_path: Path = typer.Option(..., help="Target JSON file used to export exploration memory and workflow registry."),
) -> None:
    settings = _settings()
    target = _expert_state(settings).export_bundle(output_path)
    typer.echo(f"exported={target}")
    raise typer.Exit(code=0)


@app.command("import-expert-state")
def import_expert_state(
    input_path: Path = typer.Option(..., help="Path to a previously exported expert state JSON file."),
) -> None:
    settings = _settings()
    memory_path, artifact_path = _expert_state(settings).import_bundle(input_path)
    if memory_path:
        typer.echo(f"exploration_memory={memory_path}")
    typer.echo(f"workflow_artifacts={artifact_path}")
    raise typer.Exit(code=0)


@app.command("audit-migration-readiness")
def audit_migration_readiness(
    bundle_path: Path | None = typer.Option(
        None,
        help="Optional exported expert-state bundle to audit instead of the current local state.",
    ),
    as_json: bool = typer.Option(False, "--json", help="Print JSON instead of text."),
) -> None:
    settings = _settings()
    report = _migration_readiness(settings).audit(bundle_path=bundle_path)
    payload = report.to_mapping()

    if as_json:
        _echo_json(payload)
        raise typer.Exit(code=0 if report.ready else 1)

    _echo_migration_report_text(report)
    raise typer.Exit(code=0 if report.ready else 1)


@app.command("quarantine-migration-drifts")
def quarantine_migration_drifts(
    as_json: bool = typer.Option(False, "--json", help="Print JSON instead of text."),
) -> None:
    settings = _settings()
    report, updated = _migration_readiness(settings).quarantine_local_dependency_drifts()
    payload = {
        "report": report.to_mapping(),
        "updated_count": len(updated),
        "updated_records": [item.to_mapping() for item in updated],
    }

    if as_json:
        _echo_json(payload)
        raise typer.Exit(code=0 if not updated else 1)

    _echo_migration_report_text(report)
    typer.echo(f"updated_count={len(updated)}")
    if updated:
        typer.echo("updated_records:")
        for item in updated:
            typer.echo(
                f"- {item.app_name} | record_id={item.record_id} | "
                f"lifecycle_status={item.lifecycle_status} | lifecycle_reason={item.lifecycle_reason}"
            )
    raise typer.Exit(code=0 if not updated else 1)


@app.command("plan-task-route")
def plan_task_route(
    task: str = typer.Option(..., help="High-level task description used for routing."),
    validation_query: str = typer.Option("", help="Optional query sent into the workflow run."),
    sample_path: Path | None = typer.Option(None, help="Optional sample file used as a temporary knowledge source."),
    file: list[Path] | None = typer.Option(None, "--file", help="Repeat this option to attach uploaded files for routing."),
    dataset_id: str = typer.Option("", help="Optional existing Dify dataset id."),
    workflow_mode: str = typer.Option("native", help="Preferred knowledge workflow mode: native or api-retrieval."),
    service_url_template: str = typer.Option("", help="Optional HTTP URL template for HTTP workflow routing."),
    provider_id: str = typer.Option("", help="Optional tool provider id for tool workflow routing."),
    provider_type: str = typer.Option("", help="Optional tool provider type."),
    provider_name: str = typer.Option("", help="Optional tool provider name."),
    tool_name: str = typer.Option("", help="Optional tool name."),
    model_profile: str = typer.Option("small_text", help="Preferred model profile: small_text, balanced_text, or default."),
    force_refresh_memory: bool = typer.Option(False, help="Refresh exploration memory before planning."),
    as_json: bool = typer.Option(False, "--json", help="Print JSON instead of text."),
) -> None:
    settings = _settings()
    memory_service = _exploration_memory(settings)
    memory = memory_service.load()
    if force_refresh_memory or memory is None:
        memory, _ = memory_service.refresh()

    request = RuntimeFileIngestionService().normalize_request(
        ExpertTaskRequest(
            task=task,
            app_name="route-plan",
            validation_query=validation_query,
            sample_path=None if sample_path is None else str(sample_path),
            dataset_id=dataset_id.strip() or None,
            runtime_files=_runtime_files_from_paths(file),
            workflow_mode=workflow_mode,
            service_url_template=service_url_template.strip() or None,
            provider_id=provider_id.strip() or None,
            provider_type=provider_type.strip() or None,
            provider_name=provider_name.strip() or None,
            tool_name=tool_name.strip() or None,
            model_profile=model_profile.strip() or "small_text",
        )
    ).request
    route = _task_router().route(
        request=request,
        blueprints=_blueprint_registry().list_blueprints(),
        workflow_artifacts=_expert_state(settings).list_workflow_artifacts(),
        exploration_memory=memory,
    )
    payload = {
        "action": route.action,
        "reason": route.reason,
        "blueprint_id": route.blueprint_id,
        "artifact_record_id": route.artifact_record_id,
        "missing_inputs": route.missing_inputs,
        "required_capabilities": route.required_capabilities,
        "recommended_model_profile": route.recommended_model_profile,
        "confidence": route.confidence,
        "planning_source": route.planning_source,
        "planning_summary": route.planning_summary,
        "intent_tags": route.intent_tags,
        "strategy_hints": route.strategy_hints,
        "task_execution_plan": None if route.task_execution_plan is None else route.task_execution_plan.to_mapping(),
        "feasibility_summary": route.feasibility_summary,
        "feasibility_warnings": route.feasibility_warnings,
        "feasibility_profile": None if route.feasibility_profile is None else route.feasibility_profile.to_mapping(),
    }

    if as_json:
        _echo_json(payload)
        raise typer.Exit(code=0 if route.action != "no_match" else 1)

    _echo_json(payload)
    raise typer.Exit(code=0 if route.action != "no_match" else 1)


@app.command("run-expert-task")
def run_expert_task(
    task: str = typer.Option(..., help="High-level task description used for routing and execution."),
    app_name: str = typer.Option(..., help="App name used when the expert route decides to build a new workflow."),
    validation_query: str = typer.Option("", help="Optional query sent into the workflow run."),
    description: str = typer.Option("", help="Description for newly created workflow apps."),
    sample_path: Path | None = typer.Option(None, help="Optional sample file used as a temporary knowledge source."),
    file: list[Path] | None = typer.Option(None, "--file", help="Repeat this option to attach uploaded files for execution."),
    dataset_id: str = typer.Option("", help="Optional existing Dify dataset id."),
    workflow_mode: str = typer.Option("native", help="Preferred knowledge workflow mode when a knowledge blueprint is selected."),
    model_profile: str = typer.Option("small_text", help="Preferred model profile: small_text, balanced_text, or default."),
    external_service_url: str = typer.Option(
        "https://postman-echo.com/get",
        help="External HTTP endpoint used by the complex workflow blueprint.",
    ),
    service_url_template: str = typer.Option("", help="HTTP URL template used when the HTTP workflow blueprint is selected."),
    provider_id: str = typer.Option("", help="Tool provider id for tool workflow routing."),
    provider_type: str = typer.Option("", help="Tool provider type for tool workflow routing."),
    provider_name: str = typer.Option("", help="Tool provider name for tool workflow routing."),
    tool_name: str = typer.Option("", help="Tool name for tool workflow routing."),
    tool_label: str = typer.Option("", help="Tool label used as the Dify node title."),
    tool_description: str = typer.Option("", help="Tool description."),
    tool_parameters_json: str = typer.Option("{}", help="JSON object for tool parameters."),
    tool_parameters_file: Path | None = typer.Option(
        None,
        help="Path to a JSON file containing tool parameters. Takes precedence over --tool-parameters-json.",
    ),
    preferred_language: str = typer.Option("zh-CN", help="Preferred output language, for example zh-CN or en-US."),
    long_text_execution_mode: str = typer.Option("", help="Optional long-text execution mode: direct or chunked_reduce."),
    knowledge_query_mode: str = typer.Option("", help="Optional knowledge query mode: single_query or expanded_query."),
    published_certification_mode: str = typer.Option(
        "auto",
        help="Published certification mode: auto, required, or disabled.",
    ),
    quality_threshold: float = typer.Option(0.72, help="Quality gate threshold between 0 and 1."),
    max_tuning_rounds: int = typer.Option(3, help="Maximum auto-tuning rounds after the initial build."),
    auto_tune: bool = typer.Option(True, help="Automatically tune and retry when the quality gate fails."),
    enable_openclaw_evaluation: bool = typer.Option(
        True,
        help="Use the real OpenClaw agent as an additional evaluator during build quality checks.",
    ),
    enable_openclaw_tuning: bool = typer.Option(
        True,
        help="Use the real OpenClaw agent to suggest the next tuning move after a failed quality gate.",
    ),
    publish_workflow: bool = typer.Option(True, help="Publish newly built workflows so they can be reused later."),
    prefer_reuse: bool = typer.Option(True, help="Prefer already published reusable workflows when possible."),
    force_refresh_memory: bool = typer.Option(False, help="Refresh exploration memory before routing."),
    reference_app_id: str = typer.Option(
        "",
        help=(
            "Optional Dify app id used when refreshing real block configs and snapshots. "
            "It does not grant arbitrary in-place graph editing."
        ),
    ),
    target_app_id: str = typer.Option(
        "",
        help=(
            "Optional existing Dify workflow app id to sync in place. "
            "Only bounded single-app blueprint builds support this."
        ),
    ),
    as_json: bool = typer.Option(False, "--json", help="Print JSON instead of text."),
) -> None:
    settings = _settings()
    tool_parameters = _load_tool_parameters(tool_parameters_json, tool_parameters_file)
    result = _expert_executor(settings).execute(
        ExpertTaskRequest(
            task=task,
            app_name=app_name,
            validation_query=validation_query,
            description=description,
            sample_path=None if sample_path is None else str(sample_path),
            dataset_id=dataset_id.strip() or None,
            runtime_files=_runtime_files_from_paths(file),
            workflow_mode=workflow_mode,
            model_profile=model_profile.strip() or "small_text",
            external_service_url=external_service_url,
            service_url_template=service_url_template.strip() or None,
            provider_id=provider_id.strip() or None,
            provider_type=provider_type.strip() or None,
            provider_name=provider_name.strip() or None,
            tool_name=tool_name.strip() or None,
            tool_label=tool_label.strip() or None,
            tool_description=tool_description,
            tool_parameters=tool_parameters,
            preferred_language=preferred_language.strip() or "zh-CN",
            long_text_execution_mode=long_text_execution_mode.strip().lower(),
            knowledge_query_mode=knowledge_query_mode.strip().lower(),
            published_certification_required=_published_certification_flag(published_certification_mode),
            quality_threshold=max(0.0, min(1.0, quality_threshold)),
            max_tuning_rounds=max(0, max_tuning_rounds),
            auto_tune=auto_tune,
            enable_openclaw_evaluation=enable_openclaw_evaluation,
            enable_openclaw_tuning=enable_openclaw_tuning,
            publish_workflow=publish_workflow,
            prefer_reuse=prefer_reuse,
            force_refresh_memory=force_refresh_memory,
            reference_app_id=reference_app_id.strip() or None,
            target_app_id=target_app_id.strip() or None,
        )
    )
    payload = {
        "route": {
            "action": result.route.action,
            "reason": result.route.reason,
            "blueprint_id": result.route.blueprint_id,
            "artifact_record_id": result.route.artifact_record_id,
            "missing_inputs": result.route.missing_inputs,
            "required_capabilities": result.route.required_capabilities,
            "recommended_model_profile": result.route.recommended_model_profile,
            "confidence": result.route.confidence,
            "planning_source": result.route.planning_source,
            "planning_summary": result.route.planning_summary,
            "intent_tags": result.route.intent_tags,
            "strategy_hints": result.route.strategy_hints,
            "task_execution_plan": (
                None if result.route.task_execution_plan is None else result.route.task_execution_plan.to_mapping()
            ),
            "feasibility_summary": result.route.feasibility_summary,
            "feasibility_warnings": result.route.feasibility_warnings,
            "feasibility_profile": (
                None if result.route.feasibility_profile is None else result.route.feasibility_profile.to_mapping()
            ),
        },
        "workflow": None if result.workflow_result is None else _workflow_result_payload(result.workflow_result),
        "reused_artifact": None if result.reused_artifact is None else result.reused_artifact.to_mapping(),
        "registered_artifact": None if result.registered_artifact is None else result.registered_artifact.to_mapping(),
        "execution_trace": _execution_trace_payload(result.execution_trace),
        "run_status": result.run_status,
        "run_outputs": result.run_outputs,
        "run_error": result.run_error,
        "evaluation": None if result.evaluation is None else result.evaluation.to_mapping(),
        "quality_gate_passed": result.quality_gate_passed,
        "tuning_attempts": [item.to_mapping() for item in result.tuning_attempts],
        "exploration_memory_generated_at": None if result.exploration_memory is None else result.exploration_memory.generated_at,
    }

    if as_json:
        _echo_json(payload)
        raise typer.Exit(code=0 if result.run_status == "succeeded" else 1)

    _echo_json(payload)
    raise typer.Exit(code=0 if result.run_status == "succeeded" else 1)


@app.command("list-expert-e2e-scenarios")
def list_expert_e2e_scenarios(
    as_json: bool = typer.Option(False, "--json", help="Print JSON instead of text."),
) -> None:
    settings = _settings()
    items = [item.to_mapping() for item in _expert_e2e_validation(settings).list_scenarios()]
    if as_json:
        _echo_json(items)
        raise typer.Exit(code=0)

    for item in items:
        typer.echo(f"{item['scenario_id']} | {item['title']} | {', '.join(item['tags'])}")
    raise typer.Exit(code=0)


@app.command("list-task-planning-stress-scenarios")
def list_task_planning_stress_scenarios(
    as_json: bool = typer.Option(False, "--json", help="Print JSON instead of text."),
) -> None:
    settings = _settings()
    items = [item.to_mapping() for item in _task_planning_stress_suite(settings).list_scenarios()]
    if as_json:
        _echo_json(items)
        raise typer.Exit(code=0)

    for item in items:
        typer.echo(f"{item['scenario_id']} | {item['title']}")
    raise typer.Exit(code=0)


@app.command("run-task-planning-stress-tests")
def run_task_planning_stress_tests(
    scenario_id: list[str] = typer.Option(
        [],
        "--scenario-id",
        help="Repeat to select specific planning stress scenarios. Defaults to the full suite.",
    ),
    heuristic_only: bool = typer.Option(
        False,
        "--heuristic-only",
        help="Use the local heuristic router only and skip real OpenClaw planning calls for faster stress runs.",
    ),
    as_json: bool = typer.Option(False, "--json", help="Print JSON instead of text."),
) -> None:
    settings = _settings()
    report = _task_planning_stress_suite(settings, heuristic_only=heuristic_only).run(
        scenario_ids=[item for item in scenario_id if str(item).strip()] or None,
    )
    payload = report.to_mapping()
    if as_json:
        _echo_json(payload)
        raise typer.Exit(code=0 if report.success else 1)

    _echo_json(payload)
    raise typer.Exit(code=0 if report.success else 1)


@app.command("show-upgrade-boundaries")
def show_upgrade_boundaries(
    as_json: bool = typer.Option(False, "--json", help="Print JSON instead of text."),
) -> None:
    contracts = _blueprint_constraints().list_contracts()
    allowed_upgrades = [
        {
            "from_blueprint_id": contract.blueprint_id,
            "to_blueprint_id": candidate_blueprint_id,
        }
        for contract in contracts
        for candidate_blueprint_id in contract.fallback_blueprint_ids
    ]
    payload = {
        "policy": [
            "Tune parameters and prompts before changing the blueprint.",
            "Automatic blueprint upgrades are one-hop only.",
            "Automatic blueprint upgrades must be declared in the current blueprint contract.",
            "Automatic blueprint upgrades must move to a strictly stronger auto-upgrade rank.",
            "Automatic blueprint upgrades must stay within at least one compatible upgrade track.",
            "A single execution may perform at most one automatic blueprint upgrade.",
            "reference_app_id is discovery-only and does not authorize arbitrary in-place graph patching.",
            "target_app_id only supports bounded sync into a single existing workflow app draft.",
        ],
        "contracts": [item.to_mapping() for item in contracts],
        "allowed_automatic_upgrades": allowed_upgrades,
    }
    if as_json:
        _echo_json(payload)
        raise typer.Exit(code=0)

    _echo_json(payload)
    raise typer.Exit(code=0)


@app.command("validate-expert-e2e-suite")
def validate_expert_e2e_suite(
    app_name_prefix: str = typer.Option(..., help="Prefix used to create Dify app names for the e2e scenarios."),
    sample_path: Path | None = typer.Option(
        None,
        help="Optional sample file used as a temporary knowledge source. Defaults to examples/knowledge/ocde-sample-zh.txt.",
    ),
    dataset_id: str = typer.Option("", help="Optional existing Dify dataset id used instead of uploading a sample."),
    scenario_id: list[str] = typer.Option(
        [],
        "--scenario-id",
        help="Repeat to select specific scenarios. Defaults to the recommended e2e scenarios.",
    ),
    publish_workflow: bool = typer.Option(False, help="Publish workflows created by the e2e suite."),
    prefer_reuse: bool = typer.Option(False, help="Allow reuse of already published expert workflows."),
    force_refresh_memory: bool = typer.Option(False, help="Refresh exploration memory before the suite runs."),
    max_tuning_rounds: int = typer.Option(2, help="Maximum tuning rounds per scenario."),
    enable_openclaw_evaluation: bool = typer.Option(
        True,
        help="Use the real OpenClaw agent as an additional evaluator during the suite.",
    ),
    enable_openclaw_tuning: bool = typer.Option(
        True,
        help="Use the real OpenClaw agent to suggest the next tuning move during the suite.",
    ),
    as_json: bool = typer.Option(False, "--json", help="Print JSON instead of text."),
) -> None:
    settings = _settings()
    resolved_dataset_id = dataset_id.strip() or None
    resolved_sample_path = sample_path
    if resolved_sample_path is None and resolved_dataset_id is None:
        default_sample = settings.project_root / "examples" / "knowledge" / "ocde-sample-zh.txt"
        if default_sample.exists():
            resolved_sample_path = default_sample
        else:
            raise typer.BadParameter("Provide --sample-path or --dataset-id for e2e validation.")

    report, report_path = _expert_e2e_validation(settings).validate(
        app_name_prefix=app_name_prefix,
        sample_path=resolved_sample_path,
        dataset_id=resolved_dataset_id,
        scenario_ids=scenario_id or None,
        publish_workflow=publish_workflow,
        prefer_reuse=prefer_reuse,
        force_refresh_memory=force_refresh_memory,
        max_tuning_rounds=max(0, max_tuning_rounds),
        enable_openclaw_evaluation=enable_openclaw_evaluation,
        enable_openclaw_tuning=enable_openclaw_tuning,
    )
    payload = report.to_mapping()
    payload["report_path"] = str(report_path)

    if as_json:
        _echo_json(payload)
        raise typer.Exit(code=0 if report.success else 1)

    _echo_json(payload)
    raise typer.Exit(code=0 if report.success else 1)


@app.command("build-http-service-workflow")
def build_http_service_workflow(
    name: str = typer.Option(..., help="Name for the new Dify workflow app."),
    service_url_template: str = typer.Option(
        ...,
        help="HTTP URL template. Use Dify variables like {{#start.query#}} when needed.",
    ),
    query: str = typer.Option(..., help="Validation query sent into the workflow."),
    description: str = typer.Option("", help="Description for the Dify app."),
    publish: bool = typer.Option(False, help="Publish the workflow after the real validation run."),
    as_json: bool = typer.Option(False, "--json", help="Print JSON instead of text."),
) -> None:
    settings = _settings()
    result = _http_service_workflow(settings).build_and_validate(
        app_name=name,
        validation_query=query,
        service_url_template=service_url_template,
        description=description,
        publish=publish,
    )

    payload = {
        "app_id": result.app_id,
        "app_name": result.app_name,
        "mode": result.mode,
        "draft_hash": result.draft_hash,
        "workflow_run_id": result.workflow_run_id,
        "task_id": result.task_id,
        "run_source": result.run_source,
        "run_status": result.run_status,
        "run_outputs": result.run_outputs,
        "run_error": result.run_error,
        "published": result.published,
        "published_at": result.published_at,
    }

    if as_json:
        _echo_json(payload)
        raise typer.Exit(code=0 if result.run_status == "succeeded" else 1)

    typer.echo(f"app_id={result.app_id}")
    typer.echo(f"app_name={result.app_name}")
    typer.echo(f"draft_hash={result.draft_hash}")
    typer.echo(f"workflow_run_id={result.workflow_run_id}")
    typer.echo(f"task_id={result.task_id}")
    typer.echo(f"run_source={result.run_source}")
    typer.echo(f"run_status={result.run_status}")
    typer.echo(f"published={result.published}")
    if result.run_error:
        typer.echo(f"run_error={result.run_error}")
    if result.run_outputs:
        _echo_json(result.run_outputs)
    raise typer.Exit(code=0 if result.run_status == "succeeded" else 1)


@app.command("build-tool-workflow")
def build_tool_workflow(
    name: str = typer.Option(..., help="Name for the new Dify workflow app."),
    query: str = typer.Option(..., help="Validation query sent into the workflow."),
    provider_id: str = typer.Option(..., help="Tool provider id."),
    provider_type: str = typer.Option(..., help="Tool provider type, for example builtin or workflow."),
    provider_name: str = typer.Option(..., help="Tool provider name."),
    tool_name: str = typer.Option(..., help="Tool name."),
    tool_label: str = typer.Option(..., help="Tool label used as the node title."),
    tool_description: str = typer.Option("", help="Tool description."),
    tool_parameters_json: str = typer.Option("{}", help="JSON object for tool parameters."),
    tool_parameters_file: Path | None = typer.Option(
        None,
        help="Path to a JSON file containing tool parameters. Takes precedence over --tool-parameters-json.",
    ),
    description: str = typer.Option("", help="Description for the Dify app."),
    publish: bool = typer.Option(False, help="Publish the workflow after the real validation run."),
    as_json: bool = typer.Option(False, "--json", help="Print JSON instead of text."),
) -> None:
    settings = _settings()
    try:
        raw_parameters = (
            tool_parameters_file.read_text(encoding="utf-8")
            if tool_parameters_file is not None
            else tool_parameters_json
        )
        parsed_parameters = json.loads(raw_parameters)
    except json.JSONDecodeError as exc:
        source = "--tool-parameters-file" if tool_parameters_file is not None else "--tool-parameters-json"
        raise typer.BadParameter(f"Invalid {source}: {exc}") from exc
    if not isinstance(parsed_parameters, dict):
        source = "--tool-parameters-file" if tool_parameters_file is not None else "--tool-parameters-json"
        raise typer.BadParameter(f"{source} must decode to a JSON object.")

    result = _tool_workflow(settings).build_and_validate(
        app_name=name,
        validation_query=query,
        provider_id=provider_id,
        provider_type=provider_type,
        provider_name=provider_name,
        tool_name=tool_name,
        tool_label=tool_label,
        tool_description=tool_description,
        tool_parameters=parsed_parameters,
        description=description,
        publish=publish,
    )

    payload = {
        "app_id": result.app_id,
        "app_name": result.app_name,
        "mode": result.mode,
        "draft_hash": result.draft_hash,
        "workflow_run_id": result.workflow_run_id,
        "task_id": result.task_id,
        "run_source": result.run_source,
        "run_status": result.run_status,
        "run_outputs": result.run_outputs,
        "run_error": result.run_error,
        "published": result.published,
        "published_at": result.published_at,
    }

    if as_json:
        _echo_json(payload)
        raise typer.Exit(code=0 if result.run_status == "succeeded" else 1)

    typer.echo(f"app_id={result.app_id}")
    typer.echo(f"app_name={result.app_name}")
    typer.echo(f"draft_hash={result.draft_hash}")
    typer.echo(f"workflow_run_id={result.workflow_run_id}")
    typer.echo(f"task_id={result.task_id}")
    typer.echo(f"run_source={result.run_source}")
    typer.echo(f"run_status={result.run_status}")
    typer.echo(f"published={result.published}")
    if result.run_error:
        typer.echo(f"run_error={result.run_error}")
    if result.run_outputs:
        _echo_json(result.run_outputs)
    raise typer.Exit(code=0 if result.run_status == "succeeded" else 1)


@app.command("validate-sample-knowledge-base")
def validate_sample_knowledge_base(
    sample_path: Path = typer.Option(
        ...,
        help="Path to a sample text file that will be uploaded into a temporary dataset.",
    ),
    app_name: str = typer.Option(..., help="Name for the validation workflow app."),
    query: str = typer.Option(..., help="Validation query for dataset hit testing and workflow run."),
    description: str = typer.Option("", help="Description for the Dify app."),
    publish_workflow: bool = typer.Option(False, help="Publish the validation workflow after it succeeds."),
    workflow_mode: str = typer.Option(
        "native",
        help="Workflow validation mode: native or api-retrieval.",
    ),
    as_json: bool = typer.Option(False, "--json", help="Print JSON instead of text."),
) -> None:
    settings = _settings()
    normalized_mode = workflow_mode.strip().lower()
    if normalized_mode not in {"native", "api-retrieval"}:
        raise typer.BadParameter("workflow-mode must be 'native' or 'api-retrieval'.")
    result = _knowledge_validation(settings).create_sample_dataset_and_validate(
        sample_path=sample_path,
        validation_query=query,
        app_name=app_name,
        description=description,
        publish_workflow=publish_workflow,
        workflow_mode=normalized_mode,
    )

    payload = {
        "dataset_id": result.dataset_id,
        "dataset_name": result.dataset_name,
        "document_id": result.document_id,
        "document_name": result.document_name,
        "indexing_status": result.indexing_status,
        "query": result.query,
        "workflow_mode": normalized_mode,
        "retrieval_model": result.retrieval_model,
        "hit_testing": result.hit_testing,
        "workflow": None
        if result.workflow_result is None
        else {
            "app_id": result.workflow_result.app_id,
            "app_name": result.workflow_result.app_name,
            "mode": result.workflow_result.mode,
            "draft_hash": result.workflow_result.draft_hash,
            "workflow_run_id": result.workflow_result.workflow_run_id,
            "task_id": result.workflow_result.task_id,
            "run_source": result.workflow_result.run_source,
            "run_status": result.workflow_result.run_status,
            "run_outputs": result.workflow_result.run_outputs,
            "run_error": result.workflow_result.run_error,
            "published": result.workflow_result.published,
            "published_at": result.workflow_result.published_at,
        },
    }

    workflow_status = result.workflow_result.run_status if result.workflow_result else None
    success = result.indexing_status == "completed" and workflow_status == "succeeded"

    if as_json:
        _echo_json(payload)
        raise typer.Exit(code=0 if success else 1)

    typer.echo(f"dataset_id={result.dataset_id}")
    typer.echo(f"dataset_name={result.dataset_name}")
    typer.echo(f"document_id={result.document_id}")
    typer.echo(f"document_name={result.document_name}")
    typer.echo(f"indexing_status={result.indexing_status}")
    typer.echo(f"query={result.query}")
    typer.echo(f"workflow_mode={normalized_mode}")
    _echo_json(result.hit_testing)
    if result.workflow_result is not None:
        typer.echo(f"workflow_app_id={result.workflow_result.app_id}")
        typer.echo(f"workflow_run_source={result.workflow_result.run_source}")
        typer.echo(f"workflow_run_status={result.workflow_result.run_status}")
        if result.workflow_result.run_outputs:
            _echo_json(result.workflow_result.run_outputs)
        if result.workflow_result.run_error:
            typer.echo(f"workflow_run_error={result.workflow_result.run_error}")
    raise typer.Exit(code=0 if success else 1)


@app.command("build-workflow-from-spec")
def build_workflow_from_spec(
    spec_path: Path = typer.Option(..., help="Path to a JSON or YAML workflow spec file."),
    as_json: bool = typer.Option(False, "--json", help="Print JSON instead of text."),
) -> None:
    settings = _settings()
    spec = _load_spec_file(spec_path)
    result = _workflow_spec(settings).build_and_validate(spec)

    payload = {
        "app_id": result.app_id,
        "app_name": result.app_name,
        "mode": result.mode,
        "draft_hash": result.draft_hash,
        "workflow_run_id": result.workflow_run_id,
        "task_id": result.task_id,
        "run_source": result.run_source,
        "run_status": result.run_status,
        "run_outputs": result.run_outputs,
        "run_error": result.run_error,
        "published": result.published,
        "published_at": result.published_at,
    }

    if as_json:
        _echo_json(payload)
        raise typer.Exit(code=0 if result.run_status == "succeeded" else 1)

    typer.echo(f"app_id={result.app_id}")
    typer.echo(f"app_name={result.app_name}")
    typer.echo(f"draft_hash={result.draft_hash}")
    typer.echo(f"workflow_run_id={result.workflow_run_id}")
    typer.echo(f"task_id={result.task_id}")
    typer.echo(f"run_source={result.run_source}")
    typer.echo(f"run_status={result.run_status}")
    typer.echo(f"published={result.published}")
    if result.run_error:
        typer.echo(f"run_error={result.run_error}")
    if result.run_outputs:
        _echo_json(result.run_outputs)
    raise typer.Exit(code=0 if result.run_status == "succeeded" else 1)


@app.command("validate-complex-capability-workflow")
def validate_complex_capability_workflow(
    sample_path: Path = typer.Option(
        ...,
        help="Path to a sample text file that will be uploaded into a temporary dataset.",
    ),
    app_name: str = typer.Option(..., help="Name for the validation workflow app."),
    query: str = typer.Option(..., help="Validation query for dataset testing and workflow run."),
    description: str = typer.Option("", help="Description for the Dify app."),
    publish_workflow: bool = typer.Option(False, help="Publish the validation workflow after it succeeds."),
    external_service_url: str = typer.Option(
        "https://postman-echo.com/get",
        help="External HTTP endpoint used by the probe node.",
    ),
    model_provider: str = typer.Option(
        "",
        help="Optional model provider override, for example langgenius/gemini/google.",
    ),
    model_name: str = typer.Option(
        "",
        help="Optional model name override, used together with --model-provider.",
    ),
    time_tool_provider_id: str = typer.Option(
        "time",
        help="Builtin provider id used to locate the time tool.",
    ),
    time_tool_name: str = typer.Option(
        "current_time",
        help="Tool name under the selected provider.",
    ),
    time_tool_timezone: str = typer.Option(
        "Asia/Shanghai",
        help="Timezone passed into the time tool node.",
    ),
    time_tool_format: str = typer.Option(
        "%Y-%m-%d %H:%M:%S",
        help="strftime format passed into the time tool node.",
    ),
    as_json: bool = typer.Option(False, "--json", help="Print JSON instead of text."),
) -> None:
    settings = _settings()
    if bool(model_provider.strip()) != bool(model_name.strip()):
        raise typer.BadParameter("--model-provider and --model-name must be provided together.")
    result = _complex_workflow(settings).create_sample_dataset_and_validate(
        sample_path=sample_path,
        validation_query=query,
        app_name=app_name,
        description=description,
        publish_workflow=publish_workflow,
        external_service_url=external_service_url,
        model_provider=model_provider.strip() or None,
        model_name=model_name.strip() or None,
        time_tool_provider_id=time_tool_provider_id,
        time_tool_name=time_tool_name,
        time_tool_timezone=time_tool_timezone,
        time_tool_format=time_tool_format,
    )

    payload = {
        "dataset": {
            "dataset_id": result.dataset.dataset_id,
            "dataset_name": result.dataset.dataset_name,
            "document_id": result.dataset.document_id,
            "document_name": result.dataset.document_name,
            "indexing_status": result.dataset.indexing_status,
            "query": result.dataset.query,
            "retrieval_model": result.dataset.retrieval_model,
            "hit_testing": result.dataset.hit_testing,
        },
        "external_service_url": result.external_service_url,
        "model_provider": model_provider.strip() or None,
        "model_name": model_name.strip() or None,
        "time_tool_provider_id": result.time_tool_provider_id,
        "time_tool_name": result.time_tool_name,
        "workflow": {
            "app_id": result.workflow_result.app_id,
            "app_name": result.workflow_result.app_name,
            "mode": result.workflow_result.mode,
            "draft_hash": result.workflow_result.draft_hash,
            "workflow_run_id": result.workflow_result.workflow_run_id,
            "task_id": result.workflow_result.task_id,
            "run_source": result.workflow_result.run_source,
            "run_status": result.workflow_result.run_status,
            "run_outputs": result.workflow_result.run_outputs,
            "run_error": result.workflow_result.run_error,
            "published": result.workflow_result.published,
            "published_at": result.workflow_result.published_at,
        },
    }

    success = result.dataset.indexing_status == "completed" and result.workflow_result.run_status == "succeeded"

    if as_json:
        _echo_json(payload)
        raise typer.Exit(code=0 if success else 1)

    typer.echo(f"dataset_id={result.dataset.dataset_id}")
    typer.echo(f"dataset_name={result.dataset.dataset_name}")
    typer.echo(f"document_id={result.dataset.document_id}")
    typer.echo(f"document_name={result.dataset.document_name}")
    typer.echo(f"indexing_status={result.dataset.indexing_status}")
    typer.echo(f"query={result.dataset.query}")
    typer.echo(f"external_service_url={result.external_service_url}")
    if model_provider.strip() and model_name.strip():
        typer.echo(f"model={model_provider.strip()}::{model_name.strip()}")
    typer.echo(f"time_tool_provider_id={result.time_tool_provider_id}")
    typer.echo(f"time_tool_name={result.time_tool_name}")
    _echo_json(result.dataset.hit_testing)
    typer.echo(f"workflow_app_id={result.workflow_result.app_id}")
    typer.echo(f"workflow_run_source={result.workflow_result.run_source}")
    typer.echo(f"workflow_run_status={result.workflow_result.run_status}")
    if result.workflow_result.run_outputs:
        _echo_json(result.workflow_result.run_outputs)
    if result.workflow_result.run_error:
        typer.echo(f"workflow_run_error={result.workflow_result.run_error}")
    raise typer.Exit(code=0 if success else 1)


@app.command("validate-advanced-node-suite")
def validate_advanced_node_suite(
    sample_path: Path = typer.Option(
        ...,
        help="Path to a sample text file that will be uploaded into a temporary dataset for native knowledge testing.",
    ),
    app_name_prefix: str = typer.Option(
        ...,
        help="Prefix used to create the iteration, loop, and native-knowledge workflow apps.",
    ),
    query: str = typer.Option(
        ...,
        help="Validation query used for the workflow runs and sample dataset hit testing.",
    ),
    description: str = typer.Option("", help="Description for the Dify apps."),
    publish_workflow: bool = typer.Option(False, help="Publish each validation workflow after it succeeds."),
    as_json: bool = typer.Option(False, "--json", help="Print JSON instead of text."),
) -> None:
    settings = _settings()
    result = _advanced_node_validation(settings).validate_suite(
        sample_path=sample_path,
        validation_query=query,
        app_name_prefix=app_name_prefix,
        description=description,
        publish_workflow=publish_workflow,
    )

    def workflow_payload(item) -> dict[str, object]:
        workflow = item.workflow_result
        return {
            "scenario": item.scenario,
            "app_id": workflow.app_id,
            "app_name": workflow.app_name,
            "mode": workflow.mode,
            "draft_hash": workflow.draft_hash,
            "workflow_run_id": workflow.workflow_run_id,
            "task_id": workflow.task_id,
            "run_source": workflow.run_source,
            "run_status": workflow.run_status,
            "run_outputs": workflow.run_outputs,
            "run_error": workflow.run_error,
            "published": workflow.published,
            "published_at": workflow.published_at,
        }

    payload = {
        "dataset": None
        if result.dataset is None
        else {
            "dataset_id": result.dataset.dataset_id,
            "dataset_name": result.dataset.dataset_name,
            "document_id": result.dataset.document_id,
            "document_name": result.dataset.document_name,
            "indexing_status": result.dataset.indexing_status,
            "query": result.dataset.query,
            "retrieval_model": result.dataset.retrieval_model,
            "hit_testing": result.dataset.hit_testing,
        },
        "iteration_workflow": workflow_payload(result.iteration_workflow),
        "loop_workflow": workflow_payload(result.loop_workflow),
        "native_knowledge_workflow": workflow_payload(result.native_knowledge_workflow),
    }

    success = all(
        item.workflow_result.run_status == "succeeded"
        for item in (
            result.iteration_workflow,
            result.loop_workflow,
            result.native_knowledge_workflow,
        )
    )

    if as_json:
        _echo_json(payload)
        raise typer.Exit(code=0 if success else 1)

    if result.dataset is not None:
        typer.echo(f"dataset_id={result.dataset.dataset_id}")
        typer.echo(f"dataset_name={result.dataset.dataset_name}")
        typer.echo(f"document_id={result.dataset.document_id}")
        typer.echo(f"document_name={result.dataset.document_name}")
        typer.echo(f"indexing_status={result.dataset.indexing_status}")

    for item in (
        result.iteration_workflow,
        result.loop_workflow,
        result.native_knowledge_workflow,
    ):
        workflow = item.workflow_result
        typer.echo(f"scenario={item.scenario}")
        typer.echo(f"app_id={workflow.app_id}")
        typer.echo(f"app_name={workflow.app_name}")
        typer.echo(f"run_source={workflow.run_source}")
        typer.echo(f"run_status={workflow.run_status}")
        if workflow.run_outputs:
            _echo_json(workflow.run_outputs)
        if workflow.run_error:
            typer.echo(f"run_error={workflow.run_error}")

    raise typer.Exit(code=0 if success else 1)


@app.command("build-minimal-workflow")
def build_minimal_workflow(
    name: str = typer.Option(..., help="Name for the new Dify workflow app."),
    query: str = typer.Option("请用一句话向我问好。", help="Validation query to run against the draft workflow."),
    description: str = typer.Option("", help="Description for the Dify app."),
    system_prompt: str = typer.Option(
        DEFAULT_MINIMAL_SYSTEM_PROMPT,
        help="System prompt for the LLM node.",
    ),
    user_prompt_template: str = typer.Option(
        "{{#start.query#}}",
        help="Prompt template for the user message in the LLM node.",
    ),
    publish: bool = typer.Option(False, help="Publish the workflow after the real validation run."),
    as_json: bool = typer.Option(False, "--json", help="Print JSON instead of text."),
) -> None:
    settings = _settings()
    service = MinimalWorkflowService(_dify(settings))
    result = service.build_and_validate(
        MinimalWorkflowRequest(
            app_name=name,
            validation_query=query,
            description=description,
            system_prompt=system_prompt,
            user_prompt_template=user_prompt_template,
            publish=publish,
        )
    )

    payload = {
        "app_id": result.app_id,
        "app_name": result.app_name,
        "mode": result.mode,
        "model_provider": result.model_provider,
        "model_name": result.model_name,
        "draft_hash": result.draft_hash,
        "workflow_run_id": result.workflow_run_id,
        "task_id": result.task_id,
        "run_status": result.run_status,
        "run_outputs": result.run_outputs,
        "run_error": result.run_error,
        "attempted_models": result.attempted_models,
        "published": result.published,
        "published_at": result.published_at,
    }

    if as_json:
        _echo_json(payload)
        raise typer.Exit(code=0 if result.run_status == "succeeded" else 1)

    typer.echo(f"app_id={result.app_id}")
    typer.echo(f"app_name={result.app_name}")
    typer.echo(f"model={result.model_provider}::{result.model_name}")
    typer.echo(f"draft_hash={result.draft_hash}")
    typer.echo(f"workflow_run_id={result.workflow_run_id}")
    typer.echo(f"task_id={result.task_id}")
    typer.echo(f"run_status={result.run_status}")
    typer.echo(f"attempted_models={len(result.attempted_models)}")
    typer.echo(f"published={result.published}")
    if result.run_error:
        typer.echo(f"run_error={result.run_error}")
    if result.run_outputs:
        _echo_json(result.run_outputs)
    raise typer.Exit(code=0 if result.run_status == "succeeded" else 1)


@app.command("list-component-templates")
def list_component_templates(
    as_json: bool = typer.Option(False, "--json", help="Print JSON instead of text."),
) -> None:
    settings = _settings()
    items = [item.to_mapping() for item in _component_library(settings).list_templates()]
    if as_json:
        _echo_json(items)
        raise typer.Exit(code=0)

    for item in items:
        typer.echo(
            f"{item['component_id']} | {item['generation_mode']} | {item['title']} | {item['summary']}"
        )
    raise typer.Exit(code=0)


@app.command("generate-component-bundle")
def generate_component_bundle(
    output_dir: Path | None = typer.Option(None, help="Output directory for the generated component bundle."),
    service_base_url: str = typer.Option(
        "http://host.docker.internal:18921",
        help="Base URL used by generated HTTP-service components.",
    ),
    as_json: bool = typer.Option(False, "--json", help="Print JSON instead of text."),
) -> None:
    settings = _settings()
    target_dir = output_dir or (settings.project_root / "runtime" / "component-bundles" / "default")
    bundle_path = _component_library(settings).generate_bundle(
        output_dir=target_dir,
        service_base_url=service_base_url,
    )
    payload = {
        "bundle_path": str(bundle_path),
        "service_base_url": service_base_url,
        "component_count": len(_component_library(settings).list_templates()),
    }
    if as_json:
        _echo_json(payload)
        raise typer.Exit(code=0)

    _echo_json(payload)
    raise typer.Exit(code=0)


@app.command("build-component-workflows")
def build_component_workflows(
    component_id: list[str] = typer.Option(
        [],
        "--component-id",
        help="Repeat this option to build a subset of component ids. Builds all by default.",
    ),
    service_base_url: str = typer.Option(
        "http://host.docker.internal:18921",
        help="Base URL used by HTTP-service components.",
    ),
    app_name_prefix: str = typer.Option("", help="Optional prefix for generated app names."),
    model_profile: str = typer.Option("small_text", help="Preferred model profile for generated components."),
    publish: bool = typer.Option(False, help="Publish generated workflows after validation."),
    as_json: bool = typer.Option(False, "--json", help="Print JSON instead of text."),
) -> None:
    settings = _settings()
    results = _component_library(settings).build_components(
        component_ids=component_id,
        service_base_url=service_base_url,
        app_name_prefix=app_name_prefix,
        publish=publish,
        model_profile=model_profile,
    )
    payload = [item.to_mapping() for item in results]
    success = all(item.run_status == "succeeded" for item in results)

    if as_json:
        _echo_json(payload)
        raise typer.Exit(code=0 if success else 1)

    _echo_json(payload)
    raise typer.Exit(code=0 if success else 1)


def main() -> None:
    app()


if __name__ == "__main__":
    main()
