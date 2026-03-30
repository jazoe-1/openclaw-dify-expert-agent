from __future__ import annotations

import json
import re
from typing import Any

from openclaw_dify_expert_agent.domain.expert import (
    CapabilityBlueprint,
    ExpertTaskRequest,
    TaskRouteDecision,
)
from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus
from openclaw_dify_expert_agent.domain.quality import (
    WORKFLOW_TUNING_OPENCLAW,
    ExpertQualityEvaluation,
    WorkflowTuningAttempt,
    WorkflowTuningPlan,
)
from openclaw_dify_expert_agent.domain.workflow_spec import WorkflowSpecResult
from openclaw_dify_expert_agent.infrastructure.openclaw.client import OpenClawClient


class OpenClawTuningAdvisorService:
    def __init__(self, openclaw: OpenClawClient) -> None:
        self._openclaw = openclaw

    def advise(
        self,
        *,
        request: ExpertTaskRequest,
        route: TaskRouteDecision,
        blueprint: CapabilityBlueprint,
        evaluation: ExpertQualityEvaluation,
        workflow_result: WorkflowSpecResult,
        prior_attempts: list[WorkflowTuningAttempt],
        candidate_blueprints: list[CapabilityBlueprint],
        heuristic_plan: WorkflowTuningPlan | None = None,
    ) -> tuple[ProbeResult, WorkflowTuningPlan | None]:
        prompt = self._build_prompt(
            request=request,
            route=route,
            blueprint=blueprint,
            evaluation=evaluation,
            workflow_result=workflow_result,
            prior_attempts=prior_attempts,
            candidate_blueprints=candidate_blueprints,
            heuristic_plan=heuristic_plan,
        )
        probe, payload = self._openclaw.run_agent_json(
            message=prompt,
            agent_id="tuning-advisor",
            thinking="low",
            timeout_seconds=90,
            session_scope="tuning-advisor",
        )
        if probe.status == ProbeStatus.ERROR or payload is None:
            return probe, None

        text = self._extract_openclaw_text(payload)
        if not text.strip():
            return (
                ProbeResult(
                    name="openclaw.tuning_advisor",
                    status=ProbeStatus.ERROR,
                    detail="OpenClaw tuning advisor returned an empty response.",
                ),
                None,
            )
        plan = self._parse_plan(text)
        if plan is None:
            return (
                ProbeResult(
                    name="openclaw.tuning_advisor",
                    status=ProbeStatus.ERROR,
                    detail="OpenClaw tuning advisor response was not valid JSON.",
                ),
                None,
            )
        return (
            ProbeResult(
                name="openclaw.tuning_advisor",
                status=ProbeStatus.OK,
                detail="OpenClaw adaptive tuning advice completed.",
                metadata={
                    "strategy": plan.strategy,
                    "target_blueprint_id": plan.target_blueprint_id,
                    "confidence": plan.confidence,
                },
            ),
            plan,
        )

    def _build_prompt(
        self,
        *,
        request: ExpertTaskRequest,
        route: TaskRouteDecision,
        blueprint: CapabilityBlueprint,
        evaluation: ExpertQualityEvaluation,
        workflow_result: WorkflowSpecResult,
        prior_attempts: list[WorkflowTuningAttempt],
        candidate_blueprints: list[CapabilityBlueprint],
        heuristic_plan: WorkflowTuningPlan | None,
    ) -> str:
        candidate_payload = [
            {
                "blueprint_id": item.blueprint_id,
                "build_strategy": item.build_strategy,
                "required_inputs": item.required_inputs,
                "required_capabilities": item.required_capabilities,
            }
            for item in candidate_blueprints
        ]
        prior_attempt_payload = [item.to_mapping() for item in prior_attempts]
        payload = {
            "task": request.task,
            "validation_query": request.validation_query,
            "preferred_language": request.preferred_language,
            "quality_threshold": request.quality_threshold,
            "current_blueprint_id": blueprint.blueprint_id,
            "current_build_strategy": blueprint.build_strategy,
            "route_reason": route.reason,
            "route_required_capabilities": route.required_capabilities,
            "feasibility_profile": None if route.feasibility_profile is None else route.feasibility_profile.to_mapping(),
            "evaluation": evaluation.to_mapping(),
            "failure_attribution": (
                None if evaluation.failure_attribution is None else evaluation.failure_attribution.to_mapping()
            ),
            "workflow_run_status": workflow_result.run_status,
            "workflow_run_error": workflow_result.run_error,
            "workflow_run_output_keys": sorted(self._collect_output_keys(workflow_result.run_outputs)),
            "workflow_run_output_excerpt": evaluation.output_excerpt or self._output_excerpt(workflow_result.run_outputs),
            "current_compile_preferences": {
                "long_text_execution_mode": request.long_text_execution_mode,
                "knowledge_query_mode": request.knowledge_query_mode,
                "published_certification_required": request.published_certification_required,
            },
            "published_certification": {
                "published": workflow_result.published,
                "published_certified": workflow_result.published_certified,
                "published_certification_error": workflow_result.published_certification_error,
            },
            "heuristic_plan": None if heuristic_plan is None else heuristic_plan.to_mapping(),
            "prior_attempts": prior_attempt_payload,
            "candidate_blueprints": candidate_payload,
            "allowed_request_override_fields": [
                "workflow_mode",
                "model_profile",
                "preferred_language",
                "response_sections",
                "quality_prompt_suffix",
                "knowledge_retrieval_model",
                "knowledge_query_mode",
                "long_text_execution_mode",
                "published_certification_required",
                "synthesize_http_response",
                "synthesize_tool_response",
                "minimal_system_prompt_override",
                "minimal_user_prompt_template_override",
            ],
        }
        return (
            "You are the OCDE adaptive tuning advisor.\n"
            "Your job is to decide the single best next tuning move after a real workflow result failed the quality gate.\n"
            "Optimize for final result quality, not for workflow complexity or node count.\n"
            "You may either keep the current blueprint and change request overrides, or upgrade to one of the candidate blueprints.\n"
            "Do not suggest fields outside the allowed override list. Output JSON only.\n\n"
            "Rules:\n"
            "1. Prioritize fixes that directly address the failed quality signals.\n"
            "1a. If failure_attribution is present, use it as the primary diagnosis and only use raw signals as supporting evidence.\n"
            "2. Upgrade the blueprint only when the current one is unlikely to satisfy the execution contract.\n"
            "3. Avoid repeating a strategy that already failed in prior attempts.\n"
            "4. Prefer grounded evidence, verification traces, structured output, and real execution receipts when the task contract requires them.\n"
            "5. If no retry is justified, return should_retry=false.\n\n"
            "JSON schema:\n"
            '{"should_retry":true,"strategy":"","reason":"","target_blueprint_id":null,'
            '"request_overrides":{},"confidence":0.0,"notes":[]}\n\n'
            "context:\n"
            f"{json.dumps(payload, ensure_ascii=False, indent=2)}"
        )

    @staticmethod
    def _output_excerpt(payload: Any) -> str:
        if payload is None:
            return ""
        if isinstance(payload, dict):
            for key in ("text", "answer", "result", "output"):
                value = payload.get(key)
                if isinstance(value, str) and value.strip():
                    return value[:2000]
        text = json.dumps(payload, ensure_ascii=False) if not isinstance(payload, str) else payload
        return text[:2000]

    def _collect_output_keys(self, payload: Any) -> set[str]:
        keys: set[str] = set()
        if isinstance(payload, dict):
            for key, value in payload.items():
                keys.add(str(key))
                keys.update(self._collect_output_keys(value))
        elif isinstance(payload, list):
            for item in payload:
                keys.update(self._collect_output_keys(item))
        return keys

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

    def _parse_plan(self, text: str) -> WorkflowTuningPlan | None:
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
        if payload.get("should_retry") is False:
            return None

        confidence = payload.get("confidence", 0.0)
        try:
            normalized_confidence = float(confidence)
        except (TypeError, ValueError):
            normalized_confidence = 0.0

        request_overrides = payload.get("request_overrides")
        if not isinstance(request_overrides, dict):
            request_overrides = {}
        notes = payload.get("notes")
        metadata = {}
        if isinstance(notes, list):
            metadata["notes"] = [str(item).strip() for item in notes if str(item).strip()]

        strategy = str(payload.get("strategy") or "").strip()
        reason = str(payload.get("reason") or "").strip()
        target_blueprint_id = payload.get("target_blueprint_id")
        if not strategy and not request_overrides and not target_blueprint_id:
            return None
        return WorkflowTuningPlan(
            strategy=strategy or "openclaw_adaptive_tuning",
            reason=reason or "OpenClaw requested another adaptive tuning attempt.",
            request_overrides=request_overrides,
            target_blueprint_id=(str(target_blueprint_id).strip() or None) if target_blueprint_id is not None else None,
            planner_source=WORKFLOW_TUNING_OPENCLAW,
            confidence=max(0.0, min(1.0, normalized_confidence)),
            metadata=metadata,
        )
