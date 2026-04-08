from __future__ import annotations

from typing import Any

from openclaw_dify_expert_agent.application.services.llm_model_selection import LLMModelSelectionService
from openclaw_dify_expert_agent.application.services.workflow_spec import WorkflowSpecService
from openclaw_dify_expert_agent.domain.expert import MODEL_PROFILE_SMALL_TEXT
from openclaw_dify_expert_agent.domain.feasibility import TaskFeasibilityProfile
from openclaw_dify_expert_agent.domain.workflow_spec import WorkflowSpec, WorkflowSpecResult
from openclaw_dify_expert_agent.infrastructure.dify.advanced_graphs import build_tool_workflow_graph
from openclaw_dify_expert_agent.infrastructure.dify.client import DifyClient
from openclaw_dify_expert_agent.infrastructure.dify.graph_factory import DEFAULT_WORKFLOW_FEATURES
from openclaw_dify_expert_agent.infrastructure.dify.structured_response_packager import (
    apply_structured_response_packager,
)


class ToolWorkflowService:
    def __init__(self, dify: DifyClient) -> None:
        self._workflow_spec = WorkflowSpecService(dify)
        self._model_selection = LLMModelSelectionService(dify)

    def build_and_validate(
        self,
        *,
        app_name: str,
        validation_query: str,
        target_app_id: str | None = None,
        provider_id: str,
        provider_type: str,
        provider_name: str,
        tool_name: str,
        tool_label: str,
        tool_description: str,
        tool_parameters: dict[str, dict[str, Any]],
        description: str = "",
        publish: bool = False,
        model_profile: str = MODEL_PROFILE_SMALL_TEXT,
        model_provider: str | None = None,
        model_name: str | None = None,
        synthesize_response: bool = False,
        preferred_language: str = "zh-CN",
        response_sections: list[str] | None = None,
        quality_prompt_suffix: str = "",
        task_profile: TaskFeasibilityProfile | None = None,
    ) -> WorkflowSpecResult:
        graph = build_tool_workflow_graph(
            provider_id=provider_id,
            provider_type=provider_type,
            provider_name=provider_name,
            tool_name=tool_name,
            tool_label=tool_label,
            tool_description=tool_description,
            tool_parameters=tool_parameters,
        )
        if synthesize_response:
            _, model = self._model_selection.select_model(
                profile=model_profile,
                model_provider=model_provider,
                model_name=model_name,
                feasibility_profile=task_profile,
                build_strategy="tool",
            )
            if model is None:
                raise RuntimeError("No chat-capable model is available for tool response synthesis.")
            graph = self._wrap_tool_response_graph(
                graph=graph,
                model_provider=str(model["provider"]),
                model_name=str(model["model"]),
                preferred_language=preferred_language,
                response_sections=response_sections or [],
                quality_prompt_suffix=quality_prompt_suffix,
            )

        spec = WorkflowSpec(
            app_name=app_name,
            validation_query=validation_query,
            graph=graph,
            features=DEFAULT_WORKFLOW_FEATURES,
            description=description,
            publish=publish,
            marked_comment="created by ocde tool workflow service",
            target_app_id=target_app_id,
        )
        return self._workflow_spec.build_and_validate(spec)

    def _wrap_tool_response_graph(
        self,
        *,
        graph: dict[str, Any],
        model_provider: str,
        model_name: str,
        preferred_language: str,
        response_sections: list[str],
        quality_prompt_suffix: str,
    ) -> dict[str, Any]:
        nodes = list(graph.get("nodes") or [])
        edges = list(graph.get("edges") or [])

        end_node = next((node for node in nodes if node.get("id") == "end_1"), None)
        if end_node is None:
            return graph

        end_outputs = end_node.get("data", {}).get("outputs")
        if isinstance(end_outputs, list) and end_outputs:
            end_outputs[0]["value_selector"] = ["llm_1", "text"]

        edges = [
            edge
            for edge in edges
            if not (edge.get("source") == "tool_1" and edge.get("target") == "end_1")
        ]
        edges.append(self._edge("tool_1", "llm_1", "tool", "llm"))
        edges.append(self._edge("llm_1", "end_1", "llm", "end"))
        nodes.append(
            self._llm_node(
                node_id="llm_1",
                title="结果整理",
                description="将工具原始结果整理成中文答案",
                model_provider=model_provider,
                model_name=model_name,
                system_prompt=self._response_prompt(
                    preferred_language=preferred_language,
                    response_sections=response_sections,
                    quality_prompt_suffix=quality_prompt_suffix,
                ),
                user_prompt_template="用户问题：\n{{#start.query#}}\n\n工具原始输出：\n{{#tool_1.text#}}",
                position_x=700,
                position_y=60,
            )
        )
        wrapped = {**graph, "nodes": nodes, "edges": edges}
        return apply_structured_response_packager(
            graph=wrapped,
            source_node_id="llm_1",
            source_node_type="llm",
            response_sections=response_sections,
            position_x=1020,
            position_y=60,
        )

    @staticmethod
    def _response_prompt(
        *,
        preferred_language: str,
        response_sections: list[str],
        quality_prompt_suffix: str,
    ) -> str:
        language_instruction = "默认使用简体中文回答。" if preferred_language.lower().startswith("zh") else ""
        section_instruction = (
            f"请按“{'、'.join(response_sections)}”结构输出。"
            if response_sections
            else "请直接给出用户可用的结果说明。"
        )
        suffix = quality_prompt_suffix.strip()
        pieces = [
            "请基于工具原始输出直接回答用户问题，不要编造工具未提供的事实。",
            language_instruction,
            section_instruction,
        ]
        if suffix:
            pieces.append(suffix)
        return "\n".join(item for item in pieces if item)

    @staticmethod
    def _llm_node(
        *,
        node_id: str,
        title: str,
        description: str,
        model_provider: str,
        model_name: str,
        system_prompt: str,
        user_prompt_template: str,
        position_x: int,
        position_y: int,
    ) -> dict[str, Any]:
        return {
            "id": node_id,
            "data": {
                "title": title,
                "desc": description,
                "type": "llm",
                "selected": False,
                "model": {
                    "provider": model_provider,
                    "name": model_name,
                    "mode": "chat",
                    "completion_params": {"temperature": 0.2},
                },
                "prompt_template": [
                    {"role": "system", "text": system_prompt, "jinja2_text": None},
                    {"role": "user", "text": user_prompt_template, "jinja2_text": None},
                ],
                "prompt_config": {"jinja2_variables": []},
                "context": {"enabled": False, "variable_selector": None},
                "memory": None,
                "vision": {"enabled": False, "configs": {"variable_selector": ["sys", "files"], "detail": "high"}},
                "structured_output": None,
                "structured_output_enabled": False,
                "reasoning_format": "tagged",
            },
            "position": {"x": position_x, "y": position_y},
            "positionAbsolute": {"x": position_x, "y": position_y},
            "sourcePosition": "right",
            "targetPosition": "left",
            "type": "custom",
            "width": 241,
            "height": 120,
            "selected": False,
        }

    @staticmethod
    def _edge(source: str, target: str, source_type: str, target_type: str) -> dict[str, Any]:
        return {
            "id": f"{source}-source-{target}-target",
            "type": "custom",
            "source": source,
            "target": target,
            "sourceHandle": "source",
            "targetHandle": "target",
            "data": {
                "sourceType": source_type,
                "targetType": target_type,
                "isInIteration": False,
                "isInLoop": False,
            },
            "zIndex": 0,
        }
