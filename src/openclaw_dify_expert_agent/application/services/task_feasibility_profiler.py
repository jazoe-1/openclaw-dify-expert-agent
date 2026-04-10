from __future__ import annotations

from dataclasses import replace
import math
import re
from pathlib import Path

from openclaw_dify_expert_agent.domain.expert import (
    MODEL_PROFILE_BALANCED_TEXT,
    MODEL_PROFILE_DEFAULT,
    MODEL_PROFILE_SMALL_TEXT,
    ExpertTaskRequest,
    ExplorationMemory,
)
from openclaw_dify_expert_agent.domain.feasibility import (
    RISK_LEVEL_HIGH,
    RISK_LEVEL_LOW,
    RISK_LEVEL_MEDIUM,
    TaskContractInference,
    TaskFeasibilityProfile,
    WORKLOAD_SCALE_HUGE,
    WORKLOAD_SCALE_LARGE,
    WORKLOAD_SCALE_MEDIUM,
    WORKLOAD_SCALE_SMALL,
    WORKLOAD_SCALE_TINY,
)


class TaskFeasibilityProfilerService:
    LONG_TEXT_MARKERS = (
        "long context",
        "large context",
        "long document",
        "large document",
        "hundreds of thousands of tokens",
        "tens of thousands of tokens",
        "长文本",
        "长文档",
        "超长",
        "几十万token",
        "几万token",
        "海量",
        "批量文档",
    )
    RETRIEVAL_MARKERS = (
        "knowledge base",
        "evidence",
        "citation",
        "rag",
        "dataset",
        "retrieval",
        "知识库",
        "文档",
        "资料",
        "证据",
        "依据",
    )
    EXPLICIT_RETRIEVAL_REQUEST_MARKERS = (
        "knowledge",
        "knowledge base",
        "dataset",
        "retrieval",
        "rag",
        "知识库",
        "检索",
    )
    RETRIEVAL_NEGATION_PATTERNS = (
        "(?:\u4e0d\u8981|\u4e0d\u8981\u628a|\u4e0d\u5e94|\u4e0d\u80fd|\u65e0\u9700|\u4e0d\u7528|\u7981\u6b62|\u907f\u514d).{0,24}(?:\u77e5\u8bc6\u5e93|\u68c0\u7d22|dataset|knowledge|retrieval|rag)",
        "(?:\u77e5\u8bc6\u5e93|\u68c0\u7d22|dataset|knowledge|retrieval|rag).{0,16}(?:\u4efb\u52a1|\u6a21\u5f0f|\u8def\u5f84|\u6d41\u7a0b)?(?:\u4e0d\u5e94|\u4e0d\u80fd|\u65e0\u9700|\u4e0d\u7528|\u7981\u6b62)",
        "(?:\u4e0d\u8981|\u4e0d\u8981\u628a|avoid|do not|don't|not).{0,24}(?:knowledge|retrieval|dataset|rag)",
        "(?:not a|without).{0,16}(?:knowledge|retrieval|dataset|rag)",
    )
    ITERATION_MARKERS = (
        "batch",
        "foreach",
        "per document",
        "per file",
        "iterate",
        "loop",
        "批量",
        "多份",
        "一批",
        "逐个",
        "逐段",
        "遍历",
        "迭代",
        "循环",
        "每个",
    )
    EXTRACTION_MARKERS = (
        "extract",
        "extraction",
        "json",
        "schema",
        "table",
        "field",
        "classification",
        "label",
        "structured",
        "抽取",
        "提取",
        "结构化",
        "表格",
        "字段",
        "分类",
        "标签",
    )
    VERIFICATION_MARKERS = (
        "verify",
        "validation",
        "audit",
        "check",
        "review",
        "consistency",
        "核验",
        "校验",
        "审计",
        "检查",
        "复核",
        "一致性",
    )
    ACTION_MARKERS = (
        "execute",
        "call",
        "invoke",
        "submit",
        "create",
        "update",
        "delete",
        "sync",
        "trigger",
        "执行",
        "调用",
        "提交",
        "创建",
        "更新",
        "删除",
        "同步",
        "触发",
    )
    GENERATION_MARKERS = (
        "generate",
        "write",
        "rewrite",
        "summarize",
        "draft",
        "answer",
        "生成",
        "撰写",
        "改写",
        "总结",
        "回答",
    )
    DOCUMENT_PLAN_MARKERS = (
        "integration plan",
        "implementation plan",
        "handover",
        "runbook",
        "status contract",
        "polling plan",
        "polling rule",
        "workflow design",
        "architecture design",
        "集成方案",
        "落地方案",
        "实施方案",
        "交接",
        "接手",
        "运行手册",
        "状态契约",
        "最小状态契约",
        "轮询方案",
        "轮询规则",
        "工作流设计",
        "后端改造清单",
        "项目边界",
        "职责",
        "风险与边界",
    )
    DOCUMENT_GROUNDING_MARKERS = (
        "based on the attached document",
        "based on the document",
        "do not invent",
        "do not introduce undocumented",
        "基于附件",
        "基于附带文档",
        "基于文档",
        "只基于",
        "仅基于",
        "不得引入文档未提及",
        "不要引入文档未提及",
        "文档未提及",
        "依据",
        "引用",
        "原文",
        "锚点",
    )
    EXTERNAL_MARKERS = ("http", "api", "webhook", "接口", "服务")
    TOOL_MARKERS = ("tool", "mcp", "plugin", "工具", "插件")
    CJK_RE = re.compile(r"[\u4e00-\u9fff]")
    ASCII_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")

    def profile(
        self,
        *,
        request: ExpertTaskRequest,
        exploration_memory: ExplorationMemory | None,
        contract_inference: TaskContractInference | None = None,
    ) -> TaskFeasibilityProfile:
        normalized_task = f"{request.task}\n{request.validation_query}".strip().lower()
        request_tokens = self._estimate_tokens(normalized_task)
        explicit_long_token_request = self._looks_like_long_token_request(normalized_task)
        source_tokens = self._estimate_source_tokens(
            request=request,
            exploration_memory=exploration_memory,
            normalized_task=normalized_task,
        )
        runtime_input_kinds = sorted({item for item in request.runtime_file_kinds() if item})
        requires_multimodal_preprocessing = bool(
            set(runtime_input_kinds) & {"image", "audio", "video"}
        )
        direct_prompt_tokens = request_tokens + source_tokens
        batch_size_hint = self._batch_size_hint(normalized_task)
        knowledge_source_attached = bool(request.sample_path or request.dataset_id)
        retrieval_source_attached = knowledge_source_attached
        text_suggests_retrieval = self._contains_any(normalized_task, self.RETRIEVAL_MARKERS)
        if request.has_document_source() and not retrieval_source_attached:
            text_suggests_retrieval = text_suggests_retrieval and self._contains_any(
                normalized_task,
                self.EXPLICIT_RETRIEVAL_REQUEST_MARKERS,
            )
        retrieval_negated = self._negates_retrieval_request(normalized_task)
        if retrieval_negated and not retrieval_source_attached:
            text_suggests_retrieval = False

        requires_retrieval = (
            retrieval_source_attached
            or text_suggests_retrieval
            or explicit_long_token_request
        )
        requires_chunking = (
            source_tokens >= 12000
            or self._contains_any(normalized_task, self.LONG_TEXT_MARKERS)
            or explicit_long_token_request
        )
        requires_iteration = batch_size_hint > 1 or self._contains_any(normalized_task, self.ITERATION_MARKERS)
        requires_external_service = bool(request.service_url_template) or self._contains_any(
            normalized_task,
            self.EXTERNAL_MARKERS,
        )
        requires_tooling = bool(request.tool_name or request.provider_id) or self._contains_any(
            normalized_task,
            self.TOOL_MARKERS,
        )
        document_planning_request = self._is_document_planning_request(
            request=request,
            normalized_task=normalized_task,
        )
        if document_planning_request and request.has_document_source() and not retrieval_source_attached and retrieval_negated:
            requires_retrieval = False
        if document_planning_request:
            requires_external_service = bool(request.service_url_template)
            requires_tooling = bool(request.tool_name or request.provider_id)
        if requires_multimodal_preprocessing:
            requires_tooling = True
            requires_external_service = True
        requires_grounding = (
            requires_retrieval
            or self._contains_any(normalized_task, self.VERIFICATION_MARKERS)
            or document_planning_request
            or self._contains_any(normalized_task, self.DOCUMENT_GROUNDING_MARKERS)
        )
        requires_verification = self._contains_any(normalized_task, self.VERIFICATION_MARKERS)
        requires_structured_output = self._contains_any(normalized_task, self.EXTRACTION_MARKERS) or (
            "spreadsheet" in runtime_input_kinds
        )
        requires_side_effect_execution = (
            (requires_external_service or requires_tooling)
            and self._contains_any(normalized_task, self.ACTION_MARKERS)
        )
        objective_type = self._objective_type(
            normalized_task=normalized_task,
            requires_structured_output=requires_structured_output,
            requires_verification=requires_verification,
            requires_side_effect_execution=requires_side_effect_execution,
            requires_grounding=requires_grounding,
        )
        risk_level = self._risk_level(
            requires_chunking=requires_chunking,
            requires_iteration=requires_iteration,
            requires_verification=requires_verification,
            requires_side_effect_execution=requires_side_effect_execution,
            requires_grounding=requires_grounding,
            requires_structured_output=requires_structured_output,
        )

        total_tokens = max(request_tokens, direct_prompt_tokens)
        workload_scale = self._workload_scale(total_tokens)
        safe_direct_model_profile = self._safe_direct_model_profile(direct_prompt_tokens)
        pure_llm_path_allowed = not any(
            (
                requires_chunking,
                requires_retrieval,
                requires_iteration,
                requires_verification,
                requires_side_effect_execution,
                requires_grounding,
            )
        )
        small_model_direct_answer_allowed = (
            direct_prompt_tokens <= 3500
            and not requires_chunking
            and not (requires_retrieval and source_tokens > 4000)
            and workload_scale in {WORKLOAD_SCALE_TINY, WORKLOAD_SCALE_SMALL}
            and pure_llm_path_allowed
        )

        profile = TaskFeasibilityProfile(
            objective_type=objective_type,
            risk_level=risk_level,
            workload_scale=workload_scale,
            estimated_request_tokens=request_tokens,
            estimated_source_tokens=source_tokens,
            estimated_total_tokens=total_tokens,
            direct_prompt_tokens=direct_prompt_tokens,
            batch_size_hint=batch_size_hint,
            knowledge_source_attached=knowledge_source_attached,
            requires_chunking=requires_chunking,
            requires_retrieval=requires_retrieval,
            requires_iteration=requires_iteration,
            requires_external_service=requires_external_service,
            requires_tooling=requires_tooling,
            requires_grounding=requires_grounding,
            requires_verification=requires_verification,
            requires_structured_output=requires_structured_output,
            requires_side_effect_execution=requires_side_effect_execution,
            runtime_input_kinds=runtime_input_kinds,
            requires_multimodal_preprocessing=requires_multimodal_preprocessing,
            pure_llm_path_allowed=pure_llm_path_allowed,
            small_model_direct_answer_allowed=small_model_direct_answer_allowed,
            safe_direct_model_profile=safe_direct_model_profile,
            recommended_build_strategies=self._recommended_build_strategies(
                requires_retrieval=requires_retrieval,
                requires_chunking=requires_chunking,
                requires_iteration=requires_iteration,
                requires_external_service=requires_external_service,
                requires_tooling=requires_tooling,
                requires_grounding=requires_grounding,
                requires_verification=requires_verification,
                requires_structured_output=requires_structured_output,
                requires_side_effect_execution=requires_side_effect_execution,
                requires_multimodal_preprocessing=requires_multimodal_preprocessing,
            ),
            forbidden_build_strategies=self._forbidden_build_strategies(
                requires_chunking=requires_chunking,
                requires_retrieval=requires_retrieval,
                requires_iteration=requires_iteration,
                requires_external_service=requires_external_service,
                requires_tooling=requires_tooling,
                requires_verification=requires_verification,
                requires_side_effect_execution=requires_side_effect_execution,
                requires_multimodal_preprocessing=requires_multimodal_preprocessing,
            ),
            intent_markers=self._intent_markers(
                requires_retrieval=requires_retrieval,
                requires_chunking=requires_chunking,
                requires_iteration=requires_iteration,
                requires_external_service=requires_external_service,
                requires_tooling=requires_tooling,
                requires_verification=requires_verification,
                requires_structured_output=requires_structured_output,
                requires_side_effect_execution=requires_side_effect_execution,
                requires_multimodal_preprocessing=requires_multimodal_preprocessing,
            ),
            warnings=self._warnings(
                pure_llm_path_allowed=pure_llm_path_allowed,
                small_model_direct_answer_allowed=small_model_direct_answer_allowed,
                direct_prompt_tokens=direct_prompt_tokens,
                requires_chunking=requires_chunking,
                requires_retrieval=requires_retrieval,
                knowledge_source_attached=knowledge_source_attached,
                requires_verification=requires_verification,
                requires_structured_output=requires_structured_output,
                requires_side_effect_execution=requires_side_effect_execution,
                runtime_input_kinds=runtime_input_kinds,
                requires_multimodal_preprocessing=requires_multimodal_preprocessing,
            ),
            reasoning=self._reasoning(
                objective_type=objective_type,
                risk_level=risk_level,
                request_tokens=request_tokens,
                source_tokens=source_tokens,
                batch_size_hint=batch_size_hint,
                requires_retrieval=requires_retrieval,
                requires_chunking=requires_chunking,
                requires_iteration=requires_iteration,
                requires_verification=requires_verification,
                requires_structured_output=requires_structured_output,
                requires_side_effect_execution=requires_side_effect_execution,
                runtime_input_kinds=runtime_input_kinds,
                requires_multimodal_preprocessing=requires_multimodal_preprocessing,
            ),
            strategy_signature=self._strategy_signature(
                objective_type=objective_type,
                risk_level=risk_level,
                workload_scale=workload_scale,
                requires_chunking=requires_chunking,
                requires_retrieval=requires_retrieval,
                requires_iteration=requires_iteration,
                requires_external_service=requires_external_service,
                requires_tooling=requires_tooling,
                requires_grounding=requires_grounding,
                requires_verification=requires_verification,
                requires_structured_output=requires_structured_output,
                requires_side_effect_execution=requires_side_effect_execution,
                runtime_input_kinds=runtime_input_kinds,
                requires_multimodal_preprocessing=requires_multimodal_preprocessing,
            ),
        )
        if contract_inference is None:
            return profile
        return self.apply_contract(profile=profile, contract=contract_inference)

    def _is_document_planning_request(self, *, request: ExpertTaskRequest, normalized_task: str) -> bool:
        if request.service_url_template or request.provider_id or request.tool_name:
            return False
        if not request.has_document_source():
            return False
        return self._contains_any(normalized_task, self.DOCUMENT_PLAN_MARKERS)

    def apply_contract(
        self,
        *,
        profile: TaskFeasibilityProfile,
        contract: TaskContractInference | None,
    ) -> TaskFeasibilityProfile:
        if contract is None:
            return profile

        merged = replace(profile)
        if contract.objective_type:
            merged.objective_type = self._merge_objective_type(
                base=merged.objective_type,
                contract=contract.objective_type,
            )
        if contract.risk_level:
            merged.risk_level = self._max_risk_level(merged.risk_level, contract.risk_level)
        if contract.workload_scale:
            merged.workload_scale = self._max_workload_scale(merged.workload_scale, contract.workload_scale)
        if contract.batch_size_hint is not None and contract.batch_size_hint > 0:
            merged.batch_size_hint = max(merged.batch_size_hint, contract.batch_size_hint)

        for field_name in (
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
        ):
            if getattr(contract, field_name) is True:
                setattr(merged, field_name, True)

        if contract.pure_llm_path_allowed is False:
            merged.pure_llm_path_allowed = False
        if contract.small_model_direct_answer_allowed is False:
            merged.small_model_direct_answer_allowed = False
        if contract.safe_direct_model_profile:
            merged.safe_direct_model_profile = self._max_model_profile(
                merged.safe_direct_model_profile,
                contract.safe_direct_model_profile,
            )

        merged.recommended_build_strategies = self._merge_sequence(
            contract.recommended_build_strategies,
            merged.recommended_build_strategies,
        )
        merged.forbidden_build_strategies = self._merge_sequence(
            merged.forbidden_build_strategies,
            contract.forbidden_build_strategies,
        )
        merged.intent_markers = self._merge_sequence(merged.intent_markers, contract.intent_markers)
        merged.warnings = self._merge_sequence(merged.warnings, contract.warnings)
        contract_reasoning: list[str] = []
        if contract.summary:
            contract_reasoning.append(f"OpenClaw contract summary: {contract.summary}")
        if contract.confidence > 0:
            contract_reasoning.append(f"OpenClaw contract confidence={contract.confidence:.2f}")
        merged.reasoning = self._merge_sequence(contract_reasoning, contract.reasoning, merged.reasoning)

        if any(
            (
                merged.requires_chunking,
                merged.requires_retrieval,
                merged.requires_iteration,
                merged.requires_verification,
                merged.requires_side_effect_execution,
                merged.requires_grounding,
            )
        ):
            merged.pure_llm_path_allowed = False

        if (
            not merged.pure_llm_path_allowed
            or merged.requires_chunking
            or (merged.requires_retrieval and merged.estimated_source_tokens > 4000)
            or merged.workload_scale not in {WORKLOAD_SCALE_TINY, WORKLOAD_SCALE_SMALL}
        ):
            merged.small_model_direct_answer_allowed = False

        merged.strategy_signature = self._strategy_signature(
            objective_type=merged.objective_type,
            risk_level=merged.risk_level,
            workload_scale=merged.workload_scale,
            requires_chunking=merged.requires_chunking,
            requires_retrieval=merged.requires_retrieval,
            requires_iteration=merged.requires_iteration,
            requires_external_service=merged.requires_external_service,
            requires_tooling=merged.requires_tooling,
            requires_grounding=merged.requires_grounding,
            requires_verification=merged.requires_verification,
            requires_structured_output=merged.requires_structured_output,
            requires_side_effect_execution=merged.requires_side_effect_execution,
            runtime_input_kinds=merged.runtime_input_kinds,
            requires_multimodal_preprocessing=merged.requires_multimodal_preprocessing,
        )
        return merged

    def _estimate_source_tokens(
        self,
        *,
        request: ExpertTaskRequest,
        exploration_memory: ExplorationMemory | None,
        normalized_task: str,
    ) -> int:
        if request.sample_path:
            sample_path = Path(request.sample_path)
            if sample_path.exists() and sample_path.is_file():
                try:
                    file_size = sample_path.stat().st_size
                    if file_size > 2_000_000:
                        return max(15000, math.ceil(file_size / 3.2))
                    text = sample_path.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    return 12000
                return max(1, self._estimate_tokens(text))

        if request.document_text:
            return max(1, self._estimate_tokens(request.document_text))

        if request.dataset_id:
            if self._contains_any(normalized_task, self.LONG_TEXT_MARKERS):
                return 60000
            if self._contains_any(normalized_task, self.ITERATION_MARKERS):
                return 18000
            return 9000

        if exploration_memory is not None and exploration_memory.datasets:
            if self._contains_any(normalized_task, self.RETRIEVAL_MARKERS):
                return 9000
        return 0

    def _batch_size_hint(self, normalized_task: str) -> int:
        if any(
            marker in normalized_task
            for marker in (
                "hundreds of thousands of tokens",
                "tens of thousands of tokens",
                "几万token",
                "几十万token",
                "batch",
                "批量文档",
            )
        ):
            return 8
        if self._contains_any(normalized_task, self.ITERATION_MARKERS):
            return 4
        return 1

    def _estimate_tokens(self, text: str) -> int:
        cjk_count = len(self.CJK_RE.findall(text))
        ascii_tokens = self.ASCII_TOKEN_RE.findall(text)
        ascii_chars = sum(len(token) for token in ascii_tokens)
        remaining = max(0, len(text) - cjk_count - ascii_chars)
        estimate = (cjk_count / 1.7) + (ascii_chars / 4.0) + (remaining / 2.0)
        return max(1, math.ceil(estimate))

    @staticmethod
    def _workload_scale(total_tokens: int) -> str:
        if total_tokens <= 800:
            return WORKLOAD_SCALE_TINY
        if total_tokens <= 4000:
            return WORKLOAD_SCALE_SMALL
        if total_tokens <= 12000:
            return WORKLOAD_SCALE_MEDIUM
        if total_tokens <= 60000:
            return WORKLOAD_SCALE_LARGE
        return WORKLOAD_SCALE_HUGE

    @staticmethod
    def _safe_direct_model_profile(direct_prompt_tokens: int) -> str:
        if direct_prompt_tokens <= 3500:
            return MODEL_PROFILE_SMALL_TEXT
        if direct_prompt_tokens <= 12000:
            return MODEL_PROFILE_BALANCED_TEXT
        return MODEL_PROFILE_DEFAULT

    @staticmethod
    def _recommended_build_strategies(
        *,
        requires_retrieval: bool,
        requires_chunking: bool,
        requires_iteration: bool,
        requires_external_service: bool,
        requires_tooling: bool,
        requires_grounding: bool,
        requires_verification: bool,
        requires_structured_output: bool,
        requires_side_effect_execution: bool,
        requires_multimodal_preprocessing: bool,
    ) -> list[str]:
        items: list[str] = []
        if requires_multimodal_preprocessing and (requires_tooling or requires_external_service):
            items.extend(["complex", "tool", "http-service"])
        elif requires_side_effect_execution and (requires_grounding or requires_verification):
            items.extend(["complex", "advanced-suite"])
        elif requires_verification and requires_iteration:
            items.extend(["advanced-suite", "complex"])
        elif requires_retrieval and requires_iteration:
            items.extend(["advanced-suite", "knowledge-api"])
        elif requires_retrieval and (requires_external_service or requires_tooling):
            items.extend(["complex", "knowledge-api"])
        elif requires_verification and requires_grounding:
            items.extend(["complex", "knowledge-api"])
        elif requires_retrieval:
            items.extend(["knowledge-api", "knowledge-native"])
        elif requires_side_effect_execution and requires_external_service:
            items.extend(["http-service", "complex"])
        elif requires_side_effect_execution and requires_tooling:
            items.extend(["tool", "complex"])
        elif requires_external_service and requires_tooling:
            items.extend(["complex", "tool"])
        elif requires_external_service:
            items.append("http-service")
        elif requires_tooling:
            items.append("tool")
        elif requires_chunking and not requires_retrieval:
            items.extend(["long-text-analysis", "advanced-suite"])
        elif requires_structured_output:
            items.extend(["knowledge-api", "minimal"])
        else:
            items.append("minimal")
        if requires_chunking:
            for strategy in ("long-text-analysis", "advanced-suite", "knowledge-api"):
                if strategy not in items:
                    items.append(strategy)
        return items

    @staticmethod
    def _forbidden_build_strategies(
        *,
        requires_chunking: bool,
        requires_retrieval: bool,
        requires_iteration: bool,
        requires_external_service: bool,
        requires_tooling: bool,
        requires_verification: bool,
        requires_side_effect_execution: bool,
        requires_multimodal_preprocessing: bool,
    ) -> list[str]:
        items: list[str] = []
        if requires_chunking or requires_retrieval or requires_verification:
            items.append("minimal")
        if requires_multimodal_preprocessing:
            items.append("minimal")
        if requires_iteration:
            items.extend(["minimal", "http-service", "tool"])
        if requires_external_service and requires_retrieval:
            items.append("minimal")
        if requires_tooling and requires_retrieval:
            items.append("minimal")
        if requires_side_effect_execution:
            items.append("minimal")
        result: list[str] = []
        for item in items:
            if item not in result:
                result.append(item)
        return result

    @staticmethod
    def _intent_markers(
        *,
        requires_retrieval: bool,
        requires_chunking: bool,
        requires_iteration: bool,
        requires_external_service: bool,
        requires_tooling: bool,
        requires_verification: bool,
        requires_structured_output: bool,
        requires_side_effect_execution: bool,
        requires_multimodal_preprocessing: bool,
    ) -> list[str]:
        items: list[str] = []
        if requires_retrieval:
            items.append("knowledge-grounded")
        if requires_chunking:
            items.append("long-context")
        if requires_iteration:
            items.append("batch-processing")
        if requires_external_service:
            items.append("service-orchestration")
        if requires_tooling:
            items.append("tool-orchestration")
        if requires_verification:
            items.append("verification")
        if requires_structured_output:
            items.append("structured-output")
        if requires_side_effect_execution:
            items.append("actuation")
        if requires_multimodal_preprocessing:
            items.append("multimodal-preprocess")
        return items

    @staticmethod
    def _warnings(
        *,
        pure_llm_path_allowed: bool,
        small_model_direct_answer_allowed: bool,
        direct_prompt_tokens: int,
        requires_chunking: bool,
        requires_retrieval: bool,
        knowledge_source_attached: bool,
        requires_verification: bool,
        requires_structured_output: bool,
        requires_side_effect_execution: bool,
        runtime_input_kinds: list[str],
        requires_multimodal_preprocessing: bool,
    ) -> list[str]:
        items: list[str] = []
        if not pure_llm_path_allowed:
            items.append("任务目标与纯 LLM 单轮直答不匹配，需要工作流能力约束。")
        if not small_model_direct_answer_allowed:
            items.append(f"直接输入规模约 {direct_prompt_tokens} tokens，不应直接交给 small_text 档位模型处理。")
        if requires_chunking:
            items.append("任务已经触发分块约束，必须先切分再归纳。")
        if requires_retrieval:
            items.append("任务需要检索式证据链，不能只靠一次性提示词回答。")
        if requires_retrieval and not knowledge_source_attached:
            items.append("任务需要知识源，但当前请求未附带 sample_path 或 dataset_id。")
        if requires_verification:
            items.append("任务带有核验/审计属性，不能只输出结论，必须有校验步骤。")
        if requires_structured_output:
            items.append("任务带有抽取/结构化约束，输出必须可解析或可复核。")
        if requires_side_effect_execution:
            items.append("任务包含执行型目标，必须有真实工具或服务调用链路。")
        if runtime_input_kinds:
            items.append("运行时输入包含 " + ",".join(runtime_input_kinds) + "。")
        if requires_multimodal_preprocessing:
            items.append("多模态输入需要前处理，不能直接按纯文本问答处理。")
        return items

    @staticmethod
    def _reasoning(
        *,
        objective_type: str,
        risk_level: str,
        request_tokens: int,
        source_tokens: int,
        batch_size_hint: int,
        requires_retrieval: bool,
        requires_chunking: bool,
        requires_iteration: bool,
        requires_verification: bool,
        requires_structured_output: bool,
        requires_side_effect_execution: bool,
        runtime_input_kinds: list[str],
        requires_multimodal_preprocessing: bool,
    ) -> list[str]:
        items = [
            f"任务目标类型={objective_type}。",
            f"风险等级={risk_level}。",
            f"请求文本估算 {request_tokens} tokens。",
            f"源数据估算 {source_tokens} tokens。",
        ]
        if batch_size_hint > 1:
            items.append(f"检测到批量/遍历信号，批处理规模提示={batch_size_hint}。")
        if requires_retrieval:
            items.append("命中了知识/证据信号，应该走检索式工作流。")
        if requires_chunking:
            items.append("命中了长文本/超长上下文信号，必须先分块。")
        if requires_iteration:
            items.append("命中了批处理或逐段处理信号，应优先考虑 iteration/loop。")
        if requires_verification:
            items.append("任务包含核验/审计信号，应补充验证或复核链路。")
        if requires_structured_output:
            items.append("任务包含抽取/结构化信号，应优先选择可控输出链路。")
        if requires_side_effect_execution:
            items.append("任务包含执行信号，应优先选择可调用工具或服务的链路。")
        if runtime_input_kinds:
            items.append("检测到运行时输入类型=" + ",".join(runtime_input_kinds) + "。")
        if requires_multimodal_preprocessing:
            items.append("检测到多模态前处理需求，应先做 OCR/ASR/文档解析。")
        return items

    @staticmethod
    def _strategy_signature(
        *,
        objective_type: str,
        risk_level: str,
        workload_scale: str,
        requires_chunking: bool,
        requires_retrieval: bool,
        requires_iteration: bool,
        requires_external_service: bool,
        requires_tooling: bool,
        requires_grounding: bool,
        requires_verification: bool,
        requires_structured_output: bool,
        requires_side_effect_execution: bool,
        runtime_input_kinds: list[str],
        requires_multimodal_preprocessing: bool,
    ) -> str:
        parts = [f"objective={objective_type}", f"risk={risk_level}", f"scale={workload_scale}"]
        flags = {
            "chunking": requires_chunking,
            "retrieval": requires_retrieval,
            "iteration": requires_iteration,
            "external": requires_external_service,
            "tool": requires_tooling,
            "grounding": requires_grounding,
            "verification": requires_verification,
            "structured": requires_structured_output,
            "actuation": requires_side_effect_execution,
            "multimodal": requires_multimodal_preprocessing,
        }
        parts.extend(f"{key}={int(value)}" for key, value in flags.items())
        if runtime_input_kinds:
            parts.append("inputs=" + ",".join(sorted(runtime_input_kinds)))
        return "|".join(parts)

    @staticmethod
    def _contains_any(text: str, markers: tuple[str, ...]) -> bool:
        lowered = text.lower()
        return any(marker.lower() in lowered for marker in markers)

    @classmethod
    def _negates_retrieval_request(cls, text: str) -> bool:
        lowered = text.lower()
        return any(re.search(pattern, lowered, re.IGNORECASE) for pattern in cls.RETRIEVAL_NEGATION_PATTERNS)

    @staticmethod
    def _looks_like_long_token_request(text: str) -> bool:
        lowered = text.lower()
        if "token" not in lowered:
            return False
        return True

    def _objective_type(
        self,
        *,
        normalized_task: str,
        requires_structured_output: bool,
        requires_verification: bool,
        requires_side_effect_execution: bool,
        requires_grounding: bool,
    ) -> str:
        if requires_side_effect_execution:
            return "actuation"
        if requires_verification:
            return "verification"
        if requires_structured_output:
            return "extraction"
        if requires_grounding:
            return "grounded_analysis"
        if self._contains_any(normalized_task, self.GENERATION_MARKERS):
            return "generation"
        return "general"

    @staticmethod
    def _risk_level(
        *,
        requires_chunking: bool,
        requires_iteration: bool,
        requires_verification: bool,
        requires_side_effect_execution: bool,
        requires_grounding: bool,
        requires_structured_output: bool,
    ) -> str:
        if requires_side_effect_execution or requires_verification:
            return "high"
        if requires_chunking or requires_iteration or requires_grounding or requires_structured_output:
            return "medium"
        return "low"

    @staticmethod
    def _max_risk_level(base: str, candidate: str) -> str:
        order = {
            RISK_LEVEL_LOW: 0,
            RISK_LEVEL_MEDIUM: 1,
            RISK_LEVEL_HIGH: 2,
        }
        return candidate if order.get(candidate, -1) > order.get(base, -1) else base

    @staticmethod
    def _max_workload_scale(base: str, candidate: str) -> str:
        order = {
            WORKLOAD_SCALE_TINY: 0,
            WORKLOAD_SCALE_SMALL: 1,
            WORKLOAD_SCALE_MEDIUM: 2,
            WORKLOAD_SCALE_LARGE: 3,
            WORKLOAD_SCALE_HUGE: 4,
        }
        return candidate if order.get(candidate, -1) > order.get(base, -1) else base

    @staticmethod
    def _max_model_profile(base: str, candidate: str) -> str:
        order = {
            MODEL_PROFILE_SMALL_TEXT: 0,
            MODEL_PROFILE_BALANCED_TEXT: 1,
            MODEL_PROFILE_DEFAULT: 2,
        }
        return candidate if order.get(candidate, -1) > order.get(base, -1) else base

    @staticmethod
    def _merge_objective_type(*, base: str, contract: str) -> str:
        specificity = {
            "general": 0,
            "generation": 1,
            "grounded_analysis": 2,
            "extraction": 3,
            "verification": 4,
            "actuation": 5,
        }
        return contract if specificity.get(contract, -1) > specificity.get(base, -1) else base

    @staticmethod
    def _merge_sequence(*sequences: list[str]) -> list[str]:
        merged: list[str] = []
        for sequence in sequences:
            for item in sequence:
                normalized = str(item).strip()
                if normalized and normalized not in merged:
                    merged.append(normalized)
        return merged
