from __future__ import annotations

import importlib.util
import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

MANIFEST_FILENAME = ".ocde-install.json"
CLI_MODULE = "openclaw_dify_expert_agent.interfaces.cli"


def resolve_python(project_root: Path) -> Path:
    windows = project_root / ".venv" / "Scripts" / "python.exe"
    if windows.exists():
        return windows

    posix = project_root / ".venv" / "bin" / "python"
    if posix.exists():
        return posix

    raise FileNotFoundError(f"Unable to locate project Python interpreter under {project_root}")


def split_command(command: str) -> list[str]:
    return shlex.split(command, posix=os.name != "nt")


def load_install_manifest(skill_root: Path) -> dict[str, str]:
    manifest_path = skill_root / MANIFEST_FILENAME
    if not manifest_path.exists():
        return {}
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def resolve_project_root(skill_root: Path, manifest: dict[str, str]) -> Path | None:
    from_env = os.environ.get("OCDE_PROJECT_ROOT")
    if from_env:
        return Path(from_env).expanduser().resolve()

    manifest_root = manifest.get("project_root")
    if manifest_root:
        candidate = Path(manifest_root).expanduser().resolve()
        if candidate.exists():
            return candidate

    for candidate in (skill_root, *skill_root.parents):
        if (candidate / "pyproject.toml").exists() and (candidate / "src").exists():
            return candidate

    return None


def current_python_has_project() -> bool:
    return importlib.util.find_spec("openclaw_dify_expert_agent") is not None


def resolve_cli_command(skill_root: Path) -> tuple[list[str], Path | None]:
    env_command = os.environ.get("OCDE_COMMAND")
    if env_command:
        return split_command(env_command), None

    installed = shutil.which("ocde")
    if installed:
        return [installed], None

    manifest = load_install_manifest(skill_root)
    project_root = resolve_project_root(skill_root, manifest)

    if current_python_has_project():
        return [sys.executable, "-m", CLI_MODULE], project_root

    env_python = os.environ.get("OCDE_PYTHON")
    if env_python:
        return [str(Path(env_python).expanduser().resolve()), "-m", CLI_MODULE], project_root

    manifest_python = manifest.get("python_path")
    if manifest_python:
        candidate = Path(manifest_python).expanduser().resolve()
        if candidate.exists():
            return [str(candidate), "-m", CLI_MODULE], project_root

    if project_root is not None:
        return [str(resolve_python(project_root)), "-m", CLI_MODULE], project_root

    raise RuntimeError(
        "Unable to locate the OpenClaw Dify Expert Agent runtime. "
        "Set OCDE_COMMAND, OCDE_PROJECT_ROOT, or OCDE_PYTHON."
    )


def main() -> int:
    skill_root = Path(__file__).resolve().parents[1]
    command_prefix, cwd = resolve_cli_command(skill_root)

    command = [
        *command_prefix,
        "build-minimal-workflow",
        "--json",
        *sys.argv[1:],
    ]

    completed = subprocess.run(
        command,
        cwd=cwd,
        text=True,
    )
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
