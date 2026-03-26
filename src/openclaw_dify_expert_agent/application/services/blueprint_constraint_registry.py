from __future__ import annotations

from openclaw_dify_expert_agent.domain.expert import (
    MODEL_PROFILE_BALANCED_TEXT,
    MODEL_PROFILE_DEFAULT,
    MODEL_PROFILE_SMALL_TEXT,
)
from openclaw_dify_expert_agent.domain.feasibility import (
    BlueprintCapabilityContract,
    WORKLOAD_SCALE_HUGE,
    WORKLOAD_SCALE_LARGE,
    WORKLOAD_SCALE_MEDIUM,
    WORKLOAD_SCALE_SMALL,
    WORKLOAD_SCALE_TINY,
)


class BlueprintConstraintRegistryService:
    def __init__(self) -> None:
        self._contracts = {
            "minimal-chat-zh": BlueprintCapabilityContract(
                blueprint_id="minimal-chat-zh",
                supported_workload_scales=[WORKLOAD_SCALE_TINY, WORKLOAD_SCALE_SMALL],
                max_direct_prompt_tokens=3500,
                supports_structured_output=True,
                preferred_model_profile=MODEL_PROFILE_SMALL_TEXT,
            ),
            "http-service-probe": BlueprintCapabilityContract(
                blueprint_id="http-service-probe",
                supported_workload_scales=[WORKLOAD_SCALE_TINY, WORKLOAD_SCALE_SMALL, WORKLOAD_SCALE_MEDIUM],
                max_direct_prompt_tokens=5000,
                handles_external_service=True,
                supports_structured_output=True,
                supports_side_effect_execution=True,
                preferred_model_profile=MODEL_PROFILE_SMALL_TEXT,
            ),
            "tool-execution": BlueprintCapabilityContract(
                blueprint_id="tool-execution",
                supported_workload_scales=[WORKLOAD_SCALE_TINY, WORKLOAD_SCALE_SMALL, WORKLOAD_SCALE_MEDIUM],
                max_direct_prompt_tokens=5000,
                handles_tooling=True,
                supports_structured_output=True,
                supports_side_effect_execution=True,
                preferred_model_profile=MODEL_PROFILE_SMALL_TEXT,
            ),
            "knowledge-native-zh": BlueprintCapabilityContract(
                blueprint_id="knowledge-native-zh",
                supported_workload_scales=[
                    WORKLOAD_SCALE_TINY,
                    WORKLOAD_SCALE_SMALL,
                    WORKLOAD_SCALE_MEDIUM,
                    WORKLOAD_SCALE_LARGE,
                ],
                max_direct_prompt_tokens=2500,
                handles_large_inputs_via_retrieval=True,
                supports_grounding=True,
                supports_structured_output=True,
                preferred_model_profile=MODEL_PROFILE_SMALL_TEXT,
                fallback_blueprint_ids=["knowledge-api-zh", "advanced-node-suite-zh"],
            ),
            "knowledge-api-zh": BlueprintCapabilityContract(
                blueprint_id="knowledge-api-zh",
                supported_workload_scales=[
                    WORKLOAD_SCALE_TINY,
                    WORKLOAD_SCALE_SMALL,
                    WORKLOAD_SCALE_MEDIUM,
                    WORKLOAD_SCALE_LARGE,
                    WORKLOAD_SCALE_HUGE,
                ],
                max_direct_prompt_tokens=3000,
                handles_large_inputs_via_retrieval=True,
                handles_external_service=True,
                supports_grounding=True,
                supports_structured_output=True,
                preferred_model_profile=MODEL_PROFILE_BALANCED_TEXT,
                fallback_blueprint_ids=["advanced-node-suite-zh", "complex-capability-zh"],
            ),
            "complex-capability-zh": BlueprintCapabilityContract(
                blueprint_id="complex-capability-zh",
                supported_workload_scales=[
                    WORKLOAD_SCALE_TINY,
                    WORKLOAD_SCALE_SMALL,
                    WORKLOAD_SCALE_MEDIUM,
                    WORKLOAD_SCALE_LARGE,
                    WORKLOAD_SCALE_HUGE,
                ],
                max_direct_prompt_tokens=3500,
                handles_large_inputs_via_retrieval=True,
                handles_external_service=True,
                handles_tooling=True,
                supports_grounding=True,
                supports_verification=True,
                supports_structured_output=True,
                supports_side_effect_execution=True,
                preferred_model_profile=MODEL_PROFILE_BALANCED_TEXT,
                fallback_blueprint_ids=["advanced-node-suite-zh", "knowledge-api-zh"],
            ),
            "advanced-node-suite-zh": BlueprintCapabilityContract(
                blueprint_id="advanced-node-suite-zh",
                supported_workload_scales=[
                    WORKLOAD_SCALE_TINY,
                    WORKLOAD_SCALE_SMALL,
                    WORKLOAD_SCALE_MEDIUM,
                    WORKLOAD_SCALE_LARGE,
                    WORKLOAD_SCALE_HUGE,
                ],
                max_direct_prompt_tokens=3000,
                handles_large_inputs_via_retrieval=True,
                handles_large_inputs_via_iteration=True,
                supports_grounding=True,
                supports_verification=True,
                supports_structured_output=True,
                preferred_model_profile=MODEL_PROFILE_DEFAULT,
                fallback_blueprint_ids=["knowledge-api-zh", "complex-capability-zh"],
            ),
            "long-text-analysis-zh": BlueprintCapabilityContract(
                blueprint_id="long-text-analysis-zh",
                supported_workload_scales=[
                    WORKLOAD_SCALE_TINY,
                    WORKLOAD_SCALE_SMALL,
                    WORKLOAD_SCALE_MEDIUM,
                    WORKLOAD_SCALE_LARGE,
                    WORKLOAD_SCALE_HUGE,
                ],
                max_direct_prompt_tokens=2800,
                handles_large_inputs_via_iteration=True,
                supports_grounding=True,
                supports_verification=True,
                supports_structured_output=True,
                preferred_model_profile=MODEL_PROFILE_BALANCED_TEXT,
                fallback_blueprint_ids=["advanced-node-suite-zh", "knowledge-api-zh"],
            ),
        }

    def contract_for(self, blueprint_id: str) -> BlueprintCapabilityContract:
        return self._contracts.get(
            blueprint_id,
            BlueprintCapabilityContract(blueprint_id=blueprint_id),
        )
