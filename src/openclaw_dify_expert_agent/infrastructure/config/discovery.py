from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _normalize_path(value: str | Path | None) -> Path | None:
    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    expanded = os.path.expandvars(os.path.expanduser(raw))
    return Path(expanded).resolve()


def resolve_project_root(start: Path) -> Path:
    current = start.resolve()
    for candidate in (current, *current.parents):
        if (candidate / "pyproject.toml").exists() and (candidate / "skills").exists():
            return candidate
    return current.parents[4]


def resolve_openclaw_home_dir(openclaw_home: Path | None = None) -> Path:
    explicit = _normalize_path(openclaw_home)
    if explicit is not None:
        return explicit

    for key in ("HOME", "USERPROFILE"):
        candidate = _normalize_path(os.environ.get(key))
        if candidate is not None:
            return candidate

    return Path.home().resolve()


def discover_openclaw_repo_path(project_root: Path) -> Path | None:
    candidates = [
        project_root / "openclaw",
        project_root.parent / "openclaw",
        project_root.parent.parent / "openclaw",
    ]
    seen: set[Path] = set()
    for candidate in candidates:
        resolved = candidate.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        if (resolved / "openclaw.mjs").exists():
            return resolved
    return None


def resolve_repo_local_state_dir(repo_path: Path | None) -> Path | None:
    if repo_path is None:
        return None
    candidate = repo_path / ".openclaw-state"
    if (candidate / "openclaw.json").exists():
        return candidate
    return None


@dataclass(slots=True)
class OpenClawLayout:
    home_dir: Path
    state_dir: Path
    config_path: Path
    workspace_path: Path
    repo_path: Path | None


def resolve_openclaw_layout(
    *,
    project_root: Path,
    openclaw_home: Path | None = None,
    openclaw_state_dir: Path | None = None,
    openclaw_config_path: Path | None = None,
    openclaw_workspace_path: Path | None = None,
    openclaw_repo_path: Path | None = None,
    repo_path_is_explicit: bool = False,
) -> OpenClawLayout:
    normalized_home = _normalize_path(openclaw_home)
    normalized_state_dir = _normalize_path(openclaw_state_dir)
    normalized_config_path = _normalize_path(openclaw_config_path)
    normalized_workspace_path = _normalize_path(openclaw_workspace_path)
    normalized_repo_path = _normalize_path(openclaw_repo_path)

    home_dir = resolve_openclaw_home_dir(normalized_home)
    repo_path = normalized_repo_path or discover_openclaw_repo_path(project_root)
    repo_state_dir = resolve_repo_local_state_dir(repo_path)
    official_state_dir = home_dir / ".openclaw"

    if normalized_state_dir is not None:
        state_dir = normalized_state_dir
    elif normalized_workspace_path is not None:
        state_dir = normalized_workspace_path.parent
    elif normalized_config_path is not None:
        state_dir = normalized_config_path.parent
    elif repo_state_dir is not None and (
        repo_path_is_explicit or not (official_state_dir / "openclaw.json").exists()
    ):
        state_dir = repo_state_dir
    else:
        state_dir = official_state_dir

    config_path = normalized_config_path or (state_dir / "openclaw.json")
    workspace_path = normalized_workspace_path or (state_dir / "workspace")

    return OpenClawLayout(
        home_dir=home_dir,
        state_dir=state_dir,
        config_path=config_path,
        workspace_path=workspace_path,
        repo_path=repo_path,
    )
