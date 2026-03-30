from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4

from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus
from openclaw_dify_expert_agent.infrastructure.config.settings import Settings
from openclaw_dify_expert_agent.infrastructure.dify.advanced_graphs import (
    _code_node,
    _edge,
    _end_node_with_outputs,
    _http_node,
    _start_node,
)
from openclaw_dify_expert_agent.infrastructure.dify.client import DifyClient
from openclaw_dify_expert_agent.infrastructure.dify.graph_factory import DEFAULT_WORKFLOW_FEATURES


SMOKE_HTTP_TIMEOUT_MS = 3000


@dataclass(frozen=True, slots=True)
class _SmokeProbeExpectation:
    probe_name: str
    output_prefix: str
    configured_url: str
    runtime_url: str
    accepted_status_codes: set[int] | None = None
    accepted_status_range: tuple[int, int] | None = None
    success_detail: str = ""
    failure_hint: str = ""


class WorkflowRuntimeSmokeService:
    def __init__(self, settings: Settings, dify: DifyClient) -> None:
        self._settings = settings
        self._dify = dify

    def run(self) -> list[ProbeResult]:
        login_probe = self._dify.login()
        if login_probe.status != ProbeStatus.OK:
            return [
                ProbeResult(
                    name="dify.workflow_runtime_smoke",
                    status=ProbeStatus.WARN,
                    detail="Skipped workflow runtime smoke probe because Dify login is not ready.",
                    metadata={"reason": login_probe.detail},
                )
            ]

        gateway_display_url = self._gateway_http_probe_url(self._settings.openclaw_gateway_url)
        gateway_runtime_url = self._dify.normalize_workflow_runtime_url(gateway_display_url)
        service_display_url = self._workflow_service_probe_url(self._settings.workflow_service_api_base_url)
        service_runtime_url = self._dify.normalize_workflow_runtime_url(service_display_url)
        expectations = [
            _SmokeProbeExpectation(
                probe_name="dify.workflow_runtime_host",
                output_prefix="gateway",
                configured_url=gateway_display_url,
                runtime_url=gateway_runtime_url,
                accepted_status_codes={200},
                success_detail="Workflow runtime can reach the configured host-side probe endpoint.",
                failure_hint="This usually means the runtime-side host alias or local service topology is not wired correctly.",
            ),
            _SmokeProbeExpectation(
                probe_name="dify.workflow_service_api_runtime",
                output_prefix="service",
                configured_url=service_display_url,
                runtime_url=service_runtime_url,
                accepted_status_range=(200, 499),
                success_detail="Workflow runtime can reach the configured Dify workflow service probe endpoint.",
                failure_hint="Check DIFY_WORKFLOW_SERVICE_API_BASE_URL and container-visible hostnames for the target deployment.",
            ),
        ]

        app_name = f"ocde-health-runtime-smoke-{uuid4().hex[:8]}"
        app_id: str | None = None
        cleanup_probe: ProbeResult | None = None
        results: list[ProbeResult] = []

        try:
            create_probe, app = self._dify.create_app(name=app_name, mode="workflow", description="temporary runtime smoke probe")
            if create_probe.status == ProbeStatus.ERROR or app is None:
                results = [self._shared_failure_probe(create_probe.detail)]
                return results
            app_id = str(app.get("id") or "")
            if not app_id:
                results = [self._shared_failure_probe("Runtime smoke app creation did not return an app id.")]
                return results

            sync_probe, sync_data = self._dify.sync_draft_workflow(
                app_id=app_id,
                graph=self._build_graph(gateway_runtime_url=gateway_runtime_url, service_runtime_url=service_runtime_url),
                features=DEFAULT_WORKFLOW_FEATURES,
            )
            if sync_probe.status == ProbeStatus.ERROR or sync_data is None:
                results = [self._shared_failure_probe(sync_probe.detail)]
                return results

            run_probe, events = self._dify.run_draft_workflow(app_id=app_id, inputs={"query": "runtime smoke"})
            if run_probe.status == ProbeStatus.ERROR:
                results = [self._shared_failure_probe(run_probe.detail)]
                return results

            final_event = next(
                (item for item in reversed(events) if item.get("event") == "workflow_finished"),
                {},
            )
            final_data = final_event.get("data") or {}
            run_status = str(final_data.get("status") or "").strip().lower()
            if run_status != "succeeded":
                error_detail = final_data.get("error") or run_probe.detail or run_status or "unknown"
                results = [self._shared_failure_probe(f"Runtime smoke workflow finished with status {run_status or 'unknown'}: {error_detail}")]
                return results

            outputs = final_data.get("outputs") or {}
            if not isinstance(outputs, dict):
                results = [self._shared_failure_probe("Runtime smoke workflow did not expose structured outputs.")]
                return results

            results = [self._evaluate_expectation(expectation, outputs) for expectation in expectations]
        finally:
            if app_id:
                cleanup_probe = self._dify.delete_app(app_id)
        if cleanup_probe is not None and cleanup_probe.status != ProbeStatus.OK:
            results.append(
                ProbeResult(
                    name="dify.workflow_runtime_smoke_cleanup",
                    status=ProbeStatus.WARN,
                    detail=f"Runtime smoke cleanup was not clean: {cleanup_probe.detail}",
                    metadata=cleanup_probe.metadata,
                )
            )
        return results

    @staticmethod
    def _gateway_http_probe_url(url: str | None = None) -> str:
        raw_url = str(url or "").strip()
        parsed = urlparse(raw_url)
        scheme = parsed.scheme
        if scheme == "ws":
            scheme = "http"
        elif scheme == "wss":
            scheme = "https"
        elif not scheme:
            scheme = "http"
        path = parsed.path or "/"
        return parsed._replace(scheme=scheme, path=path).geturl()

    @staticmethod
    def _workflow_service_probe_url(base_url: str | None) -> str:
        normalized_base_url = str(base_url or "").strip().rstrip("/")
        if not normalized_base_url:
            return "/v1/parameters"
        return f"{normalized_base_url}/v1/parameters"

    def _build_graph(self, *, gateway_runtime_url: str, service_runtime_url: str) -> dict[str, Any]:
        return {
            "nodes": [
                _start_node(position_x=80, position_y=320),
                self._smoke_http_node(
                    node_id="http_gateway_1",
                    title="Runtime Host Probe",
                    description="Probe the configured host-side runtime endpoint from inside workflow execution.",
                    url=gateway_runtime_url,
                    position_x=420,
                    position_y=180,
                ),
                self._smoke_http_node(
                    node_id="http_service_1",
                    title="Workflow Service Probe",
                    description="Probe the configured workflow service base URL from inside workflow execution.",
                    url=service_runtime_url,
                    position_x=420,
                    position_y=420,
                ),
                _code_node(
                    node_id="code_summary_1",
                    title="Runtime Smoke Summary",
                    description="Collect status codes and short excerpts for health reporting.",
                    code=self._summary_code(),
                    outputs={
                        "gateway_status_code": {"type": "number", "children": None},
                        "gateway_body_excerpt": {"type": "string", "children": None},
                        "service_status_code": {"type": "number", "children": None},
                        "service_body_excerpt": {"type": "string", "children": None},
                    },
                    variables=[
                        {"variable": "gateway_body", "value_selector": ["http_gateway_1", "body"]},
                        {"variable": "gateway_status_code", "value_selector": ["http_gateway_1", "status_code"]},
                        {"variable": "service_body", "value_selector": ["http_service_1", "body"]},
                        {"variable": "service_status_code", "value_selector": ["http_service_1", "status_code"]},
                    ],
                    position_x=760,
                    position_y=300,
                ),
                _end_node_with_outputs(
                    node_id="end_1",
                    title="Runtime Smoke Output",
                    description="Return runtime smoke probe details.",
                    outputs=[
                        {
                            "variable": "gateway_status_code",
                            "value_selector": ["code_summary_1", "gateway_status_code"],
                            "value_type": "number",
                        },
                        {
                            "variable": "gateway_body_excerpt",
                            "value_selector": ["code_summary_1", "gateway_body_excerpt"],
                            "value_type": "string",
                        },
                        {
                            "variable": "service_status_code",
                            "value_selector": ["code_summary_1", "service_status_code"],
                            "value_type": "number",
                        },
                        {
                            "variable": "service_body_excerpt",
                            "value_selector": ["code_summary_1", "service_body_excerpt"],
                            "value_type": "string",
                        },
                    ],
                    position_x=1100,
                    position_y=300,
                ),
            ],
            "edges": [
                _edge("start", "http_gateway_1", "start", "http-request"),
                _edge("start", "http_service_1", "start", "http-request"),
                _edge("http_gateway_1", "code_summary_1", "http-request", "code"),
                _edge("http_service_1", "code_summary_1", "http-request", "code"),
                _edge("code_summary_1", "end_1", "code", "end"),
            ],
            "viewport": {"x": 0, "y": 0, "zoom": 0.78},
        }

    @staticmethod
    def _smoke_http_node(
        *,
        node_id: str,
        title: str,
        description: str,
        url: str,
        position_x: int,
        position_y: int,
    ) -> dict[str, Any]:
        node = _http_node(
            node_id=node_id,
            title=title,
            description=description,
            url=url,
            position_x=position_x,
            position_y=position_y,
        )
        node_data = node["data"]
        node_data["timeout"] = {
            "max_connect_timeout": SMOKE_HTTP_TIMEOUT_MS,
            "max_read_timeout": SMOKE_HTTP_TIMEOUT_MS,
            "max_write_timeout": SMOKE_HTTP_TIMEOUT_MS,
        }
        node_data["retry_config"] = {
            "retry_enabled": False,
            "max_retries": 0,
            "retry_interval": 0,
        }
        return node

    @staticmethod
    def _summary_code() -> str:
        return (
            "import json\n\n"
            "def _excerpt(value, limit=240):\n"
            "    if value is None:\n"
            "        return ''\n"
            "    if isinstance(value, str):\n"
            "        text = value.strip()\n"
            "    else:\n"
            "        text = json.dumps(value, ensure_ascii=False)\n"
            "    return text if len(text) <= limit else text[:limit] + '...'\n\n"
            "def _to_int(value):\n"
            "    if isinstance(value, bool) or value is None:\n"
            "        return None\n"
            "    if isinstance(value, int):\n"
            "        return value\n"
            "    text = str(value).strip()\n"
            "    return int(text) if text.isdigit() else None\n\n"
            "def main(gateway_body, gateway_status_code, service_body, service_status_code):\n"
            "    return {\n"
            "        'gateway_status_code': _to_int(gateway_status_code),\n"
            "        'gateway_body_excerpt': _excerpt(gateway_body),\n"
            "        'service_status_code': _to_int(service_status_code),\n"
            "        'service_body_excerpt': _excerpt(service_body),\n"
            "    }\n"
        )

    def _evaluate_expectation(self, expectation: _SmokeProbeExpectation, outputs: dict[str, Any]) -> ProbeResult:
        status_code = self._parse_status_code(outputs.get(f"{expectation.output_prefix}_status_code"))
        body_excerpt = self._excerpt(outputs.get(f"{expectation.output_prefix}_body_excerpt"))
        accepted = False
        if status_code is not None:
            if expectation.accepted_status_codes is not None:
                accepted = status_code in expectation.accepted_status_codes
            elif expectation.accepted_status_range is not None:
                lower, upper = expectation.accepted_status_range
                accepted = lower <= status_code <= upper

        detail = expectation.success_detail if accepted else (
            f"Workflow runtime probe failed for {expectation.configured_url}. "
            f"Observed status_code={status_code!r}. {expectation.failure_hint}"
        )
        return ProbeResult(
            name=expectation.probe_name,
            status=ProbeStatus.OK if accepted else ProbeStatus.ERROR,
            detail=detail,
            metadata={
                "configured_url": expectation.configured_url,
                "runtime_url": expectation.runtime_url,
                "status_code": status_code,
                "body_excerpt": body_excerpt,
            },
        )

    @staticmethod
    def _shared_failure_probe(detail: str) -> ProbeResult:
        return ProbeResult(
            name="dify.workflow_runtime_smoke",
            status=ProbeStatus.ERROR,
            detail=f"Workflow runtime smoke probe failed: {detail}",
        )

    @staticmethod
    def _parse_status_code(value: Any) -> int | None:
        if isinstance(value, bool) or value is None:
            return None
        if isinstance(value, int):
            return value
        text = str(value).strip()
        return int(text) if text.isdigit() else None

    @staticmethod
    def _excerpt(value: Any, limit: int = 240) -> str:
        if value is None:
            return ""
        text = str(value).strip()
        return text if len(text) <= limit else text[:limit] + "..."
