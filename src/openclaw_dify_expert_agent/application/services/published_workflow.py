from __future__ import annotations

from openclaw_dify_expert_agent.domain.models import ProbeStatus
from openclaw_dify_expert_agent.domain.runtime_users import (
    DEFAULT_REUSE_RUN_USER_ID,
    normalize_workflow_user_id,
)
from openclaw_dify_expert_agent.domain.workflow_spec import WorkflowSpecResult
from openclaw_dify_expert_agent.infrastructure.dify.client import DifyClient


class PublishedWorkflowService:
    def __init__(self, dify: DifyClient) -> None:
        self._dify = dify

    def run(
        self,
        *,
        app_id: str,
        app_name: str,
        mode: str,
        inputs: dict[str, object],
        user: str = DEFAULT_REUSE_RUN_USER_ID,
    ) -> WorkflowSpecResult:
        login_probe = self._dify.login()
        if login_probe.status == ProbeStatus.ERROR:
            return WorkflowSpecResult(
                app_id=app_id,
                app_name=app_name,
                mode=mode,
                draft_hash="",
                run_source="published",
                run_status="failed",
                run_error=login_probe.detail,
            )

        api_key_probe, api_key = self._dify.create_app_api_key(app_id)
        if api_key_probe.status == ProbeStatus.ERROR or api_key is None:
            return WorkflowSpecResult(
                app_id=app_id,
                app_name=app_name,
                mode=mode,
                draft_hash="",
                run_source="published",
                run_status="failed",
                run_error=api_key_probe.detail,
            )

        api_key_id = api_key.get("id")
        app_token = api_key.get("token")
        if not isinstance(api_key_id, str) or not api_key_id.strip():
            return WorkflowSpecResult(
                app_id=app_id,
                app_name=app_name,
                mode=mode,
                draft_hash="",
                run_source="published",
                run_status="failed",
                run_error="App API key response did not include an id.",
            )
        if not isinstance(app_token, str) or not app_token.strip():
            self._dify.delete_app_api_key(app_id, api_key_id)
            return WorkflowSpecResult(
                app_id=app_id,
                app_name=app_name,
                mode=mode,
                draft_hash="",
                run_source="published",
                run_status="failed",
                run_error="App API key response did not include a token.",
            )

        try:
            run_probe, payload = self._dify.run_published_workflow(
                app_token=app_token,
                inputs=inputs,
                user=normalize_workflow_user_id(user, purpose="reuse-run"),
            )
        finally:
            self._dify.delete_app_api_key(app_id, api_key_id)

        raw_payload = payload or {}
        data = raw_payload.get("data") if isinstance(raw_payload.get("data"), dict) else {}
        return WorkflowSpecResult(
            app_id=app_id,
            app_name=app_name,
            mode=mode,
            draft_hash="",
            workflow_run_id=raw_payload.get("workflow_run_id"),
            task_id=raw_payload.get("task_id"),
            run_source="published",
            run_status=data.get("status") or ("failed" if run_probe.status == ProbeStatus.ERROR else None),
            run_outputs=data.get("outputs") or {},
            run_error=data.get("error") or (None if run_probe.status != ProbeStatus.ERROR else run_probe.detail),
            published=True,
        )
