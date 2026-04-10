from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
import re
from typing import Any

import httpx

from openclaw_dify_expert_agent.domain.expert import (
    CapabilityBlueprint,
    ExpertTaskRequest,
    ExplorationMemory,
    TaskRouteDecision,
)
from openclaw_dify_expert_agent.domain.quality import ExpertQualityEvaluation
from openclaw_dify_expert_agent.domain.task_execution import (
    TaskExecutionRun,
    TaskStageExecutionRecord,
)
from openclaw_dify_expert_agent.domain.workflow_spec import WorkflowSpecResult


class TaskStageOrchestratorService:
    BACKTICK_ANCHOR_RE = re.compile(r"`[^`\n]{2,120}`")
    HTTP_ROUTE_ANCHOR_RE = re.compile(r"(?i)\b(?:get|post|put|patch|delete)\s+/[a-z0-9_./{}:-]{3,160}")
    API_PATH_ANCHOR_RE = re.compile(r"/api/[A-Za-z0-9_./{}:-]{3,160}")
    FILE_ANCHOR_RE = re.compile(r"(?i)\b(?:[\w.-]+[\\/])*[\w.-]+\.(?:md|txt|json|ya?ml|toml|env|ini|cfg|conf|py|ps1|sh)\b")
    ENV_VAR_ANCHOR_RE = re.compile(r"\b[A-Z][A-Z0-9_]{5,}\b")
    COMMAND_ANCHOR_RE = re.compile(r"(?i)\bocde(?:\s+[a-z0-9_.-]+){0,4}\b")
    SNAKE_CASE_ANCHOR_RE = re.compile(r"\b[a-z][a-z0-9]*(?:_[a-z0-9]+){1,6}\b")

    def __init__(self, *, http_timeout_seconds: float = 8.0) -> None:
        self._http_timeout_seconds = max(2.0, http_timeout_seconds)

    def prepare(
        self,
        *,
        request: ExpertTaskRequest,
        route: TaskRouteDecision,
        exploration_memory: ExplorationMemory | None,
        available_blueprints: list[CapabilityBlueprint] | None = None,
    ) -> TaskExecutionRun | None:
        plan = route.task_execution_plan
        if plan is None or not plan.stages:
            return None

        records: list[TaskStageExecutionRecord] = []
        warnings: list[str] = []
        for stage in plan.stages:
            binding = self._stage_binding(
                stage_id=stage.stage_id,
                stage_type=stage.stage_type,
                required_capabilities=stage.required_capabilities,
                preferred_blueprint_ids=stage.preferred_blueprint_ids,
                request=request,
                route=route,
                available_blueprints=available_blueprints or [],
            )
            warning = self._binding_warning(
                stage_id=stage.stage_id,
                binding=binding,
                primary_blueprint_id=route.blueprint_id,
            )
            if warning and warning not in warnings:
                warnings.append(warning)
            if stage.stage_id == "inspect_reference_workflow":
                records.append(
                    self._inspect_reference_workflow(
                        request=request,
                        stage_type=stage.stage_type,
                        exploration_memory=exploration_memory,
                        binding=binding,
                    )
                )
                continue
            if stage.stage_id == "inspect_supplied_implementation":
                records.append(
                    self._inspect_supplied_implementation(
                        request=request,
                        stage_type=stage.stage_type,
                        binding=binding,
                    )
                )
                continue
            if stage.stage_id == "ground_document_evidence":
                records.append(
                    self._ground_document_evidence(
                        request=request,
                        stage_type=stage.stage_type,
                        binding=binding,
                    )
                )
                continue
            if stage.stage_id == "ground_knowledge_evidence":
                records.append(
                    self._ground_knowledge_evidence(
                        request=request,
                        stage_type=stage.stage_type,
                        exploration_memory=exploration_memory,
                        binding=binding,
                    )
                )
                continue
            if stage.stage_id == "execute_http_checks":
                records.append(
                    self._execute_http_checks(
                        request=request,
                        stage_type=stage.stage_type,
                        binding=binding,
                    )
                )
                continue
            if stage.stage_id == "execute_tool_steps":
                records.append(
                    self._prepare_tool_execution(
                        request=request,
                        stage_type=stage.stage_type,
                        exploration_memory=exploration_memory,
                        binding=binding,
                    )
                )
                continue
            records.append(
                TaskStageExecutionRecord(
                    stage_id=stage.stage_id,
                    status="pending",
                    summary="Deferred until workflow build or post-build verification completes.",
                    stage_type=stage.stage_type,
                    details={"execution_binding": binding},
                )
            )

        return self._refresh_run(TaskExecutionRun(stage_records=records, warnings=warnings))

    def enrich_workflow_result(
        self,
        *,
        execution_run: TaskExecutionRun | None,
        request: ExpertTaskRequest,
        route: TaskRouteDecision,
        workflow_result: WorkflowSpecResult,
    ) -> TaskExecutionRun | None:
        if execution_run is None:
            return None

        self._update_result_backed_stages(
            execution_run=execution_run,
            request=request,
            workflow_result=workflow_result,
        )
        verification = self._build_verification_receipt(
            request=request,
            route=route,
            workflow_result=workflow_result,
            execution_run=execution_run,
        )
        self._update_verification_stage(
            execution_run=execution_run,
            verification=verification,
        )
        self._inject_run_outputs(
            execution_run=execution_run,
            workflow_result=workflow_result,
            verification=verification,
        )
        return self._refresh_run(execution_run)

    def apply_quality_evaluation(
        self,
        *,
        execution_run: TaskExecutionRun | None,
        workflow_result: WorkflowSpecResult | None,
        evaluation: ExpertQualityEvaluation | None,
    ) -> TaskExecutionRun | None:
        if execution_run is None:
            return None

        verification_record = self._record_for_stage(execution_run, "verify_solution")
        if verification_record is not None and evaluation is not None:
            details = dict(verification_record.details)
            details["quality_gate_passed"] = evaluation.passed
            details["quality_score"] = evaluation.score
            details["quality_threshold"] = evaluation.threshold
            details["quality_summary"] = evaluation.summary
            details["failed_signals"] = [
                item.name
                for item in evaluation.signals
                if not item.passed
            ]
            verification_record.details = details
            verification_record.status = "succeeded" if evaluation.passed and verification_record.status != "failed" else "failed"
            verification_record.summary = (
                f"Verification completed with quality score {evaluation.score:.4f}."
                if evaluation.passed
                else f"Verification found release blockers; quality score {evaluation.score:.4f}."
            )
            verification_record.completed_at = self._now()

        refreshed = self._refresh_run(execution_run)
        if workflow_result is not None:
            verification = None if verification_record is None else dict(verification_record.details)
            if verification is not None:
                verification["status"] = verification_record.status
            self._inject_run_outputs(
                execution_run=refreshed,
                workflow_result=workflow_result,
                verification=verification,
            )
        return refreshed

    def mark_build_failed(
        self,
        *,
        execution_run: TaskExecutionRun | None,
        error: str,
    ) -> TaskExecutionRun | None:
        if execution_run is None:
            return None

        completed_at = self._now()
        for record in execution_run.stage_records:
            if record.status != "pending":
                continue
            record.status = "skipped"
            record.summary = "Skipped because workflow build did not complete."
            record.error = error
            record.completed_at = completed_at
        return self._refresh_run(execution_run)

    def _inspect_reference_workflow(
        self,
        *,
        request: ExpertTaskRequest,
        stage_type: str,
        exploration_memory: ExplorationMemory | None,
        binding: dict[str, Any],
    ) -> TaskStageExecutionRecord:
        if not request.reference_app_id:
            return self._completed_record(
                stage_id="inspect_reference_workflow",
                stage_type=stage_type,
                status="skipped",
                summary="No reference_app_id was provided for reference workflow inspection.",
                binding=binding,
            )

        if exploration_memory is None:
            return self._completed_record(
                stage_id="inspect_reference_workflow",
                stage_type=stage_type,
                status="skipped",
                summary="Reference workflow inspection needs refreshed exploration memory.",
                details={"reference_app_id": request.reference_app_id},
                binding=binding,
            )

        details = {
            "reference_app_id": request.reference_app_id,
            "block_type_count": len(exploration_memory.block_types),
            "block_types": exploration_memory.block_types[:24],
            "block_catalog_source": exploration_memory.block_catalog_source,
            "snapshot_index_path": exploration_memory.block_snapshot_index_path,
        }
        summary = (
            f"Loaded {len(exploration_memory.block_types)} reference workflow block types for boundary inspection."
            if exploration_memory.block_types
            else "Reference workflow context loaded, but no block snapshot details were available."
        )
        return self._completed_record(
            stage_id="inspect_reference_workflow",
            stage_type=stage_type,
            status="succeeded",
            summary=summary,
            details=details,
            binding=binding,
        )

    def _inspect_supplied_implementation(
        self,
        *,
        request: ExpertTaskRequest,
        stage_type: str,
        binding: dict[str, Any],
    ) -> TaskStageExecutionRecord:
        text = (request.document_text or "").strip()
        if not text:
            return self._completed_record(
                stage_id="inspect_supplied_implementation",
                stage_type=stage_type,
                status="skipped",
                summary="No supplied implementation text was available for inspection.",
                binding=binding,
            )

        anchors = self._text_anchors(text, limit=8)
        hints = self._implementation_hints(text)
        details = {
            "source_char_count": len(text),
            "anchors": anchors,
            "implementation_hints": hints,
            "runtime_file_kinds": request.runtime_file_kinds(),
        }
        summary = f"Captured {len(anchors)} implementation anchors and {len(hints)} change hints."
        return self._completed_record(
            stage_id="inspect_supplied_implementation",
            stage_type=stage_type,
            status="succeeded",
            summary=summary,
            details=details,
            binding=binding,
        )

    def _ground_document_evidence(
        self,
        *,
        request: ExpertTaskRequest,
        stage_type: str,
        binding: dict[str, Any],
    ) -> TaskStageExecutionRecord:
        text = (request.document_text or "").strip()
        if not text:
            return self._completed_record(
                stage_id="ground_document_evidence",
                stage_type=stage_type,
                status="skipped",
                summary="No document text was available for evidence grounding.",
                binding=binding,
            )

        anchors = self._text_anchors(text, limit=8)
        details = {
            "source_char_count": len(text),
            "anchors": anchors,
            "runtime_file_kinds": request.runtime_file_kinds(),
        }
        summary = f"Grounded {len(anchors)} document anchors for downstream synthesis."
        return self._completed_record(
            stage_id="ground_document_evidence",
            stage_type=stage_type,
            status="succeeded",
            summary=summary,
            details=details,
            binding=binding,
        )

    def _ground_knowledge_evidence(
        self,
        *,
        request: ExpertTaskRequest,
        stage_type: str,
        exploration_memory: ExplorationMemory | None,
        binding: dict[str, Any],
    ) -> TaskStageExecutionRecord:
        if not request.dataset_id and not request.sample_path:
            return self._completed_record(
                stage_id="ground_knowledge_evidence",
                stage_type=stage_type,
                status="skipped",
                summary="No dataset or sample path was available for knowledge grounding.",
                binding=binding,
            )

        if request.dataset_id:
            dataset = self._find_dataset(
                datasets=[] if exploration_memory is None else exploration_memory.datasets,
                dataset_id=request.dataset_id,
            )
            details = {
                "dataset_id": request.dataset_id,
                "dataset_name": None if dataset is None else dataset.get("name") or dataset.get("dataset_name"),
                "sample_path": request.sample_path,
                "knowledge_query_mode": request.knowledge_query_mode or "auto",
                "verified_in_memory": dataset is not None,
            }
            if exploration_memory is not None and dataset is None:
                return self._completed_record(
                    stage_id="ground_knowledge_evidence",
                    stage_type=stage_type,
                    status="failed",
                    summary=f"Dataset {request.dataset_id} was not found in the current Dify exploration memory.",
                    details=details,
                    binding=binding,
                )
            summary = (
                "Validated the bound dataset for grounded retrieval."
                if dataset is not None
                else "Registered the dataset binding; runtime retrieval will validate it during workflow execution."
            )
            return self._completed_record(
                stage_id="ground_knowledge_evidence",
                stage_type=stage_type,
                status="succeeded",
                summary=summary,
                details=details,
                binding=binding,
            )

        sample_path = Path(request.sample_path or "")
        exists = sample_path.exists()
        return self._completed_record(
            stage_id="ground_knowledge_evidence",
            stage_type=stage_type,
            status="succeeded" if exists else "failed",
            summary=(
                "Registered the supplied sample file for temporary dataset creation."
                if exists
                else f"Sample path {sample_path} does not exist."
            ),
            details={
                "dataset_id": request.dataset_id,
                "sample_path": request.sample_path,
                "sample_exists": exists,
                "knowledge_query_mode": request.knowledge_query_mode or "auto",
            },
            binding=binding,
        )

    def _execute_http_checks(
        self,
        *,
        request: ExpertTaskRequest,
        stage_type: str,
        binding: dict[str, Any],
    ) -> TaskStageExecutionRecord:
        url = (request.service_url_template or request.external_service_url or "").strip()
        if not url:
            return self._completed_record(
                stage_id="execute_http_checks",
                stage_type=stage_type,
                status="skipped",
                summary="No HTTP target was available for preflight checks.",
                binding=binding,
            )
        if "{" in url and "}" in url:
            return TaskStageExecutionRecord(
                stage_id="execute_http_checks",
                status="pending",
                summary="HTTP target contains runtime placeholders; local preflight is deferred to workflow runtime.",
                stage_type=stage_type,
                details=self._binding_details({"url": url, "placeholder_deferred": True}, binding=binding),
            )

        started_at = self._now()
        try:
            with httpx.Client(follow_redirects=True, timeout=self._http_timeout_seconds) as client:
                response = client.get(url)
            details = {
                "url": url,
                "final_url": str(response.url),
                "status_code": response.status_code,
                "content_type": response.headers.get("content-type"),
                "elapsed_ms": int(response.elapsed.total_seconds() * 1000),
                "body_excerpt": (response.text or "")[:400],
                "reachable": True,
                "healthy": response.status_code < 400,
            }
            summary = (
                f"HTTP preflight reached {url} with status {response.status_code}."
            )
            return TaskStageExecutionRecord(
                stage_id="execute_http_checks",
                status="succeeded",
                summary=summary,
                stage_type=stage_type,
                details=self._binding_details(details, binding=binding),
                started_at=started_at,
                completed_at=self._now(),
            )
        except Exception as exc:
            return TaskStageExecutionRecord(
                stage_id="execute_http_checks",
                status="failed",
                summary=f"HTTP preflight failed for {url}.",
                stage_type=stage_type,
                details=self._binding_details({"url": url, "reachable": False}, binding=binding),
                error=str(exc),
                started_at=started_at,
                completed_at=self._now(),
            )

    def _prepare_tool_execution(
        self,
        *,
        request: ExpertTaskRequest,
        stage_type: str,
        exploration_memory: ExplorationMemory | None,
        binding: dict[str, Any],
    ) -> TaskStageExecutionRecord:
        if not request.provider_id or not request.tool_name:
            return self._completed_record(
                stage_id="execute_tool_steps",
                stage_type=stage_type,
                status="skipped",
                summary="No tool binding was available for execution preflight.",
                binding=binding,
            )

        details = {
            "provider_id": request.provider_id,
            "provider_type": request.provider_type,
            "provider_name": request.provider_name,
            "tool_name": request.tool_name,
            "tool_label": request.tool_label,
        }
        if exploration_memory is None:
            return TaskStageExecutionRecord(
                stage_id="execute_tool_steps",
                status="pending",
                summary="Tool binding captured; workflow runtime will validate and execute it.",
                stage_type=stage_type,
                details=self._binding_details(details, binding=binding),
            )

        tool = self._find_tool(
            tools_by_kind=exploration_memory.tools_by_kind,
            provider_id=request.provider_id,
            provider_name=request.provider_name,
            tool_name=request.tool_name,
        )
        if tool is None:
            return self._completed_record(
                stage_id="execute_tool_steps",
                stage_type=stage_type,
                status="failed",
                summary=f"Requested tool {request.provider_id}::{request.tool_name} was not found in the current Dify exploration memory.",
                details=details,
                binding=binding,
            )

        return TaskStageExecutionRecord(
            stage_id="execute_tool_steps",
            status="pending",
            summary=f"Resolved tool binding {request.provider_id}::{request.tool_name}; workflow runtime will execute it.",
            stage_type=stage_type,
            details=self._binding_details(
                {
                    **details,
                    "resolved_tool_kind": tool.get("kind"),
                    "resolved_tool_label": tool.get("tool_label") or tool.get("label"),
                },
                binding=binding,
            ),
        )

    def _update_result_backed_stages(
        self,
        *,
        execution_run: TaskExecutionRun,
        request: ExpertTaskRequest,
        workflow_result: WorkflowSpecResult,
    ) -> None:
        output_text = self._extract_output_text(workflow_result.run_outputs)
        output_available = bool(output_text.strip()) or bool(workflow_result.run_outputs)
        completed_at = self._now()

        synthesize = self._record_for_stage(execution_run, "synthesize_solution")
        if synthesize is not None and synthesize.status == "pending":
            details = dict(synthesize.details)
            details.update(
                {
                    "run_status": workflow_result.run_status,
                    "output_preview": output_text[:240],
                    "output_keys": sorted(str(key) for key in workflow_result.run_outputs.keys()),
                }
            )
            synthesize.status = "succeeded" if workflow_result.run_status == "succeeded" and output_available else "failed"
            synthesize.summary = (
                "Workflow build produced a solution payload for downstream delivery."
                if synthesize.status == "succeeded"
                else "Workflow build did not expose a consumable synthesis payload."
            )
            synthesize.details = details
            synthesize.completed_at = completed_at

        deliver = self._record_for_stage(execution_run, "deliver_result")
        if deliver is not None and deliver.status == "pending":
            details = dict(deliver.details)
            details.update(
                {
                    "preferred_language": request.preferred_language,
                    "output_preview": output_text[:240],
                    "output_keys": sorted(str(key) for key in workflow_result.run_outputs.keys()),
                }
            )
            deliver.status = "succeeded" if workflow_result.run_status == "succeeded" and output_available else "failed"
            deliver.summary = (
                "Workflow build produced deliverable output."
                if deliver.status == "succeeded"
                else "Workflow build did not produce a deliverable result."
            )
            deliver.details = details
            deliver.completed_at = completed_at

        tool = self._record_for_stage(execution_run, "execute_tool_steps")
        if tool is not None and tool.status == "pending":
            details = dict(tool.details)
            details.update(
                {
                    "provider_id": request.provider_id,
                    "tool_name": request.tool_name,
                    "receipt_source": "workflow_validation",
                    "run_status": workflow_result.run_status,
                    "output_keys": sorted(str(key) for key in workflow_result.run_outputs.keys()),
                }
            )
            tool.status = "succeeded" if workflow_result.run_status == "succeeded" else "failed"
            tool.summary = (
                "Tool execution was validated through workflow runtime."
                if tool.status == "succeeded"
                else "Workflow runtime did not complete tool execution successfully."
            )
            tool.details = details
            tool.completed_at = completed_at

        http_record = self._record_for_stage(execution_run, "execute_http_checks")
        if http_record is not None and http_record.status == "succeeded":
            details = dict(http_record.details)
            details["workflow_run_status"] = workflow_result.run_status
            http_record.details = details

    def _update_verification_stage(
        self,
        *,
        execution_run: TaskExecutionRun,
        verification: dict[str, Any],
    ) -> None:
        record = self._record_for_stage(execution_run, "verify_solution")
        if record is None:
            return
        record.status = "succeeded" if verification.get("status") == "passed" else "failed"
        record.summary = (
            "Verification confirmed coverage for the requested contract."
            if record.status == "succeeded"
            else "Verification found coverage or evidence gaps that need attention."
        )
        details = dict(record.details)
        details.update(verification)
        record.details = details
        record.completed_at = self._now()

    def _inject_run_outputs(
        self,
        *,
        execution_run: TaskExecutionRun,
        workflow_result: WorkflowSpecResult,
        verification: dict[str, Any] | None,
    ) -> None:
        outputs = dict(workflow_result.run_outputs or {})

        document_record = self._record_for_stage(execution_run, "ground_document_evidence") or self._record_for_stage(
            execution_run,
            "inspect_supplied_implementation",
        )
        if document_record is not None and document_record.details.get("anchors") and "documents" not in outputs:
            outputs["documents"] = list(document_record.details["anchors"])

        knowledge_record = self._record_for_stage(execution_run, "ground_knowledge_evidence")
        if knowledge_record is not None and "datasets" not in outputs:
            dataset_items = [
                item
                for item in (
                    knowledge_record.details.get("dataset_id"),
                    knowledge_record.details.get("sample_path"),
                )
                if item
            ]
            if dataset_items:
                outputs["datasets"] = dataset_items

        http_record = self._record_for_stage(execution_run, "execute_http_checks")
        if http_record is not None and http_record.details:
            if "http" not in outputs:
                outputs["http"] = dict(http_record.details)
            status_code = http_record.details.get("status_code")
            if status_code is not None and "status_code" not in outputs:
                outputs["status_code"] = status_code

        tool_record = self._record_for_stage(execution_run, "execute_tool_steps")
        if tool_record is not None and tool_record.details and "tool" not in outputs:
            outputs["tool"] = dict(tool_record.details)

        if verification is not None:
            outputs["verification"] = dict(verification)

        outputs["task_execution"] = execution_run.to_mapping()
        workflow_result.run_outputs = outputs

    def _build_verification_receipt(
        self,
        *,
        request: ExpertTaskRequest,
        route: TaskRouteDecision,
        workflow_result: WorkflowSpecResult,
        execution_run: TaskExecutionRun,
    ) -> dict[str, Any]:
        output_text = self._extract_output_text(workflow_result.run_outputs)
        checks: list[dict[str, Any]] = []

        checks.append(
            self._check(
                name="workflow_run",
                passed=workflow_result.run_status == "succeeded",
                detail=f"workflow_result.run_status={workflow_result.run_status}",
            )
        )
        checks.append(
            self._check(
                name="output_presence",
                passed=bool(output_text.strip()) or bool(workflow_result.run_outputs),
                detail="Verified that the workflow produced text or structured outputs.",
            )
        )
        if request.preferred_language.lower().startswith("zh"):
            checks.append(
                self._check(
                    name="language_alignment",
                    passed=self._contains_cjk(output_text),
                    detail="Checked that the output keeps Chinese user-facing text.",
                )
            )

        profile = route.feasibility_profile
        if profile is not None and profile.requires_grounding:
            grounded = bool(
                workflow_result.run_outputs.get("documents")
                or workflow_result.run_outputs.get("datasets")
                or workflow_result.run_outputs.get("sources")
                or self._record_for_stage(execution_run, "ground_document_evidence")
                or self._record_for_stage(execution_run, "ground_knowledge_evidence")
            )
            checks.append(
                self._check(
                    name="grounding_evidence",
                    passed=grounded,
                    detail="Checked for document anchors or bound knowledge receipts.",
                )
            )
        if profile is not None and profile.requires_side_effect_execution:
            side_effect_ready = bool(
                workflow_result.run_outputs.get("http")
                or workflow_result.run_outputs.get("tool")
                or workflow_result.run_outputs.get("status_code") is not None
                or (self._record_for_stage(execution_run, "execute_http_checks") or TaskStageExecutionRecord("")).status
                == "succeeded"
                or (self._record_for_stage(execution_run, "execute_tool_steps") or TaskStageExecutionRecord("")).status
                == "succeeded"
            )
            checks.append(
                self._check(
                    name="side_effect_evidence",
                    passed=side_effect_ready,
                    detail="Checked for HTTP preflight or tool execution receipts.",
                )
            )
        if profile is not None and profile.requires_structured_output:
            checks.append(
                self._check(
                    name="structured_output",
                    passed=self._has_nested_structure(workflow_result.run_outputs) or self._looks_like_markdown_table(output_text),
                    detail="Checked for machine-readable or table-like output structure.",
                )
            )

        failed_checks = [item["name"] for item in checks if not bool(item.get("passed"))]
        return {
            "status": "passed" if not failed_checks else "needs_attention",
            "checks": checks,
            "failed_checks": failed_checks,
            "check_count": len(checks),
        }

    @staticmethod
    def _check(*, name: str, passed: bool, detail: str) -> dict[str, Any]:
        return {"name": name, "passed": passed, "detail": detail}

    def _completed_record(
        self,
        *,
        stage_id: str,
        stage_type: str,
        status: str,
        summary: str,
        details: dict[str, Any] | None = None,
        binding: dict[str, Any] | None = None,
    ) -> TaskStageExecutionRecord:
        completed_at = self._now()
        return TaskStageExecutionRecord(
            stage_id=stage_id,
            status=status,
            summary=summary,
            stage_type=stage_type,
            details=self._binding_details(details, binding=binding),
            started_at=completed_at,
            completed_at=completed_at,
        )

    def _binding_details(
        self,
        details: dict[str, Any] | None,
        *,
        binding: dict[str, Any] | None,
    ) -> dict[str, Any]:
        payload = {} if details is None else dict(details)
        if binding is not None:
            payload["execution_binding"] = dict(binding)
        return payload

    def _stage_binding(
        self,
        *,
        stage_id: str,
        stage_type: str,
        required_capabilities: list[str],
        preferred_blueprint_ids: list[str],
        request: ExpertTaskRequest,
        route: TaskRouteDecision,
        available_blueprints: list[CapabilityBlueprint],
    ) -> dict[str, Any]:
        selected_blueprint_id = self._resolve_stage_blueprint(
            stage_id=stage_id,
            required_capabilities=required_capabilities,
            preferred_blueprint_ids=preferred_blueprint_ids,
            route=route,
            available_blueprints=available_blueprints,
        )
        primary_match = bool(route.blueprint_id and selected_blueprint_id == route.blueprint_id)
        if stage_id == "inspect_reference_workflow":
            return {
                "execution_mode": "local",
                "executor": "reference_workflow_snapshot",
                "selected_blueprint_id": None,
                "preferred_blueprint_ids": preferred_blueprint_ids,
                "resolved_by_primary_blueprint": False,
                "rationale": "Reference workflow inspection is executed locally from exploration memory snapshots.",
            }
        if stage_id in {"inspect_supplied_implementation", "ground_document_evidence"}:
            return {
                "execution_mode": "local",
                "executor": "document_grounding",
                "selected_blueprint_id": None,
                "preferred_blueprint_ids": preferred_blueprint_ids,
                "resolved_by_primary_blueprint": False,
                "rationale": "Document and code anchors are extracted locally before synthesis.",
            }
        if stage_id == "ground_knowledge_evidence":
            return {
                "execution_mode": "primary_workflow" if primary_match else "workflow_handoff",
                "executor": "knowledge_grounding",
                "selected_blueprint_id": selected_blueprint_id,
                "preferred_blueprint_ids": preferred_blueprint_ids,
                "resolved_by_primary_blueprint": primary_match,
                "rationale": (
                    "The knowledge source stays as a dedicated grounding stage so retrieval can remain bounded."
                ),
            }
        if stage_id == "execute_http_checks":
            url = (request.service_url_template or request.external_service_url or "").strip()
            if url and "{" not in url and "}" not in url:
                return {
                    "execution_mode": "local",
                    "executor": "http_preflight",
                    "selected_blueprint_id": selected_blueprint_id,
                    "preferred_blueprint_ids": preferred_blueprint_ids,
                    "resolved_by_primary_blueprint": primary_match,
                    "rationale": "Concrete HTTP targets can be preflighted locally before any workflow build.",
                }
            return {
                "execution_mode": "primary_workflow" if primary_match else "workflow_handoff",
                "executor": "http_runtime",
                "selected_blueprint_id": selected_blueprint_id,
                "preferred_blueprint_ids": preferred_blueprint_ids,
                "resolved_by_primary_blueprint": primary_match,
                "rationale": "HTTP targets with runtime placeholders must be checked inside a workflow-aware execution stage.",
            }
        if stage_id == "execute_tool_steps":
            return {
                "execution_mode": "primary_workflow" if primary_match else "workflow_handoff",
                "executor": "tool_runtime",
                "selected_blueprint_id": selected_blueprint_id,
                "preferred_blueprint_ids": preferred_blueprint_ids,
                "resolved_by_primary_blueprint": primary_match,
                "rationale": "Tool calls stay isolated so side effects do not leak into document analysis stages.",
            }
        if stage_id in {"synthesize_solution", "deliver_result"}:
            return {
                "execution_mode": "primary_workflow" if route.blueprint_id else "deferred",
                "executor": "primary_blueprint",
                "selected_blueprint_id": route.blueprint_id,
                "preferred_blueprint_ids": preferred_blueprint_ids,
                "resolved_by_primary_blueprint": bool(route.blueprint_id),
                "rationale": "Final synthesis and delivery stay on the selected primary blueprint.",
            }
        if stage_id == "verify_solution":
            return {
                "execution_mode": "local",
                "executor": "quality_gate",
                "selected_blueprint_id": None,
                "preferred_blueprint_ids": preferred_blueprint_ids,
                "resolved_by_primary_blueprint": False,
                "rationale": "Verification is applied locally so the release gate stays consistent across blueprints.",
            }
        return {
            "execution_mode": "deferred",
            "executor": stage_type or "stage",
            "selected_blueprint_id": selected_blueprint_id,
            "preferred_blueprint_ids": preferred_blueprint_ids,
            "resolved_by_primary_blueprint": primary_match,
            "rationale": "This stage has no specialized local executor yet and remains deferred to workflow runtime.",
        }

    @staticmethod
    def _binding_warning(
        *,
        stage_id: str,
        binding: dict[str, Any],
        primary_blueprint_id: str | None,
    ) -> str | None:
        execution_mode = str(binding.get("execution_mode") or "").strip().lower()
        selected_blueprint_id = binding.get("selected_blueprint_id")
        if execution_mode == "workflow_handoff" and selected_blueprint_id:
            return (
                f"Stage {stage_id} is assigned to {selected_blueprint_id} instead of the primary blueprint "
                f"{primary_blueprint_id or 'none'}."
            )
        if execution_mode == "deferred":
            return f"Stage {stage_id} remains deferred because no concrete executor was resolved."
        return None

    @staticmethod
    def _resolve_stage_blueprint(
        *,
        stage_id: str,
        required_capabilities: list[str],
        preferred_blueprint_ids: list[str],
        route: TaskRouteDecision,
        available_blueprints: list[CapabilityBlueprint],
    ) -> str | None:
        blueprint_index = {item.blueprint_id: item for item in available_blueprints}
        required = {item.strip() for item in required_capabilities if item.strip()}
        route_blueprint = None if route.blueprint_id is None else blueprint_index.get(route.blueprint_id)
        if route_blueprint is not None:
            route_capabilities = {item.strip() for item in route_blueprint.required_capabilities if item.strip()}
            if (not required or required <= route_capabilities) or route.blueprint_id in preferred_blueprint_ids:
                return route.blueprint_id
        for blueprint_id in preferred_blueprint_ids:
            candidate = blueprint_index.get(blueprint_id)
            if candidate is None:
                continue
            candidate_capabilities = {item.strip() for item in candidate.required_capabilities if item.strip()}
            if not required or required <= candidate_capabilities:
                return blueprint_id
        for candidate in available_blueprints:
            candidate_capabilities = {item.strip() for item in candidate.required_capabilities if item.strip()}
            if not required or required <= candidate_capabilities:
                return candidate.blueprint_id
        if stage_id in {"synthesize_solution", "deliver_result"}:
            return route.blueprint_id
        return None

    @staticmethod
    def _find_dataset(*, datasets: list[dict[str, Any]], dataset_id: str) -> dict[str, Any] | None:
        normalized_id = dataset_id.strip().lower()
        for item in datasets:
            candidate_id = str(item.get("id") or item.get("dataset_id") or "").strip().lower()
            if candidate_id and candidate_id == normalized_id:
                return item
        return None

    @staticmethod
    def _find_tool(
        *,
        tools_by_kind: dict[str, list[dict[str, Any]]],
        provider_id: str,
        provider_name: str | None,
        tool_name: str,
    ) -> dict[str, Any] | None:
        normalized_provider_id = provider_id.strip().lower()
        normalized_provider_name = (provider_name or "").strip().lower()
        normalized_tool_name = tool_name.strip().lower()
        for kind, items in tools_by_kind.items():
            for item in items:
                candidate_provider_id = str(item.get("provider_id") or item.get("provider") or "").strip().lower()
                candidate_provider_name = str(item.get("provider_name") or item.get("name") or "").strip().lower()
                candidate_tool_name = str(item.get("tool_name") or item.get("name") or "").strip().lower()
                if normalized_tool_name and candidate_tool_name != normalized_tool_name:
                    continue
                provider_matches = normalized_provider_id and candidate_provider_id == normalized_provider_id
                provider_name_matches = normalized_provider_name and candidate_provider_name == normalized_provider_name
                if provider_matches or provider_name_matches:
                    return {"kind": kind, **item}
        return None

    @staticmethod
    def _record_for_stage(
        execution_run: TaskExecutionRun,
        stage_id: str,
    ) -> TaskStageExecutionRecord | None:
        for record in execution_run.stage_records:
            if record.stage_id == stage_id:
                return record
        return None

    def _refresh_run(self, execution_run: TaskExecutionRun) -> TaskExecutionRun:
        succeeded = sum(1 for item in execution_run.stage_records if item.status == "succeeded")
        failed = sum(1 for item in execution_run.stage_records if item.status == "failed")
        pending = sum(1 for item in execution_run.stage_records if item.status == "pending")
        skipped = sum(1 for item in execution_run.stage_records if item.status == "skipped")

        if not execution_run.stage_records:
            execution_run.status = "skipped"
            execution_run.summary = "No task stages were executed."
            return execution_run
        if failed and not succeeded and not pending:
            execution_run.status = "failed"
        elif failed or pending:
            execution_run.status = "partial"
        elif skipped and not succeeded:
            execution_run.status = "skipped"
        else:
            execution_run.status = "succeeded"
        execution_run.summary = (
            f"stage_execution status={execution_run.status}; "
            f"succeeded={succeeded}, failed={failed}, pending={pending}, skipped={skipped}."
        )
        return execution_run

    def _text_anchors(self, text: str, *, limit: int) -> list[str]:
        anchors: list[str] = []
        seen: set[str] = set()
        for pattern in (
            self.BACKTICK_ANCHOR_RE,
            self.HTTP_ROUTE_ANCHOR_RE,
            self.API_PATH_ANCHOR_RE,
            self.FILE_ANCHOR_RE,
            self.ENV_VAR_ANCHOR_RE,
            self.COMMAND_ANCHOR_RE,
            self.SNAKE_CASE_ANCHOR_RE,
        ):
            for match in pattern.finditer(text):
                candidate = match.group(0).strip()
                normalized = candidate.lower()
                if not candidate or normalized in seen:
                    continue
                seen.add(normalized)
                anchors.append(candidate)
                if len(anchors) >= limit:
                    return anchors

        if anchors:
            return anchors

        for line in text.splitlines():
            candidate = line.strip()
            if not candidate:
                continue
            anchors.append(candidate[:160])
            if len(anchors) >= limit:
                break
        return anchors

    @staticmethod
    def _implementation_hints(text: str) -> list[str]:
        lowered = text.lower()
        hints: list[str] = []
        if "poll" in lowered and "return none" in lowered and "terminal_reason" not in lowered:
            hints.append("polling path may drop non-terminal states without explicit terminal reasoning")
        if "poll" in lowered and "timeout" not in lowered and "max_retry" not in lowered and "max_attempt" not in lowered:
            hints.append("polling logic appears to lack an explicit timeout or retry ceiling")
        if re.search(r"if\s+.+:\s*return.+\n\s*return\s+none", text, re.IGNORECASE):
            hints.append("control flow falls back to None without structured error attribution")
        if re.search(r"\bwhile\s+(?:true|1)\b", lowered) and "break" not in lowered:
            hints.append("loop may be missing an explicit exit guard")
        return hints

    @staticmethod
    def _extract_output_text(run_outputs: dict[str, Any]) -> str:
        if not isinstance(run_outputs, dict):
            return ""
        candidates: list[str] = []
        for key in ("text", "answer", "output", "summary", "final_answer"):
            value = run_outputs.get(key)
            if isinstance(value, str) and value.strip():
                candidates.append(value.strip())
        if candidates:
            return "\n".join(dict.fromkeys(candidates))
        for value in run_outputs.values():
            if isinstance(value, str) and value.strip():
                candidates.append(value.strip())
            elif isinstance(value, dict):
                nested = value.get("text")
                if isinstance(nested, str) and nested.strip():
                    candidates.append(nested.strip())
        return "\n".join(dict.fromkeys(candidates))

    @staticmethod
    def _contains_cjk(text: str) -> bool:
        return any("\u4e00" <= char <= "\u9fff" for char in text)

    @staticmethod
    def _has_nested_structure(value: Any) -> bool:
        if isinstance(value, dict):
            return any(isinstance(item, (dict, list)) for item in value.values()) or bool(value)
        if isinstance(value, list):
            return any(isinstance(item, (dict, list)) for item in value) or bool(value)
        return False

    @staticmethod
    def _looks_like_markdown_table(text: str) -> bool:
        return text.count("|") >= 4 and "\n" in text

    @staticmethod
    def _now() -> str:
        return datetime.now(UTC).isoformat()
