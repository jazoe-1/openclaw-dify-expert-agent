import json
from pathlib import Path

import pytest

from openclaw_dify_expert_agent.application.services.component_library import (
    ComponentLibraryService,
)
from openclaw_dify_expert_agent.domain.workflow import MinimalWorkflowResult
from openclaw_dify_expert_agent.domain.workflow_spec import WorkflowSpecResult


class FakeMinimalWorkflow:
    def __init__(self) -> None:
        self.requests = []

    def build_and_validate(self, request):
        self.requests.append(request)
        return MinimalWorkflowResult(
            app_id="minimal-app",
            app_name=request.app_name,
            mode="workflow",
            model_provider="provider",
            model_name="model",
            draft_hash="draft-minimal",
            run_status="succeeded",
            run_outputs={"text": "ok"},
        )


class FakeHttpWorkflow:
    def __init__(self) -> None:
        self.requests = []

    def build_and_validate(self, **kwargs):
        self.requests.append(kwargs)
        return WorkflowSpecResult(
            app_id="http-app",
            app_name=kwargs["app_name"],
            mode="workflow",
            draft_hash="draft-http",
            run_status="succeeded",
            run_outputs={"text": "ok"},
        )


class FakeLongTextWorkflow:
    def __init__(self) -> None:
        self.requests = []

    def build_and_validate(self, **kwargs):
        self.requests.append(kwargs)
        return WorkflowSpecResult(
            app_id="long-text-app",
            app_name=kwargs["app_name"],
            mode="workflow",
            draft_hash="draft-long-text",
            run_status="succeeded",
            run_outputs={"text": "ok", "structured_output": {"执行摘要": "ok"}},
        )


def test_component_library_lists_all_requested_templates() -> None:
    service = ComponentLibraryService()

    items = service.list_templates()
    component_ids = {item.component_id for item in items}

    assert "similar-question-zh" in component_ids
    assert "reading-comprehension-qa-zh" in component_ids
    assert "document-parse-http" in component_ids
    assert "table-extract-http" in component_ids
    assert "asr-http" in component_ids
    assert "tts-http" in component_ids
    assert "long-text-analysis-zh" in component_ids
    assert "ocr-http" in component_ids
    assert "official-document-format-zh" in component_ids
    assert "multi-turn-rewrite-zh" in component_ids


def test_component_library_generates_bundle_files(tmp_path: Path) -> None:
    template_path = tmp_path / "component_hub.py"
    template_path.write_text("print('component hub')\n", encoding="utf-8")

    service = ComponentLibraryService(service_template_path=template_path)
    bundle_dir = service.generate_bundle(
        output_dir=tmp_path / "bundle",
        service_base_url="http://host.docker.internal:18921",
    )

    catalog_path = bundle_dir / "component-catalog.json"
    similar_task_path = bundle_dir / "tasks" / "similar-question-zh.json"
    long_text_task_path = bundle_dir / "tasks" / "long-text-analysis-zh.json"
    ocr_task_path = bundle_dir / "tasks" / "ocr-http.json"
    service_copy_path = bundle_dir / "services" / "component_hub.py"
    readme_path = bundle_dir / "README.md"
    boundaries_path = bundle_dir / "SCENARIO-BOUNDARIES.md"

    assert catalog_path.exists()
    assert similar_task_path.exists()
    assert long_text_task_path.exists()
    assert ocr_task_path.exists()
    assert service_copy_path.exists()
    assert readme_path.exists()
    assert boundaries_path.exists()

    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    component_ids = {item["component_id"] for item in catalog}
    assert "similar-question-zh" in component_ids
    assert "ocr-http" in component_ids
    assert "long-text-analysis-zh" in component_ids

    similar_catalog = next(item for item in catalog if item["component_id"] == "similar-question-zh")
    assert similar_catalog["enterprise_objective"]
    assert similar_catalog["llm_problem_focus"]
    assert similar_catalog["supported_scenarios"]
    assert similar_catalog["non_goals"]
    assert similar_catalog["input_requirements"]
    assert similar_catalog["output_requirements"]
    assert similar_catalog["risk_controls"]

    similar_task = json.loads(similar_task_path.read_text(encoding="utf-8"))
    assert similar_task["enterprise_objective"]
    assert similar_task["llm_problem_focus"]
    assert similar_task["supported_scenarios"]
    assert similar_task["non_goals"]
    assert similar_task["input_requirements"]
    assert similar_task["output_requirements"]
    assert similar_task["risk_controls"]
    assert similar_task["minimal_request"]["system_prompt"]

    long_text_task = json.loads(long_text_task_path.read_text(encoding="utf-8"))
    assert long_text_task["advanced_request"]["workflow_builder_id"] == "long-text-analysis"
    assert "document_text" in long_text_task["validation_inputs"]
    assert long_text_task["generation_mode"] == "advanced-workflow"

    ocr_task = json.loads(ocr_task_path.read_text(encoding="utf-8"))
    assert ocr_task["http_request"]["service_url_template"].startswith("http://host.docker.internal:18921/ocr")
    boundaries_markdown = boundaries_path.read_text(encoding="utf-8")
    assert "similar-question-zh" in boundaries_markdown
    assert "enterprise_objective" in boundaries_markdown
    assert "risk_controls" in boundaries_markdown


def test_component_library_builds_minimal_http_and_advanced_components() -> None:
    minimal_workflow = FakeMinimalWorkflow()
    http_workflow = FakeHttpWorkflow()
    long_text_workflow = FakeLongTextWorkflow()
    service = ComponentLibraryService(
        minimal_workflow=minimal_workflow,
        http_workflow=http_workflow,
        long_text_workflow=long_text_workflow,
    )

    results = service.build_components(
        component_ids=["similar-question-zh", "ocr-http", "long-text-analysis-zh"],
        service_base_url="http://host.docker.internal:18921",
        app_name_prefix="OCDE ",
        publish=True,
        model_profile="balanced_text",
    )

    assert len(results) == 3
    assert minimal_workflow.requests
    assert http_workflow.requests
    assert long_text_workflow.requests
    assert minimal_workflow.requests[0].app_name.startswith("OCDE ")
    assert http_workflow.requests[0]["app_name"].startswith("OCDE ")
    assert long_text_workflow.requests[0]["app_name"].startswith("OCDE ")
    assert http_workflow.requests[0]["service_url_template"].startswith("http://host.docker.internal:18921/ocr")
    assert http_workflow.requests[0]["publish"] is True
    assert "document_text" in long_text_workflow.requests[0]["validation_inputs"]
    assert long_text_workflow.requests[0]["publish"] is True


def test_component_library_rejects_unknown_component_ids() -> None:
    service = ComponentLibraryService()

    with pytest.raises(ValueError, match="Unknown component ids"):
        service.build_components(
            component_ids=["missing-component"],
            service_base_url="http://host.docker.internal:18921",
        )
