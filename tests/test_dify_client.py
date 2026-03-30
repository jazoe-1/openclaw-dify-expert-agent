import json

from openclaw_dify_expert_agent.domain.models import ProbeStatus
from openclaw_dify_expert_agent.infrastructure.config.settings import Settings
from openclaw_dify_expert_agent.infrastructure.dify.client import DifyClient


class FakeStreamResponse:
    def __init__(self, *, status_code: int, lines: list[str], text: str = "") -> None:
        self.status_code = status_code
        self._lines = lines
        self._text = text
        self.read_called = False

    @property
    def text(self) -> str:
        if self.status_code >= 400 and not self.read_called:
            raise RuntimeError("response body must be read before accessing text")
        return self._text

    def read(self) -> bytes:
        self.read_called = True
        return self._text.encode("utf-8")

    def iter_lines(self):
        for item in self._lines:
            yield item

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None


class FakeStreamClient:
    def __init__(self, response: FakeStreamResponse) -> None:
        self._response = response
        self.calls: list[dict[str, object]] = []

    def stream(self, *args, **kwargs):
        self.calls.append({"args": args, **kwargs})
        return self._response


class FakeJsonResponse:
    def __init__(self, *, status_code: int, payload: dict[str, object]) -> None:
        self.status_code = status_code
        self._payload = payload
        self.text = json.dumps(payload, ensure_ascii=False)

    def json(self) -> dict[str, object]:
        return self._payload


class FakeTimeoutClient:
    def __init__(self, response: FakeJsonResponse) -> None:
        self._response = response
        self.calls: list[dict[str, object]] = []

    def post(self, url: str, **kwargs):
        self.calls.append({"url": url, **kwargs})
        return self._response


class FakeRequestClient:
    def __init__(self, responses: list[FakeJsonResponse]) -> None:
        self._responses = responses
        self.calls: list[dict[str, object]] = []

    def request(self, method: str, url: str, **kwargs):
        self.calls.append({"method": method, "url": url, **kwargs})
        return self._responses.pop(0)


def test_run_draft_workflow_stops_after_workflow_finished_without_waiting_for_stream_close() -> None:
    response = FakeStreamResponse(
        status_code=200,
        lines=[
            "event: workflow_started",
            'data: {"event":"workflow_started","task_id":"task-1"}',
            "event: workflow_finished",
            'data: {"workflow_run_id":"run-1","task_id":"task-1","data":{"status":"succeeded"}}',
            "data: this line should never be read",
        ],
    )
    client = DifyClient(Settings(dify_base_url="http://127.0.0.1"))
    client._client = FakeStreamClient(response)  # type: ignore[assignment]

    probe, events = client.run_draft_workflow(app_id="app-1", inputs={"query": "ping"})

    assert probe.status == ProbeStatus.OK
    assert probe.metadata == {"workflow_run_id": "run-1", "task_id": "task-1"}
    assert events[-1]["event"] == "workflow_finished"
    assert not any(item.get("raw") == "this line should never be read" for item in events if isinstance(item, dict))


def test_run_draft_workflow_reads_streaming_error_body_before_accessing_text() -> None:
    response = FakeStreamResponse(
        status_code=401,
        lines=[],
        text=json.dumps({"code": "unauthorized", "message": "Invalid Authorization token."}),
    )
    client = DifyClient(Settings(dify_base_url="http://127.0.0.1"))
    client._client = FakeStreamClient(response)  # type: ignore[assignment]

    probe, events = client.run_draft_workflow(app_id="app-1", inputs={"query": "ping"})

    assert probe.status == ProbeStatus.ERROR
    assert "401" in probe.detail
    assert "Invalid Authorization token" in probe.detail
    assert events == []


def test_run_published_workflow_uses_dedicated_workflow_timeout() -> None:
    response = FakeJsonResponse(
        status_code=200,
        payload={
            "workflow_run_id": "run-1",
            "task_id": "task-1",
            "data": {"status": "succeeded", "outputs": {"text": "ok"}},
        },
    )
    client = DifyClient(
        Settings(
            dify_base_url="http://127.0.0.1",
            dify_request_timeout_seconds=30,
            dify_workflow_run_timeout_seconds=123,
        )
    )
    fake_http = FakeTimeoutClient(response)
    client._client = fake_http  # type: ignore[assignment]

    probe, payload = client.run_published_workflow(
        app_token="token",
        inputs={"query": "ping"},
        user="tester",
    )

    assert probe.status == ProbeStatus.OK
    assert payload is not None
    assert fake_http.calls[0]["timeout"] == 123


def test_run_draft_workflow_uses_dedicated_workflow_timeout() -> None:
    response = FakeStreamResponse(
        status_code=200,
        lines=[
            "event: workflow_finished",
            'data: {"workflow_run_id":"run-1","task_id":"task-1","data":{"status":"succeeded"}}',
        ],
    )
    client = DifyClient(
        Settings(
            dify_base_url="http://127.0.0.1",
            dify_request_timeout_seconds=30,
            dify_workflow_run_timeout_seconds=123,
        )
    )
    fake_http = FakeStreamClient(response)
    client._client = fake_http  # type: ignore[assignment]

    probe, events = client.run_draft_workflow(app_id="app-1", inputs={"query": "ping"})

    assert probe.status == ProbeStatus.OK
    assert events[-1]["event"] == "workflow_finished"
    assert fake_http.calls[0]["timeout"] == 123


def test_normalize_workflow_runtime_url_rewrites_localhost_for_local_dify() -> None:
    client = DifyClient(Settings(dify_base_url="http://127.0.0.1"))

    rewritten = client.normalize_workflow_runtime_url(
        "http://127.0.0.1:18789/solve?query={{#start.query#}}"
    )

    assert rewritten == "http://host.docker.internal:18789/solve?query={{#start.query#}}"


def test_normalize_workflow_runtime_url_keeps_remote_targets_unchanged() -> None:
    client = DifyClient(Settings(dify_base_url="http://127.0.0.1"))

    rewritten = client.normalize_workflow_runtime_url("https://postman-echo.com/get?foo=bar")

    assert rewritten == "https://postman-echo.com/get?foo=bar"


def test_normalize_workflow_runtime_url_keeps_localhost_for_remote_dify() -> None:
    client = DifyClient(Settings(dify_base_url="https://dify.example.com"))

    rewritten = client.normalize_workflow_runtime_url("http://127.0.0.1:18789/health")

    assert rewritten == "http://127.0.0.1:18789/health"


def test_normalize_workflow_runtime_url_uses_configured_host_alias() -> None:
    client = DifyClient(
        Settings(
            dify_base_url="http://127.0.0.1",
            dify_workflow_host_alias="docker-host.local",
        )
    )

    rewritten = client.normalize_workflow_runtime_url("http://localhost:18789/health")

    assert rewritten == "http://docker-host.local:18789/health"


def test_delete_dataset_falls_back_to_post_delete_endpoint() -> None:
    client = DifyClient(Settings(dify_base_url="http://127.0.0.1"))
    client._client = FakeRequestClient(
        [
            FakeJsonResponse(status_code=404, payload={"message": "not found"}),
            FakeJsonResponse(status_code=200, payload={"result": "ok"}),
        ]
    )  # type: ignore[assignment]

    probe = client.delete_dataset("dataset-1")

    assert probe.status == ProbeStatus.OK
    assert probe.metadata["method"] == "POST"
