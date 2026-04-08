from __future__ import annotations

from openclaw_dify_expert_agent.application.services.llm_model_selection import (
    LLMModelSelectionService,
)
from openclaw_dify_expert_agent.domain.models import ProbeStatus
from openclaw_dify_expert_agent.domain.workflow import MinimalWorkflowRequest, MinimalWorkflowResult
from openclaw_dify_expert_agent.infrastructure.dify.client import DifyClient
from openclaw_dify_expert_agent.infrastructure.dify.graph_factory import (
    DEFAULT_WORKFLOW_FEATURES,
    build_minimal_workflow_graph,
)


class MinimalWorkflowService:
    def __init__(self, dify: DifyClient) -> None:
        self._dify = dify
        self._model_selection = LLMModelSelectionService(dify)

    def build_and_validate(self, request: MinimalWorkflowRequest) -> MinimalWorkflowResult:
        login_probe = self._dify.login()
        if login_probe.status == ProbeStatus.ERROR:
            raise RuntimeError(login_probe.detail)

        model_probe, models = self._model_selection.rank_models(
            profile=request.model_profile,
            model_provider=request.preferred_model_provider,
            model_name=request.preferred_model_name,
            feasibility_profile=request.task_profile,
            build_strategy=request.build_strategy,
        )
        if model_probe.status == ProbeStatus.ERROR or not models:
            raise RuntimeError(model_probe.detail)

        if request.target_app_id:
            app_probe, app = self._dify.get_app_summary(request.target_app_id)
            if app_probe.status == ProbeStatus.ERROR or app is None:
                raise RuntimeError(app_probe.detail)
            if str(app.get("mode") or "workflow").strip() != "workflow":
                raise RuntimeError(
                    f"Target app {request.target_app_id} is not a workflow app: {app.get('mode') or 'unknown'}"
                )
        else:
            create_probe, app = self._dify.create_app(
                name=request.app_name,
                mode="workflow",
                description=request.description,
            )
            if create_probe.status == ProbeStatus.ERROR or app is None:
                raise RuntimeError(create_probe.detail)

        attempted_models: list[str] = []
        last_result: MinimalWorkflowResult | None = None
        current_draft_hash = self._load_current_draft_hash(app["id"])

        for model in models[:8]:
            attempted_models.append(f"{model['provider']}::{model['model']}")
            graph = build_minimal_workflow_graph(
                model_provider=model["provider"],
                model_name=model["model"],
                system_prompt=request.system_prompt,
                user_prompt_template=request.user_prompt_template,
            )

            sync_probe, sync_data = self._dify.sync_draft_workflow(
                app_id=app["id"],
                graph=graph,
                features=DEFAULT_WORKFLOW_FEATURES,
                draft_hash=current_draft_hash,
            )
            if sync_probe.status == ProbeStatus.ERROR and self._is_draft_sync_conflict(sync_probe.detail):
                current_draft_hash = self._load_current_draft_hash(app["id"]) or current_draft_hash
                sync_probe, sync_data = self._dify.sync_draft_workflow(
                    app_id=app["id"],
                    graph=graph,
                    features=DEFAULT_WORKFLOW_FEATURES,
                    draft_hash=current_draft_hash,
                )
            if sync_probe.status == ProbeStatus.ERROR or sync_data is None:
                last_result = MinimalWorkflowResult(
                    app_id=app["id"],
                    app_name=app["name"],
                    mode=app["mode"],
                    model_provider=model["provider"],
                    model_name=model["model"],
                    draft_hash="",
                    run_status="failed",
                    run_error=sync_probe.detail,
                    attempted_models=attempted_models.copy(),
                )
                continue
            current_draft_hash = self._extract_draft_hash(sync_data) or current_draft_hash

            run_probe, events = self._dify.run_draft_workflow(
                app_id=app["id"],
                inputs={"query": request.validation_query},
            )

            final_event = next(
                (item for item in reversed(events) if item.get("event") == "workflow_finished"),
                {},
            )
            final_data = final_event.get("data") or {}

            last_result = MinimalWorkflowResult(
                app_id=app["id"],
                app_name=app["name"],
                mode=app["mode"],
                model_provider=model["provider"],
                model_name=model["model"],
                draft_hash=sync_data.get("hash", ""),
                workflow_run_id=final_event.get("workflow_run_id"),
                task_id=final_event.get("task_id"),
                run_status=final_data.get("status") or ("failed" if run_probe.status == ProbeStatus.ERROR else None),
                run_outputs=final_data.get("outputs") or {},
                run_error=final_data.get("error") or (None if run_probe.status != ProbeStatus.ERROR else run_probe.detail),
                attempted_models=attempted_models.copy(),
            )

            if last_result.run_status == "succeeded":
                if request.publish:
                    publish_probe, publish_data = self._dify.publish_workflow(
                        app_id=app["id"],
                        marked_name="v1",
                        marked_comment="created by ocde minimal workflow service",
                    )
                    if publish_probe.status == ProbeStatus.ERROR:
                        raise RuntimeError(publish_probe.detail)
                    last_result.published = True
                    last_result.published_at = (publish_data or {}).get("created_at")
                return last_result

        if last_result is None:
            raise RuntimeError("No model attempt was executed.")
        return last_result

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
