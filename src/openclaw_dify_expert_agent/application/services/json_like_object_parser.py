from __future__ import annotations

import json
import re
from typing import Any


_CODE_FENCE_RE = re.compile(r"```(?:json|JSON)?\s*(.*?)\s*```", re.DOTALL)


def parse_first_json_object(text: str) -> dict[str, Any] | None:
    decoder = json.JSONDecoder()
    for candidate in _candidate_texts(text):
        stripped = candidate.strip()
        if not stripped:
            continue
        try:
            payload = json.loads(stripped)
        except json.JSONDecodeError:
            payload = None
        if isinstance(payload, dict):
            return payload
        for index, char in enumerate(stripped):
            if char != "{":
                continue
            try:
                payload, _ = decoder.raw_decode(stripped[index:])
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict):
                return payload
    return None


def extract_json_like_field(text: str, *, field_name: str, field_names: list[str]) -> str | None:
    candidates = _candidate_texts(text)
    targeted = [
        candidate
        for candidate in candidates
        if f'"{field_name}"' in candidate and any(f'"{item}"' in candidate for item in field_names)
    ]
    ordered = [*targeted, *[candidate for candidate in candidates if candidate not in targeted]]
    pattern = _field_pattern(field_name=field_name, field_names=field_names)
    for candidate in ordered:
        object_text = _extract_object_slice(candidate)
        if not object_text:
            continue
        match = pattern.search(object_text)
        if match is not None:
            return match.group("value").strip().rstrip(",")
    return None


def decode_json_like_string(raw: str | None) -> str | None:
    candidate = _normalize_raw_fragment(raw)
    if candidate is None:
        return None
    try:
        payload = json.loads(candidate)
    except json.JSONDecodeError:
        if candidate.startswith('"'):
            candidate = candidate[1:]
        if candidate.endswith('"'):
            candidate = candidate[:-1]
        normalized = _decode_loose_string(candidate).strip()
        return normalized or None
    if payload is None:
        return None
    normalized = str(payload).strip()
    return normalized or None


def decode_json_like_string_list(raw: str | None) -> list[str]:
    candidate = _normalize_raw_fragment(raw)
    if candidate is None:
        return []
    try:
        payload = json.loads(candidate)
    except json.JSONDecodeError:
        return _decode_loose_string_list(candidate)
    if isinstance(payload, list):
        return [str(item).strip() for item in payload if str(item).strip()]
    if payload is None:
        return []
    normalized = str(payload).strip()
    return [normalized] if normalized else []


def decode_json_like_bool(raw: str | None) -> bool | None:
    candidate = _normalize_raw_fragment(raw)
    if candidate is None:
        return None
    try:
        payload = json.loads(candidate)
    except json.JSONDecodeError:
        lowered = candidate.lower()
        if re.search(r"\btrue\b", lowered):
            return True
        if re.search(r"\bfalse\b", lowered):
            return False
        return None
    if isinstance(payload, bool):
        return payload
    if isinstance(payload, str):
        lowered = payload.strip().lower()
        if lowered == "true":
            return True
        if lowered == "false":
            return False
    return None


def decode_json_like_int(raw: str | None) -> int | None:
    candidate = _normalize_raw_fragment(raw)
    if candidate is None:
        return None
    try:
        payload = json.loads(candidate)
    except json.JSONDecodeError:
        match = re.search(r"-?\d+", candidate)
        return None if match is None else int(match.group(0))
    if isinstance(payload, bool):
        return None
    if isinstance(payload, int):
        return payload
    if isinstance(payload, float):
        return int(payload)
    if isinstance(payload, str):
        match = re.search(r"-?\d+", payload)
        return None if match is None else int(match.group(0))
    return None


def decode_json_like_float(raw: str | None) -> float | None:
    candidate = _normalize_raw_fragment(raw)
    if candidate is None:
        return None
    try:
        payload = json.loads(candidate)
    except json.JSONDecodeError:
        match = re.search(r"-?\d+(?:\.\d+)?", candidate)
        return None if match is None else float(match.group(0))
    if isinstance(payload, bool):
        return None
    if isinstance(payload, (int, float)):
        return float(payload)
    if isinstance(payload, str):
        match = re.search(r"-?\d+(?:\.\d+)?", payload)
        return None if match is None else float(match.group(0))
    return None


def _candidate_texts(text: str) -> list[str]:
    stripped = str(text or "").strip()
    candidates: list[str] = []
    if stripped:
        candidates.append(stripped)
    for match in _CODE_FENCE_RE.finditer(stripped):
        candidate = match.group(1).strip()
        if candidate and candidate not in candidates:
            candidates.append(candidate)
    return candidates


def _extract_object_slice(candidate: str) -> str:
    stripped = str(candidate or "").strip()
    if not stripped:
        return ""
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start < 0 or end <= start:
        return stripped
    return stripped[start : end + 1]


def _field_pattern(*, field_name: str, field_names: list[str]) -> re.Pattern[str]:
    follow_fields = [item for item in field_names if item != field_name]
    if follow_fields:
        tail = "|".join(re.escape(item) for item in follow_fields)
        ending = rf',\s*"(?:(?:{tail}))"\s*:|,?\s*\}}'
    else:
        ending = r",?\s*\}"
    return re.compile(
        rf'"{re.escape(field_name)}"\s*:\s*(?P<value>.+?)(?={ending})',
        re.DOTALL,
    )


def _normalize_raw_fragment(raw: str | None) -> str | None:
    candidate = str(raw or "").strip()
    if not candidate or candidate.lower() == "null":
        return None
    return candidate.rstrip(",")


def _decode_loose_string(value: str) -> str:
    normalized = str(value or "")
    replacements = {
        r"\\": "\\",
        r"\/": "/",
        r"\"": '"',
        r"\n": "\n",
        r"\r": "\r",
        r"\t": "\t",
    }
    for source, target in replacements.items():
        normalized = normalized.replace(source, target)
    return normalized


def _decode_loose_string_list(candidate: str) -> list[str]:
    normalized = candidate.strip()
    if not normalized:
        return []
    if normalized.startswith("["):
        normalized = normalized[1:]
    if normalized.endswith("]"):
        normalized = normalized[:-1]
    if not normalized.strip():
        return []
    parts = re.split(r',(?=\s*")', normalized)
    values: list[str] = []
    for part in parts:
        item = part.strip().rstrip(",")
        if not item:
            continue
        if item.startswith('"'):
            item = item[1:]
        if item.endswith('"'):
            item = item[:-1]
        decoded = _decode_loose_string(item).strip()
        if decoded:
            values.append(decoded)
    return values
