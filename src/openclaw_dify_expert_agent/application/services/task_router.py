from __future__ import annotations

from openclaw_dify_expert_agent.domain.expert import (
    CapabilityBlueprint,
    ExpertTaskRequest,
    ExplorationMemory,
    TaskRouteDecision,
    WorkflowArtifactRecord,
    TASK_ROUTE_BUILD_BLUEPRINT,
    TASK_ROUTE_MISSING_INPUTS,
    TASK_ROUTE_NO_MATCH,
    TASK_ROUTE_REUSE_PUBLISHED,
    MODEL_PROFILE_SMALL_TEXT,
)


class TaskRouterService:
    CAPABILITY_KEYWORDS: dict[str, tuple[str, ...]] = {
        "knowledge-base": ("知识库", "知识", "文档", "资料", "检索", "dataset", "rag"),
        "http-service": ("http", "api", "接口", "服务", "请求", "probe", "回显"),
        "builtin-tool": ("工具", "时间", "tool", "current time", "builtin"),
        "tool": ("工具", "tool", "mcp", "插件"),
        "iteration": ("迭代", "iteration", "遍历"),
        "loop": ("循环", "loop"),
        "llm-review": ("审校", "review", "检查", "校验"),
        "llm": ("回答", "生成", "问答", "assistant", "总结"),
    }

    def route(
        self,
        *,
        request: ExpertTaskRequest,
        blueprints: list[CapabilityBlueprint],
        workflow_artifacts: list[WorkflowArtifactRecord],
        exploration_memory: ExplorationMemory | None,
    ) -> TaskRouteDecision:
        text = self._normalized_text(request)
        requested_profile = request.model_profile.strip() or MODEL_PROFILE_SMALL_TEXT
        blueprint = self._best_blueprint(text=text, blueprints=blueprints, request=request, memory=exploration_memory)
        blueprint = self._apply_knowledge_mode_preference(
            blueprint=blueprint,
            blueprints=blueprints,
            workflow_mode=request.workflow_mode,
        )
        reusable = self._best_reusable_artifact(text=text, artifacts=workflow_artifacts)

        if request.prefer_reuse and reusable is not None and reusable.published:
            reuse_score = self._artifact_score(text=text, artifact=reusable)
            blueprint_score = 0.0 if blueprint is None else self._blueprint_score(
                text=text,
                blueprint=blueprint,
                request=request,
                memory=exploration_memory,
            )
            if reuse_score >= blueprint_score and reuse_score > 0:
                return TaskRouteDecision(
                    action=TASK_ROUTE_REUSE_PUBLISHED,
                    reason=f"优先复用已发布工作流 {reusable.app_name}，匹配分数更高。",
                    artifact_record_id=reusable.record_id,
                    required_capabilities=reusable.capabilities,
                    recommended_model_profile=reusable.recommended_model_profile or requested_profile,
                    confidence=reuse_score,
                )

        if blueprint is None:
            return TaskRouteDecision(
                action=TASK_ROUTE_NO_MATCH,
                reason="没有找到足够匹配的蓝图，也没有可直接复用的已发布工作流。",
                confidence=0.0,
            )

        missing_inputs = self._missing_inputs(blueprint=blueprint, request=request)
        score = self._blueprint_score(text=text, blueprint=blueprint, request=request, memory=exploration_memory)
        if missing_inputs:
            return TaskRouteDecision(
                action=TASK_ROUTE_MISSING_INPUTS,
                reason=f"蓝图 {blueprint.title} 匹配成功，但缺少执行输入。",
                blueprint_id=blueprint.blueprint_id,
                missing_inputs=missing_inputs,
                required_capabilities=blueprint.required_capabilities,
                recommended_model_profile=requested_profile,
                confidence=score,
            )

        return TaskRouteDecision(
            action=TASK_ROUTE_BUILD_BLUEPRINT,
            reason=f"选择蓝图 {blueprint.title} 进行构建或更新。",
            blueprint_id=blueprint.blueprint_id,
            required_capabilities=blueprint.required_capabilities,
            recommended_model_profile=requested_profile,
            confidence=score,
        )

    def _best_blueprint(
        self,
        *,
        text: str,
        blueprints: list[CapabilityBlueprint],
        request: ExpertTaskRequest,
        memory: ExplorationMemory | None,
    ) -> CapabilityBlueprint | None:
        scored = sorted(
            blueprints,
            key=lambda item: self._blueprint_score(text=text, blueprint=item, request=request, memory=memory),
            reverse=True,
        )
        if not scored:
            return None
        best = scored[0]
        if self._blueprint_score(text=text, blueprint=best, request=request, memory=memory) <= 0:
            return next((item for item in blueprints if item.build_strategy == "minimal"), None)
        return best

    def _best_reusable_artifact(
        self,
        *,
        text: str,
        artifacts: list[WorkflowArtifactRecord],
    ) -> WorkflowArtifactRecord | None:
        published = [item for item in artifacts if item.published]
        if not published:
            return None
        ranked = sorted(
            published,
            key=lambda item: (
                self._artifact_score(text=text, artifact=item),
                item.created_at,
                item.published_at or item.updated_at,
                item.reuse_count,
            ),
            reverse=True,
        )
        if not ranked or self._artifact_score(text=text, artifact=ranked[0]) <= 0:
            return None
        return ranked[0]

    @staticmethod
    def _apply_knowledge_mode_preference(
        *,
        blueprint: CapabilityBlueprint | None,
        blueprints: list[CapabilityBlueprint],
        workflow_mode: str,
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

        preferred = next((item for item in blueprints if item.build_strategy == target_strategy), None)
        return preferred or blueprint

    def _blueprint_score(
        self,
        *,
        text: str,
        blueprint: CapabilityBlueprint,
        request: ExpertTaskRequest,
        memory: ExplorationMemory | None,
    ) -> float:
        score = 0.0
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

        if memory is not None and blueprint.required_capabilities:
            score += self._memory_capability_bonus(blueprint=blueprint, memory=memory)
        if len(blueprint.required_capabilities) > 1:
            score -= (len(blueprint.required_capabilities) - 1) * 0.6
        return score

    def _artifact_score(self, *, text: str, artifact: WorkflowArtifactRecord) -> float:
        score = 0.0
        if "复用" in text or "reuse" in text:
            score += 2.5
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
        if "知识库" in text and artifact.bound_dataset_ids:
            score += 1.0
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
    def _missing_inputs(*, blueprint: CapabilityBlueprint, request: ExpertTaskRequest) -> list[str]:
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
