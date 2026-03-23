from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


DEFAULT_MINIMAL_SYSTEM_PROMPT = (
    "你是一个可靠、简洁、对中文用户友好的 AI 助手。"
    "请默认使用简体中文直接回答用户问题。"
)


@dataclass(slots=True)
class MinimalWorkflowRequest:
    app_name: str
    validation_query: str
    description: str = ""
    system_prompt: str = DEFAULT_MINIMAL_SYSTEM_PROMPT
    user_prompt_template: str = "{{#start.query#}}"
    publish: bool = False


@dataclass(slots=True)
class MinimalWorkflowResult:
    app_id: str
    app_name: str
    mode: str
    model_provider: str
    model_name: str
    draft_hash: str
    workflow_run_id: str | None = None
    task_id: str | None = None
    run_status: str | None = None
    run_outputs: dict[str, Any] = field(default_factory=dict)
    run_error: str | None = None
    attempted_models: list[str] = field(default_factory=list)
    published: bool = False
    published_at: int | str | None = None
