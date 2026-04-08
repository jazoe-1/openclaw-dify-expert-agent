from openclaw_dify_expert_agent.application.services.artifact_lifecycle_governor import (
    ARTIFACT_LIFECYCLE_ACTIVE,
    ARTIFACT_LIFECYCLE_QUARANTINED,
    ARTIFACT_LIFECYCLE_RETIRED,
    ArtifactLifecycleGovernorService,
)
from openclaw_dify_expert_agent.domain.expert import WorkflowArtifactRecord


def test_governor_allows_legacy_published_artifact_without_quality_score() -> None:
    artifact = WorkflowArtifactRecord(
        record_id="legacy",
        blueprint_id="knowledge-native-zh",
        scenario="knowledge",
        app_id="app-1",
        app_name="Legacy Artifact",
        mode="workflow",
        validation_query="query",
        published=True,
    )

    updated = ArtifactLifecycleGovernorService().apply(artifact)

    assert updated.lifecycle_status == ARTIFACT_LIFECYCLE_ACTIVE
    assert "legacy-quality-missing" in updated.lifecycle_tags


def test_governor_quarantines_failed_artifact() -> None:
    artifact = WorkflowArtifactRecord(
        record_id="bad",
        blueprint_id="knowledge-native-zh",
        scenario="knowledge",
        app_id="app-1",
        app_name="Bad Artifact",
        mode="workflow",
        validation_query="query",
        published=True,
        last_run_status="failed",
        last_quality_gate_passed=False,
    )

    updated = ArtifactLifecycleGovernorService().apply(artifact)

    assert updated.lifecycle_status == ARTIFACT_LIFECYCLE_QUARANTINED


def test_governor_retires_stale_unused_artifact() -> None:
    artifact = WorkflowArtifactRecord(
        record_id="old",
        blueprint_id="knowledge-native-zh",
        scenario="knowledge",
        app_id="app-1",
        app_name="Old Artifact",
        mode="workflow",
        validation_query="query",
        published=True,
        last_quality_score=0.93,
        last_quality_gate_passed=True,
        updated_at="2026-01-01T00:00:00+00:00",
    )

    updated = ArtifactLifecycleGovernorService().apply(artifact)

    assert updated.lifecycle_status == ARTIFACT_LIFECYCLE_RETIRED


def test_governor_quarantines_published_artifact_that_failed_certification() -> None:
    artifact = WorkflowArtifactRecord(
        record_id="cert-bad",
        blueprint_id="knowledge-api-zh",
        scenario="knowledge",
        app_id="app-1",
        app_name="Cert Bad Artifact",
        mode="workflow",
        validation_query="query",
        published=True,
        published_certified=False,
        last_quality_score=0.93,
        last_quality_gate_passed=True,
    )

    updated = ArtifactLifecycleGovernorService().apply(artifact)

    assert updated.lifecycle_status == ARTIFACT_LIFECYCLE_QUARANTINED
    assert "published-certification-failed" in updated.lifecycle_tags


def test_governor_preserves_migration_drift_quarantine() -> None:
    artifact = WorkflowArtifactRecord(
        record_id="migration-drift",
        blueprint_id="knowledge-api-zh",
        scenario="knowledge",
        app_id="app-1",
        app_name="Migration Drift Artifact",
        mode="workflow",
        validation_query="query",
        published=True,
        last_quality_score=0.93,
        last_quality_gate_passed=True,
        lifecycle_status=ARTIFACT_LIFECYCLE_QUARANTINED,
        lifecycle_reason="Artifact failed migration readiness checks.",
        lifecycle_tags=["migration-drift", "migration:missing_dataset"],
    )

    updated = ArtifactLifecycleGovernorService().apply(artifact)

    assert updated.lifecycle_status == ARTIFACT_LIFECYCLE_QUARANTINED
    assert updated.lifecycle_reason == "Artifact failed migration readiness checks."
    assert "migration-drift" in updated.lifecycle_tags
