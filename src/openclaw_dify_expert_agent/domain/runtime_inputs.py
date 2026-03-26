from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


FILE_KIND_TEXT = "text"
FILE_KIND_DOCUMENT = "document"
FILE_KIND_SPREADSHEET = "spreadsheet"
FILE_KIND_CODE = "code"
FILE_KIND_IMAGE = "image"
FILE_KIND_AUDIO = "audio"
FILE_KIND_VIDEO = "video"
FILE_KIND_ARCHIVE = "archive"
FILE_KIND_BINARY = "binary"
FILE_KIND_UNKNOWN = "unknown"

RUNTIME_FILE_MODE_NONE = "none"
RUNTIME_FILE_MODE_DIRECT = "direct"
RUNTIME_FILE_MODE_NORMALIZE_TO_TEXT = "normalize_to_text"
RUNTIME_FILE_MODE_DATASET_BOUND = "dataset_bound"


@dataclass(slots=True)
class RuntimeFileReference:
    path: str | None = None
    url: str | None = None
    name: str = ""
    mime_type: str | None = None
    file_kind: str | None = None
    upload_file_id: str | None = None
    input_name: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.path = self._normalized(self.path)
        self.url = self._normalized(self.url)
        self.name = self._normalized(self.name) or self._derived_name()
        self.mime_type = self._normalized(self.mime_type)
        self.file_kind = self._normalized(self.file_kind) or FILE_KIND_UNKNOWN
        self.upload_file_id = self._normalized(self.upload_file_id)
        self.input_name = self._normalized(self.input_name)
        self.metadata = {
            str(key): value
            for key, value in self.metadata.items()
            if str(key).strip()
        }
        if not any((self.path, self.url, self.upload_file_id)):
            raise ValueError("RuntimeFileReference requires path, url, or upload_file_id.")

    @staticmethod
    def _normalized(value: str | None) -> str | None:
        if value is None:
            return None
        normalized = str(value).strip()
        return normalized or None

    def _derived_name(self) -> str:
        if self.path:
            return Path(self.path).name
        if self.url:
            parsed = urlparse(self.url)
            if parsed.path:
                candidate = Path(parsed.path).name
                if candidate:
                    return candidate
        if self.upload_file_id:
            return self.upload_file_id
        return ""

    def to_mapping(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "url": self.url,
            "name": self.name,
            "mime_type": self.mime_type,
            "file_kind": self.file_kind,
            "upload_file_id": self.upload_file_id,
            "input_name": self.input_name,
            "metadata": self.metadata,
        }

    @classmethod
    def from_mapping(cls, payload: dict[str, Any]) -> "RuntimeFileReference":
        return cls(
            path=payload.get("path"),
            url=payload.get("url"),
            name=str(payload.get("name") or "").strip(),
            mime_type=payload.get("mime_type"),
            file_kind=payload.get("file_kind"),
            upload_file_id=payload.get("upload_file_id"),
            input_name=str(payload.get("input_name") or "").strip(),
            metadata=payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {},
        )

    def dify_file_type(self) -> str:
        if self.file_kind == FILE_KIND_IMAGE:
            return "image"
        if self.file_kind == FILE_KIND_AUDIO:
            return "audio"
        if self.file_kind == FILE_KIND_VIDEO:
            return "video"
        if self.file_kind in {FILE_KIND_TEXT, FILE_KIND_DOCUMENT, FILE_KIND_SPREADSHEET, FILE_KIND_CODE}:
            return "document"
        return "custom"

    def to_dify_payload(self) -> dict[str, Any]:
        if self.url:
            return {
                "type": self.dify_file_type(),
                "transfer_method": "remote_url",
                "url": self.url,
            }
        if self.upload_file_id:
            return {
                "type": self.dify_file_type(),
                "transfer_method": "local_file",
                "upload_file_id": self.upload_file_id,
            }
        raise ValueError("RuntimeFileReference must be uploaded before converting a local path to Dify payload.")


@dataclass(slots=True)
class WorkflowInputContract:
    accepted_inputs: list[str] = field(default_factory=list)
    accepts_runtime_files: bool = False
    supported_file_kinds: list[str] = field(default_factory=list)
    runtime_file_mode: str = RUNTIME_FILE_MODE_NONE
    reusable_with_new_file_inputs: bool = True
    notes: list[str] = field(default_factory=list)
    version: str = "1"

    def __post_init__(self) -> None:
        self.accepted_inputs = [str(item).strip() for item in self.accepted_inputs if str(item).strip()]
        self.supported_file_kinds = [
            str(item).strip()
            for item in self.supported_file_kinds
            if str(item).strip()
        ]
        self.notes = [str(item).strip() for item in self.notes if str(item).strip()]
        self.runtime_file_mode = str(self.runtime_file_mode or RUNTIME_FILE_MODE_NONE).strip() or RUNTIME_FILE_MODE_NONE
        self.version = str(self.version or "1").strip() or "1"

    def to_mapping(self) -> dict[str, Any]:
        return {
            "accepted_inputs": self.accepted_inputs,
            "accepts_runtime_files": self.accepts_runtime_files,
            "supported_file_kinds": self.supported_file_kinds,
            "runtime_file_mode": self.runtime_file_mode,
            "reusable_with_new_file_inputs": self.reusable_with_new_file_inputs,
            "notes": self.notes,
            "version": self.version,
        }

    @classmethod
    def from_mapping(cls, payload: dict[str, Any] | None) -> "WorkflowInputContract":
        if not isinstance(payload, dict):
            return cls()
        return cls(
            accepted_inputs=payload.get("accepted_inputs") or [],
            accepts_runtime_files=bool(payload.get("accepts_runtime_files", False)),
            supported_file_kinds=payload.get("supported_file_kinds") or [],
            runtime_file_mode=payload.get("runtime_file_mode") or RUNTIME_FILE_MODE_NONE,
            reusable_with_new_file_inputs=bool(payload.get("reusable_with_new_file_inputs", True)),
            notes=payload.get("notes") or [],
            version=payload.get("version") or "1",
        )
