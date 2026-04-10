from __future__ import annotations

from dataclasses import dataclass, replace

from openclaw_dify_expert_agent.application.services.dify_capability_surface import (
    DifyCapabilitySurfaceService,
)
from openclaw_dify_expert_agent.domain.capabilities import ToolCapability
from openclaw_dify_expert_agent.domain.expert import ExpertTaskRequest


@dataclass(slots=True)
class ToolResolution:
    tool: ToolCapability | None
    confidence: float = 0.0
    source: str = "none"


class ToolDefinitionResolverService:
    GENERIC_TOOL_INTENT_MARKERS: tuple[str, ...] = (
        "tool",
        "tools",
        "mcp",
        "plugin",
        "builtin",
        "invoke",
        "call tool",
        "use tool",
        "use the tool",
        "调用工具",
        "使用工具",
        "工具",
        "插件",
        "ocr",
        "transcribe",
        "speech to text",
    )
    PLAIN_ANALYSIS_FILE_KINDS: frozenset[str] = frozenset({"text", "document", "code", "spreadsheet"})

    def __init__(self, capability_surface: DifyCapabilitySurfaceService | None = None) -> None:
        self._capability_surface = capability_surface or DifyCapabilitySurfaceService()

    def resolve_request(
        self,
        *,
        request: ExpertTaskRequest,
        exploration_memory,
    ) -> ExpertTaskRequest:
        surface = self._capability_surface.from_memory(exploration_memory)
        if not surface.tool_capabilities:
            return request

        resolution = self._resolve(request=request, tools=surface.tool_capabilities)
        if resolution.tool is None:
            return request

        tool = resolution.tool
        return replace(
            request,
            provider_id=request.provider_id or tool.provider_id,
            provider_type=request.provider_type or tool.provider_type,
            provider_name=request.provider_name or tool.provider_name,
            tool_name=request.tool_name or tool.tool_name,
            tool_label=request.tool_label or tool.tool_label,
            tool_description=request.tool_description or tool.description,
        )

    def _resolve(
        self,
        *,
        request: ExpertTaskRequest,
        tools: list[ToolCapability],
    ) -> ToolResolution:
        if request.provider_id and request.provider_type and request.provider_name and request.tool_name:
            exact = next(
                (
                    item
                    for item in tools
                    if item.provider_id == request.provider_id and item.tool_name == request.tool_name
                ),
                None,
            )
            return ToolResolution(tool=exact, confidence=1.0 if exact is not None else 0.0, source="explicit")

        text = "\n".join(
            item
            for item in [
                request.tool_name or "",
                request.tool_label or "",
                request.tool_description or "",
                request.task,
                request.validation_query,
            ]
            if item.strip()
        ).lower()
        if not text:
            return ToolResolution(tool=None)
        if not self._has_tool_intent(request=request, text=text):
            return ToolResolution(tool=None)

        scored = sorted(
            ((self._score(text=text, request=request, tool=item), item) for item in tools),
            key=lambda pair: pair[0],
            reverse=True,
        )
        if not scored or scored[0][0] < 6.0:
            return ToolResolution(tool=None)

        score, tool = scored[0]
        return ToolResolution(
            tool=tool,
            confidence=min(1.0, round(score / 20.0, 4)),
            source="capability-surface",
        )

    @classmethod
    def _has_tool_intent(cls, *, request: ExpertTaskRequest, text: str) -> bool:
        if any(
            [
                request.provider_id,
                request.provider_type,
                request.provider_name,
                request.tool_name,
                request.tool_label,
                request.tool_description,
            ]
        ):
            return True
        if any(marker in text for marker in cls.GENERIC_TOOL_INTENT_MARKERS):
            return True

        runtime_kinds = {item for item in request.runtime_file_kinds() if item}
        if not runtime_kinds:
            return False
        return not runtime_kinds <= cls.PLAIN_ANALYSIS_FILE_KINDS

    @staticmethod
    def _score(*, text: str, request: ExpertTaskRequest, tool: ToolCapability) -> float:
        score = 0.0
        if request.tool_name and request.tool_name.strip().lower() == tool.tool_name.lower():
            score += 16.0
        if request.provider_id and request.provider_id.strip().lower() == tool.provider_id.lower():
            score += 8.0
        if tool.tool_name.lower() in text:
            score += 10.0
        label = (tool.tool_label or "").lower()
        if label and label in text:
            score += 8.0
        provider_name = tool.provider_name.lower()
        if provider_name and provider_name in text:
            score += 5.0
        for tag in tool.tags:
            if tag and tag in text:
                score += 1.5

        runtime_kinds = set(request.runtime_file_kinds())
        tool_tags = set(tool.tags)
        if "image" in runtime_kinds and {"ocr", "vision", "image", "图片", "图像"} & tool_tags:
            score += 4.0
        if "audio" in runtime_kinds and {"asr", "audio", "speech", "语音", "音频"} & tool_tags:
            score += 4.0
        if "document" in runtime_kinds and {"document", "pdf", "文档"} & tool_tags:
            score += 3.0
        if tool.custom or tool.third_party:
            score += 0.5
        return score
