from __future__ import annotations

import json
import re
from typing import Any

from openclaw_dify_expert_agent.application.services.dify_capability_surface import (
    DifyCapabilitySurfaceService,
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
        request_payload = {
            "task": request.task,
            "validation_query": request.validation_query,
            "sample_path": request.sample_path,
            "dataset_id": request.dataset_id,
            "document_text_present": bool((request.document_text or "").strip()),
            "document_text_chars": len(request.document_text or ""),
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
            "5. If no feasible direct route exists, explain it in risks and choose the nearest feasible blueprint.\n\n"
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
        candidate = text.strip()
        if not candidate:
            return None
        if not candidate.startswith("{"):
            match = re.search(r"\{.*\}", candidate, re.DOTALL)
            if match:
                candidate = match.group(0)
        try:
            payload = json.loads(candidate)
        except json.JSONDecodeError:
            return None
        if not isinstance(payload, dict):
            return None
        return ExplorationStrategyPlan.from_mapping(payload)
