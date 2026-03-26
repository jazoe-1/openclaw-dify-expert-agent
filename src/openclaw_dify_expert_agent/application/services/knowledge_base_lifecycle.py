from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from openclaw_dify_expert_agent.domain.advanced_validation import PreparedSampleDataset
from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus
from openclaw_dify_expert_agent.infrastructure.dify.client import DifyClient


class KnowledgeBaseLifecycleService:
    def __init__(self, dify: DifyClient) -> None:
        self._dify = dify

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

    def delete_dataset(self, dataset_id: str) -> ProbeResult:
        return self._dify.delete_dataset(dataset_id)

    def cleanup_datasets(self, dataset_ids: list[str]) -> list[ProbeResult]:
        return [self.delete_dataset(dataset_id) for dataset_id in dataset_ids if str(dataset_id).strip()]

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
