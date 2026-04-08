from __future__ import annotations

from pathlib import Path
from typing import Any

from openclaw_dify_expert_agent.application.services.complex_output_contract import (
    build_complex_capability_output_contract,
)
from openclaw_dify_expert_agent.application.services.llm_model_selection import (
    LLMModelSelectionService,
)
from openclaw_dify_expert_agent.domain.expert import MODEL_PROFILE_BALANCED_TEXT
from openclaw_dify_expert_agent.domain.feasibility import TaskFeasibilityProfile
from openclaw_dify_expert_agent.domain.workflow_compile import COMPLEX_STABILITY_STANDARD
from openclaw_dify_expert_agent.application.services.knowledge_validation import (
    KnowledgeValidationService,
)
from openclaw_dify_expert_agent.application.services.workflow_spec import WorkflowSpecService
from openclaw_dify_expert_agent.domain.advanced_validation import (
    ComplexWorkflowValidationResult,
)
from openclaw_dify_expert_agent.domain.models import ProbeStatus
from openclaw_dify_expert_agent.domain.workflow_spec import WorkflowSpec
from openclaw_dify_expert_agent.infrastructure.dify.advanced_graphs import (
    build_complex_capability_workflow_graph,
)
from openclaw_dify_expert_agent.infrastructure.dify.client import DifyClient
from openclaw_dify_expert_agent.infrastructure.dify.graph_factory import DEFAULT_WORKFLOW_FEATURES
from openclaw_dify_expert_agent.infrastructure.dify.structured_response_packager import (
    apply_structured_response_packager,
)


class ComplexCapabilityWorkflowService:
    def __init__(self, dify: DifyClient) -> None:
        self._dify = dify
        self._knowledge_validation = KnowledgeValidationService(dify)
        self._workflow_spec = WorkflowSpecService(dify)
        self._model_selection = LLMModelSelectionService(dify)

    def create_sample_dataset_and_validate(
        self,
        *,
        sample_path: Path,
        validation_query: str,
        app_name: str,
        target_app_id: str | None = None,
        description: str = "",
        publish_workflow: bool = False,
        external_service_url: str = "https://postman-echo.com/get",
        model_provider: str | None = None,
        model_name: str | None = None,
        model_profile: str = MODEL_PROFILE_BALANCED_TEXT,
        time_tool_provider_id: str = "time",
        time_tool_name: str = "current_time",
        time_tool_timezone: str = "Asia/Shanghai",
        time_tool_format: str = "%Y-%m-%d %H:%M:%S",
        retrieval_model_override: dict[str, Any] | None = None,
        response_sections: list[str] | None = None,
        quality_prompt_suffix: str = "",
        stability_mode: str = COMPLEX_STABILITY_STANDARD,
        published_certification_required: bool | None = None,
        indexing_timeout_seconds: int = 180,
        poll_interval_seconds: int = 3,
        task_profile: TaskFeasibilityProfile | None = None,
    ) -> ComplexWorkflowValidationResult:
        runtime_external_service_url = self._dify.normalize_workflow_runtime_url(external_service_url)
        prepared = self._knowledge_validation.prepare_sample_dataset(
            sample_path=sample_path,
            validation_query=validation_query,
            indexing_timeout_seconds=indexing_timeout_seconds,
            poll_interval_seconds=poll_interval_seconds,
        )

        workflow_result = self.build_existing_dataset_workflow(
            app_name=app_name,
            validation_query=validation_query,
            dataset_id=prepared.dataset_id,
            target_app_id=target_app_id,
            retrieval_model=retrieval_model_override or prepared.retrieval_model,
            description=description,
            publish_workflow=publish_workflow,
            external_service_url=runtime_external_service_url,
            model_provider=model_provider,
            model_name=model_name,
            model_profile=model_profile,
            time_tool_provider_id=time_tool_provider_id,
            time_tool_name=time_tool_name,
            time_tool_timezone=time_tool_timezone,
            time_tool_format=time_tool_format,
            response_sections=response_sections,
            quality_prompt_suffix=quality_prompt_suffix,
            stability_mode=stability_mode,
            published_certification_required=published_certification_required,
            task_profile=task_profile,
        )
        time_tool = self._resolve_time_tool(
            provider_id_hint=time_tool_provider_id,
            tool_name_hint=time_tool_name,
            timezone=time_tool_timezone,
            time_format=time_tool_format,
        )

        return ComplexWorkflowValidationResult(
            dataset=prepared,
            external_service_url=external_service_url,
            time_tool_provider_id=time_tool["provider_id"],
            time_tool_name=time_tool["tool_name"],
            workflow_result=workflow_result,
        )

    def build_existing_dataset_workflow(
        self,
        *,
        app_name: str,
        validation_query: str,
        dataset_id: str,
        target_app_id: str | None = None,
        retrieval_model: dict[str, Any] | None = None,
        description: str = "",
        publish_workflow: bool = False,
        external_service_url: str = "https://postman-echo.com/get",
        model_provider: str | None = None,
        model_name: str | None = None,
        model_profile: str = MODEL_PROFILE_BALANCED_TEXT,
        time_tool_provider_id: str = "time",
        time_tool_name: str = "current_time",
        time_tool_timezone: str = "Asia/Shanghai",
        time_tool_format: str = "%Y-%m-%d %H:%M:%S",
        response_sections: list[str] | None = None,
        quality_prompt_suffix: str = "",
        stability_mode: str = COMPLEX_STABILITY_STANDARD,
        published_certification_required: bool | None = None,
        task_profile: TaskFeasibilityProfile | None = None,
    ):
        runtime_external_service_url = self._dify.normalize_workflow_runtime_url(external_service_url)
        model_probe, model = self._model_selection.select_model(
            profile=model_profile,
            model_provider=model_provider,
            model_name=model_name,
            feasibility_profile=task_profile,
            build_strategy="complex",
        )
        if model_probe.status == ProbeStatus.ERROR or model is None:
            raise RuntimeError(model_probe.detail)

        dataset_key_probe, dataset_key = self._dify.ensure_dataset_api_key()
        if dataset_key_probe.status == ProbeStatus.ERROR or dataset_key is None:
            raise RuntimeError(dataset_key_probe.detail)

        dataset_api_key = dataset_key.get("token")
        if not isinstance(dataset_api_key, str) or not dataset_api_key.strip():
            raise RuntimeError("Dataset API key response did not include a token.")

        time_tool = self._resolve_time_tool(
            provider_id_hint=time_tool_provider_id,
            tool_name_hint=time_tool_name,
            timezone=time_tool_timezone,
            time_format=time_tool_format,
        )

        normalized_retrieval_model = self._expand_complex_retrieval_model(
            retrieval_model or self._knowledge_validation.default_retrieval_model()
        )
        contract = build_complex_capability_output_contract(
            response_sections=response_sections,
            quality_prompt_suffix=quality_prompt_suffix,
            task_profile=task_profile,
        )
        graph = build_complex_capability_workflow_graph(
            dataset_id=dataset_id,
            dataset_api_key=dataset_api_key,
            service_api_base_url=self._dify.service_api_base_url(),
            retrieval_model=normalized_retrieval_model,
            external_service_url=runtime_external_service_url,
            display_external_service_url=external_service_url,
            model_provider=str(model["provider"]),
            model_name=str(model["model"]),
            time_tool_provider_id=time_tool["provider_id"],
            time_tool_provider_type=time_tool["provider_type"],
            time_tool_provider_name=time_tool["provider_name"],
            time_tool_name=time_tool["tool_name"],
            time_tool_label=time_tool["tool_label"],
            time_tool_description=time_tool["tool_description"],
            time_tool_parameters=time_tool["tool_parameters"],
            synthesis_system_prompt=contract.synthesis_system_prompt,
            synthesis_user_prompt_suffix=contract.synthesis_user_prompt_suffix,
            review_system_prompt=self._review_prompt_for_stability(
                review_system_prompt=contract.review_system_prompt,
                stability_mode=stability_mode,
            ),
        )
        graph = apply_structured_response_packager(
            graph=graph,
            source_node_id="llm_review_1",
            source_node_type="llm",
            response_sections=contract.packager_sections,
            position_x=1700,
            position_y=320,
        )
        return self._workflow_spec.build_and_validate(
            WorkflowSpec(
                app_name=app_name,
                validation_query=validation_query,
                graph=graph,
                features=DEFAULT_WORKFLOW_FEATURES,
                description=description,
                publish=publish_workflow,
                marked_comment=(
                    "created by ocde complex capability workflow service "
                    f"contract={contract.version}"
                ),
                fallback_to_published_on_failure=publish_workflow,
                published_validation_user="ocde-complex-validator",
                published_certification_required=bool(publish_workflow and published_certification_required),
                target_app_id=target_app_id,
            )
        )

    @staticmethod
    def _review_prompt_for_stability(*, review_system_prompt: str, stability_mode: str) -> str:
        normalized = stability_mode.strip().lower()
        if normalized != "stability_certified":
            return review_system_prompt
        addition = (
            "Before finishing, explicitly verify that the final answer keeps runtime evidence, "
            "knowledge grounding, and failure disclosures visible for published reuse."
        )
        if addition in review_system_prompt:
            return review_system_prompt
        return f"{review_system_prompt}\n{addition}"

    @staticmethod
    def _expand_complex_retrieval_model(retrieval_model: dict[str, Any]) -> dict[str, Any]:
        normalized = dict(retrieval_model)
        try:
            top_k = int(normalized.get("top_k") or 3)
        except (TypeError, ValueError):
            top_k = 3
        normalized["top_k"] = max(5, min(10, top_k))
        normalized.setdefault("search_method", "keyword_search")
        normalized.setdefault("reranking_enable", False)
        normalized.setdefault("score_threshold_enabled", False)
        normalized.setdefault("score_threshold", 0.0)
        return normalized

    def _resolve_time_tool(
        self,
        *,
        provider_id_hint: str,
        tool_name_hint: str,
        timezone: str,
        time_format: str,
    ) -> dict[str, Any]:
        tool_probe, providers = self._dify.list_tools("builtin")
        if tool_probe.status == ProbeStatus.ERROR:
            raise RuntimeError(tool_probe.detail)

        provider = self._find_provider(
            providers=providers,
            provider_id_hint=provider_id_hint,
            tool_name_hint=tool_name_hint,
        )
        if provider is None:
            raise RuntimeError(
                f"Unable to find builtin tool provider '{provider_id_hint}' with tool '{tool_name_hint}'."
            )

        tool = self._find_tool(provider=provider, tool_name_hint=tool_name_hint)
        if tool is None:
            raise RuntimeError(
                f"Unable to find tool '{tool_name_hint}' under provider '{provider.get('id') or provider.get('name')}'."
            )

        provider_id = str(provider.get("id") or provider.get("name") or provider_id_hint)
        provider_name = str(provider.get("name") or provider.get("id") or provider_id_hint)
        provider_type = str(provider.get("type") or "builtin")
        tool_name = str(tool.get("name") or tool_name_hint)

        return {
            "provider_id": provider_id,
            "provider_name": provider_name,
            "provider_type": provider_type,
            "tool_name": tool_name,
            "tool_label": self._localized_text(tool.get("label"), default=tool_name),
            "tool_description": self._localized_text(
                tool.get("description"),
                default=f"内置工具 {tool_name}",
            ),
            "tool_parameters": {
                "format": {"type": "constant", "value": time_format},
                "timezone": {"type": "constant", "value": timezone},
            },
        }

    @staticmethod
    def _find_provider(
        *,
        providers: list[dict[str, Any]],
        provider_id_hint: str,
        tool_name_hint: str,
    ) -> dict[str, Any] | None:
        normalized_provider = provider_id_hint.strip().lower()
        normalized_tool = tool_name_hint.strip().lower()

        for provider in providers:
            provider_id = str(provider.get("id") or "").strip().lower()
            provider_name = str(provider.get("name") or "").strip().lower()
            if normalized_provider and normalized_provider in {provider_id, provider_name}:
                return provider

        for provider in providers:
            tools = provider.get("tools")
            if not isinstance(tools, list):
                continue
            for tool in tools:
                if not isinstance(tool, dict):
                    continue
                tool_name = str(tool.get("name") or "").strip().lower()
                if normalized_tool and tool_name == normalized_tool:
                    return provider

        return None

    @staticmethod
    def _find_tool(*, provider: dict[str, Any], tool_name_hint: str) -> dict[str, Any] | None:
        tools = provider.get("tools")
        if not isinstance(tools, list):
            return None

        normalized_tool = tool_name_hint.strip().lower()
        for tool in tools:
            if not isinstance(tool, dict):
                continue
            tool_name = str(tool.get("name") or "").strip().lower()
            if normalized_tool and tool_name == normalized_tool:
                return tool

        for tool in tools:
            if isinstance(tool, dict):
                return tool
        return None

    @staticmethod
    def _localized_text(value: Any, *, default: str = "") -> str:
        if isinstance(value, str) and value.strip():
            return value
        if isinstance(value, dict):
            for key in ("zh_Hans", "zh_CN", "zh_Hant", "zh_HK", "en_US", "pt_BR", "ja_JP"):
                item = value.get(key)
                if isinstance(item, str) and item.strip():
                    return item
        return default
