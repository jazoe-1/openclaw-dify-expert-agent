from __future__ import annotations

from typing import Any

from openclaw_dify_expert_agent.application.services.dify_capability_surface import (
    DifyCapabilitySurfaceService,
)
from openclaw_dify_expert_agent.application.services.json_like_object_parser import (
    decode_json_like_bool,
    decode_json_like_float,
    decode_json_like_string,
    decode_json_like_string_list,
    extract_json_like_field,
    parse_first_json_object,
)
from openclaw_dify_expert_agent.application.services.prompt_utils import compact_json
from openclaw_dify_expert_agent.application.services.weak_execution_contract import (
    WeakExecutionContractService,
)
from openclaw_dify_expert_agent.domain.expert import ExplorationStrategyPlan
from openclaw_dify_expert_agent.domain.feasibility import TaskFeasibilityProfile
from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus
from openclaw_dify_expert_agent.infrastructure.openclaw.client import OpenClawClient


class OpenClawRoutePlannerService:
    PLAN_FIELDS = [
        "summary",
        "task_type",
        "objective_type",
        "preferred_blueprint_id",
        "preferred_build_strategy",
        "should_reuse_existing",
        "required_inputs",
        "required_capabilities",
        "intent_tags",
        "strategy_hints",
        "risks",
        "recommended_model_profile",
        "confidence",
    ]

    def __init__(self, openclaw: OpenClawClient) -> None:
        self._openclaw = openclaw
        self._capability_surface = DifyCapabilitySurfaceService()
        self._execution_contract = WeakExecutionContractService()

    def plan(
        self,
        *,
        request,
        blueprints: list,
        workflow_artifacts: list,
        exploration_memory,
        feasibility_profile: TaskFeasibilityProfile | None = None,
    ) -> tuple[ProbeResult, ExplorationStrategyPlan | None]:
        prompt = self._build_prompt(
            request=request,
            blueprints=blueprints,
            workflow_artifacts=workflow_artifacts,
            exploration_memory=exploration_memory,
            feasibility_profile=feasibility_profile,
        )
        probe, payload = self._openclaw.run_agent_json(
            message=prompt,
            agent_id="route-planner",
            thinking="low",
            timeout_seconds=90,
            session_scope="route-planner",
        )
        if probe.status == ProbeStatus.ERROR or payload is None:
            return probe, None

        text = self._extract_openclaw_text(payload)
        if not text.strip():
            return (
                ProbeResult(
                    name="openclaw.route_planner",
                    status=ProbeStatus.ERROR,
                    detail="OpenClaw route planner returned an empty response.",
                ),
                None,
            )
        plan = self._parse_plan(text)
        if plan is None:
            return (
                ProbeResult(
                    name="openclaw.route_planner",
                    status=ProbeStatus.ERROR,
                    detail="OpenClaw route planner response was not valid JSON.",
                ),
                None,
            )
        return (
            ProbeResult(
                name="openclaw.route_planner",
                status=ProbeStatus.OK,
                detail="OpenClaw route planning completed.",
                metadata={
                    "preferred_build_strategy": plan.preferred_build_strategy,
                    "preferred_blueprint_id": plan.preferred_blueprint_id,
                },
            ),
            plan,
        )

    def _build_prompt(
        self,
        *,
        request,
        blueprints: list,
        workflow_artifacts: list,
        exploration_memory,
        feasibility_profile: TaskFeasibilityProfile | None,
    ) -> str:
        blueprint_payload = [
            {
                "blueprint_id": item.blueprint_id,
                "scenario": item.scenario,
                "build_strategy": item.build_strategy,
                "required_inputs": item.required_inputs,
                "required_capabilities": item.required_capabilities,
                "node_types": item.node_types,
            }
            for item in blueprints
        ]
        artifact_payload = [
            {
                "record_id": item.record_id,
                "blueprint_id": item.blueprint_id,
                "scenario": item.scenario,
                "capabilities": item.capabilities,
                "intent_tags": item.intent_tags,
                "strategy_hints": item.strategy_hints,
                "published": item.published,
                "preferred_language": item.preferred_language,
                "recommended_model_profile": item.recommended_model_profile,
                "lifecycle_status": item.lifecycle_status,
                "last_quality_score": item.last_quality_score,
                "last_quality_gate_passed": item.last_quality_gate_passed,
                "feasibility_signature": item.feasibility_signature,
            }
            for item in workflow_artifacts[:12]
        ]
        memory_payload = {
            "dataset_count": 0 if exploration_memory is None else len(exploration_memory.datasets),
            "tool_counts": {} if exploration_memory is None else {
                key: len(value)
                for key, value in exploration_memory.tools_by_kind.items()
            },
            "block_types": [] if exploration_memory is None else exploration_memory.block_types,
        }
        capability_surface = self._capability_surface.from_memory(exploration_memory)
        source_context = self._request_source_context(request)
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
        feasibility_payload = {} if feasibility_profile is None else feasibility_profile.to_mapping()
        execution_contract = (
            {}
            if feasibility_profile is None
            else self._execution_contract.build(
                request=request,
                profile=feasibility_profile,
                capability_surface=capability_surface,
            ).to_mapping()
        )
        capability_prompt_context = self._capability_surface.to_prompt_context(capability_surface)
        return (
            "You are the OCDE route planner.\n"
            "Your job is to decide how OpenClaw should explore, compile, and reuse a Dify workflow.\n"
            "Do not answer the task directly. Output JSON only.\n\n"
            "Planning mode:\n"
            "1. Treat the weak_execution_contract as outcome guardrails, not as a rigid node-level script.\n"
            "2. Keep OpenClaw free to explore, but do not violate the feasibility_profile or capability_surface.\n"
            "3. Prefer reuse only when an existing artifact is strategy-compatible with the current workload and contract.\n"
            "4. Prefer the smallest workflow that can still satisfy result quality, evidence, and execution requirements.\n"
            "5. If no feasible direct route exists, explain it in risks and choose the nearest feasible blueprint.\n"
            "6. Respect source types: attached documents and runtime text files are `document_source`; dataset/sample "
            "bindings are `knowledge_source`.\n"
            "7. If `has_pure_document_source=true`, do not set `required_inputs` to `knowledge_source` and do not "
            "prefer `knowledge-native` or `knowledge-api` blueprints unless the task explicitly asks for dataset or "
            "knowledge-base retrieval.\n"
            "8. For handover, integration plan, migration plan, runbook, polling rule, status contract, or "
            "implementation-plan tasks grounded in attached documents, prefer `document-grounded-plan`, with "
            "`long-text-analysis` as the fallback.\n\n"
            "JSON schema:\n"
            '{"summary":"","task_type":"","objective_type":"","preferred_blueprint_id":null,'
            '"preferred_build_strategy":null,"should_reuse_existing":true,"required_inputs":[],'
            '"required_capabilities":[],"intent_tags":[],"strategy_hints":[],"risks":[],'
            '"recommended_model_profile":"small_text","confidence":0.0}\n\n'
            "request:\n"
            f"{compact_json(request_payload)}\n\n"
            "feasibility_profile:\n"
            f"{compact_json(feasibility_payload)}\n\n"
            "weak_execution_contract:\n"
            f"{compact_json(execution_contract)}\n\n"
            "capability_surface:\n"
            f"{compact_json(capability_prompt_context)}\n\n"
            "blueprints:\n"
            f"{compact_json(blueprint_payload)}\n\n"
            "registered_workflows:\n"
            f"{compact_json(artifact_payload)}\n\n"
            "workspace_summary:\n"
            f"{compact_json(memory_payload)}"
        )

    @staticmethod
    def _request_source_context(request) -> dict[str, object]:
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

    def _parse_plan(self, text: str) -> ExplorationStrategyPlan | None:
        payload = parse_first_json_object(text)
        if not isinstance(payload, dict):
            payload = self._recover_plan_payload(text)
        if not isinstance(payload, dict):
            return None
        return ExplorationStrategyPlan.from_mapping(payload)

    def _recover_plan_payload(self, text: str) -> dict[str, Any] | None:
        payload: dict[str, Any] = {}
        string_fields = {
            "summary",
            "task_type",
            "objective_type",
            "preferred_blueprint_id",
            "preferred_build_strategy",
            "recommended_model_profile",
        }
        list_fields = {
            "required_inputs",
            "required_capabilities",
            "intent_tags",
            "strategy_hints",
            "risks",
        }
        for field_name in self.PLAN_FIELDS:
            raw_value = extract_json_like_field(text, field_name=field_name, field_names=self.PLAN_FIELDS)
            if raw_value is None:
                continue
            if field_name in string_fields:
                decoded = decode_json_like_string(raw_value)
                if decoded is not None:
                    payload[field_name] = decoded
                continue
            if field_name == "should_reuse_existing":
                decoded = decode_json_like_bool(raw_value)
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
        if not self._has_recoverable_plan_signal(payload):
            return None
        return payload

    @staticmethod
    def _has_recoverable_plan_signal(payload: dict[str, Any]) -> bool:
        if not payload:
            return False
        signal_keys = {
            "preferred_blueprint_id",
            "preferred_build_strategy",
            "required_inputs",
            "required_capabilities",
            "strategy_hints",
        }
        return any(key in payload for key in signal_keys)
