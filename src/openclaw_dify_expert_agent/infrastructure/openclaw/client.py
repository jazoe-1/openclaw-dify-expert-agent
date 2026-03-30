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
from uuid import uuid4

import httpx

from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus
from openclaw_dify_expert_agent.infrastructure.config.settings import Settings


class OpenClawClient:
    SPECIALIZED_AGENT_SKILL_FILTERS: dict[str, list[str]] = {
        "route-planner": ["dify-workflow-builder"],
        "task-contract": [],
        "tuning-advisor": [],
        "quality-review": [],
    }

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
        self._ensure_specialized_agents_registered()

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

    def run_agent_json(
        self,
        *,
        message: str,
        agent_id: str = "main",
        thinking: str | None = "low",
        timeout_seconds: int = 90,
        use_local: bool = False,
        isolated_session: bool = True,
        session_scope: str | None = None,
    ) -> tuple[ProbeResult, dict[str, object] | None]:
        self._ensure_specialized_agents_registered(agent_id)
        launch = self._build_agent_launch(
            agent_id=agent_id,
            message=message,
            thinking=thinking,
            timeout_seconds=timeout_seconds,
            use_local=use_local,
            isolated_session=isolated_session,
            session_scope=session_scope,
        )
        if launch is None:
            return (
                ProbeResult(
                    name="openclaw.agent",
                    status=ProbeStatus.ERROR,
                    detail=(
                        "No usable OpenClaw agent command was found. "
                        "Set OPENCLAW_REPO_PATH or OPENCLAW_CLI_COMMAND."
                    ),
                ),
                None,
            )

        env = os.environ.copy()
        env.setdefault("OPENCLAW_SKIP_CHANNELS", "1")
        env.setdefault("CLAWDBOT_SKIP_CHANNELS", "1")
        env["OPENCLAW_CONFIG_PATH"] = str(self._settings.openclaw_config_path)
        env["OPENCLAW_STATE_DIR"] = str(self._settings.openclaw_state_dir)

        try:
            completed = subprocess.run(
                launch["command"],
                cwd=launch["cwd"],
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=max(10, timeout_seconds + 15),
                check=False,
            )
        except subprocess.TimeoutExpired:
            return (
                ProbeResult(
                    name="openclaw.agent",
                    status=ProbeStatus.ERROR,
                    detail=f"OpenClaw agent call timed out after {timeout_seconds} seconds.",
                ),
                None,
            )
        except OSError as exc:
            return (
                ProbeResult(
                    name="openclaw.agent",
                    status=ProbeStatus.ERROR,
                    detail=f"Failed to launch OpenClaw agent command: {exc}",
                ),
                None,
            )

        stdout = completed.stdout.strip()
        stderr = completed.stderr.strip()
        combined_detail = stderr or stdout
        if completed.returncode != 0:
            if agent_id != "main" and self._should_fallback_to_main_agent(combined_detail):
                return self.run_agent_json(
                    message=message,
                    agent_id="main",
                    thinking=thinking,
                    timeout_seconds=timeout_seconds,
                    use_local=use_local,
                    isolated_session=isolated_session,
                    session_scope=session_scope,
                )
            return (
                ProbeResult(
                    name="openclaw.agent",
                    status=ProbeStatus.ERROR,
                    detail=combined_detail or f"OpenClaw agent command exited with code {completed.returncode}.",
                    metadata={"returncode": completed.returncode},
                ),
                None,
            )

        if not stdout:
            return (
                ProbeResult(
                    name="openclaw.agent",
                    status=ProbeStatus.ERROR,
                    detail="OpenClaw agent command returned no stdout.",
                ),
                None,
            )

        try:
            payload = json.loads(stdout)
        except json.JSONDecodeError as exc:
            return (
                ProbeResult(
                    name="openclaw.agent",
                    status=ProbeStatus.ERROR,
                    detail=f"OpenClaw agent JSON parse failed: {exc}",
                ),
                None,
            )

        if not isinstance(payload, dict):
            return (
                ProbeResult(
                    name="openclaw.agent",
                    status=ProbeStatus.ERROR,
                    detail="OpenClaw agent command did not return a JSON object.",
                ),
                None,
            )

        return (
            ProbeResult(
                name="openclaw.agent",
                status=ProbeStatus.OK,
                detail=f"OpenClaw agent completed with status {payload.get('status') or 'unknown'}.",
            ),
            payload,
        )

    @staticmethod
    def _should_fallback_to_main_agent(detail: str) -> bool:
        lowered = (detail or "").lower()
        return "unknown agent id" in lowered

    def _build_gateway_launch(self) -> dict[str, object] | None:
        port = str(urlparse(self._settings.openclaw_gateway_url).port or 18789)

        if self._settings.openclaw_cli_command:
            command = [*self._split_command(self._settings.openclaw_cli_command), "gateway", "run", "--port", port]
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
                    "run",
                    "--port",
                    port,
                ],
                "cwd": repo,
            }

        command = self._resolve_cli_command()
        if command is None:
            return None
        return {"command": [*command, "gateway", "run", "--port", port], "cwd": None}

    def _build_agent_launch(
        self,
        *,
        agent_id: str,
        message: str,
        thinking: str | None,
        timeout_seconds: int,
        use_local: bool,
        isolated_session: bool,
        session_scope: str | None,
    ) -> dict[str, object] | None:
        command, cwd = self._resolve_command_launch()
        if command is None:
            return None

        agent_command = [*command, "agent", "--agent", agent_id, "--message", message, "--json"]
        if isolated_session:
            agent_command.extend(["--session-id", self._build_isolated_session_id(agent_id, session_scope)])
        if thinking:
            agent_command.extend(["--thinking", thinking])
        if timeout_seconds > 0:
            agent_command.extend(["--timeout", str(timeout_seconds)])
        if use_local:
            agent_command.append("--local")
        return {"command": agent_command, "cwd": cwd}

    @staticmethod
    def _build_isolated_session_id(agent_id: str, session_scope: str | None) -> str:
        raw_scope = (session_scope or agent_id or "main").strip().lower()
        normalized_scope = "".join(ch if ch.isalnum() else "-" for ch in raw_scope).strip("-") or "main"
        return f"ocde-{normalized_scope}-{uuid4().hex[:12]}"

    def _ensure_specialized_agents_registered(self, agent_id: str | None = None) -> None:
        targets = (
            {agent_id}
            if agent_id and agent_id in self.SPECIALIZED_AGENT_SKILL_FILTERS
            else set(self.SPECIALIZED_AGENT_SKILL_FILTERS)
        )
        if not targets:
            return

        config_path = self._settings.openclaw_config_path
        try:
            raw = config_path.read_text(encoding="utf-8") if config_path.exists() else "{}"
            payload = json.loads(raw)
        except (OSError, json.JSONDecodeError):
            return
        if not isinstance(payload, dict):
            return

        agents = payload.get("agents")
        if not isinstance(agents, dict):
            agents = {}
            payload["agents"] = agents

        entries = agents.get("list")
        if not isinstance(entries, list):
            entries = []
            agents["list"] = entries

        changed = False
        main_entry = self._find_agent_entry(entries, "main")
        if main_entry is None:
            entries.insert(
                0,
                {
                    "id": "main",
                    "default": True,
                    "workspace": str(self._settings.openclaw_workspace_path),
                },
            )
            changed = True
        elif not any(isinstance(item, dict) and item.get("default") is True for item in entries):
            main_entry["default"] = True
            changed = True

        for target in sorted(targets):
            skill_filter = list(self.SPECIALIZED_AGENT_SKILL_FILTERS[target])
            entry = self._find_agent_entry(entries, target)
            desired_workspace = str(self._settings.openclaw_state_dir / f"workspace-{target}")
            if entry is None:
                entries.append(
                    {
                        "id": target,
                        "workspace": desired_workspace,
                        "skills": skill_filter,
                    }
                )
                changed = True
                continue

            if entry.get("workspace") != desired_workspace:
                entry["workspace"] = desired_workspace
                changed = True
            if entry.get("skills") != skill_filter:
                entry["skills"] = skill_filter
                changed = True

        if not changed:
            return

        try:
            config_path.parent.mkdir(parents=True, exist_ok=True)
            config_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except OSError:
            return

    @staticmethod
    def _find_agent_entry(entries: list[object], agent_id: str) -> dict[str, object] | None:
        normalized = (agent_id or "").strip().lower()
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            current = str(entry.get("id") or "").strip().lower()
            if current == normalized:
                return entry
        return None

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

    def _resolve_command_launch(self) -> tuple[list[str] | None, Path | None]:
        if self._settings.openclaw_cli_command:
            command = self._split_command(self._settings.openclaw_cli_command)
            if self._command_exists(command):
                return command, None
            return None, None

        repo = self._settings.openclaw_repo_path
        if self._repo_runtime_ready(repo):
            return [self._settings.openclaw_node_binary, "openclaw.mjs"], repo

        command = self._resolve_cli_command()
        if command is None:
            return None, None
        return command, None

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
