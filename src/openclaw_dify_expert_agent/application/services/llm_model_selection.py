from __future__ import annotations

import re
from typing import Any

from openclaw_dify_expert_agent.domain.expert import (
    MODEL_PROFILE_BALANCED_TEXT,
    MODEL_PROFILE_DEFAULT,
    MODEL_PROFILE_SMALL_TEXT,
)
from openclaw_dify_expert_agent.domain.feasibility import TaskFeasibilityProfile
from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus
from openclaw_dify_expert_agent.infrastructure.dify.client import DifyClient


class LLMModelSelectionService:
    SIZE_PATTERN = re.compile(r"(?<![a-z0-9])(\d+(?:\.\d+)?)b(?![a-z0-9])", re.IGNORECASE)
    CONTEXT_PATTERN = re.compile(r"(?<![a-z0-9])(\d+)(?:k|000)(?![a-z0-9])", re.IGNORECASE)
    TOKEN_PATTERN = re.compile(r"[a-z0-9.]+", re.IGNORECASE)

    DIRECT_PROVIDER_PREFERENCE = (
        "langgenius/ollama/ollama",
        "langgenius/gemini/google",
        "langgenius/openai/openai",
        "langgenius/deepseek/deepseek",
        "langgenius/siliconflow/siliconflow",
    )
    AGGREGATOR_PROVIDER_MARKERS = ("openrouter",)

    def __init__(self, dify: DifyClient) -> None:
        self._dify = dify

    def rank_models(
        self,
        *,
        profile: str = MODEL_PROFILE_DEFAULT,
        model_provider: str | None = None,
        model_name: str | None = None,
        feasibility_profile: TaskFeasibilityProfile | None = None,
        build_strategy: str | None = None,
    ) -> tuple[ProbeResult, list[dict[str, Any]]]:
        login_probe = self._ensure_login()
        if login_probe is not None and login_probe.status == ProbeStatus.ERROR:
            return login_probe, []

        if hasattr(self._dify, "get_ranked_llm_models"):
            probe, models = self._dify.get_ranked_llm_models()
            if probe.status == ProbeStatus.ERROR:
                return probe, []
        elif hasattr(self._dify, "select_default_llm_model"):
            probe, model = self._dify.select_default_llm_model()
            models = [] if model is None else [model]
            if probe.status == ProbeStatus.ERROR:
                return probe, []
        else:
            return (
                ProbeResult(
                    name="dify.model_selection",
                    status=ProbeStatus.ERROR,
                    detail="The Dify client does not expose a model listing interface.",
                ),
                [],
            )
        if not models:
            return (
                ProbeResult(
                    name="dify.model_selection",
                    status=ProbeStatus.ERROR,
                    detail="No chat-capable LLM model is available.",
                ),
                [],
            )

        normalized_provider = (model_provider or "").strip()
        normalized_name = (model_name or "").strip()
        if bool(normalized_provider) != bool(normalized_name):
            raise ValueError("model_provider and model_name must be provided together.")

        if normalized_provider and normalized_name:
            exact = [
                item
                for item in models
                if item.get("provider") == normalized_provider and item.get("model") == normalized_name
            ]
            if not exact:
                return (
                    ProbeResult(
                        name="dify.model_selection",
                        status=ProbeStatus.ERROR,
                        detail=(
                            f"Requested model '{normalized_provider}::{normalized_name}' "
                            "is not available in the current Dify workspace."
                        ),
                    ),
                    [],
                )
            remaining = [
                item
                for item in models
                if not (item.get("provider") == normalized_provider and item.get("model") == normalized_name)
            ]
            return (
                ProbeResult(
                    name="dify.model_selection",
                    status=ProbeStatus.OK,
                    detail=f"Selected explicit model {normalized_provider}::{normalized_name}.",
                ),
                [*exact, *remaining],
            )

        profiled = self._sort_by_profile(
            models=models,
            profile=profile,
            feasibility_profile=feasibility_profile,
            build_strategy=build_strategy,
        )
        return (
            ProbeResult(
                name="dify.model_selection",
                status=ProbeStatus.OK,
                detail=f"Ranked {len(profiled)} models for profile {profile}.",
                metadata={"profile": profile, "count": len(profiled)},
            ),
            profiled,
        )

    def select_model(
        self,
        *,
        profile: str = MODEL_PROFILE_DEFAULT,
        model_provider: str | None = None,
        model_name: str | None = None,
        feasibility_profile: TaskFeasibilityProfile | None = None,
        build_strategy: str | None = None,
    ) -> tuple[ProbeResult, dict[str, Any] | None]:
        probe, ranked = self.rank_models(
            profile=profile,
            model_provider=model_provider,
            model_name=model_name,
            feasibility_profile=feasibility_profile,
            build_strategy=build_strategy,
        )
        if probe.status == ProbeStatus.ERROR or not ranked:
            return probe, None
        selected = ranked[0]
        return (
            ProbeResult(
                name="dify.model_selection",
                status=ProbeStatus.OK,
                detail=f"Selected model {selected['provider']}::{selected['model']} for profile {profile}.",
                metadata={"profile": profile},
            ),
            selected,
        )

    def _sort_by_profile(
        self,
        *,
        models: list[dict[str, Any]],
        profile: str,
        feasibility_profile: TaskFeasibilityProfile | None,
        build_strategy: str | None,
    ) -> list[dict[str, Any]]:
        indexed = list(enumerate(models))
        normalized = profile.strip().lower()
        context_requirement = self._required_context_tokens(
            feasibility_profile=feasibility_profile,
            build_strategy=build_strategy,
        )

        if normalized == MODEL_PROFILE_SMALL_TEXT:
            ranked = sorted(
                indexed,
                key=lambda item: self._small_text_key(
                    item[1],
                    item[0],
                    context_requirement=context_requirement,
                ),
            )
        elif normalized == MODEL_PROFILE_BALANCED_TEXT:
            ranked = sorted(
                indexed,
                key=lambda item: self._balanced_text_key(
                    item[1],
                    item[0],
                    context_requirement=context_requirement,
                ),
            )
        else:
            ranked = sorted(
                indexed,
                key=lambda item: self._default_key(
                    item[1],
                    item[0],
                    context_requirement=context_requirement,
                ),
            )
        return [item for _, item in ranked]

    def _default_key(
        self,
        model: dict[str, Any],
        index: int,
        *,
        context_requirement: int | None,
    ) -> tuple[int, int, int, int, int, float, int]:
        provider = str(model.get("provider") or "")
        return (
            self._context_rank(model, context_requirement),
            1 if self._looks_multimodal_model(str(model.get("model") or "")) else 0,
            1 if model.get("deprecated") else 0,
            self._provider_risk_tier(provider),
            self._provider_rank(provider),
            self._estimated_model_size(str(model.get("model") or "")),
            index,
        )

    def _small_text_key(
        self,
        model: dict[str, Any],
        index: int,
        *,
        context_requirement: int | None,
    ) -> tuple[int, int, int, int, float, int]:
        provider = str(model.get("provider") or "")
        return (
            self._context_rank(model, context_requirement),
            1 if self._looks_multimodal_model(str(model.get("model") or "")) else 0,
            self._provider_risk_tier(provider),
            self._provider_rank(provider),
            self._estimated_model_size(str(model.get("model") or "")),
            index,
        )

    def _balanced_text_key(
        self,
        model: dict[str, Any],
        index: int,
        *,
        context_requirement: int | None,
    ) -> tuple[int, int, int, int, float, float, int]:
        provider = str(model.get("provider") or "")
        size = self._estimated_model_size(str(model.get("model") or ""))
        if size >= 90:
            distance = 90.0
        else:
            distance = abs(size - 7.0)
        return (
            self._context_rank(model, context_requirement),
            1 if self._looks_multimodal_model(str(model.get("model") or "")) else 0,
            self._provider_risk_tier(provider),
            self._provider_rank(provider),
            distance,
            size,
            index,
        )

    def _required_context_tokens(
        self,
        *,
        feasibility_profile: TaskFeasibilityProfile | None,
        build_strategy: str | None,
    ) -> int | None:
        if feasibility_profile is None:
            return None
        strategy = (build_strategy or "").strip()
        if strategy in {"knowledge-native", "knowledge-api", "complex", "advanced-suite"}:
            return max(2048, feasibility_profile.estimated_request_tokens + 2500)
        return max(0, feasibility_profile.direct_prompt_tokens)

    def _context_rank(self, model: dict[str, Any], context_requirement: int | None) -> int:
        if not context_requirement:
            return 0
        available = self._estimated_context_window(model)
        if available is None:
            return 1
        return 0 if available >= context_requirement else 2

    def _estimated_model_size(self, model_name: str) -> float:
        lowered = model_name.strip().lower()
        match = self.SIZE_PATTERN.search(lowered)
        if match:
            try:
                return float(match.group(1))
            except ValueError:
                pass

        tokens = self.TOKEN_PATTERN.findall(lowered)
        token_pairs = {" ".join(tokens[index : index + 2]) for index in range(len(tokens) - 1)}
        named_sizes = (
            (("flash lite",), 3.0),
            (("nano",), 0.5),
            (("tiny",), 1.0),
            (("mini",), 2.0),
            (("lite",), 3.5),
            (("small",), 4.0),
            (("flash",), 5.0),
            (("medium",), 7.0),
            (("turbo",), 10.0),
        )
        for markers, size in named_sizes:
            for marker in markers:
                if " " in marker and marker in token_pairs:
                    return size
                if marker in tokens:
                    return size
        return 99.0

    def _estimated_context_window(self, model: dict[str, Any]) -> int | None:
        for key in ("context_size", "context_window", "max_input_tokens"):
            parsed = self._parse_context_value(model.get(key))
            if parsed is not None:
                return parsed
        properties = model.get("model_properties")
        if isinstance(properties, dict):
            for key in ("context_size", "context_window", "max_input_tokens"):
                parsed = self._parse_context_value(properties.get(key))
                if parsed is not None:
                    return parsed
        match = self.CONTEXT_PATTERN.search(str(model.get("model") or "").lower())
        if match:
            raw = match.group(1)
            try:
                value = int(raw)
            except ValueError:
                value = 0
            if "k" in match.group(0).lower():
                return value * 1000
            if value >= 1000:
                return value
            return value * 1000
        return None

    def _parse_context_value(self, value: Any) -> int | None:
        if isinstance(value, bool):
            return None
        if isinstance(value, int):
            return value if value > 0 else None
        if isinstance(value, float):
            return int(value) if value > 0 else None
        if not isinstance(value, str):
            return None
        stripped = value.strip().lower()
        if not stripped:
            return None
        match = self.CONTEXT_PATTERN.search(stripped)
        if match:
            raw = match.group(1)
            try:
                number = int(raw)
            except ValueError:
                return None
            if "k" in match.group(0).lower():
                return number * 1000
            if number >= 1000:
                return number
            return number * 1000
        try:
            parsed = int(stripped)
        except ValueError:
            return None
        return parsed if parsed > 0 else None

    def _ensure_login(self) -> ProbeResult | None:
        login = getattr(self._dify, "login", None)
        if not callable(login):
            return None
        probe = login()
        if not isinstance(probe, ProbeResult):
            return None
        return probe

    def _provider_risk_tier(self, provider: str) -> int:
        lowered = provider.strip().lower()
        return 1 if any(marker in lowered for marker in self.AGGREGATOR_PROVIDER_MARKERS) else 0

    def _provider_rank(self, provider: str) -> int:
        normalized = provider.strip()
        if normalized in self.DIRECT_PROVIDER_PREFERENCE:
            return self.DIRECT_PROVIDER_PREFERENCE.index(normalized)
        return len(self.DIRECT_PROVIDER_PREFERENCE)

    @staticmethod
    def _looks_multimodal_model(model_name: str) -> bool:
        lowered = model_name.strip().lower()
        markers = ("-vl", "vision", "image", "ocr", "qvq", "video")
        return any(marker in lowered for marker in markers)
