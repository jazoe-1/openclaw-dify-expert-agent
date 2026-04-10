from pathlib import Path

from openclaw_dify_expert_agent.application.services.runtime_file_ingestion import (
    RuntimeFileIngestionService,
)
from openclaw_dify_expert_agent.domain.expert import ExpertTaskRequest
from openclaw_dify_expert_agent.domain.runtime_inputs import RuntimeFileReference


def test_runtime_file_ingestion_extracts_document_text_from_uploaded_text_file(tmp_path: Path) -> None:
    sample = tmp_path / "report.txt"
    sample.write_text("第一段\n第二段\n第三段", encoding="utf-8")
    service = RuntimeFileIngestionService()

    prepared = service.normalize_request(
        ExpertTaskRequest(
            task="请分析这个上传文档并总结关键风险。",
            app_name="long-text",
            runtime_files=[RuntimeFileReference(path=str(sample))],
        )
    )

    assert prepared.request.document_text is not None
    assert "第一段" in prepared.request.document_text
    assert prepared.request.runtime_files[0].file_kind == "text"


def test_runtime_file_ingestion_assigns_sample_path_for_knowledge_like_file_task(tmp_path: Path) -> None:
    sample = tmp_path / "kb.txt"
    sample.write_text("项目代号是 OCDE。", encoding="utf-8")
    service = RuntimeFileIngestionService()

    prepared = service.normalize_request(
        ExpertTaskRequest(
            task="请用这个上传文件搭建知识库问答工作流。",
            app_name="knowledge",
            runtime_files=[RuntimeFileReference(path=str(sample))],
        )
    )

    assert prepared.request.sample_path == str(sample)


def test_runtime_file_ingestion_does_not_promote_negated_knowledge_task_to_sample_path(tmp_path: Path) -> None:
    sample = tmp_path / "handover.md"
    sample.write_text("交接文档正文", encoding="utf-8")
    service = RuntimeFileIngestionService()

    prepared = service.normalize_request(
        ExpertTaskRequest(
            task="请严格基于上传文档输出交接方案，不要把上传文档当成知识库检索任务。",
            app_name="document-plan",
            runtime_files=[RuntimeFileReference(path=str(sample))],
        )
    )

    assert prepared.request.sample_path is None
    assert prepared.request.document_text is not None
    assert "交接文档正文" in prepared.request.document_text
