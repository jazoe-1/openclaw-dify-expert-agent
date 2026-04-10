from __future__ import annotations

import re

from openclaw_dify_expert_agent.domain.expert import ExpertTaskRequest
from openclaw_dify_expert_agent.domain.feasibility import TaskFeasibilityProfile
from openclaw_dify_expert_agent.domain.runtime_inputs import FILE_KIND_CODE
from openclaw_dify_expert_agent.domain.task_execution import TaskExecutionPlan, TaskExecutionStage


class TaskExecutionPlannerService:
    KNOWLEDGE_MARKERS: tuple[str, ...] = (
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
        r"(?:do not|don't|avoid|not a|without).{0,24}(?:knowledge|retrieval|dataset|rag)",
    )
    DOCUMENT_MARKERS: tuple[str, ...] = (
        "document",
        "documents",
        "file",
        "files",
        "attachment",
        "attachments",
        "upload",
        "uploaded",
        "markdown",
        "report",
        "readme",
        "文档",
        "文件",
        "附件",
        "上传",
        "材料",
        "正文",
        "长文",
    )
    HTTP_MARKERS: tuple[str, ...] = (
        "http",
        "api",
        "endpoint",
        "probe",
        "status code",
        "service health",
        "接口",
        "探针",
        "状态码",
        "服务状态",
        "连通性",
    )
    TOOL_MARKERS: tuple[str, ...] = (
        "tool",
        "mcp",
        "builtin",
        "time tool",
        "调用工具",
        "工具",
        "时间工具",
        "插件",
    )
    VERIFICATION_MARKERS: tuple[str, ...] = (
        "verify",
        "verification",
        "validate",
        "validation",
        "audit",
        "check",
        "review",
        "test",
        "验证",
        "校验",
        "审计",
        "检查",
        "复测",
        "回归",
        "压测",
        "测试",
    )
    WORKFLOW_MUTATION_MARKERS: tuple[str, ...] = (
        "workflow upgrade",
        "upgrade workflow",
        "modify workflow",
        "extend workflow",
        "patch workflow",
        "refactor workflow",
        "升级工作流",
        "修改工作流",
        "扩展工作流",
        "重构工作流",
        "优化工作流",
        "改造工作流",
    )
    CODE_ANALYSIS_MARKERS: tuple[str, ...] = (
        "repo",
        "repository",
        "codebase",
        "source code",
        "refactor",
        "bug",
        "patch",
        "test plan",
        "代码",
        "代码库",
        "源码",
        "缺陷",
        "补丁",
        "重构",
        "测试方案",
    )

    def plan(
        self,
        *,
        request: ExpertTaskRequest,
        feasibility_profile: TaskFeasibilityProfile | None = None,
    ) -> TaskExecutionPlan:
        profile = feasibility_profile or TaskFeasibilityProfile()
        text = self._normalized_text(request)
        stages: list[TaskExecutionStage] = []
        reasoning: list[str] = []
        parallel_stage_groups: list[list[str]] = []
        risks: list[str] = []

        has_document_source = request.has_document_source() or self._contains_any(text, self.DOCUMENT_MARKERS)
        has_knowledge_source = self._has_knowledge_source_request(request=request, text=text)
        has_http_work = bool(request.service_url_template) or profile.requires_external_service or self._contains_any(
            text,
            self.HTTP_MARKERS,
        )
        has_tool_work = bool(request.provider_id and request.tool_name) or profile.requires_tooling or self._contains_any(
            text,
            self.TOOL_MARKERS,
        )
        wants_verification = (
            profile.requires_verification
            or profile.requires_structured_output
            or self._contains_any(text, self.VERIFICATION_MARKERS)
        )
        wants_workflow_mutation = bool(request.reference_app_id) or self._contains_any(text, self.WORKFLOW_MUTATION_MARKERS)
        wants_code_analysis = (
            FILE_KIND_CODE in request.runtime_file_kinds()
            or self._contains_any(text, self.CODE_ANALYSIS_MARKERS)
        )

        if wants_workflow_mutation:
            stages.append(
                TaskExecutionStage(
                    stage_id="inspect_reference_workflow",
                    title="Inspect Reference Workflow",
                    objective="Read the current workflow/app context before planning any upgrade or mutation boundary.",
                    stage_type="inspection",
                    required_capabilities=["llm-review"],
                    depends_on=[],
                    notes=["Prefer bounded upgrades over unscoped in-place edits."],
                )
            )
            reasoning.append("任务包含工作流升级/修改意图，先检查现有工作流边界。")
            risks.append("现有工作流变更若没有边界约束，容易破坏已发布资产的复用稳定性。")

        if wants_code_analysis and has_document_source:
            stages.append(
                TaskExecutionStage(
                    stage_id="inspect_supplied_implementation",
                    title="Inspect Supplied Implementation",
                    objective="Review the supplied code or implementation excerpt and extract concrete defects, change points, and test hooks.",
                    stage_type="analysis",
                    required_capabilities=["iteration", "llm"],
                    preferred_blueprint_ids=["long-text-analysis-zh"],
                    depends_on=[],
                )
            )
            reasoning.append("任务包含代码/实现层分析，需要先从提供的材料里抽取实现事实。")

        if has_document_source and not any(stage.stage_id == "inspect_supplied_implementation" for stage in stages):
            stages.append(
                TaskExecutionStage(
                    stage_id="ground_document_evidence",
                    title="Ground Document Evidence",
                    objective="Extract the constraints, anchors, and delivery contract directly from the supplied document source.",
                    stage_type="grounding",
                    required_capabilities=["iteration", "llm"],
                    preferred_blueprint_ids=["document-grounded-plan-zh", "long-text-analysis-zh"],
                    depends_on=[],
                )
            )
            reasoning.append("任务依赖附件/文档材料，先做文档落地分析而不是直接回答。")

        if has_knowledge_source:
            stages.append(
                TaskExecutionStage(
                    stage_id="ground_knowledge_evidence",
                    title="Ground Knowledge Evidence",
                    objective="Retrieve the required facts from the bound knowledge source and preserve evidence markers for downstream synthesis.",
                    stage_type="grounding",
                    required_capabilities=["knowledge-base"],
                    preferred_blueprint_ids=["knowledge-native-zh", "knowledge-api-zh"],
                    depends_on=[],
                )
            )
            reasoning.append("任务明确依赖知识源，必须先完成 grounded retrieval。")

        if has_http_work:
            stages.append(
                TaskExecutionStage(
                    stage_id="execute_http_checks",
                    title="Execute HTTP Checks",
                    objective="Call or probe the required HTTP/API surface and expose runtime receipts or failure reasons.",
                    stage_type="execution",
                    required_capabilities=["http-service"],
                    preferred_blueprint_ids=["http-service-probe", "complex-capability-zh"],
                    depends_on=[],
                )
            )
            reasoning.append("任务包含 HTTP/API 或服务连通性要求，需要独立执行检查。")

        if has_tool_work:
            stages.append(
                TaskExecutionStage(
                    stage_id="execute_tool_steps",
                    title="Execute Tool Steps",
                    objective="Run the required tool or MCP action and preserve structured receipts for downstream reasoning.",
                    stage_type="execution",
                    required_capabilities=["tool"],
                    preferred_blueprint_ids=["tool-execution", "complex-capability-zh"],
                    depends_on=[],
                )
            )
            reasoning.append("任务包含显式工具动作，不能退化成纯文本推测。")

        evidence_stage_ids = [
            stage.stage_id
            for stage in stages
            if stage.stage_id
            in {
                "inspect_reference_workflow",
                "inspect_supplied_implementation",
                "ground_document_evidence",
                "ground_knowledge_evidence",
                "execute_http_checks",
                "execute_tool_steps",
            }
        ]
        preferred_solution_blueprints = self._solution_blueprints(
            has_document_source=has_document_source,
            has_knowledge_source=has_knowledge_source,
            has_http_work=has_http_work,
            has_tool_work=has_tool_work,
            wants_code_analysis=wants_code_analysis,
        )
        stages.append(
            TaskExecutionStage(
                stage_id="synthesize_solution",
                title="Synthesize Solution",
                objective="Combine the gathered evidence into the user-facing solution, plan, answer, or implementation recommendation.",
                stage_type="synthesis",
                required_capabilities=self._solution_capabilities(
                    has_knowledge_source=has_knowledge_source,
                    has_http_work=has_http_work,
                    has_tool_work=has_tool_work,
                    needs_review=wants_verification,
                ),
                preferred_blueprint_ids=preferred_solution_blueprints,
                depends_on=evidence_stage_ids,
            )
        )

        if wants_verification:
            stages.append(
                TaskExecutionStage(
                    stage_id="verify_solution",
                    title="Verify Solution",
                    objective="Check coverage against the requested output contract, evidence completeness, and execution receipts before final delivery.",
                    stage_type="verification",
                    required_capabilities=["llm-review"],
                    preferred_blueprint_ids=["complex-capability-zh", "advanced-node-suite-zh"],
                    depends_on=["synthesize_solution"],
                )
            )
            reasoning.append("任务包含显式验收/结构/验证要求，需要独立复核阶段。")

        deliver_depends_on = ["verify_solution"] if any(stage.stage_id == "verify_solution" for stage in stages) else [
            "synthesize_solution"
        ]
        stages.append(
            TaskExecutionStage(
                stage_id="deliver_result",
                title="Deliver Result",
                objective="Package the final answer in the requested language and structure for direct user consumption or downstream reuse.",
                stage_type="delivery",
                required_capabilities=["llm"],
                preferred_blueprint_ids=preferred_solution_blueprints,
                depends_on=deliver_depends_on,
            )
        )

        parallel_candidates = [stage_id for stage_id in ("ground_knowledge_evidence", "execute_http_checks", "execute_tool_steps") if any(stage.stage_id == stage_id for stage in stages)]
        if len(parallel_candidates) >= 2:
            parallel_stage_groups.append(parallel_candidates)
            reasoning.append("知识检索、HTTP 检查与工具执行可并行收集证据，再汇总到统一综合阶段。")

        primary_stage_id = "synthesize_solution"
        execution_mode = "multi_stage" if self._is_multi_stage(stages=stages) else "single_stage"
        if execution_mode == "multi_stage":
            risks.append("当前系统主执行链仍以单蓝图构建为主，多阶段计划需要逐步过渡到阶段级编排执行。")

        summary = self._summary(
            execution_mode=execution_mode,
            primary_stage_id=primary_stage_id,
            stage_count=len(stages),
        )
        return TaskExecutionPlan(
            summary=summary,
            execution_mode=execution_mode,
            primary_stage_id=primary_stage_id,
            stages=stages,
            reasoning=reasoning,
            parallel_stage_groups=parallel_stage_groups,
            risks=risks,
        )

    @staticmethod
    def _normalized_text(request: ExpertTaskRequest) -> str:
        return "\n".join(
            item.strip().lower()
            for item in (request.task, request.validation_query, request.description)
            if isinstance(item, str) and item.strip()
        )

    @staticmethod
    def _contains_any(text: str, markers: tuple[str, ...]) -> bool:
        return any(marker in text for marker in markers)

    def _has_knowledge_source_request(self, *, request: ExpertTaskRequest, text: str) -> bool:
        if request.dataset_id or request.sample_path:
            return True
        if any(re.search(pattern, text, re.IGNORECASE) for pattern in self.KNOWLEDGE_NEGATION_PATTERNS):
            return False
        return self._contains_any(text, self.KNOWLEDGE_MARKERS)

    @staticmethod
    def _solution_capabilities(
        *,
        has_knowledge_source: bool,
        has_http_work: bool,
        has_tool_work: bool,
        needs_review: bool,
    ) -> list[str]:
        capabilities = ["llm"]
        if has_knowledge_source:
            capabilities.append("knowledge-base")
        if has_http_work:
            capabilities.append("http-service")
        if has_tool_work:
            capabilities.append("tool")
        if needs_review:
            capabilities.append("llm-review")
        deduped: list[str] = []
        for capability in capabilities:
            if capability not in deduped:
                deduped.append(capability)
        return deduped

    @staticmethod
    def _solution_blueprints(
        *,
        has_document_source: bool,
        has_knowledge_source: bool,
        has_http_work: bool,
        has_tool_work: bool,
        wants_code_analysis: bool,
    ) -> list[str]:
        if wants_code_analysis and has_document_source:
            items = ["long-text-analysis-zh", "document-grounded-plan-zh"]
            if has_http_work or has_tool_work or has_knowledge_source:
                items.extend(["complex-capability-zh", "advanced-node-suite-zh", "knowledge-api-zh"])
            return TaskExecutionPlannerService._dedupe(items)
        if has_document_source:
            items = ["document-grounded-plan-zh", "long-text-analysis-zh"]
            if has_knowledge_source:
                items.extend(["complex-capability-zh", "knowledge-api-zh"])
            elif has_http_work or has_tool_work:
                items.extend(["complex-capability-zh", "http-service-probe", "tool-execution"])
            return TaskExecutionPlannerService._dedupe(items)
        if has_knowledge_source and (has_http_work or has_tool_work):
            return ["complex-capability-zh", "advanced-node-suite-zh", "knowledge-api-zh"]
        if has_knowledge_source:
            return ["knowledge-native-zh", "knowledge-api-zh"]
        if has_http_work and has_tool_work:
            return ["complex-capability-zh", "tool-execution", "http-service-probe"]
        if has_http_work:
            return ["http-service-probe", "complex-capability-zh"]
        if has_tool_work:
            return ["tool-execution", "complex-capability-zh"]
        return ["minimal-chat-zh"]

    @staticmethod
    def _dedupe(items: list[str]) -> list[str]:
        deduped: list[str] = []
        seen: set[str] = set()
        for item in items:
            normalized = item.strip()
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            deduped.append(normalized)
        return deduped

    @staticmethod
    def _is_multi_stage(*, stages: list[TaskExecutionStage]) -> bool:
        material_stage_count = sum(
            1
            for stage in stages
            if stage.stage_id not in {"synthesize_solution", "deliver_result"}
        )
        execution_stage_count = sum(1 for stage in stages if stage.stage_type == "execution")
        return material_stage_count >= 2 or execution_stage_count >= 2 or (
            material_stage_count >= 1 and len(stages) >= 3
        )

    @staticmethod
    def _summary(*, execution_mode: str, primary_stage_id: str | None, stage_count: int) -> str:
        if execution_mode == "multi_stage":
            return (
                f"该任务更适合拆成 {stage_count} 个阶段处理，"
                f"主阶段是 {primary_stage_id or 'synthesize_solution'}，不应仅靠单轮提示词硬拼。"
            )
        return (
            f"该任务可在单主阶段内完成，主阶段是 {primary_stage_id or 'synthesize_solution'}，"
            "但仍保留显式交付与复核边界。"
        )
