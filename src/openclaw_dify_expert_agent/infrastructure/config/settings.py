from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from openclaw_dify_expert_agent.infrastructure.config.discovery import (
    resolve_openclaw_layout,
    resolve_project_root,
)


PROJECT_ROOT = resolve_project_root(Path(__file__))
LOCAL_DIFY_HOSTS = {"127.0.0.1", "localhost", "0.0.0.0", "::1"}
DEFAULT_DOCKER_WORKFLOW_SERVICE_API_BASE_URL = "http://api:5001"
DEFAULT_DOCKER_HOST_ALIAS = "host.docker.internal"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    openclaw_home: Path | None = None
    openclaw_state_dir: Path | None = None
    openclaw_repo_path: Path | None = None
    openclaw_workspace_path: Path | None = None
    openclaw_config_path: Path | None = None
    openclaw_cli_command: str | None = None
    openclaw_gateway_url: str = "http://127.0.0.1:18789"
    openclaw_node_binary: str = "node"
    openclaw_skill_name: str = "dify-workflow-builder"
    openclaw_start_timeout_seconds: int = 45
    ocde_state_dir: Path | None = None

    dify_base_url: str = "http://127.0.0.1"
    dify_workflow_service_api_base_url: str | None = None
    dify_workflow_host_alias: str = DEFAULT_DOCKER_HOST_ALIAS
    dify_email: str | None = None
    dify_password: SecretStr | None = None
    dify_console_token: SecretStr | None = None
    dify_login_timeout_seconds: int = 15
    dify_request_timeout_seconds: int = 60
    dify_workflow_run_timeout_seconds: int = 180
    dify_workflow_block_catalog_path: Path | None = None
    dify_extra_workflow_block_types: str | None = None

    @field_validator(
        "openclaw_home",
        "openclaw_state_dir",
        "openclaw_repo_path",
        "openclaw_workspace_path",
        "openclaw_config_path",
        "ocde_state_dir",
        "dify_workflow_block_catalog_path",
        mode="before",
    )
    @classmethod
    def _normalize_paths(cls, value: Any) -> Any:
        if value in (None, ""):
            return None
        raw = str(value).strip()
        if not raw:
            return None
        return Path(raw).expanduser()

    @field_validator("openclaw_cli_command", mode="before")
    @classmethod
    def _normalize_command(cls, value: Any) -> Any:
        if value in (None, ""):
            return None
        normalized = str(value).strip()
        return normalized or None

    @field_validator("dify_workflow_service_api_base_url", "dify_extra_workflow_block_types", mode="before")
    @classmethod
    def _normalize_optional_string(cls, value: Any) -> Any:
        if value in (None, ""):
            return None
        normalized = str(value).strip()
        return normalized or None

    @model_validator(mode="after")
    def _apply_discovered_layout(self) -> Settings:
        layout = resolve_openclaw_layout(
            project_root=PROJECT_ROOT,
            openclaw_home=self.openclaw_home,
            openclaw_state_dir=self.openclaw_state_dir,
            openclaw_config_path=self.openclaw_config_path,
            openclaw_workspace_path=self.openclaw_workspace_path,
            openclaw_repo_path=self.openclaw_repo_path,
            repo_path_is_explicit=self.openclaw_repo_path is not None,
        )
        self.openclaw_home = layout.home_dir
        self.openclaw_state_dir = layout.state_dir
        self.openclaw_config_path = layout.config_path
        self.openclaw_workspace_path = layout.workspace_path
        self.openclaw_repo_path = layout.repo_path
        return self

    @property
    def project_root(self) -> Path:
        return PROJECT_ROOT

    @property
    def skill_source_dir(self) -> Path:
        return self.project_root / "skills" / self.openclaw_skill_name

    @property
    def skill_install_dir(self) -> Path:
        return self.openclaw_workspace_path / "skills" / self.openclaw_skill_name

    @property
    def runtime_dir(self) -> Path:
        return self.project_root / "runtime"

    @property
    def log_dir(self) -> Path:
        return self.project_root / "logs"

    @property
    def expert_state_dir(self) -> Path:
        if self.ocde_state_dir is not None:
            return self.ocde_state_dir
        return self.openclaw_workspace_path / ".ocde-state" / "openclaw-dify-expert-agent"

    @property
    def extra_workflow_block_types(self) -> list[str]:
        if not self.dify_extra_workflow_block_types:
            return []
        return [
            item.strip()
            for item in self.dify_extra_workflow_block_types.split(",")
            if item.strip()
        ]

    @property
    def workflow_service_api_base_url(self) -> str:
        if self.dify_workflow_service_api_base_url:
            return self.dify_workflow_service_api_base_url.rstrip("/")

        parsed = urlparse(self.dify_base_url)
        if (parsed.hostname or "").strip().lower() in LOCAL_DIFY_HOSTS:
            return DEFAULT_DOCKER_WORKFLOW_SERVICE_API_BASE_URL

        return self.dify_base_url.rstrip("/")
