from pathlib import Path

from openclaw_dify_expert_agent.infrastructure.config.discovery import resolve_openclaw_layout


def test_repo_local_state_is_used_when_official_config_is_missing(tmp_path: Path) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()

    repo = tmp_path / "openclaw"
    repo.mkdir()
    (repo / "openclaw.mjs").write_text("", encoding="utf-8")
    repo_state = repo / ".openclaw-state"
    repo_state.mkdir()
    (repo_state / "openclaw.json").write_text("{}", encoding="utf-8")
    (repo_state / "workspace").mkdir()

    layout = resolve_openclaw_layout(
        project_root=project_root,
        openclaw_home=tmp_path / "home",
        openclaw_repo_path=repo,
        repo_path_is_explicit=True,
    )

    assert layout.state_dir == repo_state
    assert layout.config_path == repo_state / "openclaw.json"
    assert layout.workspace_path == repo_state / "workspace"


def test_official_state_wins_when_standard_config_exists(tmp_path: Path) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()

    repo = tmp_path / "openclaw"
    repo.mkdir()
    (repo / "openclaw.mjs").write_text("", encoding="utf-8")
    repo_state = repo / ".openclaw-state"
    repo_state.mkdir()
    (repo_state / "openclaw.json").write_text("{}", encoding="utf-8")

    home = tmp_path / "home"
    official_state = home / ".openclaw"
    official_state.mkdir(parents=True)
    (official_state / "openclaw.json").write_text("{}", encoding="utf-8")

    layout = resolve_openclaw_layout(
        project_root=project_root,
        openclaw_home=home,
        openclaw_repo_path=repo,
        repo_path_is_explicit=False,
    )

    assert layout.state_dir == official_state
    assert layout.workspace_path == official_state / "workspace"
