from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from openclaw_dify_expert_agent.domain.runtime_users import (
    DEFAULT_PUBLISHED_VALIDATION_USER_ID,
    normalize_workflow_user_id,
)


@dataclass(slots=True)
class WorkflowSpec:
    app_name: str
    validation_query: str
    graph: dict[str, Any]
    features: dict[str, Any]
    validation_inputs: dict[str, Any] = field(default_factory=dict)
    validation_files: list[dict[str, Any]] = field(default_factory=list)
    description: str = ""
    mode: str = "workflow"
    publish: bool = False
    marked_name: str = "v1"
    marked_comment: str = "created by ocde workflow spec service"
    environment_variables: list[dict[str, Any]] = field(default_factory=list)
    conversation_variables: list[dict[str, Any]] = field(default_factory=list)
    fallback_to_published_on_failure: bool = False
    published_validation_user: str = DEFAULT_PUBLISHED_VALIDATION_USER_ID
    published_certification_required: bool = False
    target_app_id: str | None = None

    def __post_init__(self) -> None:
        self.app_name = self.app_name.strip()
        self.validation_query = self.validation_query.strip()
        self.mode = self.mode.strip() or "workflow"
        self.description = self.description.strip()
        self.marked_name = self.marked_name.strip() or "v1"
        self.marked_comment = self.marked_comment.strip() or "created by ocde workflow spec service"
        self.target_app_id = None if self.target_app_id is None else self.target_app_id.strip() or None
        self.published_validation_user = normalize_workflow_user_id(
            self.published_validation_user,
            purpose="published-validation",
        )
        self.validation_inputs = {
            str(key): value
            for key, value in self.validation_inputs.items()
            if str(key).strip()
        }
        self.validation_files = [
            dict(item)
            for item in self.validation_files
            if isinstance(item, dict)
        ]
        if not self.validation_query and not self.validation_inputs:
            raise ValueError("spec.validation_query or spec.validation_inputs is required.")

    def resolved_validation_inputs(self) -> dict[str, Any]:
        if self.validation_inputs:
            return dict(self.validation_inputs)
        return {"query": self.validation_query}

    def resolved_validation_files(self) -> list[dict[str, Any]]:
        return [dict(item) for item in self.validation_files]

    @classmethod
    def from_mapping(cls, payload: dict[str, Any]) -> WorkflowSpec:
        app_name = payload.get("app_name")
        if not isinstance(app_name, str) or not app_name.strip():
            raise ValueError("spec.app_name is required.")

        validation_query = payload.get("validation_query", "")
        validation_inputs = payload.get("validation_inputs") or {}
        validation_files = payload.get("validation_files") or []
        if validation_query is not None and not isinstance(validation_query, str):
            raise ValueError("spec.validation_query must be a string.")
        if not isinstance(validation_inputs, dict):
            raise ValueError("spec.validation_inputs must be a JSON object.")
        if not isinstance(validation_files, list):
            raise ValueError("spec.validation_files must be a list.")
        if (not isinstance(validation_query, str) or not validation_query.strip()) and not validation_inputs:
            raise ValueError("spec.validation_query or spec.validation_inputs is required.")

        graph = payload.get("graph")
        if not isinstance(graph, dict):
            raise ValueError("spec.graph must be a JSON object.")

        features = payload.get("features")
        if not isinstance(features, dict):
            raise ValueError("spec.features must be a JSON object.")

        environment_variables = payload.get("environment_variables") or []
        if not isinstance(environment_variables, list):
            raise ValueError("spec.environment_variables must be a list.")

        conversation_variables = payload.get("conversation_variables") or []
        if not isinstance(conversation_variables, list):
            raise ValueError("spec.conversation_variables must be a list.")

        mode = payload.get("mode", "workflow")
        if not isinstance(mode, str) or not mode.strip():
            raise ValueError("spec.mode must be a non-empty string.")

        description = payload.get("description", "")
        marked_name = payload.get("marked_name", "v1")
        marked_comment = payload.get("marked_comment", "created by ocde workflow spec service")
        publish = payload.get("publish", False)
        fallback_to_published_on_failure = payload.get("fallback_to_published_on_failure", False)
        published_validation_user = payload.get(
            "published_validation_user",
            DEFAULT_PUBLISHED_VALIDATION_USER_ID,
        )
        published_certification_required = payload.get("published_certification_required", False)
        target_app_id = payload.get("target_app_id")

        if not isinstance(description, str):
            raise ValueError("spec.description must be a string.")
        if not isinstance(marked_name, str):
            raise ValueError("spec.marked_name must be a string.")
        if not isinstance(marked_comment, str):
            raise ValueError("spec.marked_comment must be a string.")
        if not isinstance(publish, bool):
            raise ValueError("spec.publish must be a boolean.")
        if not isinstance(fallback_to_published_on_failure, bool):
            raise ValueError("spec.fallback_to_published_on_failure must be a boolean.")
        if not isinstance(published_validation_user, str):
            raise ValueError("spec.published_validation_user must be a string.")
        if not isinstance(published_certification_required, bool):
            raise ValueError("spec.published_certification_required must be a boolean.")
        if target_app_id is not None and not isinstance(target_app_id, str):
            raise ValueError("spec.target_app_id must be a string.")

        return cls(
            app_name=app_name.strip(),
            validation_query=validation_query.strip() if isinstance(validation_query, str) else "",
            validation_inputs=validation_inputs,
            validation_files=validation_files,
            graph=graph,
            features=features,
            description=description,
            mode=mode.strip(),
            publish=publish,
            marked_name=marked_name,
            marked_comment=marked_comment,
            environment_variables=environment_variables,
            conversation_variables=conversation_variables,
            fallback_to_published_on_failure=fallback_to_published_on_failure,
            published_validation_user=published_validation_user,
            published_certification_required=published_certification_required,
            target_app_id=target_app_id,
        )


@dataclass(slots=True)
class WorkflowSpecResult:
    app_id: str
    app_name: str
    mode: str
    draft_hash: str
    workflow_run_id: str | None = None
    task_id: str | None = None
    run_source: str | None = None
    run_status: str | None = None
    run_outputs: dict[str, Any] = field(default_factory=dict)
    run_error: str | None = None
    published: bool = False
    published_at: int | str | None = None
    published_certified: bool | None = None
    published_certified_at: int | str | None = None
    published_certification_error: str | None = None
