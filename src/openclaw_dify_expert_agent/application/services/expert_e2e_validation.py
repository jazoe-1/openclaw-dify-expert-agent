from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from openclaw_dify_expert_agent.application.services.expert_task_executor import (
    ExpertTaskExecutorService,
)
from openclaw_dify_expert_agent.application.services.healthcheck import HealthcheckService
from openclaw_dify_expert_agent.domain.e2e import (
    ExpertE2EScenario,
    ExpertE2EScenarioResult,
    ExpertE2ESuiteReport,
)
from openclaw_dify_expert_agent.domain.expert import ExpertTaskRequest


class ExpertE2EValidationService:
    DEFAULT_SCENARIO_IDS = ("knowledge-chinese", "advanced-suite", "complex-capability")

    def __init__(
        self,
        *,
        healthcheck: HealthcheckService,
        executor: ExpertTaskExecutorService,
        report_dir: Path,
    ) -> None:
        self._healthcheck = healthcheck
        self._executor = executor
        self._report_dir = report_dir

    def list_scenarios(self) -> list[ExpertE2EScenario]:
        return [
            ExpertE2EScenario(
                scenario_id="knowledge-chinese",
                title="中文知识问答",
                task="请基于知识库用简体中文回答项目代号，并保证结果对中文用户友好。",
                validation_query="请用简体中文回答：这个项目的代号是什么？",
                description="验证 grounded knowledge workflow 的中文结果质量。",
                workflow_mode="native",
                model_profile="small_text",
                preferred_language="zh-CN",
                expected_blueprint_ids=["knowledge-native-zh", "knowledge-api-zh"],
                allowed_actions=["build_from_blueprint", "reuse_published_workflow"],
                tags=["knowledge", "chinese", "grounding"],
            ),
            ExpertE2EScenario(
                scenario_id="complex-capability",
                title="复杂能力编排",
                task=(
                    "请构建一个结合知识库、HTTP 探针和时间工具的复杂工作流，"
                    "用简体中文输出结论、证据和运行检查，并回答项目代号。"
                ),
                validation_query=(
                    "请结合知识库、当前时间和 HTTP 检查结果，"
                    "用简体中文按结论、证据、运行检查三段输出并回答项目代号。"
                ),
                description="验证复杂编排、质量门禁与自动调优闭环。",
                workflow_mode="native",
                model_profile="small_text",
                preferred_language="zh-CN",
                expected_blueprint_ids=["complex-capability-zh", "advanced-node-suite-zh"],
                allowed_actions=["build_from_blueprint", "reuse_published_workflow"],
                tags=["complex", "http", "tool", "quality-gate"],
            ),
            ExpertE2EScenario(
                scenario_id="advanced-suite",
                title="高级节点套件",
                task="请构建一个包含知识库、迭代和循环等高级节点的工作流，并用简体中文说明这些节点会输出什么。",
                validation_query="请用简体中文说明项目代号，以及迭代和循环节点会输出什么。",
                description="验证 iteration/loop/native knowledge 的组合能力。",
                workflow_mode="native",
                model_profile="small_text",
                preferred_language="zh-CN",
                expected_blueprint_ids=["advanced-node-suite-zh", "complex-capability-zh"],
                allowed_actions=["build_from_blueprint", "reuse_published_workflow"],
                tags=["advanced-suite", "iteration", "loop"],
            ),
            ExpertE2EScenario(
                scenario_id="long-text-analysis",
                title="Long Text Analysis",
                task=(
                    "Read the supplied project report document, identify the project codename, "
                    "summarize the main risks, and recommend next actions in Simplified Chinese."
                ),
                validation_query="Summarize the project report in Simplified Chinese and identify the project codename.",
                description="Validate document-source routing and long-text analysis without relying on a knowledge base.",
                workflow_mode="native",
                model_profile="balanced_text",
                preferred_language="zh-CN",
                expected_final_blueprint_ids=["long-text-analysis-zh"],
                allowed_actions=["build_from_blueprint"],
                expected_execution_modes=["build_from_blueprint"],
                request_overrides={
                    "sample_path": None,
                    "dataset_id": None,
                    "document_text": (
                        "Project report: Codename OCDE. The migration baseline is partially automated, "
                        "but service connectivity still depends on environment-specific host aliases and "
                        "container-reachable endpoints. Key risks: workflow reuse can hide topology drift, "
                        "runtime smoke coverage is incomplete for long document scenarios, and operators need "
                        "clearer upgrade boundaries before publishing reusable workflows. Next actions: add "
                        "execution traces, strengthen migration verification, and expand end-to-end coverage."
                    ),
                },
                tags=["long-text", "document", "analysis"],
            ),
        ]

    def validate(
        self,
        *,
        app_name_prefix: str,
        sample_path: Path | None = None,
        dataset_id: str | None = None,
        scenario_ids: list[str] | None = None,
        publish_workflow: bool = False,
        prefer_reuse: bool = False,
        force_refresh_memory: bool = False,
        max_tuning_rounds: int = 2,
        enable_openclaw_evaluation: bool = True,
        enable_openclaw_tuning: bool = True,
    ) -> tuple[ExpertE2ESuiteReport, Path]:
        generated_at = datetime.now(UTC).isoformat()
        selected_scenarios = self._resolve_scenarios(scenario_ids)
        report_path = self._prepare_report_path()
        health = self._healthcheck.run()
        report = ExpertE2ESuiteReport(
            generated_at=generated_at,
            sample_path=None if sample_path is None else str(sample_path),
            dataset_id=dataset_id,
            scenario_ids=[item.scenario_id for item in selected_scenarios],
            health_probes=health.probes,
            results=[],
        )
        self._write_report(report=report, path=report_path)
        if any(probe.status.value == "error" for probe in health.probes):
            return report, report_path

        for index, scenario in enumerate(selected_scenarios, start=1):
            app_name = f"{app_name_prefix} {index:02d} {scenario.title}"
            request = replace(
                ExpertTaskRequest(
                    task=scenario.task,
                    app_name=app_name,
                    validation_query=scenario.validation_query,
                    description=scenario.description,
                    sample_path=None if sample_path is None else str(sample_path),
                    dataset_id=dataset_id,
                    workflow_mode=scenario.workflow_mode,
                    model_profile=scenario.model_profile,
                    preferred_language=scenario.preferred_language,
                    publish_workflow=publish_workflow,
                    prefer_reuse=prefer_reuse,
                    force_refresh_memory=force_refresh_memory,
                    max_tuning_rounds=max(0, max_tuning_rounds),
                    auto_tune=True,
                    enable_openclaw_evaluation=enable_openclaw_evaluation,
                    enable_openclaw_tuning=enable_openclaw_tuning,
                ),
                **scenario.request_overrides,
            )
            result = self._executor.execute(request)
            execution_trace = result.execution_trace
            initial_action = result.route.action if execution_trace is None else execution_trace.initial_action
            final_blueprint_id = result.route.blueprint_id if execution_trace is None else (
                execution_trace.final_blueprint_id or result.route.blueprint_id
            )
            expected_final_blueprint_ids = scenario.expected_final_blueprint_ids or scenario.expected_blueprint_ids
            execution_mode = None if execution_trace is None else execution_trace.execution_mode
            success = (
                result.run_status == "succeeded"
                and result.quality_gate_passed
                and (not scenario.allowed_actions or initial_action in scenario.allowed_actions)
                and (not expected_final_blueprint_ids or final_blueprint_id in expected_final_blueprint_ids)
                and (not scenario.expected_execution_modes or execution_mode in scenario.expected_execution_modes)
                and len(result.tuning_attempts) >= max(0, scenario.min_tuning_attempt_count)
            )
            report.results.append(
                ExpertE2EScenarioResult(
                    scenario_id=scenario.scenario_id,
                    title=scenario.title,
                    app_name=app_name,
                    success=success,
                    initial_route_action=initial_action,
                    route_action=result.route.action,
                    initial_blueprint_id=None if execution_trace is None else execution_trace.initial_blueprint_id,
                    final_blueprint_id=final_blueprint_id,
                    execution_mode=execution_mode,
                    upgrade_applied=False if execution_trace is None else execution_trace.upgrade_applied,
                    upgrade_step_count=0 if execution_trace is None else execution_trace.upgrade_step_count,
                    artifact_usage=None if execution_trace is None else execution_trace.artifact_usage,
                    reference_app_usage=None if execution_trace is None else execution_trace.reference_app_usage,
                    planning_source=result.route.planning_source,
                    run_status=result.run_status,
                    quality_gate_passed=result.quality_gate_passed,
                    evaluation_score=None if result.evaluation is None else result.evaluation.score,
                    workflow_app_id=None if result.workflow_result is None else result.workflow_result.app_id,
                    workflow_run_id=None if result.workflow_result is None else result.workflow_result.workflow_run_id,
                    tuning_attempt_count=len(result.tuning_attempts),
                    run_error=result.run_error,
                    details={
                        "expected_blueprint_ids": scenario.expected_blueprint_ids,
                        "expected_final_blueprint_ids": scenario.expected_final_blueprint_ids,
                        "allowed_actions": scenario.allowed_actions,
                        "expected_execution_modes": scenario.expected_execution_modes,
                        "request_overrides": scenario.request_overrides,
                        "tuning_attempts": [item.to_mapping() for item in result.tuning_attempts],
                        "evaluation": None if result.evaluation is None else result.evaluation.to_mapping(),
                        "execution_trace": None if execution_trace is None else execution_trace.to_mapping(),
                    },
                )
            )
            self._write_report(report=report, path=report_path)
        self._write_report(report=report, path=report_path)
        return report, report_path

    def _resolve_scenarios(self, scenario_ids: list[str] | None) -> list[ExpertE2EScenario]:
        scenarios = {item.scenario_id: item for item in self.list_scenarios()}
        selected_ids = list(scenario_ids or self.DEFAULT_SCENARIO_IDS)
        selected: list[ExpertE2EScenario] = []
        for scenario_id in selected_ids:
            normalized = str(scenario_id).strip()
            if not normalized:
                continue
            scenario = scenarios.get(normalized)
            if scenario is None:
                raise ValueError(f"Unknown e2e scenario id: {normalized}")
            selected.append(replace(scenario))
        return selected

    def _prepare_report_path(self) -> Path:
        self._report_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        return self._report_dir / f"expert-e2e-{timestamp}.json"

    @staticmethod
    def _write_report(*, report: ExpertE2ESuiteReport, path: Path) -> None:
        path.write_text(
            json.dumps(report.to_mapping(), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
