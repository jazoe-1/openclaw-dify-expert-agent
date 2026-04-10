from __future__ import annotations

from openclaw_dify_expert_agent.application.services.complex_output_contract import (
    default_complex_response_sections,
)
from openclaw_dify_expert_agent.domain.response_sections import normalize_response_sections
from openclaw_dify_expert_agent.application.services.blueprint_constraint_registry import (
    BlueprintConstraintRegistryService,
)
from openclaw_dify_expert_agent.application.services.openclaw_tuning_advisor import (
    OpenClawTuningAdvisorService,
)
from openclaw_dify_expert_agent.application.services.strategy_guard import StrategyGuardService
from openclaw_dify_expert_agent.domain.expert import (
    MODEL_PROFILE_BALANCED_TEXT,
    MODEL_PROFILE_DEFAULT,
    MODEL_PROFILE_SMALL_TEXT,
    CapabilityBlueprint,
    ExpertTaskRequest,
    TaskRouteDecision,
)
from openclaw_dify_expert_agent.domain.quality import (
    WORKFLOW_TUNING_HEURISTIC,
    ExpertQualityEvaluation,
    WorkflowTuningAttempt,
    WorkflowTuningPlan,
)
from openclaw_dify_expert_agent.domain.workflow import DEFAULT_MINIMAL_SYSTEM_PROMPT
from openclaw_dify_expert_agent.domain.workflow_compile import (
    KNOWLEDGE_QUERY_MODE_EXPANDED,
    KNOWLEDGE_QUERY_MODE_SINGLE,
    LONG_TEXT_EXECUTION_CHUNKED_REDUCE,
    LONG_TEXT_EXECUTION_DIRECT,
)
from openclaw_dify_expert_agent.domain.workflow_spec import WorkflowSpecResult


class ExpertWorkflowTunerService:
    MAX_BLUEPRINT_UPGRADES_PER_EXECUTION = 1

    def __init__(
        self,
        *,
        advisor: OpenClawTuningAdvisorService | None = None,
        guard: StrategyGuardService | None = None,
        contracts: BlueprintConstraintRegistryService | None = None,
    ) -> None:
        self._advisor = advisor
        self._guard = guard or StrategyGuardService()
        self._contracts = contracts or BlueprintConstraintRegistryService()

    def plan_next_attempt(
        self,
        *,
        request: ExpertTaskRequest,
        blueprint: CapabilityBlueprint,
        evaluation: ExpertQualityEvaluation,
        prior_attempts: list[WorkflowTuningAttempt],
        route: TaskRouteDecision | None = None,
        workflow_result: WorkflowSpecResult | None = None,
        available_blueprints: list[CapabilityBlueprint] | None = None,
    ) -> WorkflowTuningPlan | None:
        used = {item.strategy for item in prior_attempts}
        heuristic_plan = self._heuristic_plan(
            request=request,
            blueprint=blueprint,
            evaluation=evaluation,
            used=used,
            prior_attempts=prior_attempts,
            route=route,
            available_blueprints=available_blueprints or [blueprint],
        )
        sanitized_heuristic = self._sanitize_plan(
            plan=heuristic_plan,
            request=request,
            current_blueprint=blueprint,
            route=route,
            available_blueprints=available_blueprints or [blueprint],
            prior_attempts=prior_attempts,
        )

        if (
            request.enable_openclaw_tuning
            and self._advisor is not None
            and route is not None
            and workflow_result is not None
            and available_blueprints is not None
        ):
            candidate_blueprints = self._candidate_blueprints(
                request=request,
                current_blueprint=blueprint,
                route=route,
                available_blueprints=available_blueprints,
            )
            _, advised_plan = self._advisor.advise(
                request=request,
                route=route,
                blueprint=blueprint,
                evaluation=evaluation,
                workflow_result=workflow_result,
                prior_attempts=prior_attempts,
                candidate_blueprints=candidate_blueprints,
                heuristic_plan=sanitized_heuristic,
            )
            sanitized_advised = self._sanitize_plan(
                plan=advised_plan,
                request=request,
                current_blueprint=blueprint,
                route=route,
                available_blueprints=available_blueprints,
                prior_attempts=prior_attempts,
            )
            if sanitized_advised is not None:
                return sanitized_advised

        return sanitized_heuristic

    def _heuristic_plan(
        self,
        *,
        request: ExpertTaskRequest,
        blueprint: CapabilityBlueprint,
        evaluation: ExpertQualityEvaluation,
        used: set[str],
        prior_attempts: list[WorkflowTuningAttempt],
        route: TaskRouteDecision | None,
        available_blueprints: list[CapabilityBlueprint],
    ) -> WorkflowTuningPlan | None:
        signal_map = {item.name: item for item in evaluation.signals}

        if blueprint.build_strategy in {"knowledge-native", "knowledge-api"}:
            plan = self._knowledge_mode_plan(
                request=request,
                blueprint=blueprint,
                evaluation=evaluation,
                used=used,
            )
            if plan is not None:
                return plan
            plan = self._knowledge_structure_plan(
                request=request,
                evaluation=evaluation,
                used=used,
            )
            if plan is not None:
                return plan

        if blueprint.build_strategy in {"long-text-analysis", "document-grounded-plan"}:
            plan = self._long_text_structure_plan(
                request=request,
                evaluation=evaluation,
                used=used,
            )
            if plan is not None:
                return plan

        if blueprint.build_strategy in {"http-service", "tool"}:
            plan = self._synthesis_plan(
                request=request,
                blueprint=blueprint,
                signal_map=signal_map,
                used=used,
            )
            if plan is not None:
                return plan

        if blueprint.build_strategy == "complex":
            plan = self._complex_capability_plan(
                request=request,
                evaluation=evaluation,
                used=used,
            )
            if plan is not None:
                return plan
            plan = self._structured_output_plan(
                request=request,
                blueprint=blueprint,
                signal_map=signal_map,
                used=used,
            )
            if plan is not None:
                return plan
            plan = self._complex_structure_plan(request=request, signal_map=signal_map, used=used)
            if plan is not None:
                return plan

        if blueprint.build_strategy in {"http-service", "tool"}:
            plan = self._structured_output_plan(
                request=request,
                blueprint=blueprint,
                signal_map=signal_map,
                used=used,
            )
            if plan is not None:
                return plan

        plan = self._chinese_output_plan(
            request=request,
            blueprint=blueprint,
            signal_map=signal_map,
            used=used,
        )
        if plan is not None:
            return plan

        if blueprint.build_strategy in {"knowledge-native", "knowledge-api"}:
            plan = self._retrieval_plan(request=request, used=used)
            if plan is not None:
                return plan

        plan = self._blueprint_upgrade_plan(
            request=request,
            route=route,
            blueprint=blueprint,
            evaluation=evaluation,
            available_blueprints=available_blueprints,
            prior_attempts=prior_attempts,
            used=used,
        )
        if plan is not None:
            return plan

        return self._model_profile_plan(request=request, used=used)

    def _knowledge_mode_plan(
        self,
        *,
        request: ExpertTaskRequest,
        blueprint: CapabilityBlueprint,
        evaluation: ExpertQualityEvaluation,
        used: set[str],
    ) -> WorkflowTuningPlan | None:
        if "switch_knowledge_mode" in used:
            return None
        if evaluation.score >= request.quality_threshold:
            return None
        if blueprint.build_strategy == "knowledge-native" and request.workflow_mode == "native":
            return WorkflowTuningPlan(
                strategy="switch_knowledge_mode",
                reason="Switch knowledge workflow mode from native to api-retrieval.",
                request_overrides={"workflow_mode": "api-retrieval"},
                planner_source=WORKFLOW_TUNING_HEURISTIC,
                confidence=0.68,
            )
        if blueprint.build_strategy == "knowledge-api" and request.workflow_mode == "api-retrieval":
            return WorkflowTuningPlan(
                strategy="switch_knowledge_mode",
                reason="Switch knowledge workflow mode from api-retrieval back to native.",
                request_overrides={"workflow_mode": "native"},
                planner_source=WORKFLOW_TUNING_HEURISTIC,
                confidence=0.62,
            )
        return None

    def _knowledge_structure_plan(
        self,
        *,
        request: ExpertTaskRequest,
        evaluation: ExpertQualityEvaluation,
        used: set[str],
    ) -> WorkflowTuningPlan | None:
        if "expand_knowledge_queries" in used:
            return None
        if request.knowledge_query_mode.strip().lower() == KNOWLEDGE_QUERY_MODE_EXPANDED:
            return None
        signal_map = {item.name: item for item in evaluation.signals}
        task_failed = not bool(getattr(signal_map.get("task_alignment"), "passed", False))
        scenario_failed = not bool(getattr(signal_map.get("scenario_alignment"), "passed", False))
        grounding_failed = not bool(getattr(signal_map.get("grounding_evidence"), "passed", True))
        verification_failed = not bool(getattr(signal_map.get("verification_evidence"), "passed", True))
        if not (task_failed or scenario_failed or grounding_failed or verification_failed):
            return None
        retrieval = dict(request.knowledge_retrieval_model)
        try:
            top_k = int(retrieval.get("top_k") or 3)
        except (TypeError, ValueError):
            top_k = 3
        if verification_failed and top_k >= 6:
            return None
        retrieval["top_k"] = min(8, max(5, top_k + 2))
        retrieval.setdefault("search_method", "keyword_search")
        retrieval["score_threshold_enabled"] = False
        retrieval["score_threshold"] = 0.0
        return WorkflowTuningPlan(
            strategy="expand_knowledge_queries",
            reason="Upgrade retrieval from single-query lookup to expanded-query evidence collection.",
            request_overrides={
                "knowledge_query_mode": KNOWLEDGE_QUERY_MODE_EXPANDED,
                "knowledge_retrieval_model": retrieval,
            },
            planner_source=WORKFLOW_TUNING_HEURISTIC,
            confidence=0.73,
        )

    def _long_text_structure_plan(
        self,
        *,
        request: ExpertTaskRequest,
        evaluation: ExpertQualityEvaluation,
        used: set[str],
    ) -> WorkflowTuningPlan | None:
        strategy = f"switch_long_text_execution_mode:{LONG_TEXT_EXECUTION_CHUNKED_REDUCE}"
        if strategy in used:
            return None
        if request.long_text_execution_mode.strip().lower() == LONG_TEXT_EXECUTION_CHUNKED_REDUCE:
            return None
        signal_map = {item.name: item for item in evaluation.signals}
        task_failed = not bool(getattr(signal_map.get("task_alignment"), "passed", False))
        scenario_failed = not bool(getattr(signal_map.get("scenario_alignment"), "passed", False))
        execution_failed = not bool(getattr(signal_map.get("workflow_execution"), "passed", True))
        if not (task_failed or scenario_failed or execution_failed):
            return None
        return WorkflowTuningPlan(
            strategy=strategy,
            reason="Switch long-text processing to chunked_reduce so the workflow stops depending on direct full-context reasoning.",
            request_overrides={"long_text_execution_mode": LONG_TEXT_EXECUTION_CHUNKED_REDUCE},
            planner_source=WORKFLOW_TUNING_HEURISTIC,
            confidence=0.71,
        )

    def _synthesis_plan(
        self,
        *,
        request: ExpertTaskRequest,
        blueprint: CapabilityBlueprint,
        signal_map: dict[str, object],
        used: set[str],
    ) -> WorkflowTuningPlan | None:
        if "enable_result_synthesis" in used:
            return None
        language_failed = not bool(getattr(signal_map.get("language_alignment"), "passed", False))
        task_failed = not bool(getattr(signal_map.get("task_alignment"), "passed", False))
        if not (language_failed or task_failed):
            return None
        if blueprint.build_strategy == "http-service" and not request.synthesize_http_response:
            return WorkflowTuningPlan(
                strategy="enable_result_synthesis",
                reason="Enable a synthesis step for HTTP workflow outputs.",
                request_overrides={"synthesize_http_response": True},
                planner_source=WORKFLOW_TUNING_HEURISTIC,
                confidence=0.7,
            )
        if blueprint.build_strategy == "tool" and not request.synthesize_tool_response:
            return WorkflowTuningPlan(
                strategy="enable_result_synthesis",
                reason="Enable a synthesis step for tool workflow outputs.",
                request_overrides={"synthesize_tool_response": True},
                planner_source=WORKFLOW_TUNING_HEURISTIC,
                confidence=0.7,
            )
        return None

    def _complex_capability_plan(
        self,
        *,
        request: ExpertTaskRequest,
        evaluation: ExpertQualityEvaluation,
        used: set[str],
    ) -> WorkflowTuningPlan | None:
        if "enforce_complex_capability_evidence" in used:
            return None
        signal_map = {item.name: item for item in evaluation.signals}
        capability_failed = not bool(getattr(signal_map.get("complex_capability_evidence"), "passed", True))
        issues_text = " ".join(evaluation.issues).lower()
        if not capability_failed and not any(
            token in issues_text for token in ("knowledge", "http", "time", "grounding", "verification")
        ):
            return None
        sections = request.response_sections or default_complex_response_sections()
        return WorkflowTuningPlan(
            strategy="enforce_complex_capability_evidence",
            reason="Force the complex workflow to expose knowledge, time, and HTTP evidence explicitly.",
            request_overrides={
                "response_sections": sections,
                "quality_prompt_suffix": self._merge_suffix(
                    request.quality_prompt_suffix,
                    (
                        "The runtime-check section must explicitly show knowledge evidence, current time, "
                        "and HTTP status or response details. If anything is missing, explain why."
                    ),
                ),
            },
            planner_source=WORKFLOW_TUNING_HEURISTIC,
            confidence=0.74,
        )

    def _complex_structure_plan(
        self,
        *,
        request: ExpertTaskRequest,
        signal_map: dict[str, object],
        used: set[str],
    ) -> WorkflowTuningPlan | None:
        if "enforce_complex_sections" in used:
            return None
        scenario_failed = not bool(getattr(signal_map.get("scenario_alignment"), "passed", False))
        if not scenario_failed:
            return None
        sections = request.response_sections or default_complex_response_sections()
        return WorkflowTuningPlan(
            strategy="enforce_complex_sections",
            reason="Force explicit conclusion/evidence/runtime-check sections.",
            request_overrides={
                "response_sections": sections,
                "quality_prompt_suffix": self._merge_suffix(
                    request.quality_prompt_suffix,
                    "Answer with the explicit sections 结论、证据、运行检查 and explain missing information clearly.",
                ),
            },
            planner_source=WORKFLOW_TUNING_HEURISTIC,
            confidence=0.72,
        )

    def _structured_output_plan(
        self,
        *,
        request: ExpertTaskRequest,
        blueprint: CapabilityBlueprint,
        signal_map: dict[str, object],
        used: set[str],
    ) -> WorkflowTuningPlan | None:
        if "enforce_json_structured_output" in used:
            return None
        structured_failed = not bool(getattr(signal_map.get("structured_output_contract"), "passed", True))
        if not structured_failed:
            return None
        sections = request.response_sections or self._default_response_sections(blueprint.build_strategy)
        if not sections:
            return None
        return WorkflowTuningPlan(
            strategy="enforce_json_structured_output",
            reason="Stabilize the workflow output as machine-readable structured data before escalating the model.",
            request_overrides={
                "response_sections": sections,
                "quality_prompt_suffix": self._merge_suffix(
                    request.quality_prompt_suffix,
                    (
                        "必须输出可稳定复用的结构化结果。最终答案需与分段内容一致，并可直接整理为 JSON 对象。"
                        if request.preferred_language.lower().startswith("zh")
                        else "Return stable structured output that can be packaged as a JSON object."
                    ),
                ),
            },
            planner_source=WORKFLOW_TUNING_HEURISTIC,
            confidence=0.76,
        )

    def _chinese_output_plan(
        self,
        *,
        request: ExpertTaskRequest,
        blueprint: CapabilityBlueprint,
        signal_map: dict[str, object],
        used: set[str],
    ) -> WorkflowTuningPlan | None:
        if "strengthen_chinese_output" in used:
            return None
        language_failed = not bool(getattr(signal_map.get("language_alignment"), "passed", False))
        if not language_failed:
            return None

        base_suffix = "Default to Simplified Chinese and explain unavoidable English terms in Chinese."
        overrides: dict[str, object] = {
            "quality_prompt_suffix": self._merge_suffix(request.quality_prompt_suffix, base_suffix),
        }
        if blueprint.build_strategy == "minimal":
            overrides["minimal_system_prompt_override"] = f"{DEFAULT_MINIMAL_SYSTEM_PROMPT}\n{base_suffix}"
            overrides["minimal_user_prompt_template_override"] = "请用简体中文直接完成下面任务：\n{{#start.query#}}"
        return WorkflowTuningPlan(
            strategy="strengthen_chinese_output",
            reason="Strengthen Chinese-friendly output constraints.",
            request_overrides=overrides,
            planner_source=WORKFLOW_TUNING_HEURISTIC,
            confidence=0.65,
        )

    def _retrieval_plan(self, *, request: ExpertTaskRequest, used: set[str]) -> WorkflowTuningPlan | None:
        if "strengthen_retrieval" in used:
            return None
        retrieval = dict(request.knowledge_retrieval_model)
        top_k = int(retrieval.get("top_k") or 3)
        if top_k >= 6:
            return None
        retrieval.setdefault("search_method", "keyword_search")
        retrieval["top_k"] = min(6, top_k + 2)
        retrieval["reranking_enable"] = bool(retrieval.get("reranking_enable", False))
        retrieval["score_threshold_enabled"] = False
        retrieval["score_threshold"] = 0.0
        return WorkflowTuningPlan(
            strategy="strengthen_retrieval",
            reason="Widen retrieval recall before escalating the model profile.",
            request_overrides={"knowledge_retrieval_model": retrieval},
            planner_source=WORKFLOW_TUNING_HEURISTIC,
            confidence=0.63,
        )

    def _blueprint_upgrade_plan(
        self,
        *,
        request: ExpertTaskRequest,
        route: TaskRouteDecision | None,
        blueprint: CapabilityBlueprint,
        evaluation: ExpertQualityEvaluation,
        available_blueprints: list[CapabilityBlueprint],
        prior_attempts: list[WorkflowTuningAttempt],
        used: set[str],
    ) -> WorkflowTuningPlan | None:
        if route is None or not available_blueprints:
            return None
        if self._blueprint_upgrade_attempt_count(prior_attempts) >= self.MAX_BLUEPRINT_UPGRADES_PER_EXECUTION:
            return None

        signal_map = {item.name: item for item in evaluation.signals}
        profile = route.feasibility_profile
        current_contract = self._contracts.contract_for(blueprint.blueprint_id)

        upgrade_needed = any(
            not bool(getattr(signal_map.get(name), "passed", True))
            for name in (
                "grounding_evidence",
                "verification_evidence",
                "side_effect_evidence",
                "complex_capability_evidence",
            )
        )
        if profile is not None:
            if profile.requires_verification and not current_contract.supports_verification:
                upgrade_needed = True
            if profile.requires_side_effect_execution and not current_contract.supports_side_effect_execution:
                upgrade_needed = True
            if profile.requires_iteration and blueprint.build_strategy != "advanced-suite":
                upgrade_needed = True
        if not upgrade_needed and evaluation.score >= request.quality_threshold:
            return None

        for candidate in self._candidate_blueprints(
            request=request,
            current_blueprint=blueprint,
            route=route,
            available_blueprints=available_blueprints,
        ):
            if candidate.blueprint_id == blueprint.blueprint_id:
                continue
            strategy = f"upgrade_blueprint:{candidate.blueprint_id}"
            if strategy in used:
                continue
            return WorkflowTuningPlan(
                strategy=strategy,
                reason=f"Upgrade from {blueprint.build_strategy} to {candidate.build_strategy} based on failed result quality.",
                target_blueprint_id=candidate.blueprint_id,
                planner_source=WORKFLOW_TUNING_HEURISTIC,
                confidence=0.66,
            )
        return None

    def _model_profile_plan(self, *, request: ExpertTaskRequest, used: set[str]) -> WorkflowTuningPlan | None:
        next_profile = self._next_model_profile(request.model_profile)
        if next_profile is None:
            return None
        strategy = f"switch_model_profile:{next_profile}"
        if strategy in used:
            return None
        return WorkflowTuningPlan(
            strategy=strategy,
            reason=f"Escalate the model profile to {next_profile}.",
            request_overrides={"model_profile": next_profile},
            planner_source=WORKFLOW_TUNING_HEURISTIC,
            confidence=0.58,
        )

    @staticmethod
    def _blueprint_upgrade_attempt_count(prior_attempts: list[WorkflowTuningAttempt]) -> int:
        return sum(1 for item in prior_attempts if item.target_blueprint_id)

    def _candidate_blueprints(
        self,
        *,
        request: ExpertTaskRequest,
        current_blueprint: CapabilityBlueprint,
        route: TaskRouteDecision,
        available_blueprints: list[CapabilityBlueprint],
    ) -> list[CapabilityBlueprint]:
        profile = route.feasibility_profile
        feasible = self._guard.allowed_blueprint_upgrades(
            current_blueprint=current_blueprint,
            available_blueprints=available_blueprints,
            profile=profile,
        )
        if self._requires_explicit_iteration_nodes(request):
            explicit_candidates = [
                item for item in feasible if self._supports_explicit_iteration_nodes(item)
            ]
            if explicit_candidates:
                feasible = explicit_candidates
        ordered: list[CapabilityBlueprint] = []

        def append_candidate(candidate: CapabilityBlueprint) -> None:
            if candidate.blueprint_id not in {item.blueprint_id for item in ordered}:
                ordered.append(candidate)

        append_candidate(current_blueprint)
        for candidate in feasible:
            append_candidate(candidate)
        return ordered

    @staticmethod
    def _requires_explicit_iteration_nodes(request: ExpertTaskRequest) -> bool:
        lowered = f"{request.task}\n{request.validation_query}".strip().lower()
        has_iteration = "iteration" in lowered or "迭代" in lowered or "foreach" in lowered
        has_loop = "loop" in lowered or "循环" in lowered
        if not (has_iteration and has_loop):
            return False
        return any(
            marker in lowered
            for marker in (
                "node",
                "nodes",
                "workflow",
                "build",
                "include",
                "contains",
                "advanced",
                "节点",
                "工作流",
                "构建",
                "包含",
                "高级",
            )
        )

    @staticmethod
    def _supports_explicit_iteration_nodes(blueprint: CapabilityBlueprint) -> bool:
        capabilities = set(blueprint.required_capabilities)
        return {"iteration", "loop"} <= capabilities or blueprint.build_strategy == "advanced-suite"

    def _sanitize_plan(
        self,
        *,
        plan: WorkflowTuningPlan | None,
        request: ExpertTaskRequest,
        current_blueprint: CapabilityBlueprint,
        route: TaskRouteDecision | None,
        available_blueprints: list[CapabilityBlueprint],
        prior_attempts: list[WorkflowTuningAttempt],
    ) -> WorkflowTuningPlan | None:
        if plan is None:
            return None

        used = {item.strategy for item in prior_attempts}
        blueprint_upgrade_count = self._blueprint_upgrade_attempt_count(prior_attempts)
        target_blueprint = current_blueprint
        target_blueprint_id: str | None = None
        if plan.target_blueprint_id:
            candidate = next((item for item in available_blueprints if item.blueprint_id == plan.target_blueprint_id), None)
            if candidate is not None and candidate.blueprint_id != current_blueprint.blueprint_id:
                if blueprint_upgrade_count < self.MAX_BLUEPRINT_UPGRADES_PER_EXECUTION and self._guard.is_blueprint_upgrade_allowed(
                    current_blueprint=current_blueprint,
                    candidate_blueprint=candidate,
                    profile=None if route is None else route.feasibility_profile,
                ):
                    if not self._missing_required_inputs(candidate, request):
                        target_blueprint = candidate
                        target_blueprint_id = candidate.blueprint_id

        sanitized_overrides = self._sanitize_request_overrides(
            overrides=plan.request_overrides,
            request=request,
            target_blueprint=target_blueprint,
        )
        strategy = str(plan.strategy or "").strip()
        if target_blueprint_id and (not strategy or strategy in {"openclaw_adaptive_tuning", "upgrade_blueprint"}):
            strategy = f"upgrade_blueprint:{target_blueprint_id}"
        if not strategy:
            strategy = "adjust_request_overrides"
        if strategy in used:
            return None
        if not sanitized_overrides and target_blueprint_id is None:
            return None

        return WorkflowTuningPlan(
            strategy=strategy,
            reason=plan.reason,
            request_overrides=sanitized_overrides,
            target_blueprint_id=target_blueprint_id,
            planner_source=plan.planner_source,
            confidence=plan.confidence,
            metadata=plan.metadata,
        )

    def _sanitize_request_overrides(
        self,
        *,
        overrides: dict[str, object],
        request: ExpertTaskRequest,
        target_blueprint: CapabilityBlueprint,
    ) -> dict[str, object]:
        sanitized: dict[str, object] = {}

        workflow_mode = overrides.get("workflow_mode")
        if (
            target_blueprint.build_strategy in {"knowledge-native", "knowledge-api"}
            and isinstance(workflow_mode, str)
            and workflow_mode.strip().lower() in {"native", "api-retrieval"}
        ):
            sanitized["workflow_mode"] = workflow_mode.strip().lower()

        model_profile = overrides.get("model_profile")
        if isinstance(model_profile, str) and model_profile.strip().lower() in {
            MODEL_PROFILE_SMALL_TEXT,
            MODEL_PROFILE_BALANCED_TEXT,
            MODEL_PROFILE_DEFAULT,
        }:
            sanitized["model_profile"] = model_profile.strip().lower()

        preferred_language = overrides.get("preferred_language")
        if isinstance(preferred_language, str) and preferred_language.strip():
            sanitized["preferred_language"] = preferred_language.strip()

        response_sections = overrides.get("response_sections")
        if isinstance(response_sections, list):
            sections = normalize_response_sections(response_sections)
            if sections:
                sanitized["response_sections"] = sections[:6]

        quality_prompt_suffix = overrides.get("quality_prompt_suffix")
        if isinstance(quality_prompt_suffix, str) and quality_prompt_suffix.strip():
            sanitized["quality_prompt_suffix"] = self._merge_suffix(
                request.quality_prompt_suffix,
                quality_prompt_suffix.strip()[:4000],
            )

        retrieval = overrides.get("knowledge_retrieval_model")
        if target_blueprint.build_strategy in {"knowledge-native", "knowledge-api", "complex"} and isinstance(retrieval, dict):
            sanitized_retrieval: dict[str, object] = {}
            search_method = retrieval.get("search_method")
            if isinstance(search_method, str) and search_method.strip():
                sanitized_retrieval["search_method"] = search_method.strip()
            top_k = retrieval.get("top_k")
            try:
                normalized_top_k = int(top_k)
            except (TypeError, ValueError):
                normalized_top_k = None
            if normalized_top_k is not None:
                sanitized_retrieval["top_k"] = max(1, min(10, normalized_top_k))
            for key in ("reranking_enable", "score_threshold_enabled"):
                if isinstance(retrieval.get(key), bool):
                    sanitized_retrieval[key] = retrieval[key]
            score_threshold = retrieval.get("score_threshold")
            try:
                normalized_threshold = float(score_threshold)
            except (TypeError, ValueError):
                normalized_threshold = None
            if normalized_threshold is not None:
                sanitized_retrieval["score_threshold"] = max(0.0, min(1.0, normalized_threshold))
            if sanitized_retrieval:
                sanitized["knowledge_retrieval_model"] = sanitized_retrieval

        knowledge_query_mode = overrides.get("knowledge_query_mode")
        if (
            target_blueprint.build_strategy in {"knowledge-native", "knowledge-api"}
            and isinstance(knowledge_query_mode, str)
            and knowledge_query_mode.strip().lower() in {KNOWLEDGE_QUERY_MODE_SINGLE, KNOWLEDGE_QUERY_MODE_EXPANDED}
        ):
            sanitized["knowledge_query_mode"] = knowledge_query_mode.strip().lower()

        long_text_execution_mode = overrides.get("long_text_execution_mode")
        if (
            target_blueprint.build_strategy in {"long-text-analysis", "document-grounded-plan"}
            and isinstance(long_text_execution_mode, str)
            and long_text_execution_mode.strip().lower()
            in {LONG_TEXT_EXECUTION_DIRECT, LONG_TEXT_EXECUTION_CHUNKED_REDUCE}
        ):
            sanitized["long_text_execution_mode"] = long_text_execution_mode.strip().lower()

        if isinstance(overrides.get("published_certification_required"), bool):
            sanitized["published_certification_required"] = overrides["published_certification_required"]

        if target_blueprint.build_strategy == "http-service" and isinstance(overrides.get("synthesize_http_response"), bool):
            sanitized["synthesize_http_response"] = overrides["synthesize_http_response"]
        if target_blueprint.build_strategy == "tool" and isinstance(overrides.get("synthesize_tool_response"), bool):
            sanitized["synthesize_tool_response"] = overrides["synthesize_tool_response"]

        if target_blueprint.build_strategy == "minimal":
            system_prompt = overrides.get("minimal_system_prompt_override")
            if isinstance(system_prompt, str) and system_prompt.strip():
                sanitized["minimal_system_prompt_override"] = system_prompt.strip()[:6000]
            user_prompt_template = overrides.get("minimal_user_prompt_template_override")
            if isinstance(user_prompt_template, str) and user_prompt_template.strip():
                sanitized["minimal_user_prompt_template_override"] = user_prompt_template.strip()[:4000]

        return sanitized

    @staticmethod
    def _missing_required_inputs(blueprint: CapabilityBlueprint, request: ExpertTaskRequest) -> list[str]:
        missing: list[str] = []
        for item in blueprint.required_inputs:
            if item == "knowledge_source":
                if not (request.sample_path or request.dataset_id):
                    missing.append(item)
            elif item == "service_url_template":
                if not request.service_url_template:
                    missing.append(item)
            elif item == "tool_definition":
                required = (request.provider_id, request.provider_type, request.provider_name, request.tool_name)
                if not all(required):
                    missing.append(item)
            else:
                missing.append(item)
        return missing

    @staticmethod
    def _next_model_profile(current: str) -> str | None:
        normalized = current.strip().lower() or MODEL_PROFILE_SMALL_TEXT
        if normalized == MODEL_PROFILE_SMALL_TEXT:
            return MODEL_PROFILE_BALANCED_TEXT
        if normalized == MODEL_PROFILE_BALANCED_TEXT:
            return MODEL_PROFILE_DEFAULT
        return None

    @staticmethod
    def _default_response_sections(build_strategy: str) -> list[str]:
        normalized = build_strategy.strip().lower()
        if normalized == "complex":
            return default_complex_response_sections()
        if normalized in {"http-service", "tool"}:
            return ["结果", "证据", "运行说明"]
        return []

    @staticmethod
    def _merge_suffix(existing: str, addition: str) -> str:
        normalized_existing = existing.strip()
        normalized_addition = addition.strip()
        if not normalized_existing:
            return normalized_addition
        if normalized_addition in normalized_existing:
            return normalized_existing
        return f"{normalized_existing}\n{normalized_addition}"
