from __future__ import annotations

from openclaw_dify_expert_agent.domain.capabilities import WorkflowFragmentCapability
from openclaw_dify_expert_agent.domain.runtime_inputs import (
    FILE_KIND_AUDIO,
    FILE_KIND_CODE,
    FILE_KIND_DOCUMENT,
    FILE_KIND_IMAGE,
    FILE_KIND_SPREADSHEET,
    FILE_KIND_TEXT,
)


class WorkflowFragmentCatalogService:
    def list_fragments(self, *, block_types: list[str] | None = None) -> list[WorkflowFragmentCapability]:
        fragments = list(_DEFAULT_FRAGMENTS)
        if not block_types:
            return fragments
        available = {str(item).strip() for item in block_types if str(item).strip()}
        return [item for item in fragments if set(item.required_block_types).issubset(available)]


_DEFAULT_FRAGMENTS = (
    WorkflowFragmentCapability(
        fragment_id="knowledge-grounding",
        title="知识检索接地",
        summary="使用 knowledge-retrieval 节点将答案绑定到知识源证据。",
        required_block_types=["knowledge-retrieval", "llm"],
        required_capabilities=["knowledge-base"],
        supported_objective_types=["retrieval_analysis", "verification", "structured_extraction"],
        supported_file_kinds=[FILE_KIND_TEXT, FILE_KIND_DOCUMENT],
        tags=["knowledge", "grounding", "evidence"],
    ),
    WorkflowFragmentCapability(
        fragment_id="http-service-execution",
        title="HTTP 服务调用",
        summary="通过 http-request 节点接入外部服务或企业系统。",
        required_block_types=["http-request", "code"],
        required_capabilities=["http-service"],
        supported_objective_types=["actuation", "retrieval_analysis"],
        supported_file_kinds=[FILE_KIND_TEXT, FILE_KIND_DOCUMENT, FILE_KIND_SPREADSHEET],
        tags=["http", "service", "integration"],
    ),
    WorkflowFragmentCapability(
        fragment_id="builtin-tool-execution",
        title="工具执行",
        summary="通过 tool 节点调用内置、自定义或第三方工具。",
        required_block_types=["tool"],
        required_capabilities=["tool"],
        supported_objective_types=["actuation", "generation", "verification"],
        supported_file_kinds=[FILE_KIND_TEXT, FILE_KIND_IMAGE, FILE_KIND_AUDIO, FILE_KIND_DOCUMENT],
        tags=["tool", "builtin", "third-party"],
    ),
    WorkflowFragmentCapability(
        fragment_id="iteration-map",
        title="迭代分治",
        summary="使用 iteration 节点逐条或逐段处理批量输入。",
        required_block_types=["iteration", "iteration-start", "llm"],
        required_capabilities=["iteration"],
        supported_objective_types=["batch_processing", "retrieval_analysis", "structured_extraction"],
        supported_file_kinds=[FILE_KIND_TEXT, FILE_KIND_DOCUMENT, FILE_KIND_SPREADSHEET, FILE_KIND_CODE],
        tags=["iteration", "batch", "decomposition"],
    ),
    WorkflowFragmentCapability(
        fragment_id="loop-control",
        title="循环控制",
        summary="使用 loop 节点做计数型或条件型循环。",
        required_block_types=["loop", "loop-start", "code"],
        required_capabilities=["loop"],
        supported_objective_types=["batch_processing", "verification"],
        supported_file_kinds=[FILE_KIND_TEXT],
        tags=["loop", "control", "retry"],
    ),
    WorkflowFragmentCapability(
        fragment_id="long-text-batch-reduce",
        title="长文本分块聚合",
        summary="对超长文本先切块，再批次归并，最后统一审校输出。",
        required_block_types=["code", "iteration", "llm"],
        required_capabilities=["iteration", "llm-review"],
        supported_objective_types=["retrieval_analysis", "verification", "structured_extraction"],
        supported_file_kinds=[FILE_KIND_TEXT, FILE_KIND_DOCUMENT, FILE_KIND_SPREADSHEET, FILE_KIND_CODE],
        tags=["long-text", "chunking", "aggregation"],
    ),
    WorkflowFragmentCapability(
        fragment_id="structured-packager",
        title="结构化打包",
        summary="将自由文本整理成稳定的结构化输出。",
        required_block_types=["code", "end"],
        required_capabilities=["llm"],
        supported_objective_types=["structured_extraction", "generation", "verification"],
        supported_file_kinds=[FILE_KIND_TEXT, FILE_KIND_DOCUMENT, FILE_KIND_SPREADSHEET],
        tags=["structured-output", "packaging"],
    ),
    WorkflowFragmentCapability(
        fragment_id="multimodal-preprocess",
        title="多模态预处理",
        summary="在 OCR、ASR、文档解析和表格抽取等前处理后再进入后续工作流。",
        required_block_types=["http-request", "tool"],
        required_capabilities=["http-service", "tool"],
        supported_objective_types=["retrieval_analysis", "structured_extraction"],
        supported_file_kinds=[FILE_KIND_IMAGE, FILE_KIND_AUDIO, FILE_KIND_DOCUMENT, FILE_KIND_SPREADSHEET],
        tags=["multimodal", "ocr", "asr", "document-parse"],
    ),
)
