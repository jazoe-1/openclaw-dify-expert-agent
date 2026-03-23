from __future__ import annotations

from uuid import NAMESPACE_URL, UUID, uuid5


_USER_NAMESPACE = "https://github.com/jazoe-1/openclaw-dify-expert-agent/workflow-users"


def normalize_workflow_user_id(value: str | None, *, purpose: str) -> str:
    normalized = (value or "").strip()
    if normalized:
        try:
            return str(UUID(normalized))
        except ValueError:
            pass
    seed = normalized or purpose.strip() or "workflow-run"
    return str(uuid5(NAMESPACE_URL, f"{_USER_NAMESPACE}/{purpose.strip() or 'workflow-run'}/{seed}"))


DEFAULT_PUBLISHED_VALIDATION_USER_ID = normalize_workflow_user_id(
    None,
    purpose="published-validation",
)
DEFAULT_REUSE_RUN_USER_ID = normalize_workflow_user_id(
    None,
    purpose="reuse-run",
)
