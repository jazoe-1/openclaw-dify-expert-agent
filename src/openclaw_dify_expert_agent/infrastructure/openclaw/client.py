from __future__ import annotations

import json
import os
import shlex
import shutil
import socket
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

import httpx

from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus
from openclaw_dify_expert_agent.infrastructure.config.settings import Settings


class OpenClawClient:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def probe_repo(self) -> ProbeResult:
        repo = self._settings.openclaw_repo_path
        if self._repo_runtime_ready(repo):
            return ProbeResult(
                name="openclaw.runtime",
                status=ProbeStatus.OK,
                detail=f"OpenClaw repo detected at {repo}",
            )
        command = self._resolve_cli_command()
        if command is not None:
            return ProbeResult(
                name="openclaw.runtime",
                status=ProbeStatus.OK,
                detail=f"OpenClaw CLI detected via {' '.join(command)}",
            )
        return ProbeResult(
            name="openclaw.runtime",
            status=ProbeStatus.ERROR,
            detail=(
                "Unable to locate an OpenClaw runtime. Configure OPENCLAW_REPO_PATH for repo mode, "
                "or configure OPENCLAW_CLI_COMMAND / install `openclaw` on PATH."
            ),
        )

    def probe_workspace(self) -> ProbeResult:
        workspace = self._settings.openclaw_workspace_path
        agents = workspace / "AGENTS.md"
        if workspace.exists() and agents.exists():
            return ProbeResult(
                name="openclaw.workspace",
                status=ProbeStatus.OK,
                detail=f"Workspace detected at {workspace}",
            )
        if workspace.exists():
            return ProbeResult(
                name="openclaw.workspace",
                status=ProbeStatus.WARN,
                detail=f"Workspace exists but bootstrap files are missing under {workspace}",
            )
        return ProbeResult(
            name="openclaw.workspace",
            status=ProbeStatus.WARN,
            detail=(
                f"OpenClaw workspace not ready at {workspace}. "
                "Run OpenClaw onboarding or point OPENCLAW_WORKSPACE_PATH to an initialized workspace."
            ),
        )

    def probe_gateway(self) -> ProbeResult:
        parsed = urlparse(self._settings.openclaw_gateway_url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 18789

        if not self._is_port_open(host, port):
            return ProbeResult(
                name="openclaw.gateway",
                status=ProbeStatus.WARN,
                detail=f"Gateway is not reachable at {host}:{port}",
            )

        try:
            response = httpx.get(
                self._gateway_http_probe_url(),
                timeout=5,
                follow_redirects=False,
            )
            return ProbeResult(
                name="openclaw.gateway",
                status=ProbeStatus.OK,
                detail=f"Gateway reachable with status {response.status_code}",
                metadata={"status_code": response.status_code},
            )
        except Exception as exc:
            return ProbeResult(
                name="openclaw.gateway",
                status=ProbeStatus.OK,
                detail=f"Gateway port is open but HTTP probe was inconclusive: {exc}",
            )

    def install_skill(self) -> ProbeResult:
        source = self._settings.skill_source_dir
        target = self._settings.skill_install_dir

        if not source.exists():
            return ProbeResult(
                name="openclaw.skill_install",
                status=ProbeStatus.ERROR,
                detail=f"Skill source directory missing: {source}",
            )

        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source, target, dirs_exist_ok=True)
        self._write_install_manifest(target)

        return ProbeResult(
            name="openclaw.skill_install",
            status=ProbeStatus.OK,
            detail=f"Skill synced to {target}",
        )

    def start_gateway(self) -> ProbeResult:
        existing = self.probe_gateway()
        if existing.status == ProbeStatus.OK:
            return existing

        self._settings.runtime_dir.mkdir(parents=True, exist_ok=True)
        self._settings.log_dir.mkdir(parents=True, exist_ok=True)

        launch = self._build_gateway_launch()
        if launch is None:
            return ProbeResult(
                name="openclaw.gateway",
                status=ProbeStatus.ERROR,
                detail=(
                    "No usable OpenClaw launch command was found. "
                    "Set OPENCLAW_REPO_PATH or OPENCLAW_CLI_COMMAND before starting the gateway."
                ),
            )

        env = os.environ.copy()
        env.setdefault("OPENCLAW_SKIP_CHANNELS", "1")
        env.setdefault("CLAWDBOT_SKIP_CHANNELS", "1")
        env["OPENCLAW_CONFIG_PATH"] = str(self._settings.openclaw_config_path)
        env["OPENCLAW_STATE_DIR"] = str(self._settings.openclaw_state_dir)

        log_path = self._settings.log_dir / "openclaw-gateway.log"
        log_handle = log_path.open("a", encoding="utf-8")

        creationflags = 0
        if os.name == "nt":
            creationflags = subprocess.CREATE_NEW_PROCESS_GROUP

        process = subprocess.Popen(
            launch["command"],
            cwd=launch["cwd"],
            env=env,
            stdout=log_handle,
            stderr=subprocess.STDOUT,
            creationflags=creationflags,
        )
        (self._settings.runtime_dir / "openclaw_gateway.pid").write_text(
            str(process.pid),
            encoding="utf-8",
        )

        deadline = time.time() + self._settings.openclaw_start_timeout_seconds
        while time.time() < deadline:
            probe = self.probe_gateway()
            if probe.status == ProbeStatus.OK:
                probe.detail = (
                    f"{probe.detail}. Started process pid={process.pid}, logs={log_path}"
                )
                return probe
            time.sleep(2)

        return ProbeResult(
            name="openclaw.gateway",
            status=ProbeStatus.ERROR,
            detail=(
                "OpenClaw gateway start timed out. "
                f"Check logs at {log_path} and pid {process.pid}."
            ),
        )

    def _build_gateway_launch(self) -> dict[str, object] | None:
        port = str(urlparse(self._settings.openclaw_gateway_url).port or 18789)

        if self._settings.openclaw_cli_command:
            command = [*self._split_command(self._settings.openclaw_cli_command), "gateway", "--port", port]
            if not self._command_exists(command):
                return None
            return {"command": command, "cwd": None}

        repo = self._settings.openclaw_repo_path
        if self._repo_runtime_ready(repo):
            return {
                "command": [
                    self._settings.openclaw_node_binary,
                    "openclaw.mjs",
                    "gateway",
                    "--port",
                    port,
                ],
                "cwd": repo,
            }

        command = self._resolve_cli_command()
        if command is None:
            return None
        return {"command": [*command, "gateway", "--port", port], "cwd": None}

    def _resolve_cli_command(self) -> list[str] | None:
        if self._settings.openclaw_cli_command:
            command = self._split_command(self._settings.openclaw_cli_command)
            if self._command_exists(command):
                return command
            return None

        discovered = shutil.which("openclaw")
        if discovered:
            return [discovered]
        return None

    def _gateway_http_probe_url(self) -> str:
        parsed = urlparse(self._settings.openclaw_gateway_url)
        scheme = parsed.scheme
        if scheme == "ws":
            scheme = "http"
        elif scheme == "wss":
            scheme = "https"
        elif not scheme:
            scheme = "http"
        path = parsed.path or "/"
        return parsed._replace(scheme=scheme, path=path).geturl()

    def _write_install_manifest(self, target: Path) -> None:
        manifest = {
            "version": 1,
            "project_root": str(self._settings.project_root),
            "python_path": sys.executable,
            "generated_at": datetime.now(UTC).isoformat(),
        }
        (target / ".ocde-install.json").write_text(
            json.dumps(manifest, ensure_ascii=True, indent=2) + "\n",
            encoding="utf-8",
        )

    @staticmethod
    def _repo_runtime_ready(repo: Path | None) -> bool:
        if repo is None:
            return False
        launcher = repo / "openclaw.mjs"
        dist = repo / "dist" / "entry.js"
        return launcher.exists() and dist.exists()

    @staticmethod
    def _split_command(command: str) -> list[str]:
        return shlex.split(command, posix=os.name != "nt")

    @staticmethod
    def _command_exists(command: list[str]) -> bool:
        if not command:
            return False
        executable = command[0]
        pathish = Path(executable)
        if any(sep in executable for sep in ("/", "\\")) or pathish.drive:
            return pathish.exists()
        return shutil.which(executable) is not None

    @staticmethod
    def _is_port_open(host: str, port: int) -> bool:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(2)
            return sock.connect_ex((host, port)) == 0
