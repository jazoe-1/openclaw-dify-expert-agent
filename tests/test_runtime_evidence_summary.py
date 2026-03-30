from openclaw_dify_expert_agent.infrastructure.dify.runtime_evidence_summary import (
    build_complex_runtime_evidence_code,
)


def test_runtime_evidence_summary_prefers_display_url_for_user_facing_probe_reference() -> None:
    namespace: dict[str, object] = {}
    exec(
        build_complex_runtime_evidence_code(
            "http://host.docker.internal:18789/health",
            display_http_url="http://127.0.0.1:18789/health",
        ),
        namespace,
    )

    result = namespace["main"](
        "原始请求",
        "改写请求",
        {"records": [{"content": "规则 R-1：仅工作日允许开放。"}]},
        "2026-03-30 20:19:05",
        {"url": "http://host.docker.internal:18789/health", "args": {"rewritten": "改写请求"}},
        200,
        {"x-envoy-upstream-service-time": "31"},
    )

    summary = result["summary"]
    assert summary["http"]["url"] == "http://127.0.0.1:18789/health"
    assert summary["http"]["display_url"] == "http://127.0.0.1:18789/health"
    assert summary["http"]["runtime_url"] == "http://host.docker.internal:18789/health"
    assert summary["http"]["observed_url"] == "http://host.docker.internal:18789/health"
    assert summary["http"]["runtime_url_rewritten"] is True
    assert summary["http"]["response_time_ms"] == 31
