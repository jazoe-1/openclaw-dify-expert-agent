from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from openclaw_dify_expert_agent.application.services.knowledge_base_lifecycle import (
    KnowledgeBaseLifecycleService,
)
from openclaw_dify_expert_agent.application.services.knowledge_output_contract import (
    build_knowledge_answer_contract,
    merge_prompt_suffix,
)
from openclaw_dify_expert_agent.application.services.llm_model_selection import (
    LLMModelSelectionService,
)
from openclaw_dify_expert_agent.domain.expert import MODEL_PROFILE_DEFAULT
from openclaw_dify_expert_agent.domain.feasibility import TaskFeasibilityProfile
from openclaw_dify_expert_agent.domain.workflow_compile import KNOWLEDGE_QUERY_MODE_SINGLE
from openclaw_dify_expert_agent.application.services.workflow_spec import WorkflowSpecService
from openclaw_dify_expert_agent.domain.advanced_validation import (
    KnowledgeValidationResult,
    PreparedSampleDataset,
)
from openclaw_dify_expert_agent.domain.models import ProbeStatus
from openclaw_dify_expert_agent.domain.workflow_spec import WorkflowSpec
from openclaw_dify_expert_agent.infrastructure.dify.advanced_graphs import (
    build_dataset_api_retrieval_workflow_graph,
    build_knowledge_answer_workflow_graph,
)
from openclaw_dify_expert_agent.infrastructure.dify.client import DifyClient
from openclaw_dify_expert_agent.infrastructure.dify.graph_factory import DEFAULT_WORKFLOW_FEATURES


class KnowledgeValidationService:
    def __init__(self, dify: DifyClient) -> None:
        self._dify = dify
        self._knowledge_bases = KnowledgeBaseLifecycleService(dify)
        self._workflow_spec = WorkflowSpecService(dify)
        self._model_selection = LLMModelSelectionService(dify)

    def create_sample_dataset_and_validate(
        self,
        *,
        sample_path: Path,
        validation_query: str,
        app_name: str,
        target_app_id: str | None = None,
        description: str = "",
        publish_workflow: bool = False,
        workflow_mode: str = "native",
        model_profile: str = MODEL_PROFILE_DEFAULT,
        model_provider: str | None = None,
        model_name: str | None = None,
        retrieval_model_override: dict[str, Any] | None = None,
        answer_prompt_suffix: str = "",
        query_mode: str = KNOWLEDGE_QUERY_MODE_SINGLE,
        published_certification_required: bool | None = None,
        indexing_timeout_seconds: int = 180,
        poll_interval_seconds: int = 3,
        task_profile: TaskFeasibilityProfile | None = None,
    ) -> KnowledgeValidationResult:
        prepared = self.prepare_sample_dataset(
            sample_path=sample_path,
            validation_query=validation_query,
            indexing_timeout_seconds=indexing_timeout_seconds,
            poll_interval_seconds=poll_interval_seconds,
        )

        model_probe, model = self._model_selection.select_model(
            profile=model_profile,
            model_provider=model_provider,
            model_name=model_name,
            feasibility_profile=task_profile,
            build_strategy="knowledge-native" if workflow_mode == "native" else "knowledge-api",
        )
        if model_probe.status == ProbeStatus.ERROR or model is None:
            raise RuntimeError(model_probe.detail)

        workflow_result = self.build_existing_dataset_workflow(
            app_name=app_name,
            validation_query=validation_query,
            dataset_id=prepared.dataset_id,
            target_app_id=target_app_id,
            retrieval_model=retrieval_model_override or prepared.retrieval_model,
            description=description,
            publish_workflow=publish_workflow,
            workflow_mode=workflow_mode,
            model_profile=model_profile,
            model_provider=str(model["provider"]),
            model_name=str(model["model"]),
            answer_prompt_suffix=answer_prompt_suffix,
            query_mode=query_mode,
            published_certification_required=published_certification_required,
            task_profile=task_profile,
        )

        return KnowledgeValidationResult(
            dataset_id=prepared.dataset_id,
            dataset_name=prepared.dataset_name,
            document_id=prepared.document_id,
            document_name=prepared.document_name,
            indexing_status=prepared.indexing_status,
            query=prepared.query,
            retrieval_model=prepared.retrieval_model,
            hit_testing=prepared.hit_testing,
            workflow_result=workflow_result,
        )

    def build_existing_dataset_workflow(
        self,
        *,
        app_name: str,
        validation_query: str,
        dataset_id: str,
        target_app_id: str | None = None,
        retrieval_model: dict[str, Any] | None = None,
        description: str = "",
        publish_workflow: bool = False,
        workflow_mode: str = "native",
        model_profile: str = MODEL_PROFILE_DEFAULT,
        model_provider: str | None = None,
        model_name: str | None = None,
        answer_prompt_suffix: str = "",
        query_mode: str = KNOWLEDGE_QUERY_MODE_SINGLE,
        published_certification_required: bool | None = None,
        task_profile: TaskFeasibilityProfile | None = None,
    ):
        normalized_retrieval_model = retrieval_model or self.default_retrieval_model()
        provider = (model_provider or "").strip()
        name = (model_name or "").strip()
        if not provider or not name:
            model_probe, model = self._model_selection.select_model(
                profile=model_profile,
                model_provider=provider or None,
                model_name=name or None,
                feasibility_profile=task_profile,
                build_strategy="knowledge-native" if workflow_mode == "native" else "knowledge-api",
            )
            if model_probe.status == ProbeStatus.ERROR or model is None:
                raise RuntimeError(model_probe.detail)
            provider = str(model["provider"])
            name = str(model["model"])

        return self._build_workflow_result(
            app_name=app_name,
            validation_query=validation_query,
            dataset_id=dataset_id,
            target_app_id=target_app_id,
            retrieval_model=normalized_retrieval_model,
            model_provider=provider,
            model_name=name,
            description=description,
            publish_workflow=publish_workflow,
            workflow_mode=workflow_mode,
            answer_prompt_suffix=answer_prompt_suffix,
            query_mode=query_mode,
            published_certification_required=published_certification_required,
            task_profile=task_profile,
        )

    @staticmethod
    def default_retrieval_model() -> dict[str, Any]:
        return KnowledgeBaseLifecycleService.default_retrieval_model()

    def prepare_sample_dataset(
        self,
        *,
        sample_path: Path,
        validation_query: str,
        indexing_timeout_seconds: int = 180,
        poll_interval_seconds: int = 3,
    ) -> PreparedSampleDataset:
        return self._knowledge_bases.prepare_sample_dataset(
            sample_path=sample_path,
            validation_query=validation_query,
            indexing_timeout_seconds=indexing_timeout_seconds,
            poll_interval_seconds=poll_interval_seconds,
        )

    def _build_workflow_result(
        self,
        *,
        app_name: str,
        validation_query: str,
        dataset_id: str,
        target_app_id: str | None,
        retrieval_model: dict[str, Any],
        model_provider: str,
        model_name: str,
        description: str,
        publish_workflow: bool,
        workflow_mode: str,
        answer_prompt_suffix: str,
        query_mode: str,
        published_certification_required: bool | None,
        task_profile: TaskFeasibilityProfile | None,
    ):
        normalized_mode = workflow_mode.strip().lower()
        if normalized_mode not in {"native", "api-retrieval"}:
            raise ValueError("workflow_mode must be 'native' or 'api-retrieval'.")

        answer_contract = build_knowledge_answer_contract(task_profile=task_profile)
        system_prompt = answer_contract.system_prompt
        merged_prompt_suffix = merge_prompt_suffix(
            answer_contract.prompt_suffix,
            answer_prompt_suffix,
        )
        if normalized_mode == "api-retrieval":
            dataset_key_probe, dataset_key = self._dify.ensure_dataset_api_key()
            if dataset_key_probe.status == ProbeStatus.ERROR or dataset_key is None:
                raise RuntimeError(dataset_key_probe.detail)

            dataset_api_key = dataset_key.get("token")
            if not isinstance(dataset_api_key, str) or not dataset_api_key.strip():
                raise RuntimeError("Dataset API key response did not include a token.")

            graph = build_dataset_api_retrieval_workflow_graph(
                dataset_id=dataset_id,
                dataset_api_key=dataset_api_key,
                service_api_base_url=self._dify.service_api_base_url(),
                retrieval_model=retrieval_model,
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=system_prompt,
                query_mode=query_mode,
            )
            marked_comment = (
                "created by ocde knowledge api workflow service "
                f"contract={answer_contract.version}"
            )
            fallback_to_published = False
        else:
            graph = build_knowledge_answer_workflow_graph(
                dataset_id=dataset_id,
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=system_prompt,
                query_mode=query_mode,
            )
            marked_comment = (
                "created by ocde knowledge validation service "
                f"contract={answer_contract.version}"
            )
            fallback_to_published = publish_workflow

        if merged_prompt_suffix:
            self._append_llm_system_prompt(
                graph=graph,
                node_id="llm_1",
                prompt_suffix=merged_prompt_suffix,
            )

        return self._workflow_spec.build_and_validate(
            WorkflowSpec(
                app_name=app_name,
                validation_query=validation_query,
                graph=graph,
                features=DEFAULT_WORKFLOW_FEATURES,
                description=description,
                publish=publish_workflow,
                marked_comment=marked_comment,
                fallback_to_published_on_failure=fallback_to_published,
                published_validation_user="ocde-kb-validator",
                published_certification_required=bool(publish_workflow and published_certification_required),
                target_app_id=target_app_id,
            )
        )

    @staticmethod
    def _append_llm_system_prompt(*, graph: dict[str, Any], node_id: str, prompt_suffix: str) -> None:
        for node in graph.get("nodes") or []:
            if node.get("id") != node_id:
                continue
            data = node.get("data")
            if not isinstance(data, dict):
                return
            prompt_template = data.get("prompt_template")
            if not isinstance(prompt_template, list):
                return
            for item in prompt_template:
                if not isinstance(item, dict) or item.get("role") != "system":
                    continue
                current = str(item.get("text") or "").strip()
                suffix = prompt_suffix.strip()
                item["text"] = f"{current}\n{suffix}" if current else suffix
                return
