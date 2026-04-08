from __future__ import annotations

from dataclasses import replace

from openclaw_dify_expert_agent.application.services.blueprint_constraint_registry import (
    BlueprintConstraintRegistryService,
)
from openclaw_dify_expert_agent.domain.expert import (
    MODEL_PROFILE_BALANCED_TEXT,
    MODEL_PROFILE_DEFAULT,
    MODEL_PROFILE_SMALL_TEXT,
    CapabilityBlueprint,
    ExplorationStrategyPlan,
    WorkflowArtifactRecord,
)
from openclaw_dify_expert_agent.domain.feasibility import (
    TaskFeasibilityProfile,
    WORKLOAD_SCALE_HUGE,
    WORKLOAD_SCALE_LARGE,
)


class StrategyGuardService:
    PROFILE_ORDER = {
        MODEL_PROFILE_SMALL_TEXT: 0,
        MODEL_PROFILE_BALANCED_TEXT: 1,
        MODEL_PROFILE_DEFAULT: 2,
    }

    def __init__(self, contracts: BlueprintConstraintRegistryService | None = None) -> None:
        self._contracts = contracts or BlueprintConstraintRegistryService()

    def harden_plan(
        self,
        *,
        plan: ExplorationStrategyPlan | None,
        profile: TaskFeasibilityProfile,
        blueprints: list[CapabilityBlueprint],
    ) -> ExplorationStrategyPlan | None:
        if plan is None:
            return None

        required_capabilities = list(plan.required_capabilities)
        risks = list(plan.risks)

        for capability in self._profile_capabilities(profile):
            if capability not in required_capabilities:
                required_capabilities.append(capability)

        for warning in profile.warnings:
            if warning not in risks:
                risks.append(warning)

        preferred_blueprint_id = plan.preferred_blueprint_id
        preferred_build_strategy = plan.preferred_build_strategy
        if preferred_blueprint_id:
            blueprint = next((item for item in blueprints if item.blueprint_id == preferred_blueprint_id), None)
            if blueprint is None or not self.is_blueprint_feasible(blueprint=blueprint, profile=profile):
                fallback = self.preferred_blueprint_id(blueprints=blueprints, profile=profile)
                preferred_blueprint_id = fallback
                preferred_build_strategy = self._build_strategy_for_blueprint(fallback, blueprints)
            elif blueprint.build_strategy:
                preferred_build_strategy = blueprint.build_strategy

        recommended_model_profile = self.resolve_model_profile(
            requested_profile=plan.recommended_model_profile,
            feasibility_profile=profile,
            build_strategy=preferred_build_strategy,
            blueprint_id=preferred_blueprint_id,
        )

        return replace(
            plan,
            preferred_blueprint_id=preferred_blueprint_id,
            preferred_build_strategy=preferred_build_strategy,
            required_capabilities=required_capabilities,
            risks=risks,
            recommended_model_profile=recommended_model_profile,
        )

    def preferred_blueprint_id(
        self,
        *,
        blueprints: list[CapabilityBlueprint],
        profile: TaskFeasibilityProfile,
    ) -> str | None:
        candidates = [
            item
            for item in blueprints
            if self.is_blueprint_feasible(blueprint=item, profile=profile)
        ]
        if not candidates:
            return None

        for strategy in profile.recommended_build_strategies:
            match = next((item for item in candidates if item.build_strategy == strategy), None)
            if match is not None:
                return match.blueprint_id
        return candidates[0].blueprint_id

    def is_blueprint_feasible(
        self,
        *,
        blueprint: CapabilityBlueprint,
        profile: TaskFeasibilityProfile,
    ) -> bool:
        return self._is_blueprint_feasible(
            blueprint=blueprint,
            profile=profile,
            allow_overbuild_escalation=False,
        )

    def is_blueprint_upgrade_feasible(
        self,
        *,
        blueprint: CapabilityBlueprint,
        profile: TaskFeasibilityProfile,
    ) -> bool:
        return self._is_blueprint_feasible(
            blueprint=blueprint,
            profile=profile,
            allow_overbuild_escalation=True,
        )

    def is_blueprint_upgrade_allowed(
        self,
        *,
        current_blueprint: CapabilityBlueprint,
        candidate_blueprint: CapabilityBlueprint,
        profile: TaskFeasibilityProfile | None,
    ) -> bool:
        if candidate_blueprint.blueprint_id == current_blueprint.blueprint_id:
            return False

        current_contract = self._contract_for_blueprint(current_blueprint)
        candidate_contract = self._contract_for_blueprint(candidate_blueprint)
        if candidate_blueprint.blueprint_id not in current_contract.fallback_blueprint_ids:
            return False
        if candidate_contract.auto_upgrade_rank <= current_contract.auto_upgrade_rank:
            return False

        current_tracks = set(current_contract.upgrade_tracks)
        candidate_tracks = set(candidate_contract.upgrade_tracks)
        if current_tracks and candidate_tracks and current_tracks.isdisjoint(candidate_tracks):
            return False

        if profile is None:
            return True
        return self.is_blueprint_upgrade_feasible(
            blueprint=candidate_blueprint,
            profile=profile,
        )

    def allowed_blueprint_upgrades(
        self,
        *,
        current_blueprint: CapabilityBlueprint,
        available_blueprints: list[CapabilityBlueprint],
        profile: TaskFeasibilityProfile | None,
    ) -> list[CapabilityBlueprint]:
        current_contract = self._contract_for_blueprint(current_blueprint)
        allowed: list[CapabilityBlueprint] = []
        seen_ids: set[str] = set()
        for blueprint_id in current_contract.fallback_blueprint_ids:
            candidate = next((item for item in available_blueprints if item.blueprint_id == blueprint_id), None)
            if candidate is None or candidate.blueprint_id in seen_ids:
                continue
            if self.is_blueprint_upgrade_allowed(
                current_blueprint=current_blueprint,
                candidate_blueprint=candidate,
                profile=profile,
            ):
                allowed.append(candidate)
                seen_ids.add(candidate.blueprint_id)
        return allowed

    def _is_blueprint_feasible(
        self,
        *,
        blueprint: CapabilityBlueprint,
        profile: TaskFeasibilityProfile,
        allow_overbuild_escalation: bool,
    ) -> bool:
        contract = self._contract_for_blueprint(blueprint)
        if contract.supported_workload_scales and profile.workload_scale not in contract.supported_workload_scales:
            return False
        if (
            profile.direct_prompt_tokens > contract.max_direct_prompt_tokens
            and not contract.handles_large_inputs_via_retrieval
            and not contract.handles_large_inputs_via_iteration
        ):
            return False
        if profile.requires_chunking and not (
            contract.handles_large_inputs_via_retrieval or contract.handles_large_inputs_via_iteration
        ):
            return False
        if profile.requires_retrieval and not contract.handles_large_inputs_via_retrieval:
            return False
        if profile.requires_grounding and not contract.supports_grounding:
            return False
        if profile.requires_verification and not contract.supports_verification:
            return False
        if profile.requires_structured_output and not contract.supports_structured_output:
            return False
        if profile.requires_side_effect_execution and not contract.supports_side_effect_execution:
            return False
        if self._is_overbuilt_for_profile(
            blueprint=blueprint,
            profile=profile,
            allow_overbuild_escalation=allow_overbuild_escalation,
        ):
            return False
        if (
            profile.requires_iteration
            and not contract.handles_large_inputs_via_iteration
            and not contract.handles_large_inputs_via_retrieval
            and (
                profile.requires_chunking
                or profile.requires_retrieval
                or (profile.batch_size_hint > 3 and not profile.requires_side_effect_execution)
            )
        ):
            return False
        if profile.requires_external_service and profile.requires_retrieval:
            return contract.handles_external_service
        if profile.requires_tooling and profile.requires_retrieval:
            return contract.handles_tooling or contract.handles_large_inputs_via_iteration
        if profile.requires_external_service and blueprint.build_strategy == "minimal":
            return False
        if profile.requires_tooling and blueprint.build_strategy == "minimal":
            return False
        return blueprint.build_strategy not in profile.forbidden_build_strategies

    @staticmethod
    def _is_overbuilt_for_profile(
        *,
        blueprint: CapabilityBlueprint,
        profile: TaskFeasibilityProfile,
        allow_overbuild_escalation: bool = False,
    ) -> bool:
        if blueprint.build_strategy == "complex":
            return not any(
                (
                    profile.requires_external_service,
                    profile.requires_tooling,
                    profile.requires_verification,
                    profile.requires_structured_output,
                    profile.requires_side_effect_execution,
                )
            )
        if blueprint.build_strategy == "advanced-suite":
            if allow_overbuild_escalation:
                # Initial routing should avoid overbuilding simple knowledge QA,
                # but tuning needs a narrower escape hatch when stronger evidence
                # or richer orchestration becomes necessary after a failed run.
                return not any(
                    (
                        profile.requires_iteration,
                        profile.requires_chunking,
                        profile.batch_size_hint > 1,
                        profile.requires_grounding,
                        profile.requires_verification,
                        profile.requires_structured_output,
                    )
                )
            return not any(
                (
                    profile.requires_iteration,
                    profile.requires_chunking,
                    profile.batch_size_hint > 1,
                )
            )
        return False

    def is_artifact_feasible(
        self,
        *,
        artifact: WorkflowArtifactRecord,
        blueprints: list[CapabilityBlueprint],
        profile: TaskFeasibilityProfile,
    ) -> bool:
        blueprint = next((item for item in blueprints if item.blueprint_id == artifact.blueprint_id), None)
        contract = self._contract_for_artifact(artifact=artifact, blueprint=blueprint)
        if blueprint is not None:
            if not self.is_blueprint_feasible(blueprint=blueprint, profile=profile):
                return False
        else:
            if (
                profile.requires_retrieval
                and not contract.handles_large_inputs_via_retrieval
                and "knowledge-base" not in artifact.capabilities
            ):
                return False
            if (
                profile.requires_iteration
                and not contract.handles_large_inputs_via_iteration
                and not set(artifact.capabilities) & {"iteration", "loop"}
            ):
                return False
            if (
                profile.requires_verification
                and not contract.supports_verification
                and "llm-review" not in artifact.capabilities
                and artifact.scenario not in {"complex", "advanced-suite"}
            ):
                return False
            if (
                profile.requires_external_service
                and not contract.handles_external_service
                and "http-service" not in artifact.capabilities
                and not artifact.external_service_urls
            ):
                return False
            if profile.workload_scale in {WORKLOAD_SCALE_LARGE, WORKLOAD_SCALE_HUGE} and artifact.scenario == "minimal":
                return False
        if (
            profile.requires_grounding
            and not contract.supports_grounding
            and not artifact.bound_dataset_ids
            and "knowledge-base" not in artifact.capabilities
        ):
            return False
        if (
            profile.requires_retrieval
            and not artifact.bound_dataset_ids
            and not contract.handles_large_inputs_via_retrieval
            and "knowledge-base" not in artifact.capabilities
        ):
            return False
        if (
            profile.requires_external_service
            and not artifact.external_service_urls
            and not contract.handles_external_service
            and "http-service" not in artifact.capabilities
        ):
            return False
        if (
            profile.requires_iteration
            and not contract.handles_large_inputs_via_iteration
            and not set(artifact.capabilities) & {"iteration", "loop"}
        ):
            return False
        if (
            profile.requires_verification
            and not contract.supports_verification
            and "llm-review" not in artifact.capabilities
            and artifact.scenario not in {"complex", "advanced-suite"}
        ):
            return False
        if (
            profile.requires_structured_output
            and not contract.supports_structured_output
            and "structured-output-required" not in artifact.feasibility_tags
        ):
            return False
        if artifact.feasibility_tags:
            artifact_tags = set(artifact.feasibility_tags)
            for tag in profile.critical_tags():
                if tag.startswith("scale:"):
                    continue
                if tag not in artifact_tags:
                    return False
        return True

    def _contract_for_artifact(
        self,
        *,
        artifact: WorkflowArtifactRecord,
        blueprint: CapabilityBlueprint | None,
    ):
        if blueprint is not None:
            return self._contract_for_blueprint(blueprint)
        return self._contract_for_blueprint(
            CapabilityBlueprint(
                blueprint_id=artifact.blueprint_id or artifact.scenario or artifact.record_id,
                title=artifact.app_name or artifact.blueprint_id or artifact.scenario,
                summary=artifact.description or artifact.validation_query,
                scenario=artifact.scenario,
                build_strategy=artifact.scenario,
            )
        )

    def build_blockers(
        self,
        *,
        blueprint: CapabilityBlueprint,
        profile: TaskFeasibilityProfile,
    ) -> list[str]:
        issues: list[str] = []
        contract = self._contract_for_blueprint(blueprint)
        if profile.requires_chunking and not (
            contract.handles_large_inputs_via_retrieval or contract.handles_large_inputs_via_iteration
        ):
            issues.append("当前蓝图不支持长文本分块处理。")
        if profile.requires_retrieval and not contract.handles_large_inputs_via_retrieval:
            issues.append("当前蓝图不支持检索式知识处理。")
        if profile.requires_grounding and not contract.supports_grounding:
            issues.append("当前蓝图不支持证据约束或知识锚定。")
        if profile.requires_verification and not contract.supports_verification:
            issues.append("当前蓝图不支持核验/复核链路。")
        if profile.requires_structured_output and not contract.supports_structured_output:
            issues.append("当前蓝图不支持稳定的结构化输出。")
        if profile.requires_side_effect_execution and not contract.supports_side_effect_execution:
            issues.append("当前蓝图不支持执行型任务所需的工具或服务调用。")
        if (
            profile.requires_iteration
            and not contract.handles_large_inputs_via_iteration
            and not contract.handles_large_inputs_via_retrieval
            and (
                profile.requires_chunking
                or profile.requires_retrieval
                or (profile.batch_size_hint > 3 and not profile.requires_side_effect_execution)
            )
        ):
            issues.append("当前蓝图不支持批量或逐段处理。")
        if (
            profile.direct_prompt_tokens > contract.max_direct_prompt_tokens
            and not contract.handles_large_inputs_via_retrieval
            and not contract.handles_large_inputs_via_iteration
        ):
            issues.append(
                f"当前蓝图的安全直输上限约 {contract.max_direct_prompt_tokens} tokens，"
                f"但任务直输规模约 {profile.direct_prompt_tokens} tokens。"
            )
        if profile.workload_scale in {WORKLOAD_SCALE_LARGE, WORKLOAD_SCALE_HUGE} and blueprint.build_strategy == "minimal":
            issues.append("大规模长文本任务不能走 minimal 单轮直答工作流。")
        if profile.risk_level == "high" and blueprint.build_strategy == "minimal":
            issues.append("高风险任务不能走 minimal 单轮直答工作流。")
        return issues
    def resolve_model_profile(
        self,
        *,
        requested_profile: str | None,
        feasibility_profile: TaskFeasibilityProfile,
        build_strategy: str | None,
        blueprint_id: str | None = None,
    ) -> str:
        normalized_requested = (requested_profile or "").strip() or MODEL_PROFILE_SMALL_TEXT
        normalized_build_strategy = (build_strategy or "").strip()
        selected = normalized_requested
        if not feasibility_profile.small_model_direct_answer_allowed and normalized_build_strategy in {
            "minimal",
            "http-service",
            "tool",
        }:
            selected = self._max_profile(selected, feasibility_profile.safe_direct_model_profile)
        if blueprint_id:
            contract = self._contract_for_blueprint(
                CapabilityBlueprint(
                    blueprint_id=blueprint_id,
                    title=blueprint_id,
                    summary=blueprint_id,
                    scenario=normalized_build_strategy or blueprint_id,
                    build_strategy=normalized_build_strategy or blueprint_id,
                )
            )
            if normalized_build_strategy in {"complex", "advanced-suite"} or feasibility_profile.risk_level == "high":
                selected = self._max_profile(selected, contract.preferred_model_profile)
        return selected

    def blueprint_bonus(self, *, blueprint: CapabilityBlueprint, profile: TaskFeasibilityProfile) -> float:
        contract = self._contract_for_blueprint(blueprint)
        score = 0.0
        if blueprint.build_strategy in profile.recommended_build_strategies:
            score += 6.0
        if profile.requires_retrieval and contract.handles_large_inputs_via_retrieval:
            score += 3.0
        if profile.requires_iteration and contract.handles_large_inputs_via_iteration:
            score += 4.0
        if profile.requires_external_service and contract.handles_external_service:
            score += 2.5
        if profile.requires_tooling and contract.handles_tooling:
            score += 2.5
        if profile.requires_grounding and contract.supports_grounding:
            score += 3.0
        if profile.requires_verification and contract.supports_verification:
            score += 3.5
        if profile.requires_structured_output and contract.supports_structured_output:
            score += 2.0
        if profile.requires_side_effect_execution and contract.supports_side_effect_execution:
            score += 3.0
        if profile.workload_scale == WORKLOAD_SCALE_HUGE and contract.handles_large_inputs_via_iteration:
            score += 3.0
        return score

    @staticmethod
    def _profile_capabilities(profile: TaskFeasibilityProfile) -> list[str]:
        items: list[str] = []
        if profile.requires_retrieval:
            items.append("knowledge-base")
        if profile.requires_external_service:
            items.append("http-service")
        if profile.requires_tooling:
            items.append("tool")
        if profile.requires_iteration:
            items.extend(["iteration", "loop"])
        if profile.requires_verification:
            items.append("llm-review")
        return items

    @staticmethod
    def _build_strategy_for_blueprint(
        blueprint_id: str | None,
        blueprints: list[CapabilityBlueprint],
    ) -> str | None:
        if not blueprint_id:
            return None
        blueprint = next((item for item in blueprints if item.blueprint_id == blueprint_id), None)
        if blueprint is None:
            return None
        return blueprint.build_strategy

    def _contract_for_blueprint(self, blueprint: CapabilityBlueprint):
        contract = self._contracts.contract_for(blueprint.blueprint_id)
        if contract.supported_workload_scales:
            return contract

        inferred = self._contracts.contract_for(self._synthetic_contract_id(blueprint.build_strategy))
        if inferred.supported_workload_scales:
            return inferred

        if blueprint.build_strategy == "knowledge-native":
            return replace(
                contract,
                supported_workload_scales=["tiny", "small", "medium", "large"],
                max_direct_prompt_tokens=2500,
                handles_large_inputs_via_retrieval=True,
                supports_grounding=True,
                supports_structured_output=True,
                preferred_model_profile=MODEL_PROFILE_SMALL_TEXT,
            )
        if blueprint.build_strategy == "knowledge-api":
            return replace(
                contract,
                supported_workload_scales=["tiny", "small", "medium", "large", "huge"],
                max_direct_prompt_tokens=3000,
                handles_large_inputs_via_retrieval=True,
                handles_external_service=True,
                supports_grounding=True,
                supports_structured_output=True,
                preferred_model_profile=MODEL_PROFILE_BALANCED_TEXT,
            )
        if blueprint.build_strategy == "complex":
            return replace(
                contract,
                supported_workload_scales=["tiny", "small", "medium", "large", "huge"],
                max_direct_prompt_tokens=3500,
                handles_large_inputs_via_retrieval=True,
                handles_external_service=True,
                handles_tooling=True,
                supports_grounding=True,
                supports_verification=True,
                supports_structured_output=True,
                supports_side_effect_execution=True,
                preferred_model_profile=MODEL_PROFILE_BALANCED_TEXT,
            )
        if blueprint.build_strategy == "advanced-suite":
            return replace(
                contract,
                supported_workload_scales=["tiny", "small", "medium", "large", "huge"],
                max_direct_prompt_tokens=3000,
                handles_large_inputs_via_retrieval=True,
                handles_large_inputs_via_iteration=True,
                supports_grounding=True,
                supports_verification=True,
                supports_structured_output=True,
                preferred_model_profile=MODEL_PROFILE_DEFAULT,
            )
        if blueprint.build_strategy == "document-grounded-plan":
            return replace(
                contract,
                supported_workload_scales=["tiny", "small", "medium", "large", "huge"],
                max_direct_prompt_tokens=2800,
                handles_large_inputs_via_iteration=True,
                supports_grounding=True,
                supports_verification=True,
                supports_structured_output=True,
                preferred_model_profile=MODEL_PROFILE_BALANCED_TEXT,
            )
        if blueprint.build_strategy == "http-service":
            return replace(
                contract,
                supported_workload_scales=["tiny", "small", "medium"],
                max_direct_prompt_tokens=5000,
                handles_external_service=True,
                supports_structured_output=True,
                supports_side_effect_execution=True,
                preferred_model_profile=MODEL_PROFILE_SMALL_TEXT,
            )
        if blueprint.build_strategy == "tool":
            return replace(
                contract,
                supported_workload_scales=["tiny", "small", "medium"],
                max_direct_prompt_tokens=5000,
                handles_tooling=True,
                supports_structured_output=True,
                supports_side_effect_execution=True,
                preferred_model_profile=MODEL_PROFILE_SMALL_TEXT,
            )
        if blueprint.build_strategy == "minimal":
            return replace(
                contract,
                supported_workload_scales=["tiny", "small"],
                max_direct_prompt_tokens=3500,
                supports_structured_output=True,
                preferred_model_profile=MODEL_PROFILE_SMALL_TEXT,
            )
        return contract

    @staticmethod
    def _synthetic_contract_id(build_strategy: str) -> str:
        mapping = {
            "minimal": "minimal-chat-zh",
            "http-service": "http-service-probe",
            "tool": "tool-execution",
            "knowledge-native": "knowledge-native-zh",
            "knowledge-api": "knowledge-api-zh",
            "complex": "complex-capability-zh",
            "advanced-suite": "advanced-node-suite-zh",
            "document-grounded-plan": "document-grounded-plan-zh",
        }
        return mapping.get(build_strategy, build_strategy)

    def _max_profile(self, left: str, right: str) -> str:
        left_score = self.PROFILE_ORDER.get(left, 0)
        right_score = self.PROFILE_ORDER.get(right, 0)
        return left if left_score >= right_score else right
