from __future__ import annotations


class RuntimeSelfHealingService:
    TRANSIENT_MARKERS = (
        "timeout",
        "timed out",
        "connection",
        "connect",
        "reset",
        "temporarily unavailable",
        "503",
        "502",
        "504",
        "gateway",
        "stream closed",
    )

    def __init__(self, *, max_retries: int = 1) -> None:
        self._max_retries = max(0, max_retries)

    def should_retry_draft_run(self, *, probe, events: list[dict[str, object]], attempt_index: int) -> bool:
        if attempt_index >= self._max_retries:
            return False
        if getattr(probe, "status", None).value == "error":
            return self._looks_transient(getattr(probe, "detail", ""))
        final = next((item for item in reversed(events) if item.get("event") == "workflow_finished"), None)
        if final is None:
            return True
        data = final.get("data") or {}
        return not bool(data.get("status"))

    def should_retry_published_run(self, *, probe, payload: dict[str, object] | None, attempt_index: int) -> bool:
        if attempt_index >= self._max_retries:
            return False
        if getattr(probe, "status", None).value == "error":
            return self._looks_transient(getattr(probe, "detail", ""))
        raw_payload = payload or {}
        data = raw_payload.get("data") if isinstance(raw_payload.get("data"), dict) else {}
        status = str(data.get("status") or "").strip().lower()
        if not status:
            return True
        if status == "failed":
            return self._looks_transient(str(data.get("error") or ""))
        return False

    def _looks_transient(self, detail: str) -> bool:
        lowered = str(detail or "").lower()
        return any(marker in lowered for marker in self.TRANSIENT_MARKERS)
