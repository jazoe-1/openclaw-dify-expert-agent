import json
from pathlib import Path

from openclaw_dify_expert_agent.infrastructure.config.settings import Settings
from openclaw_dify_expert_agent.infrastructure.openclaw.client import OpenClawClient


def _client(tmp_path: Path) -> OpenClawClient:
    settings = Settings(
        openclaw_home=tmp_path / "home",
        openclaw_cli_command="python",
        openclaw_repo_path=None,
        openclaw_state_dir=tmp_path / "state",
        openclaw_workspace_path=tmp_path / "workspace",
        openclaw_config_path=tmp_path / "state" / "openclaw.json",
    )
    return OpenClawClient(settings)


def test_build_agent_launch_uses_isolated_session_id_by_default(tmp_path: Path) -> None:
    client = _client(tmp_path)

    launch = client._build_agent_launch(  # type: ignore[attr-defined]
        agent_id="quality-review",
        message="review",
        thinking="low",
        timeout_seconds=90,
        use_local=False,
        isolated_session=True,
        session_scope="quality-review",
    )

    assert launch is not None
    command = launch["command"]
    assert "--session-id" in command
    session_id = command[command.index("--session-id") + 1]
    assert session_id.startswith("ocde-quality-review-")


def test_build_agent_launch_can_disable_isolated_session(tmp_path: Path) -> None:
    client = _client(tmp_path)

    launch = client._build_agent_launch(  # type: ignore[attr-defined]
        agent_id="route-planner",
        message="plan",
        thinking="low",
        timeout_seconds=90,
        use_local=False,
        isolated_session=False,
        session_scope="route-planner",
    )

    assert launch is not None
    command = launch["command"]
    assert "--session-id" not in command


def test_ensure_specialized_agents_registered_patches_openclaw_config(tmp_path: Path) -> None:
    client = _client(tmp_path)
    config_path = client._settings.openclaw_config_path  # type: ignore[attr-defined]
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(
        json.dumps(
            {
                "agents": {
                    "defaults": {
                        "workspace": str(client._settings.openclaw_workspace_path),  # type: ignore[attr-defined]
                    }
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    client._ensure_specialized_agents_registered("quality-review")  # type: ignore[attr-defined]

    payload = json.loads(config_path.read_text(encoding="utf-8"))
    entries = payload["agents"]["list"]
    main_entry = next(item for item in entries if item["id"] == "main")
    review_entry = next(item for item in entries if item["id"] == "quality-review")

    assert main_entry["default"] is True
    assert main_entry["workspace"] == str(client._settings.openclaw_workspace_path)  # type: ignore[attr-defined]
    assert review_entry["skills"] == []
    assert review_entry["workspace"].endswith("workspace-quality-review")


def test_build_gateway_launch_uses_gateway_run_subcommand(tmp_path: Path) -> None:
    client = _client(tmp_path)

    launch = client._build_gateway_launch()  # type: ignore[attr-defined]

    assert launch is not None
    assert launch["cwd"] is None
    assert launch["command"][-4:] == ["gateway", "run", "--port", "18789"]
