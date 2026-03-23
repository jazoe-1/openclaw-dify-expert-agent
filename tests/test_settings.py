from pathlib import Path

from openclaw_dify_expert_agent.infrastructure.config.settings import Settings


def test_default_skill_path_derivation() -> None:
    settings = Settings()
    assert settings.skill_source_dir.name == settings.openclaw_skill_name
    assert settings.skill_install_dir.name == settings.openclaw_skill_name


def test_default_openclaw_paths_follow_official_layout() -> None:
    settings = Settings(
        openclaw_repo_path=Path.cwd() / "missing-openclaw-repo",
        openclaw_state_dir=None,
        openclaw_workspace_path=None,
        openclaw_config_path=None,
    )

    assert settings.openclaw_state_dir.name == ".openclaw"
    assert settings.openclaw_workspace_path == settings.openclaw_state_dir / "workspace"
    assert settings.openclaw_config_path == settings.openclaw_state_dir / "openclaw.json"


def test_explicit_workspace_and_config_drive_layout(tmp_path: Path) -> None:
    workspace_path = (tmp_path / "custom-workspace").resolve()
    config_path = (tmp_path / "custom-state" / "openclaw.json").resolve()

    settings = Settings(
        openclaw_repo_path=None,
        openclaw_state_dir=None,
        openclaw_workspace_path=workspace_path,
        openclaw_config_path=config_path,
    )

    assert settings.openclaw_workspace_path == workspace_path
    assert settings.openclaw_config_path == config_path


def test_expert_state_dir_defaults_under_workspace(tmp_path: Path) -> None:
    workspace_path = (tmp_path / "workspace").resolve()
    config_path = (tmp_path / "state" / "openclaw.json").resolve()

    settings = Settings(
        openclaw_workspace_path=workspace_path,
        openclaw_config_path=config_path,
    )

    assert settings.expert_state_dir == workspace_path / ".ocde-state" / "openclaw-dify-expert-agent"
