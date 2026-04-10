from __future__ import annotations

import re

SECTION_NOISE_CHARS = " ：:;；,.，。 "
SECTION_SPLIT_RE = re.compile(r"[、,，/|；;]+")
SECTION_ORDINAL_PREFIX_RE = re.compile(
    r"^(?:第?\s*)?[一二三四五六七八九十百零两0-9]+\s*(?:段|部分|节|章节)\s*",
    re.IGNORECASE,
)
SECTION_COUNT_SUFFIX_RE = re.compile(
    r"\s*(?:第?\s*)?[一二三四五六七八九十百零两0-9]+\s*(?:段|部分)\s*"
    r"(?:输出|展开|组织|撰写|回答)?\s*$",
    re.IGNORECASE,
)
SECTION_ACTION_SUFFIX_RE = re.compile(r"\s*(?:输出|展开|组织|撰写|回答)\s*$", re.IGNORECASE)
EXPLICIT_SECTION_PATTERNS = (
    re.compile(
        r"(?:按|按照|请按|请严格按|必须按|必须严格按)(?:以下)?\s*[:：]?\s*"
        r"(?P<body>[^\n]{4,160}?)"
        r"(?:\s*(?:第?\s*)?[一二三四五六七八九十百零两0-9]+\s*(?:段|部分))?"
        r"(?:输出|展开|组织|撰写|回答)",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:sections?|章节|部分)\s*[:：]?\s*(?P<body>[^\n]{4,160})",
        re.IGNORECASE,
    ),
)


def normalize_response_section_name(value: str) -> str:
    candidate = re.sub(r"[“”\"'`]", "", str(value or ""))
    candidate = re.sub(r"\s+", " ", candidate).strip(SECTION_NOISE_CHARS)
    if not candidate:
        return ""
    candidate = SECTION_ORDINAL_PREFIX_RE.sub("", candidate)
    candidate = SECTION_COUNT_SUFFIX_RE.sub("", candidate)
    candidate = SECTION_ACTION_SUFFIX_RE.sub("", candidate)
    return candidate.strip(SECTION_NOISE_CHARS)


def normalize_response_sections(response_sections: list[str] | None) -> list[str]:
    normalized: list[str] = []
    seen: set[str] = set()
    for item in response_sections or []:
        section = normalize_response_section_name(str(item))
        if not section:
            continue
        key = section.lower()
        if key in seen:
            continue
        seen.add(key)
        normalized.append(section)
    return normalized


def extract_explicit_response_sections(text: str) -> list[str]:
    compact_text = (text or "").strip()
    if not compact_text:
        return []
    for pattern in EXPLICIT_SECTION_PATTERNS:
        for match in pattern.finditer(compact_text):
            body = str(match.group("body") or "").strip()
            if not body:
                continue
            parts = [normalize_response_section_name(item) for item in SECTION_SPLIT_RE.split(body)]
            sections: list[str] = []
            seen: set[str] = set()
            for item in parts:
                if len(item) < 2 or len(item) > 24:
                    continue
                key = item.lower()
                if key in seen:
                    continue
                seen.add(key)
                sections.append(item)
            if 2 <= len(sections) <= 8:
                return sections
    return []
