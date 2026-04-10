from __future__ import annotations

import csv
import json
import mimetypes
import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from openclaw_dify_expert_agent.domain.expert import ExpertTaskRequest
from openclaw_dify_expert_agent.domain.runtime_inputs import (
    FILE_KIND_ARCHIVE,
    FILE_KIND_AUDIO,
    FILE_KIND_BINARY,
    FILE_KIND_CODE,
    FILE_KIND_DOCUMENT,
    FILE_KIND_IMAGE,
    FILE_KIND_SPREADSHEET,
    FILE_KIND_TEXT,
    FILE_KIND_UNKNOWN,
    FILE_KIND_VIDEO,
    RuntimeFileReference,
)


@dataclass(slots=True)
class PreparedRuntimeInputs:
    request: ExpertTaskRequest
    warnings: list[str] = field(default_factory=list)


class RuntimeFileIngestionService:
    TEXT_EXTENSIONS = {
        ".txt",
        ".md",
        ".markdown",
        ".rst",
        ".json",
        ".jsonl",
        ".yaml",
        ".yml",
        ".xml",
        ".html",
        ".htm",
        ".csv",
        ".tsv",
        ".log",
        ".sql",
    }
    CODE_EXTENSIONS = {
        ".py",
        ".js",
        ".jsx",
        ".ts",
        ".tsx",
        ".java",
        ".go",
        ".rs",
        ".c",
        ".cc",
        ".cpp",
        ".h",
        ".hpp",
        ".cs",
        ".php",
        ".rb",
        ".sh",
        ".ps1",
        ".bat",
    }
    DOCUMENT_EXTENSIONS = {".pdf", ".docx"}
    SPREADSHEET_EXTENSIONS = {".xlsx", ".xlsm", ".csv", ".tsv"}
    IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tif", ".tiff"}
    AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}
    VIDEO_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".webm"}
    ARCHIVE_EXTENSIONS = {".zip", ".7z", ".rar", ".tar", ".gz"}
    DOCUMENT_TASK_MARKERS = (
        "长文本",
        "长文档",
        "长文",
        "文档分析",
        "阅读理解",
        "总结全文",
        "分析全文",
        "报告分析",
        "合同分析",
        "long text",
        "long document",
        "document analysis",
        "read comprehension",
    )
    KNOWLEDGE_TASK_MARKERS = (
        "知识库",
        "知识问答",
        "rag",
        "dataset",
        "knowledge",
        "retrieval",
        "检索",
        "问答",
    )

    KNOWLEDGE_NEGATION_PATTERNS = (
        r"(?:不要|不要把|不应|不能|无需|不用|禁止|避免).{0,24}(?:知识库|检索|dataset|knowledge|retrieval|rag)",
        r"(?:知识库|检索|dataset|knowledge|retrieval|rag).{0,16}(?:任务|模式|路径|流程)?(?:不应|不能|无需|不用|禁止)",
        r"(?:不要|不要把|avoid|do not|don't|not).{0,24}(?:knowledge|retrieval|dataset|rag)",
        r"(?:not a|without).{0,16}(?:knowledge|retrieval|dataset|rag)",
    )

    def __init__(self, *, max_document_chars: int = 220_000) -> None:
        self._max_document_chars = max(20_000, max_document_chars)

    def normalize_request(self, request: ExpertTaskRequest) -> PreparedRuntimeInputs:
        warnings: list[str] = []
        normalized_runtime_files = [self._normalize_reference(item) for item in request.runtime_files]
        local_files = [item for item in normalized_runtime_files if item.path]
        sample_path = request.sample_path
        if sample_path is None:
            first_local = next((item for item in local_files if item.path), None)
            if first_local is not None and self._looks_like_knowledge_task(request):
                sample_path = first_local.path

        document_text = request.document_text
        if not document_text:
            extracted_texts: list[str] = []
            total_chars = 0
            sources = list(local_files)
            if request.sample_path and all((request.sample_path != item.path for item in sources if item.path)):
                sources.insert(
                    0,
                    self._normalize_reference(RuntimeFileReference(path=request.sample_path)),
                )
            for item in sources:
                extracted = self._extract_text(item)
                if extracted is None:
                    if item.path and item.file_kind in {FILE_KIND_DOCUMENT, FILE_KIND_SPREADSHEET, FILE_KIND_TEXT, FILE_KIND_CODE}:
                        warnings.append(f"Unable to extract text from {Path(item.path).name}.")
                    continue
                if total_chars >= self._max_document_chars:
                    warnings.append("Document text was truncated to stay within the normalization limit.")
                    break
                remaining = self._max_document_chars - total_chars
                chunk = extracted[:remaining]
                if chunk:
                    extracted_texts.append(chunk)
                    total_chars += len(chunk)
                if len(extracted) > remaining:
                    warnings.append("Document text was truncated to stay within the normalization limit.")
                    break
            if extracted_texts and (local_files or self._looks_like_document_task(request)):
                document_text = "\n\n".join(extracted_texts).strip() or None

        return PreparedRuntimeInputs(
            request=replace(
                request,
                sample_path=sample_path,
                document_text=document_text,
                runtime_files=normalized_runtime_files,
            ),
            warnings=warnings,
        )

    def _looks_like_document_task(self, request: ExpertTaskRequest) -> bool:
        text = self._request_text(request)
        return any(marker.lower() in text for marker in self.DOCUMENT_TASK_MARKERS)

    def _looks_like_knowledge_task(self, request: ExpertTaskRequest) -> bool:
        text = self._request_text(request)
        if any(re.search(pattern, text, re.IGNORECASE) for pattern in self.KNOWLEDGE_NEGATION_PATTERNS):
            return False
        return any(marker.lower() in text for marker in self.KNOWLEDGE_TASK_MARKERS)

    @staticmethod
    def _request_text(request: ExpertTaskRequest) -> str:
        return f"{request.task}\n{request.validation_query}".lower()

    def _normalize_reference(self, item: RuntimeFileReference) -> RuntimeFileReference:
        if item.mime_type and item.file_kind and item.name:
            return item
        mime_type = item.mime_type
        if not mime_type and item.path:
            mime_type = mimetypes.guess_type(item.path)[0]
        if not mime_type and item.url:
            mime_type = mimetypes.guess_type(item.url)[0]
        file_kind = item.file_kind if item.file_kind and item.file_kind != FILE_KIND_UNKNOWN else self._infer_file_kind(item, mime_type)
        name = item.name
        if not name and item.path:
            name = Path(item.path).name
        return replace(
            item,
            mime_type=mime_type,
            file_kind=file_kind,
            name=name,
        )

    def _infer_file_kind(self, item: RuntimeFileReference, mime_type: str | None) -> str:
        suffix = ""
        candidate = item.path or item.url or ""
        if candidate:
            suffix = Path(candidate).suffix.lower()
        if suffix in self.TEXT_EXTENSIONS:
            return FILE_KIND_SPREADSHEET if suffix in {".csv", ".tsv"} else FILE_KIND_TEXT
        if suffix in self.CODE_EXTENSIONS:
            return FILE_KIND_CODE
        if suffix in self.DOCUMENT_EXTENSIONS:
            return FILE_KIND_DOCUMENT
        if suffix in self.SPREADSHEET_EXTENSIONS:
            return FILE_KIND_SPREADSHEET
        if suffix in self.IMAGE_EXTENSIONS:
            return FILE_KIND_IMAGE
        if suffix in self.AUDIO_EXTENSIONS:
            return FILE_KIND_AUDIO
        if suffix in self.VIDEO_EXTENSIONS:
            return FILE_KIND_VIDEO
        if suffix in self.ARCHIVE_EXTENSIONS:
            return FILE_KIND_ARCHIVE
        normalized_mime = (mime_type or "").lower()
        if normalized_mime.startswith("text/"):
            return FILE_KIND_TEXT
        if normalized_mime.startswith("image/"):
            return FILE_KIND_IMAGE
        if normalized_mime.startswith("audio/"):
            return FILE_KIND_AUDIO
        if normalized_mime.startswith("video/"):
            return FILE_KIND_VIDEO
        if "pdf" in normalized_mime or "word" in normalized_mime or "officedocument.wordprocessingml" in normalized_mime:
            return FILE_KIND_DOCUMENT
        if "sheet" in normalized_mime or "excel" in normalized_mime or "csv" in normalized_mime:
            return FILE_KIND_SPREADSHEET
        if normalized_mime:
            return FILE_KIND_BINARY
        return FILE_KIND_UNKNOWN

    def _extract_text(self, item: RuntimeFileReference) -> str | None:
        if not item.path:
            return None
        path = Path(item.path)
        if not path.exists() or not path.is_file():
            return None
        if item.file_kind in {FILE_KIND_TEXT, FILE_KIND_CODE}:
            return path.read_text(encoding="utf-8", errors="ignore")
        if item.file_kind == FILE_KIND_SPREADSHEET:
            return self._extract_spreadsheet_text(path)
        if item.file_kind == FILE_KIND_DOCUMENT:
            suffix = path.suffix.lower()
            if suffix == ".pdf":
                return self._extract_pdf_text(path)
            if suffix == ".docx":
                return self._extract_docx_text(path)
        return None

    def _extract_spreadsheet_text(self, path: Path) -> str | None:
        suffix = path.suffix.lower()
        if suffix in {".csv", ".tsv"}:
            delimiter = "\t" if suffix == ".tsv" else ","
            with path.open("r", encoding="utf-8", errors="ignore", newline="") as handle:
                reader = csv.reader(handle, delimiter=delimiter)
                rows = [", ".join(cell.strip() for cell in row if cell is not None) for row in reader]
            return "\n".join(row for row in rows if row).strip() or None
        try:
            from openpyxl import load_workbook  # type: ignore
        except ImportError:
            return None
        workbook = load_workbook(filename=path, read_only=True, data_only=True)
        try:
            lines: list[str] = []
            for sheet in workbook.worksheets:
                lines.append(f"# {sheet.title}")
                for row in sheet.iter_rows(values_only=True):
                    values = [str(cell).strip() for cell in row if cell is not None and str(cell).strip()]
                    if values:
                        lines.append(" | ".join(values))
            return "\n".join(lines).strip() or None
        finally:
            workbook.close()

    @staticmethod
    def _extract_pdf_text(path: Path) -> str | None:
        try:
            from pypdf import PdfReader  # type: ignore
        except ImportError:
            return None
        reader = PdfReader(str(path))
        texts = [(page.extract_text() or "").strip() for page in reader.pages]
        return "\n\n".join(text for text in texts if text).strip() or None

    @staticmethod
    def _extract_docx_text(path: Path) -> str | None:
        try:
            from docx import Document  # type: ignore
        except ImportError:
            return None
        document = Document(str(path))
        paragraphs = [paragraph.text.strip() for paragraph in document.paragraphs if paragraph.text.strip()]
        tables: list[str] = []
        for table in document.tables:
            for row in table.rows:
                values = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if values:
                    tables.append(" | ".join(values))
        return "\n".join([*paragraphs, *tables]).strip() or None

    @staticmethod
    def runtime_files_from_paths(paths: list[Path]) -> list[RuntimeFileReference]:
        items: list[RuntimeFileReference] = []
        for path in paths:
            items.append(RuntimeFileReference(path=str(path)))
        return items

    @staticmethod
    def runtime_files_from_payload(payload: Any) -> list[RuntimeFileReference]:
        if not isinstance(payload, list):
            raise ValueError("runtime_files must be a list.")
        items: list[RuntimeFileReference] = []
        for item in payload:
            if isinstance(item, RuntimeFileReference):
                items.append(item)
                continue
            if not isinstance(item, dict):
                raise ValueError("runtime_files items must be objects.")
            items.append(RuntimeFileReference.from_mapping(item))
        return items

    @staticmethod
    def parse_runtime_files_json(raw: str) -> list[RuntimeFileReference]:
        payload = json.loads(raw)
        return RuntimeFileIngestionService.runtime_files_from_payload(payload)
