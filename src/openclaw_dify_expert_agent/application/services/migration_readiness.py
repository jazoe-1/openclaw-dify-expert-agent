from __future__ import annotations

from datetime import UTC, datetime
import json
from pathlib import Path
import sys
from urllib.parse import urlparse

from openclaw_dify_expert_agent.application.services.dify_capability_surface import (
    DifyCapabilitySurfaceService,
)
from openclaw_dify_expert_agent.application.services.expert_state import ExpertStateService
from openclaw_dify_expert_agent.application.services.artifact_lifecycle_governor import (
    ARTIFACT_LIFECYCLE_QUARANTINED,
)
from openclaw_dify_expert_agent.domain.expert import ExplorationMemory, WorkflowArtifactRecord
from openclaw_dify_expert_agent.domain.migration import (
    ArtifactMigrationAudit,
    MIGRATION_SEVERITY_ERROR,
    MIGRATION_SEVERITY_INFO,
    MIGRATION_SEVERITY_WARN,
    MigrationIssue,
    MigrationReadinessReport,
)
from openclaw_dify_expert_agent.domain.models import ProbeStatus
from openclaw_dify_expert_agent.infrastructure.config.settings import LOCAL_DIFY_HOSTS, Settings
from openclaw_dify_expert_agent.infrastructure.dify.client import DifyClient


class MigrationReadinessService:
    TOOL_KINDS = ("builtin", "api", "workflow", "mcp")

    def __init__(
        self,
        settings: Settings,
        *,
        dify: DifyClient,
        state: ExpertStateService,
        capability_surface: DifyCapabilitySurfaceService | None = None,
    ) -> None:
        self._settings = settings
        self._dify = dify
        self._state = state
        self._capability_surface = capability_surface or DifyCapabilitySurfaceService()

    def audit(self, *, bundle_path: Path | None = None) -> MigrationReadinessReport:
        memory, artifacts, source, source_bundle_path = self._load_source(bundle_path=bundle_path)
        report = MigrationReadinessReport(
            generated_at=datetime.now(UTC).isoformat(),
            source=source,
            source_bundle_path=None if source_bundle_path is None else str(source_bundle_path),
            current_dify_base_url=self._settings.dify_base_url,
            source_dify_base_url=None if memory is None else memory.dify_base_url or None,
            workflow_service_api_base_url=self._settings.workflow_service_api_base_url or "",
            workflow_host_alias=self._settings.dify_workflow_host_alias or "",
            install_manifest_path=str(self._install_manifest_path()),
            artifact_count=len(artifacts),
        )

        report.issues.extend(self._audit_install_manifest())
        if memory is not None and memory.dify_base_url and memory.dify_base_url != self._settings.dify_base_url:
            report.issues.append(
                MigrationIssue(
                    severity=MIGRATION_SEVERITY_WARN,
                    code="dify_base_url_changed",
                    message=(
                        "The expert-state bundle was created from a different Dify base URL. "
                        "Existing app, dataset, and tool ids may not match this environment."
                    ),
                    details={
                        "source_dify_base_url": memory.dify_base_url,
                        "current_dify_base_url": self._settings.dify_base_url,
                    },
                )
            )

        login_probe = self._dify.login()
        if login_probe.status == ProbeStatus.ERROR:
            report.issues.append(
                MigrationIssue(
                    severity=MIGRATION_SEVERITY_ERROR,
                    code="dify_login_failed",
                    message=f"Dify login failed: {login_probe.detail}",
                )
            )
            if artifacts:
                report.issues.append(
                    MigrationIssue(
                        severity=MIGRATION_SEVERITY_WARN,
                        code="artifact_checks_skipped",
                        message="Artifact dependency checks were skipped because Dify login is not ready.",
                        details={"artifact_count": len(artifacts)},
                    )
                )
            for artifact in artifacts:
                report.artifacts.append(self._audit_artifact_local_only(artifact))
            return self._finalize_report(report)

        apps_probe, apps = self._dify.list_all_apps(limit=100, max_pages=20)
        app_index = self._id_index(apps) if apps_probe.status != ProbeStatus.ERROR else None
        if apps_probe.status == ProbeStatus.ERROR:
            report.issues.append(
                MigrationIssue(
                    severity=MIGRATION_SEVERITY_WARN,
                    code="apps_unverifiable",
                    message=f"Unable to verify Dify apps in the target environment: {apps_probe.detail}",
                )
            )

        datasets_probe, datasets = self._dify.list_datasets()
        dataset_index = self._id_index(datasets) if datasets_probe.status != ProbeStatus.ERROR else None
        if datasets_probe.status == ProbeStatus.ERROR:
            report.issues.append(
                MigrationIssue(
                    severity=MIGRATION_SEVERITY_WARN,
                    code="datasets_unverifiable",
                    message=f"Unable to verify Dify datasets in the target environment: {datasets_probe.detail}",
                )
            )

        tools_by_kind: dict[str, list[dict[str, object]]] = {}
        tool_probe_errors: list[str] = []
        for kind in self.TOOL_KINDS:
            tool_probe, tool_items = self._dify.list_tools(kind)
            if tool_probe.status == ProbeStatus.ERROR:
                tool_probe_errors.append(f"{kind}: {tool_probe.detail}")
            else:
                tools_by_kind[kind] = tool_items

        tool_index: set[tuple[str, str]] | None = None
        if not tool_probe_errors:
            surface = self._capability_surface.build(
                tools_by_kind=tools_by_kind,
                datasource_plugins=[],
                datasets=datasets,
                block_types=[],
            )
            tool_index = {
                (item.provider_id.strip().lower(), item.tool_name.strip().lower())
                for item in surface.tool_capabilities
                if item.provider_id and item.tool_name
            }
        else:
            report.issues.append(
                MigrationIssue(
                    severity=MIGRATION_SEVERITY_WARN,
                    code="tools_unverifiable",
                    message="Unable to verify tool bindings in the target environment.",
                    details={"errors": tool_probe_errors},
                )
            )

        if not artifacts:
            report.issues.append(
                MigrationIssue(
                    severity=MIGRATION_SEVERITY_INFO,
                    code="no_artifacts",
                    message="No reusable workflow artifacts were found to audit.",
                )
            )
            return self._finalize_report(report)

        for artifact in artifacts:
            report.artifacts.append(
                self._audit_artifact(
                    artifact=artifact,
                    app_index=app_index,
                    dataset_index=dataset_index,
                    tool_index=tool_index,
                )
            )
        return self._finalize_report(report)

    def quarantine_local_dependency_drifts(self) -> tuple[MigrationReadinessReport, list[WorkflowArtifactRecord]]:
        report = self.audit()
        audits_by_record_id = {item.record_id: item for item in report.artifacts}
        updated_records: list[WorkflowArtifactRecord] = []
        for artifact in self._state.list_workflow_artifacts():
            audit = audits_by_record_id.get(artifact.record_id)
            if audit is None:
                continue
            error_codes = [item.code for item in audit.issues if item.severity == MIGRATION_SEVERITY_ERROR]
            if not error_codes:
                continue
            updated = WorkflowArtifactRecord.from_mapping(artifact.to_mapping())
            updated.lifecycle_status = ARTIFACT_LIFECYCLE_QUARANTINED
            updated.lifecycle_reason = self._dependency_drift_reason(error_codes)
            updated.lifecycle_checked_at = report.generated_at
            tags = {str(item).strip() for item in updated.lifecycle_tags if str(item).strip()}
            tags.add("migration-drift")
            for code in error_codes:
                tags.add(f"migration:{code}")
            updated.lifecycle_tags = sorted(tags)
            self._state.upsert_workflow_artifact(updated)
            updated_records.append(updated)
        return report, updated_records

    def _audit_install_manifest(self) -> list[MigrationIssue]:
        manifest_path = self._install_manifest_path()
        if not manifest_path.exists():
            return [
                MigrationIssue(
                    severity=MIGRATION_SEVERITY_WARN,
                    code="install_manifest_missing",
                    message="Installed skill manifest was not found in the OpenClaw workspace. Rerun `ocde install-skill` after migration.",
                    details={"manifest_path": str(manifest_path)},
                )
            ]

        try:
            payload = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return [
                MigrationIssue(
                    severity=MIGRATION_SEVERITY_WARN,
                    code="install_manifest_invalid",
                    message=f"Installed skill manifest could not be read cleanly: {exc}",
                    details={"manifest_path": str(manifest_path)},
                )
            ]

        issues: list[MigrationIssue] = []
        recorded_root = str(payload.get("project_root") or "").strip()
        if recorded_root and Path(recorded_root) != self._settings.project_root:
            issues.append(
                MigrationIssue(
                    severity=MIGRATION_SEVERITY_WARN,
                    code="install_manifest_project_mismatch",
                    message="Installed skill manifest still points at a different project checkout.",
                    details={
                        "manifest_path": str(manifest_path),
                        "recorded_project_root": recorded_root,
                        "current_project_root": str(self._settings.project_root),
                    },
                )
            )

        recorded_python = str(payload.get("python_path") or "").strip()
        if recorded_python and Path(recorded_python) != Path(sys.executable):
            issues.append(
                MigrationIssue(
                    severity=MIGRATION_SEVERITY_WARN,
                    code="install_manifest_python_mismatch",
                    message="Installed skill manifest points at a different Python interpreter.",
                    details={
                        "manifest_path": str(manifest_path),
                        "recorded_python_path": recorded_python,
                        "current_python_path": sys.executable,
                    },
                )
            )
        return issues

    def _audit_artifact(
        self,
        *,
        artifact: WorkflowArtifactRecord,
        app_index: dict[str, dict[str, object]] | None,
        dataset_index: dict[str, dict[str, object]] | None,
        tool_index: set[tuple[str, str]] | None,
    ) -> ArtifactMigrationAudit:
        audit = ArtifactMigrationAudit(
            record_id=artifact.record_id,
            app_id=artifact.app_id,
            app_name=artifact.app_name,
            blueprint_id=artifact.blueprint_id,
            scenario=artifact.scenario,
        )
        if app_index is not None and artifact.app_id and artifact.app_id not in app_index:
            audit.issues.append(
                MigrationIssue(
                    severity=MIGRATION_SEVERITY_ERROR,
                    code="missing_app",
                    message=f"Bound app id {artifact.app_id} was not found in the target Dify environment.",
                    scope="artifact",
                )
            )

        if dataset_index is not None:
            for dataset_id in artifact.bound_dataset_ids:
                if dataset_id and dataset_id not in dataset_index:
                    audit.issues.append(
                        MigrationIssue(
                            severity=MIGRATION_SEVERITY_ERROR,
                            code="missing_dataset",
                            message=f"Bound dataset id {dataset_id} was not found in the target Dify environment.",
                            scope="artifact",
                        )
                    )

        if tool_index is not None:
            for binding in artifact.bound_tool_ids:
                provider_id, tool_name = self._parse_bound_tool(binding)
                if provider_id is None or tool_name is None:
                    audit.issues.append(
                        MigrationIssue(
                            severity=MIGRATION_SEVERITY_WARN,
                            code="invalid_tool_binding",
                            message=f"Tool binding `{binding}` could not be parsed cleanly.",
                            scope="artifact",
                        )
                    )
                    continue
                if (provider_id.lower(), tool_name.lower()) not in tool_index:
                    audit.issues.append(
                        MigrationIssue(
                            severity=MIGRATION_SEVERITY_ERROR,
                            code="missing_tool",
                            message=f"Bound tool {provider_id}::{tool_name} was not found in the target Dify environment.",
                            scope="artifact",
                        )
                    )

        for url in artifact.external_service_urls:
            issue = self._audit_external_service_url(url=url)
            if issue is not None:
                audit.issues.append(issue)

        if artifact.published and artifact.published_certified is False:
            audit.issues.append(
                MigrationIssue(
                    severity=MIGRATION_SEVERITY_WARN,
                    code="published_not_certified",
                    message="Artifact was published before but did not pass published-runtime certification.",
                    scope="artifact",
                )
            )
        if artifact.lifecycle_status and artifact.lifecycle_status != "active":
            audit.issues.append(
                MigrationIssue(
                    severity=MIGRATION_SEVERITY_WARN,
                    code="artifact_not_active",
                    message=f"Artifact lifecycle status is `{artifact.lifecycle_status}`.",
                    scope="artifact",
                    details={"lifecycle_reason": artifact.lifecycle_reason},
                )
            )
        audit.contained_by_quarantine = self._artifact_contained_by_quarantine(artifact, audit)
        audit.remediation_steps = self._artifact_remediation_steps(audit)
        return audit

    def _audit_artifact_local_only(self, artifact: WorkflowArtifactRecord) -> ArtifactMigrationAudit:
        audit = ArtifactMigrationAudit(
            record_id=artifact.record_id,
            app_id=artifact.app_id,
            app_name=artifact.app_name,
            blueprint_id=artifact.blueprint_id,
            scenario=artifact.scenario,
        )
        for url in artifact.external_service_urls:
            issue = self._audit_external_service_url(url=url)
            if issue is not None:
                audit.issues.append(issue)
        if artifact.published and artifact.published_certified is False:
            audit.issues.append(
                MigrationIssue(
                    severity=MIGRATION_SEVERITY_WARN,
                    code="published_not_certified",
                    message="Artifact was published before but did not pass published-runtime certification.",
                    scope="artifact",
                )
            )
        if artifact.lifecycle_status and artifact.lifecycle_status != "active":
            audit.issues.append(
                MigrationIssue(
                    severity=MIGRATION_SEVERITY_WARN,
                    code="artifact_not_active",
                    message=f"Artifact lifecycle status is `{artifact.lifecycle_status}`.",
                    scope="artifact",
                    details={"lifecycle_reason": artifact.lifecycle_reason},
                )
            )
        audit.contained_by_quarantine = self._artifact_contained_by_quarantine(artifact, audit)
        audit.remediation_steps = self._artifact_remediation_steps(audit)
        return audit

    def _finalize_report(self, report: MigrationReadinessReport) -> MigrationReadinessReport:
        for artifact in report.artifacts:
            if not artifact.remediation_steps:
                artifact.remediation_steps = self._artifact_remediation_steps(artifact)
        report.recommended_actions = self._report_recommended_actions(report)
        return report

    def _audit_external_service_url(self, *, url: str) -> MigrationIssue | None:
        parsed = urlparse(url)
        host = (parsed.hostname or "").strip().lower()
        scheme = (parsed.scheme or "").strip().lower()
        runtime_url = self._dify.normalize_workflow_runtime_url(url)
        if scheme not in {"http", "https"}:
            return MigrationIssue(
                severity=MIGRATION_SEVERITY_WARN,
                code="external_service_non_http",
                message=f"External service URL `{url}` is not an HTTP(S) endpoint.",
                scope="artifact",
                details={"runtime_url": runtime_url},
            )
        if host in LOCAL_DIFY_HOSTS:
            severity = (
                MIGRATION_SEVERITY_WARN
                if self._current_dify_is_local()
                else MIGRATION_SEVERITY_ERROR
            )
            return MigrationIssue(
                severity=severity,
                code="external_service_localhost",
                message=(
                    f"External service URL `{url}` uses localhost/loopback and is environment-specific."
                ),
                scope="artifact",
                details={"runtime_url": runtime_url},
            )
        configured_alias = (self._settings.dify_workflow_host_alias or "").strip().lower()
        if host in {"host.docker.internal", configured_alias}:
            return MigrationIssue(
                severity=MIGRATION_SEVERITY_WARN,
                code="external_service_host_alias",
                message=(
                    f"External service URL `{url}` depends on a container host alias and should be rechecked after migration."
                ),
                scope="artifact",
                details={"runtime_url": runtime_url},
            )
        return None

    def _load_source(
        self,
        *,
        bundle_path: Path | None,
    ) -> tuple[ExplorationMemory | None, list[WorkflowArtifactRecord], str, Path | None]:
        if bundle_path is None:
            return self._state.load_exploration_memory(), self._state.list_workflow_artifacts(), "local_state", None

        payload = json.loads(bundle_path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("Expert state bundle must be a JSON object.")
        memory_payload = payload.get("exploration_memory")
        memory = ExplorationMemory.from_mapping(memory_payload) if isinstance(memory_payload, dict) else None
        artifacts_payload = payload.get("workflow_artifacts")
        artifacts = [
            WorkflowArtifactRecord.from_mapping(item)
            for item in (artifacts_payload or [])
            if isinstance(item, dict)
        ]
        return memory, artifacts, "bundle", bundle_path

    def _install_manifest_path(self) -> Path:
        return self._settings.skill_install_dir / ".ocde-install.json"

    def _current_dify_is_local(self) -> bool:
        parsed = urlparse(self._settings.dify_base_url)
        return (parsed.hostname or "").strip().lower() in LOCAL_DIFY_HOSTS

    @staticmethod
    def _id_index(items: list[dict[str, object]]) -> dict[str, dict[str, object]]:
        index: dict[str, dict[str, object]] = {}
        for item in items:
            if not isinstance(item, dict):
                continue
            item_id = str(item.get("id") or "").strip()
            if item_id:
                index[item_id] = item
        return index

    @staticmethod
    def _parse_bound_tool(value: str) -> tuple[str | None, str | None]:
        provider_id, _, tool_name = value.partition("::")
        normalized_provider = provider_id.strip() or None
        normalized_tool = tool_name.strip() or None
        return normalized_provider, normalized_tool

    @staticmethod
    def _dependency_drift_reason(error_codes: list[str]) -> str:
        normalized = sorted({str(item).strip() for item in error_codes if str(item).strip()})
        if not normalized:
            return "Artifact failed migration readiness checks and should not be reused until dependencies are rebound."
        return (
            "Artifact failed migration readiness checks and should not be reused until dependencies are rebound: "
            + ", ".join(normalized)
        )

    def _report_recommended_actions(self, report: MigrationReadinessReport) -> list[str]:
        actions: list[str] = []
        for code in self._issue_code_sequence(report.issues):
            actions.extend(self._report_actions_for_issue_code(code))
        for code in self._issue_code_sequence(
            issue
            for artifact in report.artifacts
            for issue in artifact.issues
        ):
            actions.extend(self._aggregate_artifact_actions_for_issue_code(code, report))
        if report.source == "local_state" and any(
            not artifact.contained_by_quarantine
            and any(issue.severity == MIGRATION_SEVERITY_ERROR for issue in artifact.issues)
            for artifact in report.artifacts
        ):
            actions.append(
                "Run `ocde quarantine-migration-drifts --json` to quarantine locally stored artifacts that still have hard dependency drift before reuse routing sees them again."
            )
        if report.contained_artifact_count > 0:
            actions.append(
                f"{report.contained_artifact_count} artifact(s) already have migration drift contained by quarantine. Rebuild or rebind them only if you still want to recover those reusable assets."
            )
            actions.append(
                "If you no longer need those quarantined historical assets, run `ocde prune-migration-drift-artifacts --apply --json` to back them up and remove them from the local registry."
            )
        return self._dedupe_preserving_order(actions)

    def _report_actions_for_issue_code(self, code: str) -> list[str]:
        if code in {
            "install_manifest_missing",
            "install_manifest_invalid",
            "install_manifest_project_mismatch",
            "install_manifest_python_mismatch",
        }:
            return [
                "Run `ocde install-skill` on this machine so the installed skill manifest points at the current checkout and Python interpreter."
            ]
        if code == "dify_base_url_changed":
            return [
                "Treat imported app, dataset, and tool ids as environment-specific after the Dify base URL changes. Rebind or rebuild any artifact that still fails against the target Dify."
            ]
        if code == "dify_login_failed":
            return [
                "Fix Dify credentials or network reachability first, then rerun `ocde health --json` and `ocde audit-migration-readiness --json`."
            ]
        if code in {"apps_unverifiable", "datasets_unverifiable", "tools_unverifiable"}:
            return [
                "Verify that the target Dify account has enough permissions to list apps, datasets, and tools, then rerun the migration audit."
            ]
        if code == "artifact_checks_skipped":
            return [
                "Do not trust imported reusable artifacts until dependency checks can run successfully against the target Dify environment."
            ]
        return []

    def _aggregate_artifact_actions_for_issue_code(
        self,
        code: str,
        report: MigrationReadinessReport,
    ) -> list[str]:
        affected_count = self._affected_artifact_count(report, code)
        if affected_count <= 0:
            return []
        if code == "missing_app":
            return [
                "Rebuild or re-sync artifacts whose bound Dify app ids are missing. For bounded single-app blueprints you can target an existing app with `ocde run-expert-task --target-app-id <app_id>`; multi-app blueprints should be rebuilt in the target environment."
            ]
        if code == "missing_dataset":
            return [
                f"Recreate or rebind the missing Dify datasets referenced by {affected_count} artifact(s), then rerun the audit before reusing knowledge-dependent workflows."
            ]
        if code == "missing_tool":
            return [
                f"Enable or reconfigure the missing tool bindings referenced by {affected_count} artifact(s), then rebuild the affected workflows so the bindings match the target Dify capability surface."
            ]
        if code == "invalid_tool_binding":
            return [
                "Rebuild artifacts with invalid tool binding metadata so the target environment records clean provider and tool ids."
            ]
        if code == "external_service_localhost":
            return [
                "Replace localhost or loopback service URLs with endpoints reachable from the Dify runtime. If the workflow must call a host-side service, set `DIFY_WORKFLOW_HOST_ALIAS` for the target machine."
            ]
        if code == "external_service_host_alias":
            return [
                "Recheck container-to-host routing on the target machine and update `DIFY_WORKFLOW_HOST_ALIAS` or the bound service base URL if the current alias is not portable."
            ]
        if code == "external_service_non_http":
            return [
                "Normalize external service bindings to HTTP(S) endpoints that the Dify workflow runtime can call directly."
            ]
        if code == "published_not_certified":
            return [
                "Rerun published-runtime certification before routing users to previously published artifacts that never passed runtime validation."
            ]
        if code == "artifact_not_active":
            return [
                "Review non-active artifacts before reuse. Leave them quarantined or rebuild them until they return to an active lifecycle state."
            ]
        return []

    def _artifact_remediation_steps(self, audit: ArtifactMigrationAudit) -> list[str]:
        actions: list[str] = []
        for issue in audit.issues:
            actions.extend(self._artifact_actions_for_issue(issue.code))
        if audit.contained_by_quarantine:
            actions.append(
                "This artifact is already quarantined from reuse routing. Leave it isolated until you intentionally rebuild or rebind it."
            )
        if any(item.severity == MIGRATION_SEVERITY_ERROR for item in audit.issues):
            actions.append(
                "Do not reuse this artifact until the hard dependency errors above are resolved and the migration audit reports it as ready."
            )
        return self._dedupe_preserving_order(actions)

    def _artifact_actions_for_issue(self, code: str) -> list[str]:
        if code == "missing_app":
            return [
                "Rebuild this workflow in the target Dify environment, or sync it into an existing app with `ocde run-expert-task --target-app-id <app_id>` when the blueprint supports bounded single-app reuse."
            ]
        if code == "missing_dataset":
            return [
                "Recreate or import the missing dataset in the target Dify, then rebuild or revalidate this knowledge-dependent workflow."
            ]
        if code == "missing_tool":
            return [
                "Enable the required tool provider in the target Dify or change this workflow to use a tool that exists there, then rebuild it."
            ]
        if code == "invalid_tool_binding":
            return [
                "Rebuild this artifact so its bound tool metadata is regenerated cleanly."
            ]
        if code == "external_service_localhost":
            return [
                "Replace localhost or 127.0.0.1 service URLs with a host alias or network address that the target Dify runtime can reach."
            ]
        if code == "external_service_host_alias":
            return [
                "Verify that the configured host alias resolves from inside the target Dify containers and update `DIFY_WORKFLOW_HOST_ALIAS` if needed."
            ]
        if code == "external_service_non_http":
            return [
                "Switch this external dependency to an HTTP(S) endpoint that can be called by the workflow runtime."
            ]
        if code == "published_not_certified":
            return [
                "Run a published-runtime certification pass again before marking this artifact reusable."
            ]
        if code == "artifact_not_active":
            return [
                "Keep this artifact out of reuse routing until its lifecycle status is restored to `active`."
            ]
        return []

    @staticmethod
    def _artifact_contained_by_quarantine(
        artifact: WorkflowArtifactRecord,
        audit: ArtifactMigrationAudit,
    ) -> bool:
        if artifact.lifecycle_status != ARTIFACT_LIFECYCLE_QUARANTINED:
            return False
        tags = {str(item).strip() for item in artifact.lifecycle_tags if str(item).strip()}
        if "migration-drift" not in tags:
            return False
        return True

    @staticmethod
    def _issue_code_sequence(issues) -> list[str]:
        ordered_codes: list[str] = []
        seen: set[str] = set()
        for issue in issues:
            code = str(issue.code).strip()
            if not code or code in seen:
                continue
            ordered_codes.append(code)
            seen.add(code)
        return ordered_codes

    @staticmethod
    def _dedupe_preserving_order(items: list[str]) -> list[str]:
        retained: list[str] = []
        seen: set[str] = set()
        for item in items:
            normalized = str(item).strip()
            if not normalized or normalized in seen:
                continue
            retained.append(normalized)
            seen.add(normalized)
        return retained

    @staticmethod
    def _affected_artifact_count(report: MigrationReadinessReport, code: str) -> int:
        return sum(
            1
            for artifact in report.artifacts
            if any(issue.code == code for issue in artifact.issues)
        )
