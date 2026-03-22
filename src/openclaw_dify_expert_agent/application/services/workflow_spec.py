from __future__ import annotations

from openclaw_dify_expert_agent.domain.models import ProbeStatus
from openclaw_dify_expert_agent.domain.workflow_spec import WorkflowSpec, WorkflowSpecResult
from openclaw_dify_expert_agent.infrastructure.dify.client import DifyClient


class WorkflowSpecService:
    def __init__(self, dify: DifyClient) -> None:
        self._dify = dify

    def build_and_validate(self, spec: WorkflowSpec) -> WorkflowSpecResult:
        login_probe = self._dify.login()
        if login_probe.status == ProbeStatus.ERROR:
            raise RuntimeError(login_probe.detail)

        create_probe, app = self._dify.create_app(
            name=spec.app_name,
            mode=spec.mode,
            description=spec.description,
        )
        if create_probe.status == ProbeStatus.ERROR or app is None:
            raise RuntimeError(create_probe.detail)

        draft_hash = self._load_current_draft_hash(app["id"])

        sync_probe, sync_data = self._dify.sync_draft_workflow(
            app_id=app["id"],
            graph=spec.graph,
            features=spec.features,
            environment_variables=spec.environment_variables,
            conversation_variables=spec.conversation_variables,
            draft_hash=draft_hash,
        )
        if sync_probe.status == ProbeStatus.ERROR and self._is_draft_sync_conflict(sync_probe.detail):
            draft_hash = self._load_current_draft_hash(app["id"]) or draft_hash
            sync_probe, sync_data = self._dify.sync_draft_workflow(
                app_id=app["id"],
                graph=spec.graph,
                features=spec.features,
                environment_variables=spec.environment_variables,
                conversation_variables=spec.conversation_variables,
                draft_hash=draft_hash,
            )

        if sync_probe.status == ProbeStatus.ERROR or sync_data is None:
            return WorkflowSpecResult(
                app_id=app["id"],
                app_name=app["name"],
                mode=app["mode"],
                draft_hash="",
                run_status="failed",
                run_error=sync_probe.detail,
            )

        draft_hash = self._extract_draft_hash(sync_data) or draft_hash or ""
        run_probe, events = self._dify.run_draft_workflow(
            app_id=app["id"],
            inputs={"query": spec.validation_query},
        )

        final_event = next(
            (item for item in reversed(events) if item.get("event") == "workflow_finished"),
            {},
        )
        final_data = final_event.get("data") or {}

        result = WorkflowSpecResult(
            app_id=app["id"],
            app_name=app["name"],
            mode=app["mode"],
            draft_hash=draft_hash,
            workflow_run_id=final_event.get("workflow_run_id"),
            task_id=final_event.get("task_id"),
            run_status=final_data.get("status") or ("failed" if run_probe.status == ProbeStatus.ERROR else None),
            run_outputs=final_data.get("outputs") or {},
            run_error=final_data.get("error") or (None if run_probe.status != ProbeStatus.ERROR else run_probe.detail),
        )

        if result.run_status == "succeeded" and spec.publish:
            publish_probe, publish_data = self._dify.publish_workflow(
                app_id=app["id"],
                marked_name=spec.marked_name,
                marked_comment=spec.marked_comment,
            )
            if publish_probe.status == ProbeStatus.ERROR:
                raise RuntimeError(publish_probe.detail)
            result.published = True
            result.published_at = (publish_data or {}).get("created_at")

        return result

    def _load_current_draft_hash(self, app_id: str) -> str | None:
        draft_probe, draft_data = self._dify.get_draft_workflow(app_id)
        if draft_probe.status == ProbeStatus.ERROR or draft_data is None:
            return None
        return self._extract_draft_hash(draft_data)

    @staticmethod
    def _extract_draft_hash(payload: dict[str, object]) -> str | None:
        draft_hash = payload.get("hash")
        if isinstance(draft_hash, str) and draft_hash.strip():
            return draft_hash
        return None

    @staticmethod
    def _is_draft_sync_conflict(detail: str) -> bool:
        lowered = detail.lower()
        return "draft_workflow_not_sync" in lowered or "workflow graph might have been modified" in lowered
