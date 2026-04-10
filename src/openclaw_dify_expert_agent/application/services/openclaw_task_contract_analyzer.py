from __future__ import annotations

from typing import Any

from openclaw_dify_expert_agent.application.services.dify_capability_surface import (
    DifyCapabilitySurfaceService,
)
from openclaw_dify_expert_agent.application.services.json_like_object_parser import (
    decode_json_like_bool,
    decode_json_like_float,
    decode_json_like_int,
    decode_json_like_string,
    decode_json_like_string_list,
    extract_json_like_field,
    parse_first_json_object,
)
from openclaw_dify_expert_agent.application.services.prompt_utils import compact_json
from openclaw_dify_expert_agent.domain.expert import ExpertTaskRequest, ExplorationMemory
from openclaw_dify_expert_agent.domain.feasibility import TaskContractInference
from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus
from openclaw_dify_expert_agent.infrastructure.openclaw.client import OpenClawClient


class OpenClawTaskContractAnalyzerService:
    CONTRACT_FIELDS = [
        "summary",
        "objective_type",
        "risk_level",
        "workload_scale",
        "batch_size_hint",
        "requires_chunking",
        "requires_retrieval",
        "requires_iteration",
        "requires_external_service",
        "requires_tooling",
        "requires_grounding",
        "requires_verification",
        "requires_structured_output",
        "requires_side_effect_execution",
        "requires_multimodal_preprocessing",
        "pure_llm_path_allowed",
        "small_model_direct_answer_allowed",
        "safe_direct_model_profile",
        "recommended_build_strategies",
        "forbidden_build_strategies",
        "intent_markers",
        "warnings",
        "reasoning",
        "confidence",
    ]

    def __init__(self, openclaw: OpenClawClient) -> None:
        self._openclaw = openclaw
        self._capability_surface = DifyCapabilitySurfaceService()

    def infer(
        self,
        *,
        request: ExpertTaskRequest,
        exploration_memory: ExplorationMemory | None,
    ) -> tuple[ProbeResult, TaskContractInference | None]:
        prompt = self._build_prompt(request=request, exploration_memory=exploration_memory)
        probe, payload = self._openclaw.run_agent_json(
            message=prompt,
            agent_id="task-contract",
            thinking="low",
            timeout_seconds=90,
            session_scope="task-contract",
        )
        if probe.status == ProbeStatus.ERROR or payload is None:
            return probe, None

        text = self._extract_openclaw_text(payload)
        if not text.strip():
            return (
                ProbeResult(
                    name="openclaw.task_contract",
                    status=ProbeStatus.ERROR,
                    detail="OpenClaw task contract analyzer returned an empty response.",
                ),
                None,
            )
        contract = self._parse_contract(text)
        if contract is None:
            return (
                ProbeResult(
                    name="openclaw.task_contract",
                    status=ProbeStatus.ERROR,
                    detail="OpenClaw task contract analyzer response was not valid JSON.",
                ),
                None,
            )
        return (
            ProbeResult(
                name="openclaw.task_contract",
                status=ProbeStatus.OK,
                detail="OpenClaw task contract inference completed.",
                metadata={
                    "objective_type": contract.objective_type,
                    "risk_level": contract.risk_level,
                    "confidence": contract.confidence,
                },
            ),
            contract,
        )

    def _build_prompt(
        self,
        *,
        request: ExpertTaskRequest,
        exploration_memory: ExplorationMemory | None,
    ) -> str:
        source_context = self._request_source_context(request)
        memory_payload = {
            "dataset_count": 0 if exploration_memory is None else len(exploration_memory.datasets),
            "tool_counts": {} if exploration_memory is None else {
                key: len(value)
                for key, value in exploration_memory.tools_by_kind.items()
            },
            "block_types": [] if exploration_memory is None else exploration_memory.block_types,
        }
        request_payload = {
            "task": request.task,
            "validation_query": request.validation_query,
            "sample_path": request.sample_path,
            "dataset_id": request.dataset_id,
            "knowledge_source_attached": source_context["knowledge_source_attached"],
            "document_text_present": bool((request.document_text or "").strip()),
            "document_text_chars": len(request.document_text or ""),
            "has_document_source": source_context["has_document_source"],
            "has_pure_document_source": source_context["has_pure_document_source"],
            "document_source_mode": source_context["document_source_mode"],
            "runtime_file_count": len(request.runtime_files),
            "runtime_file_kinds": request.runtime_file_kinds(),
            "workflow_mode": request.workflow_mode,
            "service_url_template": request.service_url_template,
            "provider_id": request.provider_id,
            "provider_type": request.provider_type,
            "provider_name": request.provider_name,
            "tool_name": request.tool_name,
            "preferred_language": request.preferred_language,
            "requested_model_profile": request.model_profile,
        }
        capability_surface = self._capability_surface.from_memory(exploration_memory)
        capability_prompt_context = self._capability_surface.to_prompt_context(capability_surface)
        return (
            "You are the OCDE task contract analyzer.\n"
            "Infer the execution contract of the user's task before any workflow routing happens.\n"
            "Do not choose a blueprint and do not answer the task itself. Output JSON only.\n\n"
            "Inference rules:\n"
            "1. Be conservative. If the task implies knowledge, evidence, or cited facts, set "
            "`requires_grounding=true` and usually `requires_retrieval=true`.\n"
            "2. If the task implies review, audit, validation, checking, or quality control, set "
            "`requires_verification=true`.\n"
            "3. If the task implies extraction, schema, fields, JSON, tables, or stable machine-readable output, "
            "set `requires_structured_output=true`.\n"
            "4. If the task implies submit, sync, create, update, delete, invoke, or call external systems, set "
            "`requires_side_effect_execution=true` and also set `requires_external_service` or `requires_tooling`.\n"
            "5. If the task implies long documents, many files, many records, or large context, set "
            "`requires_chunking=true` and choose a larger `workload_scale`.\n"
            "6. If the task implies per-file, batch, foreach, iteration, loop, or segment-by-segment handling, set "
            "`requires_iteration=true` and raise `batch_size_hint`.\n"
            "7. Only allow `pure_llm_path_allowed=true` when the task can reasonably be solved in one direct answer "
            "without retrieval, chunking, verification, or side effects.\n"
            "8. Only allow `small_model_direct_answer_allowed=true` when the task is both simple and the direct-input "
            "path is still valid.\n"
            "9. Treat attached documents, normalized `document_text`, and runtime text files as `document_source`.\n"
            "10. If `has_pure_document_source=true` and there is no dataset/sample binding, do not set "
            "`requires_retrieval=true` unless the task explicitly asks for knowledge-base or dataset retrieval.\n"
            "11. For handover, integration plan, migration plan, runbook, polling rule, status contract, or "
            "implementation-plan tasks grounded only in attached documents, prefer `document-grounded-plan` or "
            "`long-text-analysis` in `recommended_build_strategies` instead of `knowledge-native` or `knowledge-api`.\n\n"
            "JSON schema:\n"
            '{"summary":"","objective_type":null,"risk_level":null,"workload_scale":null,'
            '"batch_size_hint":1,"requires_chunking":false,"requires_retrieval":false,'
            '"requires_iteration":false,"requires_external_service":false,"requires_tooling":false,'
            '"requires_grounding":false,"requires_verification":false,"requires_structured_output":false,'
            '"requires_side_effect_execution":false,"pure_llm_path_allowed":true,'
            '"small_model_direct_answer_allowed":true,"safe_direct_model_profile":"small_text",'
            '"recommended_build_strategies":[],"forbidden_build_strategies":[],"intent_markers":[],'
            '"warnings":[],"reasoning":[],"confidence":0.0}\n\n'
            "request:\n"
            f"{compact_json(request_payload)}\n\n"
            "capability_surface:\n"
            f"{compact_json(capability_prompt_context)}\n\n"
            "workspace_summary:\n"
            f"{compact_json(memory_payload)}"
        )

    @staticmethod
    def _request_source_context(request: ExpertTaskRequest) -> dict[str, object]:
        has_document_source = request.has_document_source()
        knowledge_source_attached = bool(request.sample_path or request.dataset_id)
        if has_document_source and knowledge_source_attached:
            document_source_mode = "mixed_sources"
        elif has_document_source:
            document_source_mode = "pure_document_source"
        elif knowledge_source_attached:
            document_source_mode = "knowledge_source"
        else:
            document_source_mode = "none"
        return {
            "has_document_source": has_document_source,
            "has_pure_document_source": has_document_source and not knowledge_source_attached,
            "knowledge_source_attached": knowledge_source_attached,
            "document_source_mode": document_source_mode,
        }

    @staticmethod
    def _extract_openclaw_text(payload: dict[str, Any]) -> str:
        result = payload.get("result")
        if not isinstance(result, dict):
            return ""
        payloads = result.get("payloads")
        if not isinstance(payloads, list):
            return ""
        texts = [
            str(item.get("text") or "").strip()
            for item in payloads
            if isinstance(item, dict) and str(item.get("text") or "").strip()
        ]
        return "\n".join(texts).strip()

    def _parse_contract(self, text: str) -> TaskContractInference | None:
        payload = parse_first_json_object(text)
        if not isinstance(payload, dict):
            payload = self._recover_contract_payload(text)
        if not isinstance(payload, dict):
            return None
        return TaskContractInference.from_mapping(payload)

    def _recover_contract_payload(self, text: str) -> dict[str, Any] | None:
        payload: dict[str, Any] = {}
        string_fields = {
            "summary",
            "objective_type",
            "risk_level",
            "workload_scale",
            "safe_direct_model_profile",
        }
        bool_fields = {
            "requires_chunking",
            "requires_retrieval",
            "requires_iteration",
            "requires_external_service",
            "requires_tooling",
            "requires_grounding",
            "requires_verification",
            "requires_structured_output",
            "requires_side_effect_execution",
            "requires_multimodal_preprocessing",
            "pure_llm_path_allowed",
            "small_model_direct_answer_allowed",
        }
        list_fields = {
            "recommended_build_strategies",
            "forbidden_build_strategies",
            "intent_markers",
            "warnings",
            "reasoning",
        }
        for field_name in self.CONTRACT_FIELDS:
            raw_value = extract_json_like_field(text, field_name=field_name, field_names=self.CONTRACT_FIELDS)
            if raw_value is None:
                continue
            if field_name in string_fields:
                decoded = decode_json_like_string(raw_value)
                if decoded is not None:
                    payload[field_name] = decoded
                continue
            if field_name in bool_fields:
                decoded = decode_json_like_bool(raw_value)
                if decoded is not None:
                    payload[field_name] = decoded
                continue
            if field_name == "batch_size_hint":
                decoded = decode_json_like_int(raw_value)
                if decoded is not None:
                    payload[field_name] = decoded
                continue
            if field_name == "confidence":
                decoded = decode_json_like_float(raw_value)
                if decoded is not None:
                    payload[field_name] = decoded
                continue
            if field_name in list_fields:
                payload[field_name] = decode_json_like_string_list(raw_value)
        if not self._has_recoverable_contract_signal(payload):
            return None
        return payload

    @staticmethod
    def _has_recoverable_contract_signal(payload: dict[str, Any]) -> bool:
        if not payload:
            return False
        signal_keys = {
            "objective_type",
            "risk_level",
            "workload_scale",
            "requires_chunking",
            "requires_retrieval",
            "requires_grounding",
            "requires_structured_output",
            "recommended_build_strategies",
            "forbidden_build_strategies",
        }
        return any(key in payload for key in signal_keys)
