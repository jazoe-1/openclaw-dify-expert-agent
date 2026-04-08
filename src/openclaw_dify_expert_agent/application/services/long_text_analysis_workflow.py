from __future__ import annotations

import re
from typing import Any

from openclaw_dify_expert_agent.application.services.llm_model_selection import LLMModelSelectionService
from openclaw_dify_expert_agent.application.services.workflow_spec import WorkflowSpecService
from openclaw_dify_expert_agent.domain.expert import MODEL_PROFILE_BALANCED_TEXT
from openclaw_dify_expert_agent.domain.feasibility import TaskFeasibilityProfile
from openclaw_dify_expert_agent.domain.workflow_compile import LONG_TEXT_EXECUTION_AUTO
from openclaw_dify_expert_agent.domain.workflow_spec import WorkflowSpec, WorkflowSpecResult
from openclaw_dify_expert_agent.infrastructure.dify.advanced_graphs import (
    build_long_text_analysis_workflow_graph,
)
from openclaw_dify_expert_agent.infrastructure.dify.client import DifyClient
from openclaw_dify_expert_agent.infrastructure.dify.graph_factory import DEFAULT_WORKFLOW_FEATURES


DEFAULT_LONG_TEXT_RESPONSE_SECTIONS = [
    "执行摘要",
    "关键结论",
    "主要风险",
    "后续动作",
    "证据与范围",
]
MIGRATION_PLAN_RESPONSE_SECTIONS = [
    "前置检查",
    "迁移步骤",
    "风险与回滚",
    "人工确认事项",
]
MIGRATION_PLAN_MARKERS = (
    "迁移方案",
    "上线方案",
    "部署方案",
    "执行方案",
    "升级方案",
    "迁移到另一台电脑",
    "迁移到另一台机器",
    "迁移到其他电脑",
    "rollout plan",
    "deployment plan",
    "migration plan",
    "cutover plan",
    "runbook",
)
EXPLICIT_RESPONSE_SECTION_MARKERS = (
    *MIGRATION_PLAN_RESPONSE_SECTIONS,
    *DEFAULT_LONG_TEXT_RESPONSE_SECTIONS,
)
EXPLICIT_SECTION_PATTERNS = (
    re.compile(
        r"(?:按|按照|请按|请严格按|必须按|必须严格按)(?:以下)?\s*[:：]?\s*"
        r"(?P<body>[^\n]{4,160}?)"
        r"(?:\s*[一二三四五六七八九十0-9]+段)?(?:输出|展开|组织|撰写|回答)"
    ),
    re.compile(
        r"(?:sections?|章节|部分)\s*[:：]?\s*(?P<body>[^\n]{4,160})",
        re.IGNORECASE,
    ),
)


def _normalize_response_sections(response_sections: list[str] | None) -> list[str]:
    normalized: list[str] = []
    for item in response_sections or []:
        candidate = str(item).strip()
        if candidate and candidate not in normalized:
            normalized.append(candidate)
    return normalized


def _goal_text(validation_inputs: dict[str, Any]) -> str:
    return "\n".join(
        str(validation_inputs.get(key) or "").strip()
        for key in ("analysis_goal", "query", "validation_query", "document_text")
        if str(validation_inputs.get(key) or "").strip()
    )


def _explicit_response_sections(goal_text: str) -> list[str]:
    compact_goal = (goal_text or "").strip()
    if not compact_goal:
        return []
    for pattern in EXPLICIT_SECTION_PATTERNS:
        for match in pattern.finditer(compact_goal):
            candidate = str(match.group("body") or "").strip()
            if not candidate:
                continue
            candidate = re.sub(r"[“”\"'`]", "", candidate)
            parts = [
                re.sub(r"\s+", " ", item).strip(" ：:;；,.，。 ")
                for item in re.split(r"[、,，/|；;]+", candidate)
            ]
            sections: list[str] = []
            for item in parts:
                normalized = re.sub(
                    r"^(?:第?[一二三四五六七八九十0-9]+(?:段|部分|节|章节)?\s*)",
                    "",
                    item,
                )
                normalized = re.sub(r"\s*(?:[一二三四五六七八九十0-9]+段)$", "", normalized)
                normalized = normalized.strip(" ：:;；,.，。 ")
                if len(normalized) < 2 or len(normalized) > 24 or normalized in sections:
                    continue
                sections.append(normalized)
            if 2 <= len(sections) <= 8:
                return sections
    return []


def _resolved_response_sections(
    *,
    validation_inputs: dict[str, Any],
    response_sections: list[str] | None,
) -> list[str]:
    normalized_sections = _normalize_response_sections(response_sections)
    if normalized_sections:
        return normalized_sections

    goal_text = _goal_text(validation_inputs)
    explicit_custom_sections = _explicit_response_sections(goal_text)
    if explicit_custom_sections:
        return explicit_custom_sections
    explicit_sections = [item for item in EXPLICIT_RESPONSE_SECTION_MARKERS if item in goal_text]
    if any(item in explicit_sections for item in MIGRATION_PLAN_RESPONSE_SECTIONS):
        return MIGRATION_PLAN_RESPONSE_SECTIONS.copy()
    if explicit_sections:
        return explicit_sections

    lowered_goal = goal_text.lower()
    if any(marker in lowered_goal for marker in MIGRATION_PLAN_MARKERS):
        return MIGRATION_PLAN_RESPONSE_SECTIONS.copy()
    return DEFAULT_LONG_TEXT_RESPONSE_SECTIONS.copy()


class LongTextAnalysisWorkflowService:
    def __init__(self, dify: DifyClient) -> None:
        self._workflow_spec = WorkflowSpecService(dify)
        self._model_selection = LLMModelSelectionService(dify)

    def build_and_validate(
        self,
        *,
        app_name: str,
        validation_inputs: dict[str, Any],
        target_app_id: str | None = None,
        description: str = "",
        publish: bool = False,
        model_profile: str = MODEL_PROFILE_BALANCED_TEXT,
        model_provider: str | None = None,
        model_name: str | None = None,
        preferred_language: str = "zh-CN",
        response_sections: list[str] | None = None,
        task_profile: TaskFeasibilityProfile | None = None,
        execution_mode: str = LONG_TEXT_EXECUTION_AUTO,
        published_certification_required: bool | None = None,
    ) -> WorkflowSpecResult:
        normalized_inputs = {
            str(key): value
            for key, value in validation_inputs.items()
            if str(key).strip()
        }
        selected_sections = _resolved_response_sections(
            validation_inputs=normalized_inputs,
            response_sections=response_sections,
        )
        _, model = self._model_selection.select_model(
            profile=model_profile,
            model_provider=model_provider,
            model_name=model_name,
            feasibility_profile=task_profile,
            build_strategy="advanced-suite",
        )
        if model is None:
            raise RuntimeError("No chat-capable model is available for long-text analysis.")

        graph = build_long_text_analysis_workflow_graph(
            model_provider=str(model["provider"]),
            model_name=str(model["model"]),
            preferred_language=preferred_language,
            response_sections=selected_sections,
            execution_mode=execution_mode,
        )
        validation_query = str(
            normalized_inputs.get("analysis_goal")
            or normalized_inputs.get("query")
            or normalized_inputs.get("document_text")
            or "长文本分析验证"
        ).strip() or "长文本分析验证"
        spec = WorkflowSpec(
            app_name=app_name,
            validation_query=validation_query,
            validation_inputs=normalized_inputs,
            graph=graph,
            features=DEFAULT_WORKFLOW_FEATURES,
            description=description,
            publish=publish,
            marked_comment="created by ocde long text analysis workflow service",
            fallback_to_published_on_failure=publish,
            published_validation_user="ocde-long-text-validator",
            published_certification_required=bool(publish and published_certification_required),
            target_app_id=target_app_id,
        )
        return self._workflow_spec.build_and_validate(spec)
