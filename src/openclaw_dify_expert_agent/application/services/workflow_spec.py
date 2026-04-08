from __future__ import annotations

from openclaw_dify_expert_agent.application.services.runtime_self_healing import (
    RuntimeSelfHealingService,
)
from openclaw_dify_expert_agent.domain.models import ProbeStatus
from openclaw_dify_expert_agent.domain.workflow_spec import WorkflowSpec, WorkflowSpecResult
from openclaw_dify_expert_agent.infrastructure.dify.client import DifyClient


class WorkflowSpecService:
    def __init__(self, dify: DifyClient) -> None:
        self._dify = dify
        self._self_healing = RuntimeSelfHealingService()

    def build_and_validate(self, spec: WorkflowSpec) -> WorkflowSpecResult:
        login_probe = self._dify.login()
        if login_probe.status == ProbeStatus.ERROR:
            raise RuntimeError(login_probe.detail)

        if spec.target_app_id:
            app = self._resolve_target_app(spec=spec)
        else:
            create_probe, app = self._dify.create_app(
                name=spec.app_name,
                mode=spec.mode,
                description=spec.description,
            )
            if create_probe.status == ProbeStatus.ERROR or app is None:
                raise RuntimeError(create_probe.detail)

        app_id = str(app["id"])
        app_name = str(app["name"])
        mode = str(app["mode"])
        draft_hash = self._load_current_draft_hash(app_id)

        sync_probe, sync_data = self._dify.sync_draft_workflow(
            app_id=app_id,
            graph=spec.graph,
            features=spec.features,
            environment_variables=spec.environment_variables,
            conversation_variables=spec.conversation_variables,
            draft_hash=draft_hash,
        )
        if sync_probe.status == ProbeStatus.ERROR and self._is_draft_sync_conflict(sync_probe.detail):
            draft_hash = self._load_current_draft_hash(app_id) or draft_hash
            sync_probe, sync_data = self._dify.sync_draft_workflow(
                app_id=app_id,
                graph=spec.graph,
                features=spec.features,
                environment_variables=spec.environment_variables,
                conversation_variables=spec.conversation_variables,
                draft_hash=draft_hash,
            )

        if sync_probe.status == ProbeStatus.ERROR or sync_data is None:
            return WorkflowSpecResult(
                app_id=app_id,
                app_name=app_name,
                mode=mode,
                draft_hash="",
                run_status="failed",
                run_error=sync_probe.detail,
            )

        draft_hash = self._extract_draft_hash(sync_data) or draft_hash or ""
        result = self._run_draft_validation(
            app_id=app_id,
            app_name=app_name,
            mode=mode,
            draft_hash=draft_hash,
            validation_inputs=spec.resolved_validation_inputs(),
            validation_files=spec.resolved_validation_files(),
        )

        if result.run_status != "succeeded" and spec.fallback_to_published_on_failure:
            published_result = self._run_published_validation(
                app_id=app_id,
                app_name=app_name,
                mode=mode,
                draft_hash=draft_hash,
                validation_inputs=spec.resolved_validation_inputs(),
                validation_files=spec.resolved_validation_files(),
                marked_name=spec.marked_name,
                marked_comment=spec.marked_comment,
                validation_user=spec.published_validation_user,
            )
            if published_result.run_status == "succeeded":
                result = published_result
            else:
                result.published = published_result.published
                result.published_at = published_result.published_at
                result.run_source = published_result.run_source or result.run_source
                result.workflow_run_id = published_result.workflow_run_id or result.workflow_run_id
                result.task_id = published_result.task_id or result.task_id
                result.run_error = self._combine_validation_errors(
                    draft_error=result.run_error,
                    published_error=published_result.run_error,
                )

        if result.run_status == "succeeded" and spec.publish and not result.published:
            publish_probe, publish_data = self._dify.publish_workflow(
                app_id=app_id,
                marked_name=spec.marked_name,
                marked_comment=spec.marked_comment,
            )
            if publish_probe.status == ProbeStatus.ERROR:
                raise RuntimeError(publish_probe.detail)
            result.published = True
            result.published_at = (publish_data or {}).get("created_at")

        if result.run_status == "succeeded" and spec.publish and spec.published_certification_required:
            if result.run_source == "published" and result.published:
                result.published_certified = True
                result.published_certified_at = result.published_at
                result.published_certification_error = None
            else:
                certified_result = self._run_published_validation(
                    app_id=app_id,
                    app_name=app_name,
                    mode=mode,
                    draft_hash=draft_hash,
                    validation_inputs=spec.resolved_validation_inputs(),
                    validation_files=spec.resolved_validation_files(),
                    marked_name=spec.marked_name,
                    marked_comment=spec.marked_comment,
                    validation_user=spec.published_validation_user,
                    publish_if_needed=False,
                    published_at=result.published_at,
                )
                result.published_certified = certified_result.run_status == "succeeded"
                result.published_certified_at = result.published_at if result.published_certified else None
                result.published_certification_error = None if result.published_certified else certified_result.run_error
                if certified_result.run_status != "succeeded":
                    result.run_status = "failed"
                    result.run_error = self._combine_validation_errors(
                        draft_error=result.run_error,
                        published_error=certified_result.run_error,
                    )

        return result

    def _run_draft_validation(
        self,
        *,
        app_id: str,
        app_name: str,
        mode: str,
        draft_hash: str,
        validation_inputs: dict[str, object],
        validation_files: list[dict[str, object]],
    ) -> WorkflowSpecResult:
        attempt_index = 0
        run_probe, events = self._dify.run_draft_workflow(
            app_id=app_id,
            inputs=validation_inputs,
            files=validation_files,
        )
        while self._self_healing.should_retry_draft_run(
            probe=run_probe,
            events=events,
            attempt_index=attempt_index,
        ):
            attempt_index += 1
            run_probe, events = self._dify.run_draft_workflow(
                app_id=app_id,
                inputs=validation_inputs,
                files=validation_files,
            )

        final_event = next(
            (item for item in reversed(events) if item.get("event") == "workflow_finished"),
            {},
        )
        final_data = final_event.get("data") or {}

        return WorkflowSpecResult(
            app_id=app_id,
            app_name=app_name,
            mode=mode,
            draft_hash=draft_hash,
            workflow_run_id=final_event.get("workflow_run_id"),
            task_id=final_event.get("task_id"),
            run_source="draft",
            run_status=final_data.get("status") or ("failed" if run_probe.status == ProbeStatus.ERROR else None),
            run_outputs=final_data.get("outputs") or {},
            run_error=final_data.get("error") or (None if run_probe.status != ProbeStatus.ERROR else run_probe.detail),
        )

    def _run_published_validation(
        self,
        *,
        app_id: str,
        app_name: str,
        mode: str,
        draft_hash: str,
        validation_inputs: dict[str, object],
        validation_files: list[dict[str, object]],
        marked_name: str,
        marked_comment: str,
        validation_user: str,
        publish_if_needed: bool = True,
        published_at: int | str | None = None,
    ) -> WorkflowSpecResult:
        normalized_published_at = published_at
        if publish_if_needed:
            publish_probe, publish_data = self._dify.publish_workflow(
                app_id=app_id,
                marked_name=marked_name,
                marked_comment=marked_comment,
            )
            if publish_probe.status == ProbeStatus.ERROR:
                return WorkflowSpecResult(
                    app_id=app_id,
                    app_name=app_name,
                    mode=mode,
                    draft_hash=draft_hash,
                    run_source="published",
                    run_status="failed",
                    run_error=publish_probe.detail,
                )
            normalized_published_at = (publish_data or {}).get("created_at")

        api_key_probe, api_key = self._dify.create_app_api_key(app_id)
        if api_key_probe.status == ProbeStatus.ERROR or api_key is None:
            return WorkflowSpecResult(
                app_id=app_id,
                app_name=app_name,
                mode=mode,
                draft_hash=draft_hash,
                run_source="published",
                run_status="failed",
                run_error=api_key_probe.detail,
                published=True,
                published_at=normalized_published_at,
            )

        api_key_id = api_key.get("id")
        app_token = api_key.get("token")
        if not isinstance(api_key_id, str) or not api_key_id.strip():
            return WorkflowSpecResult(
                app_id=app_id,
                app_name=app_name,
                mode=mode,
                draft_hash=draft_hash,
                run_source="published",
                run_status="failed",
                run_error="App API key response did not include an id.",
                published=True,
                published_at=normalized_published_at,
            )
        if not isinstance(app_token, str) or not app_token.strip():
            self._dify.delete_app_api_key(app_id, api_key_id)
            return WorkflowSpecResult(
                app_id=app_id,
                app_name=app_name,
                mode=mode,
                draft_hash=draft_hash,
                run_source="published",
                run_status="failed",
                run_error="App API key response did not include a token.",
                published=True,
                published_at=normalized_published_at,
            )

        try:
            attempt_index = 0
            run_probe, payload = self._dify.run_published_workflow(
                app_token=app_token,
                inputs=validation_inputs,
                user=validation_user,
                files=validation_files,
            )
            while self._self_healing.should_retry_published_run(
                probe=run_probe,
                payload=payload,
                attempt_index=attempt_index,
            ):
                attempt_index += 1
                run_probe, payload = self._dify.run_published_workflow(
                    app_token=app_token,
                    inputs=validation_inputs,
                    user=validation_user,
                    files=validation_files,
                )
        finally:
            self._dify.delete_app_api_key(app_id, api_key_id)

        raw_payload = payload or {}
        data = raw_payload.get("data") if isinstance(raw_payload.get("data"), dict) else {}
        run_status = data.get("status") or ("failed" if run_probe.status == ProbeStatus.ERROR else None)
        run_error = data.get("error") or (None if run_probe.status != ProbeStatus.ERROR else run_probe.detail)
        return WorkflowSpecResult(
            app_id=app_id,
            app_name=app_name,
            mode=mode,
            draft_hash=draft_hash,
            workflow_run_id=raw_payload.get("workflow_run_id"),
            task_id=raw_payload.get("task_id"),
            run_source="published",
            run_status=run_status,
            run_outputs=data.get("outputs") or {},
            run_error=run_error,
            published=True,
            published_at=normalized_published_at,
            published_certified=run_status == "succeeded",
            published_certified_at=normalized_published_at if run_status == "succeeded" else None,
            published_certification_error=None if run_status == "succeeded" else run_error,
        )

    @staticmethod
    def _combine_validation_errors(*, draft_error: str | None, published_error: str | None) -> str | None:
        details = []
        if draft_error:
            details.append(f"draft validation failed: {draft_error}")
        if published_error:
            details.append(f"published validation failed: {published_error}")
        if not details:
            return None
        return " | ".join(details)

    def _load_current_draft_hash(self, app_id: str) -> str | None:
        draft_probe, draft_data = self._dify.get_draft_workflow(app_id)
        if draft_probe.status == ProbeStatus.ERROR or draft_data is None:
            return None
        return self._extract_draft_hash(draft_data)

    def _resolve_target_app(self, *, spec: WorkflowSpec) -> dict[str, object]:
        app_probe, app = self._dify.get_app_summary(spec.target_app_id or "")
        if app_probe.status == ProbeStatus.ERROR:
            raise RuntimeError(app_probe.detail)
        if app is None:
            raise RuntimeError(app_probe.detail)

        app_id = str(app.get("id") or "").strip()
        app_name = str(app.get("name") or spec.app_name).strip() or spec.app_name
        app_mode = str(app.get("mode") or spec.mode).strip() or spec.mode
        if not app_id:
            raise RuntimeError("Target app summary did not include an id.")
        if app_mode != spec.mode:
            raise RuntimeError(
                f"Target app {app_id} uses mode '{app_mode}', but the requested workflow spec requires '{spec.mode}'."
            )
        return {
            "id": app_id,
            "name": app_name,
            "mode": app_mode,
        }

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
