from __future__ import annotations

from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus
from openclaw_dify_expert_agent.domain.workflow_spec import WorkflowSpecResult
from openclaw_dify_expert_agent.infrastructure.dify.client import DifyClient


class WorkflowPublicationService:
    def __init__(self, dify: DifyClient) -> None:
        self._dify = dify

    def publish(
        self,
        *,
        result: WorkflowSpecResult,
        marked_name: str = "v1",
        marked_comment: str = "created by ocde expert workflow publication service",
    ) -> tuple[ProbeResult, WorkflowSpecResult]:
        login_probe = self._dify.login()
        if login_probe.status == ProbeStatus.ERROR:
            return login_probe, result

        publish_probe, publish_data = self._dify.publish_workflow(
            app_id=result.app_id,
            marked_name=marked_name,
            marked_comment=marked_comment,
        )
        if publish_probe.status == ProbeStatus.ERROR:
            return publish_probe, result

        result.published = True
        result.published_at = (publish_data or {}).get("created_at")
        return publish_probe, result
