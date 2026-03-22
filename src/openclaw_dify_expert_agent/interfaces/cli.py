from __future__ import annotations

import json
from pathlib import Path

import yaml

import typer

from openclaw_dify_expert_agent.application.services.bootstrap import BootstrapService
from openclaw_dify_expert_agent.application.services.healthcheck import HealthcheckService
from openclaw_dify_expert_agent.application.services.minimal_workflow import MinimalWorkflowService
from openclaw_dify_expert_agent.application.services.workflow_blocks import WorkflowBlockCatalogService
from openclaw_dify_expert_agent.application.services.workflow_snapshots import WorkflowBlockSnapshotService
from openclaw_dify_expert_agent.application.services.workflow_spec import WorkflowSpecService
from openclaw_dify_expert_agent.domain.models import ProbeResult
from openclaw_dify_expert_agent.domain.workflow import MinimalWorkflowRequest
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
    typer.echo(f"run_status={result.run_status}")
    typer.echo(f"published={result.published}")
    if result.run_error:
        typer.echo(f"run_error={result.run_error}")
    if result.run_outputs:
        typer.echo(json.dumps(result.run_outputs, ensure_ascii=False, indent=2))
    raise typer.Exit(code=0 if result.run_status == "succeeded" else 1)


@app.command("build-minimal-workflow")
def build_minimal_workflow(
    name: str = typer.Option(..., help="Name for the new Dify workflow app."),
    query: str = typer.Option("Say hello in one sentence.", help="Validation query to run against the draft workflow."),
    description: str = typer.Option("", help="Description for the Dify app."),
    system_prompt: str = typer.Option(
        "你是一个可靠、简洁的 AI 助手。请直接回答用户问题。",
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
