from __future__ import annotations

from dataclasses import dataclass, field

from openclaw_dify_expert_agent.application.services.expert_state import ExpertStateService
from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus
from openclaw_dify_expert_agent.infrastructure.dify.client import DifyClient


@dataclass(slots=True)
class WorkflowCleanupReport:
    prefixes: list[str]
    login_probe: ProbeResult
    list_probe: ProbeResult
    matched_apps: list[dict[str, str]] = field(default_factory=list)
    delete_probes: list[ProbeResult] = field(default_factory=list)
    removed_artifacts: list[dict[str, str]] = field(default_factory=list)
    artifact_path: str | None = None

    @property
    def deleted_count(self) -> int:
        return sum(1 for probe in self.delete_probes if probe.status == ProbeStatus.OK)

    @property
    def failed_delete_count(self) -> int:
        return sum(1 for probe in self.delete_probes if probe.status != ProbeStatus.OK)

    def to_mapping(self) -> dict[str, object]:
        return {
            "prefixes": self.prefixes,
            "login_probe": _probe_mapping(self.login_probe),
            "list_probe": _probe_mapping(self.list_probe),
            "matched_apps": self.matched_apps,
            "delete_probes": [_probe_mapping(item) for item in self.delete_probes],
            "deleted_count": self.deleted_count,
            "failed_delete_count": self.failed_delete_count,
            "removed_artifacts": self.removed_artifacts,
            "artifact_path": self.artifact_path,
        }


class WorkflowCleanupService:
    def __init__(self, *, dify: DifyClient, state: ExpertStateService) -> None:
        self._dify = dify
        self._state = state

    def cleanup_by_prefixes(self, *, prefixes: list[str]) -> WorkflowCleanupReport:
        normalized_prefixes = [str(item).strip() for item in prefixes if str(item).strip()]
        if not normalized_prefixes:
            raise ValueError("At least one cleanup prefix is required.")

        login_probe = self._dify.login()
        if login_probe.status == ProbeStatus.ERROR:
            return WorkflowCleanupReport(
                prefixes=normalized_prefixes,
                login_probe=login_probe,
                list_probe=ProbeResult(
                    name="dify.apps",
                    status=ProbeStatus.WARN,
                    detail="Skipped app listing because login failed.",
                ),
            )

        list_probe, apps = self._dify.list_all_apps(limit=100, max_pages=20)
        matched_apps = [
            {
                "app_id": str(item.get("id") or "").strip(),
                "app_name": str(item.get("name") or "").strip(),
                "mode": str(item.get("mode") or "").strip(),
            }
            for item in apps
            if any(str(item.get("name") or "").strip().startswith(prefix) for prefix in normalized_prefixes)
        ]

        delete_probes: list[ProbeResult] = []
        for item in matched_apps:
            app_id = item["app_id"]
            if not app_id:
                delete_probes.append(
                    ProbeResult(
                        name="dify.delete_app",
                        status=ProbeStatus.WARN,
                        detail=f"Skipped deletion for app without id: {item['app_name']}",
                    )
                )
                continue
            delete_probes.append(self._dify.delete_app(app_id))

        removed_artifacts, artifact_path = self._state.remove_workflow_artifacts(
            app_ids=[item["app_id"] for item in matched_apps if item["app_id"]],
            name_prefixes=normalized_prefixes,
        )
        return WorkflowCleanupReport(
            prefixes=normalized_prefixes,
            login_probe=login_probe,
            list_probe=list_probe,
            matched_apps=matched_apps,
            delete_probes=delete_probes,
            removed_artifacts=[
                {
                    "record_id": item.record_id,
                    "app_id": item.app_id,
                    "app_name": item.app_name,
                }
                for item in removed_artifacts
            ],
            artifact_path=str(artifact_path),
        )


def _probe_mapping(probe: ProbeResult) -> dict[str, object]:
    return {
        "name": probe.name,
        "status": probe.status.value,
        "detail": probe.detail,
        "metadata": probe.metadata,
    }
