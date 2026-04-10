from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class TaskExecutionStage:
    stage_id: str
    title: str
    objective: str
    stage_type: str = "analysis"
    required_capabilities: list[str] = field(default_factory=list)
    preferred_blueprint_ids: list[str] = field(default_factory=list)
    depends_on: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @classmethod
    def from_mapping(cls, payload: dict[str, Any]) -> TaskExecutionStage:
        return cls(
            stage_id=str(payload.get("stage_id") or "").strip(),
            title=str(payload.get("title") or "").strip(),
            objective=str(payload.get("objective") or "").strip(),
            stage_type=str(payload.get("stage_type") or "analysis").strip() or "analysis",
            required_capabilities=[
                str(item).strip() for item in payload.get("required_capabilities") or [] if str(item).strip()
            ],
            preferred_blueprint_ids=[
                str(item).strip() for item in payload.get("preferred_blueprint_ids") or [] if str(item).strip()
            ],
            depends_on=[str(item).strip() for item in payload.get("depends_on") or [] if str(item).strip()],
            notes=[str(item).strip() for item in payload.get("notes") or [] if str(item).strip()],
        )

    def to_mapping(self) -> dict[str, Any]:
        return {
            "stage_id": self.stage_id,
            "title": self.title,
            "objective": self.objective,
            "stage_type": self.stage_type,
            "required_capabilities": self.required_capabilities,
            "preferred_blueprint_ids": self.preferred_blueprint_ids,
            "depends_on": self.depends_on,
            "notes": self.notes,
        }


@dataclass(slots=True)
class TaskExecutionPlan:
    summary: str = ""
    execution_mode: str = "single_stage"
    primary_stage_id: str | None = None
    stages: list[TaskExecutionStage] = field(default_factory=list)
    reasoning: list[str] = field(default_factory=list)
    parallel_stage_groups: list[list[str]] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)

    @classmethod
    def from_mapping(cls, payload: dict[str, Any]) -> TaskExecutionPlan:
        return cls(
            summary=str(payload.get("summary") or "").strip(),
            execution_mode=str(payload.get("execution_mode") or "single_stage").strip() or "single_stage",
            primary_stage_id=(
                str(payload.get("primary_stage_id")).strip()
                if payload.get("primary_stage_id") is not None
                else None
            )
            or None,
            stages=[
                TaskExecutionStage.from_mapping(item)
                for item in payload.get("stages") or []
                if isinstance(item, dict)
            ],
            reasoning=[str(item).strip() for item in payload.get("reasoning") or [] if str(item).strip()],
            parallel_stage_groups=[
                [str(stage_id).strip() for stage_id in group if str(stage_id).strip()]
                for group in payload.get("parallel_stage_groups") or []
                if isinstance(group, list)
            ],
            risks=[str(item).strip() for item in payload.get("risks") or [] if str(item).strip()],
        )

    def to_mapping(self) -> dict[str, Any]:
        return {
            "summary": self.summary,
            "execution_mode": self.execution_mode,
            "primary_stage_id": self.primary_stage_id,
            "stages": [item.to_mapping() for item in self.stages],
            "reasoning": self.reasoning,
            "parallel_stage_groups": self.parallel_stage_groups,
            "risks": self.risks,
        }

    def aggregated_capabilities(self) -> list[str]:
        merged: list[str] = []
        seen: set[str] = set()
        for stage in self.stages:
            for capability in stage.required_capabilities:
                normalized = str(capability).strip()
                if not normalized or normalized in seen:
                    continue
                seen.add(normalized)
                merged.append(normalized)
        return merged


@dataclass(slots=True)
class TaskStageExecutionRecord:
    stage_id: str
    status: str = "pending"
    summary: str = ""
    stage_type: str = "analysis"
    details: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    started_at: str | None = None
    completed_at: str | None = None

    @classmethod
    def from_mapping(cls, payload: dict[str, Any]) -> "TaskStageExecutionRecord":
        return cls(
            stage_id=str(payload.get("stage_id") or "").strip(),
            status=str(payload.get("status") or "pending").strip() or "pending",
            summary=str(payload.get("summary") or "").strip(),
            stage_type=str(payload.get("stage_type") or "analysis").strip() or "analysis",
            details=dict(payload.get("details") or {}),
            error=(str(payload["error"]).strip() if payload.get("error") else None),
            started_at=(str(payload["started_at"]).strip() if payload.get("started_at") else None),
            completed_at=(str(payload["completed_at"]).strip() if payload.get("completed_at") else None),
        )

    def to_mapping(self) -> dict[str, Any]:
        return {
            "stage_id": self.stage_id,
            "status": self.status,
            "summary": self.summary,
            "stage_type": self.stage_type,
            "details": self.details,
            "error": self.error,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
        }


@dataclass(slots=True)
class TaskExecutionRun:
    summary: str = ""
    status: str = "pending"
    stage_records: list[TaskStageExecutionRecord] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @classmethod
    def from_mapping(cls, payload: dict[str, Any]) -> "TaskExecutionRun":
        return cls(
            summary=str(payload.get("summary") or "").strip(),
            status=str(payload.get("status") or "pending").strip() or "pending",
            stage_records=[
                TaskStageExecutionRecord.from_mapping(item)
                for item in payload.get("stage_records") or []
                if isinstance(item, dict)
            ],
            warnings=[str(item).strip() for item in payload.get("warnings") or [] if str(item).strip()],
        )

    def to_mapping(self) -> dict[str, Any]:
        return {
            "summary": self.summary,
            "status": self.status,
            "stage_records": [item.to_mapping() for item in self.stage_records],
            "warnings": self.warnings,
        }
