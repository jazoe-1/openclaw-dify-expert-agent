from __future__ import annotations

from dataclasses import replace
import re

from openclaw_dify_expert_agent.application.services.artifact_lifecycle_governor import (
    ArtifactLifecycleGovernorService,
)
from openclaw_dify_expert_agent.application.services.dify_capability_surface import (
    DifyCapabilitySurfaceService,
)
from openclaw_dify_expert_agent.application.services.strategy_guard import StrategyGuardService
from openclaw_dify_expert_agent.application.services.openclaw_task_contract_analyzer import (
    OpenClawTaskContractAnalyzerService,
)
from openclaw_dify_expert_agent.application.services.task_feasibility_profiler import (
    TaskFeasibilityProfilerService,
)
from openclaw_dify_expert_agent.application.services.task_execution_planner import (
    TaskExecutionPlannerService,
)
from openclaw_dify_expert_agent.application.services.weak_execution_contract import (
    WeakExecutionContractService,
)
from openclaw_dify_expert_agent.domain.expert import (
    MODEL_PROFILE_SMALL_TEXT,
    ROUTE_PLANNING_HEURISTIC,
    ROUTE_PLANNING_HYBRID,
    ROUTE_PLANNING_OPENCLAW,
    TASK_ROUTE_BUILD_BLUEPRINT,
    TASK_ROUTE_MISSING_INPUTS,
    TASK_ROUTE_NO_MATCH,
    TASK_ROUTE_REUSE_PUBLISHED,
    CapabilityBlueprint,
    ExplorationStrategyPlan,
    ExpertTaskRequest,
    ExplorationMemory,
    TaskRouteDecision,
    WorkflowArtifactRecord,
)
from openclaw_dify_expert_agent.domain.models import ProbeStatus
from openclaw_dify_expert_agent.domain.runtime_inputs import (
    RUNTIME_FILE_MODE_DATASET_BOUND,
    RUNTIME_FILE_MODE_NORMALIZE_TO_TEXT,
)


class TaskRouterService:
    CAPABILITY_KEYWORDS: dict[str, tuple[str, ...]] = {
        "knowledge-base": ("知识库", "知识", "文档", "资料", "检索", "dataset", "rag"),
        "http-service": ("http", "api", "接口", "服务", "请求", "probe", "探测"),
        "builtin-tool": ("工具", "时间", "tool", "current time", "builtin"),
        "tool": ("工具", "tool", "mcp", "插件"),
        "iteration": ("迭代", "iteration", "遍历"),
        "loop": ("循环", "loop"),
        "llm-review": ("审校", "review", "检查", "校验"),
        "llm": ("回答", "生成", "问答", "assistant", "总结"),
    }
    OPENCLAW_CORRUPTION_HINTS: tuple[str, ...] = (
        "乱码",
        "编码损坏",
        "字符编码损坏",
        "全问号",
        "问号字符",
        "question mark",
        "all question",
    )
    DOCUMENT_SOURCE_MARKERS: tuple[str, ...] = (
        "document",
        "documents",
        "file",
        "files",
        "attachment",
        "attachments",
        "attached",
        "upload",
        "uploaded",
        "supplied",
        "appendix",
        "report",
        "readme",
        "markdown",
        ".md",
        ".pdf",
        "文档",
        "文件",
        "附件",
        "附带",
        "上传",
        "材料",
        "正文",
        "长文",
        "长文档",
        "说明文档",
        "附录",
    )
    DOCUMENT_ANALYSIS_MARKERS: tuple[str, ...] = (
        "analysis",
        "analyze",
        "analyse",
        "summary",
        "summarize",
        "plan",
        "proposal",
        "guide",
        "runbook",
        "checklist",
        "review",
        "explain",
        "brief",
        "migration",
        "cutover",
        "rollout",
        "deployment",
        "upgrade",
        "分析",
        "总结",
        "摘要",
        "解读",
        "梳理",
        "审阅",
        "说明",
        "方案",
        "执行方案",
        "上线方案",
        "部署方案",
        "迁移方案",
        "升级方案",
        "回滚",
        "步骤",
        "检查项",
        "风险",
        "人工确认",
    )
    CODE_ANALYSIS_MARKERS: tuple[str, ...] = (
        "code review",
        "source code",
        "codebase",
        "repository",
        "repo",
        "implementation",
        "bug",
        "patch",
        "refactor",
        "代码",
        "源码",
        "缺陷",
        "补丁",
        "重构",
    )
    KNOWLEDGE_ROUTE_HINTS: tuple[str, ...] = (
        "knowledge",
        "dataset",
        "rag",
        "retrieval",
        "retrieve",
        "知识库",
        "数据集",
        "检索",
        "召回",
    )
    KNOWLEDGE_NEGATION_PATTERNS: tuple[str, ...] = (
        r"(?:不要|不要把|不应|不能|无需|不用|禁止|避免).{0,24}(?:知识库|检索|dataset|knowledge|retrieval|rag)",
        r"(?:知识库|检索|dataset|knowledge|retrieval|rag).{0,16}(?:任务|模式|路径|流程)?(?:不应|不能|无需|不用|禁止)",
        r"(?:不要|不要把|avoid|do not|don't|not).{0,24}(?:knowledge|retrieval|dataset|rag)",
        r"(?:not a|without).{0,16}(?:knowledge|retrieval|dataset|rag)",
    )
    MIGRATION_PLAN_SECTIONS: tuple[str, ...] = (
        "前置检查",
        "迁移步骤",
        "风险与回滚",
        "人工确认事项",
    )

    DOCUMENT_GROUNDED_PLAN_MARKERS: tuple[str, ...] = (
        "handover",
        "integration plan",
        "integration design",
        "implementation plan",
        "status contract",
        "workflow design",
        "polling",
        "polling rules",
        "runbook",
        "migration plan",
        "cutover plan",
        "交接",
        "交接方案",
        "接手方案",
        "集成方案",
        "集成设计",
        "实施方案",
        "运行手册",
        "操作手册",
        "状态契约",
        "最小状态契约",
        "工作流设计",
        "轮询",
        "轮询退出规则",
        "日志驱动",
        "后端改造",
        "改造清单",
        "边界与职责",
    )
    DOCUMENT_GROUNDED_PLAN_SECTION_MARKERS: tuple[str, ...] = (
        "scope",
        "ownership",
        "status contract",
        "workflow design",
        "polling rules",
        "backend changes",
        "risk boundaries",
        "边界",
        "职责",
        "最小状态契约",
        "工作流设计",
        "轮询退出规则",
        "后端改造",
        "风险与边界",
    )

    def __init__(
        self,
        planner=None,
        *,
        task_contract_analyzer: OpenClawTaskContractAnalyzerService | None = None,
        profiler: TaskFeasibilityProfilerService | None = None,
        guard: StrategyGuardService | None = None,
    ) -> None:
        self._planner = planner
        self._task_contract_analyzer = task_contract_analyzer
        self._profiler = profiler or TaskFeasibilityProfilerService()
        self._guard = guard or StrategyGuardService()
        self._capability_surface = DifyCapabilitySurfaceService()
        self._execution_contract = WeakExecutionContractService()
        self._artifact_governor = ArtifactLifecycleGovernorService()
        self._execution_planner = TaskExecutionPlannerService()

    def route(
        self,
        *,
        request: ExpertTaskRequest,
        blueprints: list[CapabilityBlueprint],
        workflow_artifacts: list[WorkflowArtifactRecord],
        exploration_memory: ExplorationMemory | None,
    ) -> TaskRouteDecision:
        text = self._normalized_text(request)
        selection_text = text
        heuristic_profile = self._profiler.profile(
            request=request,
            exploration_memory=exploration_memory,
        )
        contract_probe = None
        contract_inference = None
        if self._task_contract_analyzer is not None:
            contract_probe, contract_inference = self._task_contract_analyzer.infer(
                request=request,
                exploration_memory=exploration_memory,
            )
        feasibility_profile = self._profiler.apply_contract(
            profile=heuristic_profile,
            contract=contract_inference,
        )
        if contract_probe is not None and contract_probe.status != ProbeStatus.OK:
            warning = f"OpenClaw contract inference unavailable: {contract_probe.detail}"
            if warning not in feasibility_profile.warnings:
                feasibility_profile.warnings.append(warning)
            reasoning = "Falling back to local feasibility heuristics for contract inference."
            if reasoning not in feasibility_profile.reasoning:
                feasibility_profile.reasoning.append(reasoning)
        selection_profile = self._selection_profile(
            request=request,
            text=selection_text,
            feasibility_profile=feasibility_profile,
        )
        plan, planning_source = self._strategy_plan(
            request=request,
            blueprints=blueprints,
            workflow_artifacts=workflow_artifacts,
            exploration_memory=exploration_memory,
            feasibility_profile=selection_profile,
        )
        plan = self._guard.harden_plan(
            plan=plan,
            profile=selection_profile,
            blueprints=blueprints,
        )

        blueprint = self._best_blueprint(
            text=text,
            blueprints=blueprints,
            request=request,
            memory=exploration_memory,
            plan=plan,
            feasibility_profile=selection_profile,
        )
        blueprint = self._apply_knowledge_mode_preference(
            blueprint=blueprint,
            blueprints=blueprints,
            workflow_mode=request.workflow_mode,
            feasibility_profile=selection_profile,
        )
        reusable = self._best_reusable_artifact(
            text=text,
            request=request,
            artifacts=workflow_artifacts,
            blueprints=blueprints,
            plan=plan,
            feasibility_profile=selection_profile,
        )

        requested_profile = self._recommended_model_profile(
            request=request,
            plan=plan,
            feasibility_profile=selection_profile,
            blueprint=blueprint,
        )
        capability_surface = self._capability_surface.from_memory(exploration_memory)
        execution_contract = self._execution_contract.build(
            request=request,
            profile=selection_profile,
            capability_surface=capability_surface,
        )
        task_execution_plan = self._execution_planner.plan(
            request=request,
            feasibility_profile=selection_profile,
        )
        base_confidence = 0.0 if plan is None else plan.confidence
        route_base = {
            "planning_source": planning_source,
            "planning_summary": "" if plan is None else plan.summary,
            "intent_tags": [] if plan is None else plan.intent_tags,
            "strategy_hints": [] if plan is None else plan.strategy_hints,
            "feasibility_profile": selection_profile,
            "feasibility_summary": selection_profile.summary_text(),
            "feasibility_warnings": selection_profile.warnings,
            "execution_contract_summary": execution_contract.summary,
            "task_execution_plan": task_execution_plan,
        }

        if (
            request.prefer_reuse
            and reusable is not None
            and reusable.published
            and (plan is None or plan.should_reuse_existing)
        ):
            explicit_reuse_request = "复用" in text or "reuse" in text
            reuse_score = self._artifact_score(
                text=text,
                request=request,
                artifact=reusable,
                plan=plan,
                feasibility_profile=feasibility_profile,
            )
            blueprint_score = 0.0 if blueprint is None else self._blueprint_score(
                text=text,
                blueprint=blueprint,
                request=request,
                memory=exploration_memory,
                plan=plan,
                feasibility_profile=feasibility_profile,
            )
            same_strategy = blueprint is not None and reusable.blueprint_id == blueprint.blueprint_id
            if (
                (explicit_reuse_request and reuse_score > 0)
                or (same_strategy and reuse_score > 0)
                or (reuse_score >= blueprint_score and reuse_score > 0)
            ):
                return TaskRouteDecision(
                    action=TASK_ROUTE_REUSE_PUBLISHED,
                    blueprint_id=reusable.blueprint_id,
                    reason=f"优先复用已发布工作流 {reusable.app_name}，因为它与当前任务策略兼容且得分更高。",
                    artifact_record_id=reusable.record_id,
                    required_capabilities=self._merged_capabilities(reusable.capabilities, plan),
                    recommended_model_profile=self._guard.resolve_model_profile(
                        requested_profile=reusable.recommended_model_profile or requested_profile,
                        feasibility_profile=feasibility_profile,
                        build_strategy=reusable.scenario,
                        blueprint_id=reusable.blueprint_id,
                    ),
                    confidence=max(reuse_score, base_confidence),
                    **route_base,
                )

        if blueprint is None:
            return TaskRouteDecision(
                action=TASK_ROUTE_NO_MATCH,
                reason="没有找到满足当前任务规模和能力约束的可复用工作流或蓝图。",
                recommended_model_profile=requested_profile,
                confidence=base_confidence,
                **route_base,
            )

        missing_inputs = self._missing_inputs(blueprint=blueprint, request=request)
        score = self._blueprint_score(
            text=text,
            blueprint=blueprint,
            request=request,
            memory=exploration_memory,
            plan=plan,
            feasibility_profile=feasibility_profile,
        )
        if missing_inputs:
            return TaskRouteDecision(
                action=TASK_ROUTE_MISSING_INPUTS,
                reason=f"已匹配蓝图 {blueprint.title}，但缺少必要输入。",
                blueprint_id=blueprint.blueprint_id,
                missing_inputs=missing_inputs,
                required_capabilities=self._merged_capabilities(blueprint.required_capabilities, plan),
                recommended_model_profile=requested_profile,
                confidence=max(score, base_confidence),
                **route_base,
            )

        return TaskRouteDecision(
            action=TASK_ROUTE_BUILD_BLUEPRINT,
            reason=f"选择蓝图 {blueprint.title} 进行构建或更新。",
            blueprint_id=blueprint.blueprint_id,
            required_capabilities=self._merged_capabilities(blueprint.required_capabilities, plan),
            recommended_model_profile=requested_profile,
            confidence=max(score, base_confidence),
            **route_base,
        )

    def _strategy_plan(
        self,
        *,
        request: ExpertTaskRequest,
        blueprints: list[CapabilityBlueprint],
        workflow_artifacts: list[WorkflowArtifactRecord],
        exploration_memory: ExplorationMemory | None,
        feasibility_profile,
    ) -> tuple[ExplorationStrategyPlan | None, str]:
        if self._planner is None:
            return None, ROUTE_PLANNING_HEURISTIC
        probe, plan = self._planner.plan(
            request=request,
            blueprints=blueprints,
            workflow_artifacts=workflow_artifacts,
            exploration_memory=exploration_memory,
            feasibility_profile=feasibility_profile,
        )
        if probe.status == ProbeStatus.OK and plan is not None:
            if self._openclaw_plan_has_corrupted_input_claim(request=request, plan=plan):
                warning = (
                    "OpenClaw route planner reported corrupted task text despite valid local input; "
                    "falling back to local routing heuristics."
                )
                if warning not in feasibility_profile.warnings:
                    feasibility_profile.warnings.append(warning)
                return None, ROUTE_PLANNING_HYBRID
            return self._normalize_openclaw_plan(
                request=request,
                plan=plan,
                blueprints=blueprints,
                feasibility_profile=feasibility_profile,
            )
        return None, ROUTE_PLANNING_HYBRID

    def _normalize_openclaw_plan(
        self,
        *,
        request: ExpertTaskRequest,
        plan: ExplorationStrategyPlan,
        blueprints: list[CapabilityBlueprint],
        feasibility_profile,
    ) -> tuple[ExplorationStrategyPlan, str]:
        text = self._normalized_text(request)
        normalized_plan = plan
        if self._has_pure_document_source(request) and self._prefers_document_source_route(request=request, text=text):
            normalized_plan = self._normalize_pure_document_source_plan(
                request=request,
                text=text,
                plan=normalized_plan,
                blueprints=blueprints,
                feasibility_profile=feasibility_profile,
            )
        if normalized_plan == plan:
            return normalized_plan, ROUTE_PLANNING_OPENCLAW
        warning = (
            "OpenClaw route planner preferred a knowledge/external path for a pure document-source task; "
            "the router normalized the plan to the local document-source strategy."
        )
        if warning not in feasibility_profile.warnings:
            feasibility_profile.warnings.append(warning)
        return normalized_plan, ROUTE_PLANNING_HYBRID

    def _normalize_pure_document_source_plan(
        self,
        *,
        request: ExpertTaskRequest,
        text: str,
        plan: ExplorationStrategyPlan,
        blueprints: list[CapabilityBlueprint],
        feasibility_profile,
    ) -> ExplorationStrategyPlan:
        if self._mentions_knowledge_source_request(text):
            return plan
        if not self._plan_conflicts_with_pure_document_source(
            plan=plan,
            request=request,
            text=text,
            feasibility_profile=feasibility_profile,
        ):
            return plan
        target_blueprint = self._preferred_document_source_blueprint(
            blueprints=blueprints,
            feasibility_profile=feasibility_profile,
            prefer_grounded_plan=self._prefers_document_grounded_plan_route(request=request, text=text),
        )
        if target_blueprint is None:
            return plan
        retained_capabilities = [
            item
            for item in plan.required_capabilities
            if item not in {"knowledge-base", "http-service", "builtin-tool", "tool"}
        ]
        if feasibility_profile.requires_verification and "llm-review" not in retained_capabilities:
            retained_capabilities.append("llm-review")
        if feasibility_profile.requires_iteration:
            for capability in ("iteration", "loop"):
                if capability not in retained_capabilities:
                    retained_capabilities.append(capability)
        retained_hints = [
            item
            for item in plan.strategy_hints
            if not self._hint_conflicts_with_document_source(item)
        ]
        corrective_hints = [
            "将上传附件和运行时文本视为 `document_source`，不要误判为 `knowledge_source`。",
            f"优先选择 `required_inputs` 包含 `document_source` 的蓝图：`{target_blueprint.blueprint_id}`。",
            (
                "当前任务属于交接/集成/运行手册/轮询规则类落地方案，优先 `document-grounded-plan`，"
                "缺失时再回退 `long-text-analysis`。"
                if target_blueprint.build_strategy == "document-grounded-plan"
                else "当前任务属于纯文档 grounding 分析，优先 `long-text-analysis` 处理上传文档。"
            ),
        ]
        summary = (
            "这是基于附件文档的落地方案生成任务，应直接使用 `document_source` 工作流处理上传材料并保留文档锚点；"
            "除非显式提供 dataset 或知识库绑定，否则不应走知识检索蓝图。"
            if target_blueprint.build_strategy == "document-grounded-plan"
            else "这是基于附件文档的分析任务，应直接使用 `document_source` 工作流处理上传材料并保持证据锚定；"
            "除非显式提供 dataset 或知识库绑定，否则不应走知识检索蓝图。"
        )
        return replace(
            plan,
            summary=summary,
            task_type=(
                "document-grounded-plan"
                if target_blueprint.build_strategy == "document-grounded-plan"
                else "document-grounded-analysis"
            ),
            objective_type=feasibility_profile.objective_type or plan.objective_type,
            preferred_blueprint_id=target_blueprint.blueprint_id,
            preferred_build_strategy=target_blueprint.build_strategy,
            required_inputs=["document_source"],
            required_capabilities=self._dedupe_sequence(retained_capabilities),
            intent_tags=self._dedupe_sequence(
                [
                    *plan.intent_tags,
                    "document-source",
                    (
                        "document-grounded-plan"
                        if target_blueprint.build_strategy == "document-grounded-plan"
                        else "document-grounded-analysis"
                    ),
                ]
            ),
            strategy_hints=self._dedupe_sequence([*corrective_hints, *retained_hints]),
        )

    @staticmethod
    def _hint_conflicts_with_document_source(hint: str) -> bool:
        lowered = (hint or "").lower()
        return any(
            marker in lowered
            for marker in (
                "knowledge-native",
                "knowledge-api",
                "knowledge source",
                "knowledge_source",
                "dataset",
                "知识库",
                "数据集",
                "检索",
            )
        )

    def _plan_conflicts_with_pure_document_source(
        self,
        *,
        plan: ExplorationStrategyPlan,
        request: ExpertTaskRequest,
        text: str,
        feasibility_profile,
    ) -> bool:
        if not self._has_pure_document_source(request):
            return False
        if not self._prefers_document_source_route(request=request, text=text):
            return False
        preferred_blueprint = (plan.preferred_blueprint_id or "").strip().lower()
        preferred_strategy = (plan.preferred_build_strategy or "").strip().lower()
        if "knowledge_source" in plan.required_inputs:
            return True
        if preferred_blueprint in {"knowledge-native-zh", "knowledge-api-zh"}:
            return True
        if preferred_strategy in {"knowledge-native", "knowledge-api"}:
            return True
        if (
            self._prefers_document_grounded_plan_route(request=request, text=text)
            and preferred_strategy in {"complex", "advanced-suite", "http-service", "tool"}
            and not (feasibility_profile.requires_external_service or feasibility_profile.requires_tooling)
        ):
            return True
        return bool(
            set(plan.required_capabilities) & {"knowledge-base", "http-service", "builtin-tool", "tool"}
        ) and not (feasibility_profile.requires_external_service or feasibility_profile.requires_tooling)

    def _preferred_document_source_blueprint(
        self,
        *,
        blueprints: list[CapabilityBlueprint],
        feasibility_profile,
        prefer_grounded_plan: bool,
    ) -> CapabilityBlueprint | None:
        preferred_strategies = (
            ["document-grounded-plan", "long-text-analysis"]
            if prefer_grounded_plan
            else ["long-text-analysis", "document-grounded-plan"]
        )
        for strategy in preferred_strategies:
            candidate = next(
                (
                    item
                    for item in blueprints
                    if item.build_strategy == strategy
                    and self._guard.is_blueprint_feasible(blueprint=item, profile=feasibility_profile)
                ),
                None,
            )
            if candidate is not None:
                return candidate
        return None

    def _openclaw_plan_has_corrupted_input_claim(
        self,
        *,
        request: ExpertTaskRequest,
        plan: ExplorationStrategyPlan,
    ) -> bool:
        request_text = " ".join(
            item.strip()
            for item in (request.task, request.validation_query)
            if isinstance(item, str) and item.strip()
        )
        if not request_text:
            return False
        question_marks = request_text.count("?") + request_text.count("？")
        semantic_chars = sum(
            1
            for char in request_text
            if char.isalnum() or ("\u4e00" <= char <= "\u9fff")
        )
        if semantic_chars < 8 or question_marks >= max(4, semantic_chars // 2):
            return False
        plan_text = " ".join(
            [
                plan.summary,
                *plan.strategy_hints,
                *plan.risks,
            ]
        ).lower()
        return any(hint in plan_text for hint in self.OPENCLAW_CORRUPTION_HINTS)

    def _recommended_model_profile(
        self,
        *,
        request: ExpertTaskRequest,
        plan: ExplorationStrategyPlan | None,
        feasibility_profile,
        blueprint: CapabilityBlueprint | None,
    ) -> str:
        requested = request.model_profile.strip()
        planned = "" if plan is None else (plan.recommended_model_profile or "").strip()
        selected = requested or planned or MODEL_PROFILE_SMALL_TEXT
        if planned and requested == MODEL_PROFILE_SMALL_TEXT:
            selected = planned
        return self._guard.resolve_model_profile(
            requested_profile=selected,
            feasibility_profile=feasibility_profile,
            build_strategy=None if blueprint is None else blueprint.build_strategy,
            blueprint_id=None if blueprint is None else blueprint.blueprint_id,
        )

    def _best_blueprint(
        self,
        *,
        text: str,
        blueprints: list[CapabilityBlueprint],
        request: ExpertTaskRequest,
        memory: ExplorationMemory | None,
        plan: ExplorationStrategyPlan | None,
        feasibility_profile,
    ) -> CapabilityBlueprint | None:
        feasible_blueprints = [
            item
            for item in blueprints
            if self._guard.is_blueprint_feasible(blueprint=item, profile=feasibility_profile)
        ]
        if self._prefers_document_grounded_plan_route(request=request, text=text):
            document_plan_blueprints = [
                item
                for item in feasible_blueprints
                if item.build_strategy == "document-grounded-plan"
            ]
            long_text_fallbacks = [
                item
                for item in feasible_blueprints
                if item.build_strategy == "long-text-analysis"
            ]
            preferred_document_blueprints = [*document_plan_blueprints, *long_text_fallbacks]
            if preferred_document_blueprints:
                feasible_blueprints = preferred_document_blueprints
        if self._prefers_document_analysis_primary_route(request=request, text=text):
            document_primary_blueprints = [
                item
                for item in feasible_blueprints
                if item.build_strategy in {"document-grounded-plan", "long-text-analysis"}
            ]
            if document_primary_blueprints:
                feasible_blueprints = document_primary_blueprints
        if self._prefers_document_source_route(request=request, text=text):
            document_blueprints = [
                item
                for item in feasible_blueprints
                if "document_source" in item.required_inputs
            ]
            if document_blueprints:
                feasible_blueprints = document_blueprints
        if self._requires_explicit_iteration_nodes(text):
            iteration_blueprints = [
                item
                for item in feasible_blueprints
                if set(item.required_capabilities) & {"iteration", "loop"}
            ]
            if iteration_blueprints:
                feasible_blueprints = iteration_blueprints
        if plan is not None and plan.preferred_blueprint_id:
            direct = next(
                (item for item in feasible_blueprints if item.blueprint_id == plan.preferred_blueprint_id),
                None,
            )
            if direct is not None:
                return direct

        scored = sorted(
            feasible_blueprints,
            key=lambda item: self._blueprint_score(
                text=text,
                blueprint=item,
                request=request,
                memory=memory,
                plan=plan,
                feasibility_profile=feasibility_profile,
            ),
            reverse=True,
        )
        if not scored:
            return None
        best = scored[0]
        if self._blueprint_score(
            text=text,
            blueprint=best,
            request=request,
            memory=memory,
            plan=plan,
            feasibility_profile=feasibility_profile,
        ) <= 0:
            preferred_id = self._guard.preferred_blueprint_id(
                blueprints=feasible_blueprints,
                profile=feasibility_profile,
            )
            return next((item for item in feasible_blueprints if item.blueprint_id == preferred_id), None)
        return best

    def _best_reusable_artifact(
        self,
        *,
        text: str,
        request: ExpertTaskRequest,
        artifacts: list[WorkflowArtifactRecord],
        blueprints: list[CapabilityBlueprint],
        plan: ExplorationStrategyPlan | None,
        feasibility_profile,
    ) -> WorkflowArtifactRecord | None:
        published = [
            item
            for item in artifacts
            if item.published
            and item.last_quality_gate_passed is not False
            and self._artifact_governor.reuse_allowed(self._artifact_governor.apply(item))
            and self._artifact_accepts_request(artifact=item, request=request)
            and self._guard.is_artifact_feasible(
                artifact=item,
                blueprints=blueprints,
                profile=feasibility_profile,
            )
        ]
        if not published:
            return None
        if self._requires_explicit_iteration_nodes(text):
            iteration_artifacts = [
                item
                for item in published
                if set(item.capabilities) & {"iteration", "loop"}
            ]
            if iteration_artifacts:
                published = iteration_artifacts
        ranked = sorted(
            published,
            key=lambda item: (
                self._artifact_score(
                    text=text,
                    request=request,
                    artifact=item,
                    plan=plan,
                    feasibility_profile=feasibility_profile,
                ),
                item.created_at,
                item.published_at or item.updated_at,
                item.reuse_count,
            ),
            reverse=True,
        )
        if not ranked or self._artifact_score(
            text=text,
            request=request,
            artifact=ranked[0],
            plan=plan,
            feasibility_profile=feasibility_profile,
        ) <= 0:
            return None
        return ranked[0]

    def _apply_knowledge_mode_preference(
        self,
        *,
        blueprint: CapabilityBlueprint | None,
        blueprints: list[CapabilityBlueprint],
        workflow_mode: str,
        feasibility_profile,
    ) -> CapabilityBlueprint | None:
        if blueprint is None:
            return None

        normalized_mode = workflow_mode.strip().lower()
        if normalized_mode not in {"native", "api-retrieval"}:
            return blueprint
        if blueprint.build_strategy not in {"knowledge-native", "knowledge-api"}:
            return blueprint

        target_strategy = "knowledge-native" if normalized_mode == "native" else "knowledge-api"
        if blueprint.build_strategy == target_strategy:
            return blueprint

        preferred = next(
            (
                item
                for item in blueprints
                if item.build_strategy == target_strategy
                and self._guard.is_blueprint_feasible(blueprint=item, profile=feasibility_profile)
            ),
            None,
        )
        return preferred or blueprint

    def _blueprint_score(
        self,
        *,
        text: str,
        blueprint: CapabilityBlueprint,
        request: ExpertTaskRequest,
        memory: ExplorationMemory | None,
        plan: ExplorationStrategyPlan | None,
        feasibility_profile,
    ) -> float:
        score = self._guard.blueprint_bonus(blueprint=blueprint, profile=feasibility_profile)
        if plan is not None:
            if plan.preferred_blueprint_id == blueprint.blueprint_id:
                score += 12.0
            if plan.preferred_build_strategy == blueprint.build_strategy:
                score += 8.0
            score += 2.5 * len(set(plan.required_capabilities) & set(blueprint.required_capabilities))
            if plan.required_inputs and all(item in blueprint.required_inputs for item in plan.required_inputs):
                score += 2.0

        for keyword in blueprint.route_keywords:
            if keyword.lower() in text:
                score += 3.0

        for capability in blueprint.required_capabilities:
            for keyword in self.CAPABILITY_KEYWORDS.get(capability, ()):
                if keyword.lower() in text:
                    score += 2.0
                    break

        if blueprint.build_strategy == "http-service" and request.service_url_template:
            score += 4.0
        if blueprint.build_strategy == "tool" and request.provider_id and request.tool_name:
            score += 4.0
        if blueprint.build_strategy in {"knowledge-native", "knowledge-api", "complex", "advanced-suite"}:
            if request.sample_path or request.dataset_id:
                score += 4.0
            elif memory is not None and memory.datasets:
                score += 1.0
        if self._has_pure_document_source(request):
            if "document_source" in blueprint.required_inputs:
                score += 6.0
            if "knowledge_source" in blueprint.required_inputs and "document_source" not in blueprint.required_inputs:
                score -= 10.0
        if self._prefers_document_source_route(request=request, text=text):
            if "document_source" in blueprint.required_inputs:
                score += 8.0
            else:
                score -= 6.0
        if self._prefers_document_grounded_plan_route(request=request, text=text):
            if blueprint.build_strategy == "document-grounded-plan":
                score += 14.0
            elif blueprint.build_strategy == "long-text-analysis":
                score += 4.0
            else:
                score -= 10.0
        if self._prefers_document_analysis_primary_route(request=request, text=text):
            if blueprint.build_strategy in {"document-grounded-plan", "long-text-analysis"}:
                score += 10.0
            elif blueprint.build_strategy in {"http-service", "tool"}:
                score -= 8.0
        if blueprint.build_strategy in {"long-text-analysis", "document-grounded-plan"}:
            if request.document_text:
                score += 6.0
            elif request.runtime_files:
                score += 2.0
            if feasibility_profile.requires_chunking and not feasibility_profile.requires_retrieval:
                score += 3.0

        if memory is not None and blueprint.required_capabilities:
            score += self._memory_capability_bonus(blueprint=blueprint, memory=memory)
        if len(blueprint.required_capabilities) > 1:
            score -= (len(blueprint.required_capabilities) - 1) * 0.6
        return score

    def _artifact_score(
        self,
        *,
        text: str,
        request: ExpertTaskRequest,
        artifact: WorkflowArtifactRecord,
        plan: ExplorationStrategyPlan | None,
        feasibility_profile,
    ) -> float:
        score = 0.0
        if plan is not None:
            if plan.preferred_blueprint_id and artifact.blueprint_id == plan.preferred_blueprint_id:
                score += 10.0
            if plan.preferred_build_strategy and artifact.scenario == plan.preferred_build_strategy:
                score += 6.0
            score += 2.5 * len(set(plan.required_capabilities) & set(artifact.capabilities))
            score += 2.0 * len(set(plan.intent_tags) & set(artifact.intent_tags))
            score += 1.5 * len(set(plan.strategy_hints) & set(artifact.strategy_hints))
        if "复用" in text or "reuse" in text:
            score += 6.0
        if artifact.scenario and artifact.scenario.lower() in text:
            score += 2.0
        for keyword in artifact.route_keywords:
            if keyword.lower() in text:
                score += 3.0
        for capability in artifact.capabilities:
            for keyword in self.CAPABILITY_KEYWORDS.get(capability, ()):
                if keyword.lower() in text:
                    score += 2.0
                    break
        if artifact.bound_dataset_ids and ("知识库" in text or "knowledge" in text or "dataset" in text):
            score += 1.0
        if request.sample_path and not request.dataset_id and self._artifact_supports_dataset_rebind(artifact):
            score += 2.0
        if request.document_text and "document_text" in artifact.input_contract.accepted_inputs:
            score += 4.0
        if request.runtime_files and not request.document_text and artifact.input_contract.accepts_runtime_files:
            score += 2.5
        if self._prefers_document_grounded_plan_route(request=request, text=text):
            if self._artifact_is_document_grounded_plan(artifact):
                score += 8.0
            else:
                score -= 12.0
        if feasibility_profile.strategy_signature and artifact.feasibility_signature == feasibility_profile.strategy_signature:
            score += 2.5
        if artifact.last_quality_gate_passed is True:
            score += 1.5
        if artifact.last_quality_score is not None:
            score += max(0.0, artifact.last_quality_score - 0.5)
        return score

    def _memory_capability_bonus(self, *, blueprint: CapabilityBlueprint, memory: ExplorationMemory) -> float:
        score = 0.0
        for capability in blueprint.required_capabilities:
            if capability in {"tool", "builtin-tool"} and memory.tools_by_kind.get("builtin"):
                score += 0.5
            if capability == "knowledge-base" and memory.datasets:
                score += 0.5
            if capability == "http-service" and "http-request" in memory.block_types:
                score += 0.5
            if capability == "iteration" and "iteration" in memory.block_types:
                score += 0.5
            if capability == "loop" and "loop" in memory.block_types:
                score += 0.5
        return score

    @staticmethod
    def _normalized_text(request: ExpertTaskRequest) -> str:
        return f"{request.task}\n{request.validation_query}".strip().lower()

    @staticmethod
    def _selection_profile(
        *,
        request: ExpertTaskRequest,
        text: str,
        feasibility_profile,
    ):
        if (
            TaskRouterService._prefers_document_source_route(request=request, text=text)
            and TaskRouterService._has_pure_document_source(request)
            and feasibility_profile.requires_retrieval
        ):
            # Attached documents can be grounded directly via document-source workflows.
            # Do not let an over-eager contract inference force the router into
            # knowledge-base blueprints that require a separate dataset binding.
            feasibility_profile = replace(
                feasibility_profile,
                requires_retrieval=False,
            )
        if (
            TaskRouterService._has_pure_document_source(request)
            and TaskRouterService._prefers_document_source_route(request=request, text=text)
        ):
            preferred_strategies = (
                ["document-grounded-plan", "long-text-analysis"]
                if TaskRouterService._prefers_document_grounded_plan_route(request=request, text=text)
                else ["long-text-analysis", "document-grounded-plan"]
            )
            cleaned_recommended_strategies = [
                item
                for item in feasibility_profile.recommended_build_strategies
                if item not in {"knowledge-native", "knowledge-api"}
            ]
            feasibility_profile = replace(
                feasibility_profile,
                recommended_build_strategies=TaskRouterService._dedupe_sequence(
                    [*preferred_strategies, *cleaned_recommended_strategies]
                ),
            )
        if TaskRouterService._prefers_document_analysis_primary_route(request=request, text=text):
            cleaned_recommended_strategies = [
                item
                for item in feasibility_profile.recommended_build_strategies
                if item not in {"http-service", "tool"}
            ]
            feasibility_profile = replace(
                feasibility_profile,
                requires_external_service=False,
                requires_side_effect_execution=False,
                recommended_build_strategies=TaskRouterService._dedupe_sequence(
                    ["long-text-analysis", "document-grounded-plan", *cleaned_recommended_strategies]
                ),
            )
        if not TaskRouterService._requires_explicit_iteration_nodes(text):
            return feasibility_profile
        if not (request.sample_path or request.dataset_id):
            return feasibility_profile
        if request.service_url_template or request.provider_id or request.tool_name:
            return feasibility_profile
        if TaskRouterService._mentions_explicit_external_dependencies(text):
            return feasibility_profile
        if not feasibility_profile.requires_retrieval:
            return feasibility_profile
        if not (feasibility_profile.requires_external_service or feasibility_profile.requires_tooling):
            return feasibility_profile
        # Native knowledge retrieval can satisfy grounded advanced-node requests
        # without an explicit HTTP/tool workflow.
        return replace(
            feasibility_profile,
            requires_external_service=False,
            requires_tooling=False,
        )

    @staticmethod
    def _requires_explicit_iteration_nodes(text: str) -> bool:
        lowered = (text or "").lower()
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
    def _mentions_explicit_external_dependencies(text: str) -> bool:
        lowered = (text or "").lower()
        return any(
            marker in lowered
            for marker in (
                "http",
                "api",
                "webhook",
                "tool",
                "mcp",
                "plugin",
                "接口",
                "服务",
                "工具",
                "插件",
            )
        )

    @staticmethod
    def _missing_inputs(*, blueprint: CapabilityBlueprint, request: ExpertTaskRequest) -> list[str]:
        missing: list[str] = []
        for item in blueprint.required_inputs:
            if item == "knowledge_source":
                if not (request.sample_path or request.dataset_id):
                    missing.append(item)
            elif item == "document_source":
                if not (request.document_text or request.runtime_files):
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

    @classmethod
    def _requires_explicit_migration_contract(cls, text: str) -> bool:
        normalized = text or ""
        matched_sections = [
            section
            for section in cls.MIGRATION_PLAN_SECTIONS
            if section in normalized
        ]
        if len(matched_sections) < 2:
            return False
        lowered = normalized.lower()
        return "dify" in lowered or "openclaw gateway" in lowered or "依赖" in normalized

    @classmethod
    def _artifact_matches_requested_contract(
        cls,
        *,
        artifact: WorkflowArtifactRecord,
        request: ExpertTaskRequest,
    ) -> bool:
        request_text = cls._normalized_text(request)
        if not cls._requires_explicit_migration_contract(request_text):
            return True
        artifact_text = "\n".join(
            [
                artifact.validation_query,
                artifact.description,
                artifact.planning_summary,
                *artifact.intent_tags,
                *artifact.strategy_hints,
            ]
        ).lower()
        if not all(section.lower() in artifact_text for section in cls.MIGRATION_PLAN_SECTIONS):
            return False
        if "dify" in request_text and "dify" not in artifact_text:
            return False
        if "openclaw gateway" in request_text and "openclaw gateway" not in artifact_text:
            return False
        return True

    @classmethod
    def _artifact_accepts_request(
        cls,
        *,
        artifact: WorkflowArtifactRecord,
        request: ExpertTaskRequest,
    ) -> bool:
        request_text = cls._normalized_text(request)
        if cls._prefers_document_grounded_plan_route(request=request, text=request_text):
            if not cls._artifact_is_document_grounded_plan(artifact):
                return False
        if not cls._artifact_matches_requested_contract(artifact=artifact, request=request):
            return False
        contract = artifact.input_contract
        accepted_inputs = set(contract.accepted_inputs)
        if request.dataset_id:
            return request.dataset_id in artifact.bound_dataset_ids or "dataset_id" in accepted_inputs
        if request.sample_path and not request.document_text:
            if contract.runtime_file_mode == RUNTIME_FILE_MODE_DATASET_BOUND:
                return TaskRouterService._artifact_supports_dataset_rebind(artifact)
            return contract.accepts_runtime_files
        if request.document_text and "document_text" not in accepted_inputs:
            return False
        if request.runtime_files and not request.document_text and not contract.accepts_runtime_files:
            return False
        if request.runtime_files and request.document_text:
            return "document_text" in accepted_inputs or contract.accepts_runtime_files
        if request.document_text and contract.runtime_file_mode == RUNTIME_FILE_MODE_NORMALIZE_TO_TEXT:
            return True
        return True

    @staticmethod
    def _artifact_is_document_grounded_plan(artifact: WorkflowArtifactRecord) -> bool:
        normalized_blueprint = (artifact.blueprint_id or "").strip().lower()
        normalized_scenario = (artifact.scenario or "").strip().lower()
        return normalized_blueprint == "document-grounded-plan-zh" or normalized_scenario == "document-grounded-plan"

    @staticmethod
    def _artifact_supports_dataset_rebind(artifact: WorkflowArtifactRecord) -> bool:
        contract = artifact.input_contract
        if contract.runtime_file_mode != RUNTIME_FILE_MODE_DATASET_BOUND:
            return False
        if contract.reusable_with_new_file_inputs:
            return True
        normalized_blueprint = (artifact.blueprint_id or "").strip().lower()
        normalized_scenario = (artifact.scenario or "").strip().lower()
        return normalized_blueprint in {
            "knowledge-native-zh",
            "knowledge-api-zh",
            "complex-capability-zh",
            "advanced-node-suite-zh",
        } or normalized_scenario in {
            "knowledge-native",
            "knowledge-api",
            "complex",
            "advanced-suite",
        }

    @staticmethod
    def _has_pure_document_source(request: ExpertTaskRequest) -> bool:
        return request.has_document_source() and not (request.sample_path or request.dataset_id)

    @staticmethod
    def _dedupe_sequence(items: list[str]) -> list[str]:
        deduped: list[str] = []
        seen: set[str] = set()
        for item in items:
            normalized = str(item).strip()
            if not normalized:
                continue
            key = normalized.lower()
            if key in seen:
                continue
            seen.add(key)
            deduped.append(normalized)
        return deduped

    @classmethod
    def _mentions_knowledge_source_request(cls, text: str) -> bool:
        lowered = (text or "").lower()
        if any(re.search(pattern, lowered, re.IGNORECASE) for pattern in cls.KNOWLEDGE_NEGATION_PATTERNS):
            return False
        return any(marker in lowered for marker in cls.KNOWLEDGE_ROUTE_HINTS)

    @classmethod
    def _prefers_document_source_route(cls, *, request: ExpertTaskRequest, text: str) -> bool:
        if not request.has_document_source():
            return False
        if request.service_url_template or (request.provider_id and request.tool_name):
            return False
        lowered = (text or "").lower()
        if cls._mentions_knowledge_source_request(lowered):
            return False
        if request.runtime_files and cls._has_pure_document_source(request):
            return True
        if cls._has_pure_document_source(request) and len((request.document_text or "").strip()) >= 600:
            return True
        has_document_marker = any(marker in lowered for marker in cls.DOCUMENT_SOURCE_MARKERS)
        has_analysis_marker = any(marker in lowered for marker in cls.DOCUMENT_ANALYSIS_MARKERS)
        return has_document_marker and (has_analysis_marker or cls._has_pure_document_source(request))

    @classmethod
    def _prefers_document_analysis_primary_route(cls, *, request: ExpertTaskRequest, text: str) -> bool:
        if not request.has_document_source():
            return False
        if request.sample_path or request.dataset_id or (request.provider_id and request.tool_name):
            return False
        lowered = (text or "").lower()
        if cls._mentions_knowledge_source_request(lowered):
            return False
        document_text = (request.document_text or "").strip()
        has_analysis_marker = any(marker in lowered for marker in cls.DOCUMENT_ANALYSIS_MARKERS) or any(
            marker in lowered for marker in cls.CODE_ANALYSIS_MARKERS
        )
        has_code_payload = any((item.file_kind or "").strip().lower() == "code" for item in request.runtime_files)
        looks_like_code_text = bool(
            re.search(r"(?m)^(?:def |class |import |from .+ import |return |if |for |while )", document_text)
            or re.search(r"\b[A-Z_]{6,}\b", document_text)
            or re.search(r"\b[a-z_]{3,}\(", document_text)
        )
        if has_code_payload:
            return True
        if looks_like_code_text:
            return True
        if len(document_text) >= 1200:
            return True
        return has_analysis_marker and len(document_text) >= 400

    @classmethod
    def _prefers_document_grounded_plan_route(cls, *, request: ExpertTaskRequest, text: str) -> bool:
        if not cls._has_pure_document_source(request):
            return False
        if request.service_url_template or (request.provider_id and request.tool_name):
            return False
        lowered = (text or "").lower()
        if cls._mentions_knowledge_source_request(lowered):
            return False
        if cls._requires_explicit_migration_contract(text):
            return True
        if any(marker in lowered for marker in cls.DOCUMENT_GROUNDED_PLAN_MARKERS):
            return True
        matched_sections = sum(
            1
            for marker in cls.DOCUMENT_GROUNDED_PLAN_SECTION_MARKERS
            if marker in lowered
        )
        return matched_sections >= 2

    @staticmethod
    def _merged_capabilities(
        blueprint_capabilities: list[str],
        plan: ExplorationStrategyPlan | None,
    ) -> list[str]:
        merged = list(blueprint_capabilities)
        if plan is None:
            return merged
        for item in plan.required_capabilities:
            if item not in merged:
                merged.append(item)
        return merged
