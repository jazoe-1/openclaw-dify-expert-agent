from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from openclaw_dify_expert_agent.application.services.llm_model_selection import (
    LLMModelSelectionService,
)
from openclaw_dify_expert_agent.domain.expert import MODEL_PROFILE_DEFAULT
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
        self._workflow_spec = WorkflowSpecService(dify)
        self._model_selection = LLMModelSelectionService(dify)

    def create_sample_dataset_and_validate(
        self,
        *,
        sample_path: Path,
        validation_query: str,
        app_name: str,
        description: str = "",
        publish_workflow: bool = False,
        workflow_mode: str = "native",
        model_profile: str = MODEL_PROFILE_DEFAULT,
        model_provider: str | None = None,
        model_name: str | None = None,
        indexing_timeout_seconds: int = 180,
        poll_interval_seconds: int = 3,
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
        )
        if model_probe.status == ProbeStatus.ERROR or model is None:
            raise RuntimeError(model_probe.detail)

        workflow_result = self.build_existing_dataset_workflow(
            app_name=app_name,
            validation_query=validation_query,
            dataset_id=prepared.dataset_id,
            retrieval_model=prepared.retrieval_model,
            description=description,
            publish_workflow=publish_workflow,
            workflow_mode=workflow_mode,
            model_profile=model_profile,
            model_provider=str(model["provider"]),
            model_name=str(model["model"]),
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
        retrieval_model: dict[str, Any] | None = None,
        description: str = "",
        publish_workflow: bool = False,
        workflow_mode: str = "native",
        model_profile: str = MODEL_PROFILE_DEFAULT,
        model_provider: str | None = None,
        model_name: str | None = None,
    ):
        normalized_retrieval_model = retrieval_model or self.default_retrieval_model()
        provider = (model_provider or "").strip()
        name = (model_name or "").strip()
        if not provider or not name:
            model_probe, model = self._model_selection.select_model(
                profile=model_profile,
                model_provider=provider or None,
                model_name=name or None,
            )
            if model_probe.status == ProbeStatus.ERROR or model is None:
                raise RuntimeError(model_probe.detail)
            provider = str(model["provider"])
            name = str(model["model"])

        return self._build_workflow_result(
            app_name=app_name,
            validation_query=validation_query,
            dataset_id=dataset_id,
            retrieval_model=normalized_retrieval_model,
            model_provider=provider,
            model_name=name,
            description=description,
            publish_workflow=publish_workflow,
            workflow_mode=workflow_mode,
        )

    @staticmethod
    def default_retrieval_model() -> dict[str, Any]:
        return {
            "search_method": "keyword_search",
            "reranking_enable": False,
            "top_k": 3,
            "score_threshold_enabled": False,
            "score_threshold": 0.0,
        }

    def prepare_sample_dataset(
        self,
        *,
        sample_path: Path,
        validation_query: str,
        indexing_timeout_seconds: int = 180,
        poll_interval_seconds: int = 3,
    ) -> PreparedSampleDataset:
        login_probe = self._dify.login()
        if login_probe.status == ProbeStatus.ERROR:
            raise RuntimeError(login_probe.detail)

        upload_probe, upload_payload = self._dify.upload_dataset_file(sample_path)
        if upload_probe.status == ProbeStatus.ERROR or upload_payload is None:
            raise RuntimeError(upload_probe.detail)

        upload_file_id = upload_payload.get("id")
        if not isinstance(upload_file_id, str) or not upload_file_id.strip():
            raise RuntimeError("Dataset file upload response did not include an id.")

        retrieval_model = self.default_retrieval_model()
        process_rule = {
            "mode": "custom",
            "rules": {
                "pre_processing_rules": [],
                "segmentation": {
                    "separator": "\n\n",
                    "max_tokens": 1024,
                    "chunk_overlap": 50,
                },
            },
        }

        init_probe, init_payload = self._dify.initialize_dataset_from_upload(
            upload_file_id=upload_file_id,
            indexing_technique="economy",
            process_rule=process_rule,
            retrieval_model=retrieval_model,
            doc_form="text_model",
            doc_language="English",
        )
        if init_probe.status == ProbeStatus.ERROR or init_payload is None:
            raise RuntimeError(init_probe.detail)

        dataset = init_payload.get("dataset")
        documents = init_payload.get("documents")
        if not isinstance(dataset, dict):
            raise RuntimeError("Dataset initialization response did not include dataset metadata.")
        if not isinstance(documents, list) or not documents or not isinstance(documents[0], dict):
            raise RuntimeError("Dataset initialization response did not include document metadata.")

        dataset_id = dataset.get("id")
        document = documents[0]
        document_id = document.get("id")
        if not isinstance(dataset_id, str) or not dataset_id.strip():
            raise RuntimeError("Initialized dataset did not include a dataset id.")
        if not isinstance(document_id, str) or not document_id.strip():
            raise RuntimeError("Initialized dataset did not include a document id.")

        indexing_status = self._wait_for_document_indexing(
            dataset_id=dataset_id,
            document_id=document_id,
            timeout_seconds=indexing_timeout_seconds,
            poll_interval_seconds=poll_interval_seconds,
        )
        if indexing_status != "completed":
            raise RuntimeError(f"Dataset document indexing did not complete successfully: {indexing_status}")

        hit_probe, hit_payload = self._dify.hit_test_dataset(
            dataset_id=dataset_id,
            query=validation_query,
            retrieval_model=retrieval_model,
        )
        if hit_probe.status == ProbeStatus.ERROR or hit_payload is None:
            raise RuntimeError(hit_probe.detail)

        return PreparedSampleDataset(
            dataset_id=dataset_id,
            dataset_name=str(dataset.get("name") or sample_path.stem),
            document_id=document_id,
            document_name=str(document.get("name") or sample_path.name),
            indexing_status=indexing_status,
            query=validation_query,
            retrieval_model=retrieval_model,
            hit_testing=hit_payload,
        )

    def _build_workflow_result(
        self,
        *,
        app_name: str,
        validation_query: str,
        dataset_id: str,
        retrieval_model: dict[str, Any],
        model_provider: str,
        model_name: str,
        description: str,
        publish_workflow: bool,
        workflow_mode: str,
    ):
        normalized_mode = workflow_mode.strip().lower()
        if normalized_mode not in {"native", "api-retrieval"}:
            raise ValueError("workflow_mode must be 'native' or 'api-retrieval'.")

        system_prompt = (
            "你只能根据检索到的上下文回答。"
            "请默认使用简体中文作答，优先使用自然中文表达，并尽量把英文术语翻译成中文；"
            "如果必须保留英文术语，请同时给出中文解释。"
            "如果上下文不足，请明确说明知识库中没有足够信息。"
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
            )
            marked_comment = "created by ocde knowledge api workflow service"
            fallback_to_published = False
        else:
            graph = build_knowledge_answer_workflow_graph(
                dataset_id=dataset_id,
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=system_prompt,
            )
            marked_comment = "created by ocde knowledge validation service"
            fallback_to_published = publish_workflow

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
            )
        )

    def _wait_for_document_indexing(
        self,
        *,
        dataset_id: str,
        document_id: str,
        timeout_seconds: int,
        poll_interval_seconds: int,
    ) -> str:
        deadline = time.time() + timeout_seconds
        latest_status = "unknown"

        while time.time() < deadline:
            probe, payload = self._dify.get_document_indexing_status(
                dataset_id=dataset_id,
                document_id=document_id,
            )
            if probe.status == ProbeStatus.ERROR or payload is None:
                raise RuntimeError(probe.detail)

            status = payload.get("indexing_status")
            if isinstance(status, str) and status.strip():
                latest_status = status
                if status in {"completed", "error", "paused"}:
                    return status

            time.sleep(poll_interval_seconds)

        return latest_status
