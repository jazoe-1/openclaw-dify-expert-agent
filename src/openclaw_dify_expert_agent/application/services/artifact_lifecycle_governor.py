from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from openclaw_dify_expert_agent.domain.expert import WorkflowArtifactRecord
from openclaw_dify_expert_agent.domain.runtime_inputs import RUNTIME_FILE_MODE_DATASET_BOUND


ARTIFACT_LIFECYCLE_ACTIVE = "active"
ARTIFACT_LIFECYCLE_REVIEW = "review"
ARTIFACT_LIFECYCLE_QUARANTINED = "quarantined"
ARTIFACT_LIFECYCLE_RETIRED = "retired"


@dataclass(slots=True)
class ArtifactLifecycleAssessment:
    status: str
    reason: str
    checked_at: str
    tags: list[str]
    reuse_allowed: bool


class ArtifactLifecycleGovernorService:
    def __init__(
        self,
        *,
        stale_after_days: int = 14,
        retire_after_days: int = 45,
        minimum_quality_score: float = 0.72,
    ) -> None:
        self._stale_after_days = max(1, stale_after_days)
        self._retire_after_days = max(self._stale_after_days + 1, retire_after_days)
        self._minimum_quality_score = minimum_quality_score

    def assess(
        self,
        artifact: WorkflowArtifactRecord,
        *,
        now: datetime | None = None,
    ) -> ArtifactLifecycleAssessment:
        current = now or datetime.now(UTC)
        checked_at = current.isoformat()
        tags: list[str] = []

        if artifact.bound_dataset_ids:
            tags.append("dataset-bound")
        if artifact.bound_tool_ids:
            tags.append("tool-bound")
        if artifact.input_contract.reusable_with_new_file_inputs:
            tags.append("reusable-input-contract")
        if artifact.input_contract.runtime_file_mode == RUNTIME_FILE_MODE_DATASET_BOUND:
            tags.append("dataset-runtime-mode")

        age_days = self._age_days(artifact=artifact, now=current)
        if age_days is not None and age_days >= self._stale_after_days:
            tags.append("stale")
        if artifact.last_quality_gate_passed:
            tags.append("quality-pass")
        if artifact.last_quality_gate_passed is False:
            tags.append("quality-fail")
        if artifact.published_certified is True:
            tags.append("published-certified")
        elif artifact.published_certified is False:
            tags.append("published-certification-failed")
        elif artifact.published:
            tags.append("legacy-certification-missing")
        for tag in artifact.lifecycle_tags:
            normalized = str(tag).strip()
            if normalized and normalized not in tags:
                tags.append(normalized)

        if artifact.lifecycle_status == ARTIFACT_LIFECYCLE_QUARANTINED and "migration-drift" in tags:
            return ArtifactLifecycleAssessment(
                status=ARTIFACT_LIFECYCLE_QUARANTINED,
                reason=(
                    artifact.lifecycle_reason
                    or "Artifact failed migration readiness checks and should not be reused until dependencies are rebound."
                ),
                checked_at=checked_at,
                tags=tags,
                reuse_allowed=False,
            )

        if not artifact.published:
            return ArtifactLifecycleAssessment(
                status=ARTIFACT_LIFECYCLE_REVIEW,
                reason="Artifact is not published yet and should not be reused as a stable asset.",
                checked_at=checked_at,
                tags=tags,
                reuse_allowed=False,
            )

        if artifact.published_certified is False:
            return ArtifactLifecycleAssessment(
                status=ARTIFACT_LIFECYCLE_QUARANTINED,
                reason="Artifact failed published-runtime certification and should not be reused.",
                checked_at=checked_at,
                tags=tags,
                reuse_allowed=False,
            )

        if artifact.last_quality_gate_passed is False or (artifact.last_run_status or "").lower() in {"failed", "error"}:
            return ArtifactLifecycleAssessment(
                status=ARTIFACT_LIFECYCLE_QUARANTINED,
                reason="Recent execution or quality gate failed; quarantine the artifact before reuse.",
                checked_at=checked_at,
                tags=tags,
                reuse_allowed=False,
            )

        if age_days is not None and age_days >= self._retire_after_days and artifact.reuse_count <= 0:
            return ArtifactLifecycleAssessment(
                status=ARTIFACT_LIFECYCLE_RETIRED,
                reason="Artifact has been stale for too long without reuse signals.",
                checked_at=checked_at,
                tags=tags,
                reuse_allowed=False,
            )

        if artifact.last_quality_score is None:
            tags.append("legacy-quality-missing")
            return ArtifactLifecycleAssessment(
                status=ARTIFACT_LIFECYCLE_ACTIVE,
                reason="Artifact predates lifecycle governance; allow reuse but mark it for later revalidation.",
                checked_at=checked_at,
                tags=tags,
                reuse_allowed=True,
            )

        if artifact.last_quality_score < self._minimum_quality_score:
            return ArtifactLifecycleAssessment(
                status=ARTIFACT_LIFECYCLE_REVIEW,
                reason="Artifact quality score is below the stable reuse threshold.",
                checked_at=checked_at,
                tags=tags,
                reuse_allowed=False,
            )

        if age_days is not None and age_days >= self._stale_after_days:
            return ArtifactLifecycleAssessment(
                status=ARTIFACT_LIFECYCLE_REVIEW,
                reason="Artifact is stale and should be revalidated before reuse.",
                checked_at=checked_at,
                tags=tags,
                reuse_allowed=False,
            )

        return ArtifactLifecycleAssessment(
            status=ARTIFACT_LIFECYCLE_ACTIVE,
            reason="Artifact is published, recent, and passed the latest quality gate.",
            checked_at=checked_at,
            tags=tags,
            reuse_allowed=True,
        )

    def apply(
        self,
        artifact: WorkflowArtifactRecord,
        *,
        now: datetime | None = None,
    ) -> WorkflowArtifactRecord:
        assessment = self.assess(artifact, now=now)
        updated = WorkflowArtifactRecord.from_mapping(artifact.to_mapping())
        updated.lifecycle_status = assessment.status
        updated.lifecycle_reason = assessment.reason
        updated.lifecycle_checked_at = assessment.checked_at
        updated.lifecycle_tags = assessment.tags
        return updated

    @staticmethod
    def reuse_allowed(artifact: WorkflowArtifactRecord) -> bool:
        return artifact.lifecycle_status == ARTIFACT_LIFECYCLE_ACTIVE

    @staticmethod
    def _age_days(*, artifact: WorkflowArtifactRecord, now: datetime) -> int | None:
        candidate = artifact.updated_at or artifact.last_quality_checked_at or artifact.created_at
        if not candidate:
            return None
        try:
            parsed = datetime.fromisoformat(candidate.replace("Z", "+00:00"))
        except ValueError:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return max(0, (now - parsed.astimezone(UTC)).days)
