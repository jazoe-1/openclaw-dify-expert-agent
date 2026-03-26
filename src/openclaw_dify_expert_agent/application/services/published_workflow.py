from __future__ import annotations

from pathlib import Path

from openclaw_dify_expert_agent.application.services.runtime_self_healing import (
    RuntimeSelfHealingService,
)
from openclaw_dify_expert_agent.domain.models import ProbeStatus
from openclaw_dify_expert_agent.domain.runtime_inputs import RuntimeFileReference
from openclaw_dify_expert_agent.domain.runtime_users import (
    DEFAULT_REUSE_RUN_USER_ID,
    normalize_workflow_user_id,
)
from openclaw_dify_expert_agent.domain.workflow_spec import WorkflowSpecResult
from openclaw_dify_expert_agent.infrastructure.dify.client import DifyClient


class PublishedWorkflowService:
    def __init__(self, dify: DifyClient) -> None:
        self._dify = dify
        self._self_healing = RuntimeSelfHealingService()

    def run(
        self,
        *,
        app_id: str,
        app_name: str,
        mode: str,
        inputs: dict[str, object],
        runtime_files: list[RuntimeFileReference] | None = None,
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

        normalized_user = normalize_workflow_user_id(user, purpose="reuse-run")
        try:
            file_payloads: list[dict[str, object]] = []
            for item in runtime_files or []:
                if item.url or item.upload_file_id:
                    file_payloads.append(item.to_dify_payload())
                    continue
                if item.path:
                    upload_probe, upload_payload = self._dify.upload_workflow_runtime_file(
                        app_token=app_token,
                        user=normalized_user,
                        file_path=Path(item.path),
                    )
                    if upload_probe.status == ProbeStatus.ERROR or upload_payload is None:
                        return WorkflowSpecResult(
                            app_id=app_id,
                            app_name=app_name,
                            mode=mode,
                            draft_hash="",
                            run_source="published",
                            run_status="failed",
                            run_error=upload_probe.detail,
                            published=True,
                        )
                    upload_file_id = upload_payload.get("id")
                    if not isinstance(upload_file_id, str) or not upload_file_id.strip():
                        return WorkflowSpecResult(
                            app_id=app_id,
                            app_name=app_name,
                            mode=mode,
                            draft_hash="",
                            run_source="published",
                            run_status="failed",
                            run_error="Workflow runtime file upload response did not include an id.",
                            published=True,
                        )
                    file_payloads.append(
                        RuntimeFileReference(
                            name=item.name,
                            mime_type=item.mime_type,
                            file_kind=item.file_kind,
                            upload_file_id=upload_file_id,
                            input_name=item.input_name,
                            metadata=item.metadata,
                        ).to_dify_payload()
                    )
            attempt_index = 0
            run_probe, payload = self._dify.run_published_workflow(
                app_token=app_token,
                inputs=inputs,
                user=normalized_user,
                files=file_payloads,
            )
            while self._self_healing.should_retry_published_run(
                probe=run_probe,
                payload=payload,
                attempt_index=attempt_index,
            ):
                attempt_index += 1
                run_probe, payload = self._dify.run_published_workflow(
                    app_token=app_token,
                    inputs=inputs,
                    user=normalized_user,
                    files=file_payloads,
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
