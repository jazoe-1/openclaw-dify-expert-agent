from __future__ import annotations

from openclaw_dify_expert_agent.domain.feasibility import TaskFeasibilityProfile, WeakExecutionContract


class WeakExecutionContractService:
    def build(
        self,
        *,
        request,
        profile: TaskFeasibilityProfile,
        capability_surface,
    ) -> WeakExecutionContract:
        objective_requirements: list[str] = []
        runtime_constraints: list[str] = []
        reuse_requirements: list[str] = [
            "仅复用与当前执行契约兼容且近期质量门禁通过的已发布工作流。",
        ]
        evaluation_focus: list[str] = ["优先优化最终结果质量，而不是工作流复杂度。"]

        if str(getattr(request, "preferred_language", "")).lower().startswith("zh"):
            objective_requirements.append("默认产出面向中文用户，优先使用简体中文。")
        if profile.requires_grounding:
            objective_requirements.append("输出必须给出可追溯证据或知识来源。")
            evaluation_focus.append("检查 grounding evidence 是否真实暴露。")
        if profile.requires_verification:
            objective_requirements.append("输出必须包含核验、审校或一致性检查结果。")
            evaluation_focus.append("检查 verification trace 与 failure attribution。")
        if profile.requires_structured_output:
            objective_requirements.append("输出应尽量保持稳定结构，方便后续复用或调用。")
            evaluation_focus.append("检查 structured output contract。")
        if profile.requires_side_effect_execution:
            objective_requirements.append("必须暴露真实执行回执，不能只给解释。")
            evaluation_focus.append("检查 side-effect receipts。")
        if profile.requires_chunking:
            runtime_constraints.append("长文本或大输入必须拆解，禁止整份直接塞给小模型。")
            evaluation_focus.append("检查 chunking/aggregation 后是否仍覆盖关键结论。")
        if profile.requires_iteration:
            runtime_constraints.append("批量或逐段任务应使用 iteration/loop 类能力。")
        if profile.requires_multimodal_preprocessing:
            runtime_constraints.append("多模态输入先做 OCR/ASR/文档解析等前处理，再进入 LLM 汇总。")
        if profile.runtime_input_kinds:
            runtime_constraints.append("运行时输入类型=" + ",".join(profile.runtime_input_kinds))
        if profile.requires_external_service:
            runtime_constraints.append("如果依赖外部系统，必须预留服务调用或 HTTP 节点。")
        if profile.requires_tooling:
            runtime_constraints.append("如果依赖工具，优先利用当前 Dify 工作区已存在的工具能力。")

        supported_file_kinds = sorted(set(getattr(capability_surface, "supported_file_kinds", []) or []))
        preferred_tool_kinds = sorted(
            {
                item.kind
                for item in getattr(capability_surface, "tool_capabilities", []) or []
                if item.custom or item.third_party
            }
        )

        summary_parts = [
            "目标要求=" + ("；".join(objective_requirements) if objective_requirements else "保持任务对齐"),
            "运行约束=" + ("；".join(runtime_constraints) if runtime_constraints else "按可行性画像灵活规划"),
            "复用约束=" + "；".join(reuse_requirements),
            "评估重点=" + "；".join(evaluation_focus[:4]),
        ]

        return WeakExecutionContract(
            objective_requirements=objective_requirements,
            runtime_constraints=runtime_constraints,
            reuse_requirements=reuse_requirements,
            evaluation_focus=evaluation_focus,
            supported_file_kinds=supported_file_kinds,
            preferred_tool_kinds=preferred_tool_kinds,
            summary=" | ".join(summary_parts),
        )
