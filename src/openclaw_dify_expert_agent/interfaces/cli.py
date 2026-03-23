from __future__ import annotations

import json
from pathlib import Path

import yaml

import typer

from openclaw_dify_expert_agent.application.services.bootstrap import BootstrapService
from openclaw_dify_expert_agent.application.services.advanced_node_validation import (
    AdvancedNodeValidationService,
)
from openclaw_dify_expert_agent.application.services.complex_capability_workflow import (
    ComplexCapabilityWorkflowService,
)
from openclaw_dify_expert_agent.application.services.healthcheck import HealthcheckService
from openclaw_dify_expert_agent.application.services.http_service_workflow import HttpServiceWorkflowService
from openclaw_dify_expert_agent.application.services.knowledge_validation import KnowledgeValidationService
from openclaw_dify_expert_agent.application.services.minimal_workflow import MinimalWorkflowService
from openclaw_dify_expert_agent.application.services.tool_workflow import ToolWorkflowService
from openclaw_dify_expert_agent.application.services.workspace_resources import WorkspaceResourceCatalogService
from openclaw_dify_expert_agent.application.services.workflow_blocks import WorkflowBlockCatalogService
from openclaw_dify_expert_agent.application.services.workflow_snapshots import WorkflowBlockSnapshotService
from openclaw_dify_expert_agent.application.services.workflow_spec import WorkflowSpecService
from openclaw_dify_expert_agent.domain.models import ProbeResult
from openclaw_dify_expert_agent.domain.workflow import (
    DEFAULT_MINIMAL_SYSTEM_PROMPT,
    MinimalWorkflowRequest,
)
from openclaw_dify_expert_agent.domain.workflow_spec import WorkflowSpec
from openclaw_dify_expert_agent.infrastructure.config.settings import Settings
from openclaw_dify_expert_agent.infrastructure.dify.block_catalog import load_block_catalog
from openclaw_dify_expert_agent.infrastructure.dify.client import DifyClient
from openclaw_dify_expert_agent.infrastructure.dify.graph_factory import DEFAULT_WORKFLOW_FEATURES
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


def _print_probe(probe: ProbeResult) -> None:
    metadata = f" | metadata={probe.metadata}" if probe.metadata else ""
    typer.echo(f"[{probe.status.value.upper()}] {probe.name}: {probe.detail}{metadata}")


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


@app.command()
def bootstrap(install_skill: bool = typer.Option(False, help="Install the skill into the real OpenClaw workspace.")) -> None:
    settings = _settings()
    service = BootstrapService(_openclaw(settings), settings.project_root)
    for result in service.bootstrap(install_skill=install_skill):
        _print_probe(result)


@app.command()
def health(as_json: bool = typer.Option(False, "--json", help="Print JSON instead of text.")) -> None:
    settings = _settings()
    service = HealthcheckService(_openclaw(settings), _dify(settings))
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
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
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
        typer.echo(json.dumps(payload, ensure_ascii=True, indent=2))
        raise typer.Exit(code=0)

    for probe in catalog.probes:
        _print_probe(probe)
    typer.echo(f"tool_counts={payload['tool_counts']}")
    typer.echo(f"datasource_plugin_count={payload['datasource_plugin_count']}")
    typer.echo(f"dataset_count={payload['dataset_count']}")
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
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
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
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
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
        typer.echo(json.dumps(result.run_outputs, ensure_ascii=False, indent=2))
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
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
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
        typer.echo(json.dumps(result.run_outputs, ensure_ascii=False, indent=2))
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
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
        raise typer.Exit(code=0 if success else 1)

    typer.echo(f"dataset_id={result.dataset_id}")
    typer.echo(f"dataset_name={result.dataset_name}")
    typer.echo(f"document_id={result.document_id}")
    typer.echo(f"document_name={result.document_name}")
    typer.echo(f"indexing_status={result.indexing_status}")
    typer.echo(f"query={result.query}")
    typer.echo(f"workflow_mode={normalized_mode}")
    typer.echo(json.dumps(result.hit_testing, ensure_ascii=False, indent=2))
    if result.workflow_result is not None:
        typer.echo(f"workflow_app_id={result.workflow_result.app_id}")
        typer.echo(f"workflow_run_source={result.workflow_result.run_source}")
        typer.echo(f"workflow_run_status={result.workflow_result.run_status}")
        if result.workflow_result.run_outputs:
            typer.echo(json.dumps(result.workflow_result.run_outputs, ensure_ascii=False, indent=2))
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
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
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
        typer.echo(json.dumps(result.run_outputs, ensure_ascii=False, indent=2))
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
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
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
    typer.echo(json.dumps(result.dataset.hit_testing, ensure_ascii=False, indent=2))
    typer.echo(f"workflow_app_id={result.workflow_result.app_id}")
    typer.echo(f"workflow_run_source={result.workflow_result.run_source}")
    typer.echo(f"workflow_run_status={result.workflow_result.run_status}")
    if result.workflow_result.run_outputs:
        typer.echo(json.dumps(result.workflow_result.run_outputs, ensure_ascii=False, indent=2))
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
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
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
            typer.echo(json.dumps(workflow.run_outputs, ensure_ascii=False, indent=2))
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
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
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
        typer.echo(json.dumps(result.run_outputs, ensure_ascii=False, indent=2))
    raise typer.Exit(code=0 if result.run_status == "succeeded" else 1)


def main() -> None:
    app()


if __name__ == "__main__":
    main()
