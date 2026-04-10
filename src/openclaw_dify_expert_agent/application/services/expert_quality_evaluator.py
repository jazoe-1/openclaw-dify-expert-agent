from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from openclaw_dify_expert_agent.application.services.complex_output_contract import (
    default_complex_response_sections,
)
from openclaw_dify_expert_agent.domain.expert import CapabilityBlueprint, ExpertTaskRequest, TaskRouteDecision
from openclaw_dify_expert_agent.domain.quality import (
    QUALITY_EVALUATION_HEURISTIC,
    QUALITY_EVALUATION_HYBRID,
    QUALITY_EVALUATION_OPENCLAW,
    OpenClawQualityReview,
    ExpertQualityEvaluation,
    QualityFailureAttribution,
    QualitySignal,
)
from openclaw_dify_expert_agent.domain.response_sections import (
    extract_explicit_response_sections,
    normalize_response_sections,
)
from openclaw_dify_expert_agent.domain.workflow_spec import WorkflowSpecResult
from openclaw_dify_expert_agent.infrastructure.openclaw.client import OpenClawClient


class ExpertQualityEvaluatorService:
    REVIEW_OFF_TASK_KEYS = {
        "preferred_blueprint_id",
        "preferred_build_strategy",
        "should_reuse_existing",
        "required_inputs",
        "required_capabilities",
        "intent_tags",
        "strategy_hints",
        "target_blueprint_id",
        "request_overrides",
        "should_retry",
        "heuristic_plan",
        "candidate_blueprints",
    }
    FAILURE_CATEGORY_PRIORITY = (
        "workflow_execution",
        "output_presence",
        "side_effect_evidence",
        "grounding_evidence",
        "verification_evidence",
        "structured_output_contract",
        "complex_capability_evidence",
        "task_alignment",
        "language_alignment",
        "scenario_alignment",
    )
    FAILURE_CATEGORY_MAP = {
        "workflow_execution": ("execution_failure", "fix_runtime_execution"),
        "output_presence": ("empty_output", "ensure_non_empty_result"),
        "task_alignment": ("task_misalignment", "improve_task_coverage"),
        "side_effect_evidence": ("missing_execution_receipts", "expose_execution_receipts"),
        "grounding_evidence": ("missing_grounding_evidence", "strengthen_grounding_evidence"),
        "verification_evidence": ("missing_verification_evidence", "add_verification_trace"),
        "structured_output_contract": ("missing_structured_output", "stabilize_structured_output"),
        "complex_capability_evidence": (
            "missing_complex_capability_evidence",
            "cover_missing_complex_capabilities",
        ),
        "language_alignment": ("language_misalignment", "strengthen_chinese_output"),
        "scenario_alignment": ("scenario_misalignment", "fix_response_structure"),
    }
    FAILURE_LABELS = {
        "workflow_execution": "workflow execution",
        "output_presence": "output presence",
        "task_alignment": "task alignment",
        "language_alignment": "language alignment",
        "grounding_evidence": "grounding evidence",
        "verification_evidence": "verification evidence",
        "structured_output_contract": "structured output",
        "side_effect_evidence": "execution receipts",
        "complex_capability_evidence": "complex capability evidence",
        "scenario_alignment": "scenario alignment",
    }
    CJK_RE = re.compile(r"[\u4e00-\u9fff]")
    EN_TOKEN_RE = re.compile(r"[a-zA-Z][a-zA-Z0-9_-]{1,}")
    KEYWORD_RE = re.compile(r"[\u4e00-\u9fff]{2,12}|[a-zA-Z][a-zA-Z0-9_-]{2,}")
    KEYWORD_CLEAN_RE = re.compile(r"[^0-9a-z\u4e00-\u9fff]+")
    DATE_RE = re.compile(r"(20\d{2}[-/年]\d{1,2}[-/月]\d{1,2}(?:日)?(?:[ T]\d{1,2}:\d{2}(?::\d{2})?)?)")
    TIME_RE = re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\b")
    BACKTICK_ANCHOR_RE = re.compile(r"`[^`\n]{2,120}`")
    HTTP_ROUTE_ANCHOR_RE = re.compile(r"(?i)\b(?:get|post|put|patch|delete)\s+/[a-z0-9_./{}:-]{3,160}")
    API_PATH_ANCHOR_RE = re.compile(r"/api/[A-Za-z0-9_./{}:-]{3,160}")
    FILE_ANCHOR_RE = re.compile(r"(?i)\b(?:[\w.-]+[\\/])*[\w.-]+\.(?:md|txt|json|ya?ml|toml|env|ini|cfg|conf|py|ps1|sh)\b")
    ENV_VAR_ANCHOR_RE = re.compile(r"\b[A-Z][A-Z0-9_]{5,}\b")
    COMMAND_ANCHOR_RE = re.compile(r"(?i)\bocde(?:\s+[a-z0-9_.-]+){0,4}\b")
    SNAKE_CASE_ANCHOR_RE = re.compile(r"\b[a-z][a-z0-9]*(?:_[a-z0-9]+){1,6}\b")
    DOMAIN_HINTS = (
        "知识库",
        "项目代号",
        "运行检查",
        "结论",
        "证据",
        "当前时间",
        "时间工具",
        "时间",
        "http",
        "探针",
        "状态码",
        "迭代",
        "循环",
        "服务",
        "工具",
        "知识",
    )
    REFUSAL_MARKERS = (
        "不知道",
        "无法确认",
        "无法判断",
        "没有足够信息",
        "未找到",
        "i don't know",
        "cannot determine",
        "not enough information",
    )
    STOPWORDS = {
        "请用",
        "简体中文",
        "回答",
        "说明",
        "一下",
        "这个",
        "那个",
        "请问",
        "问题",
        "结果",
        "任务",
        "workflow",
        "dify",
        "openclaw",
        "以及",
        "并且",
        "如果",
        "当前",
        "进行",
        "构建",
        "工作流",
    }
    KEYWORD_NOISE_FRAGMENTS = (
        "请基于",
        "请用",
        "请按",
        "请将",
        "请",
        "回答",
        "说明",
        "解释",
        "总结",
        "生成",
        "输出",
        "结果",
        "任务",
        "构建",
        "工作流",
        "并保证",
        "并确保",
        "并使用",
        "并按",
        "并",
        "以及",
        "如果",
        "当前",
        "进行",
        "这个",
        "那个",
        "一下",
        "什么",
        "多少",
        "如何",
        "是否",
        "用户",
        "友好",
        "简体中文",
        "中文",
        "基于",
        "对于",
        "对",
        "用",
        "的",
        "是",
        "吗",
        "呢",
        "吧",
    )

    def __init__(
        self,
        openclaw: OpenClawClient | None = None,
        *,
        acceptance_rules_path: Path | None = None,
    ) -> None:
        self._openclaw = openclaw
        self._acceptance_rules_path = acceptance_rules_path
        self._acceptance_rules_cache: str | None = None

    def evaluate(
        self,
        *,
        request: ExpertTaskRequest,
        route: TaskRouteDecision,
        blueprint: CapabilityBlueprint | None,
        workflow_result: WorkflowSpecResult,
        evaluation_mode: str = "build",
    ) -> ExpertQualityEvaluation:
        output_text = self._extract_output_text(workflow_result.run_outputs)
        signals = [
            self._execution_signal(workflow_result),
            self._output_signal(output_text, workflow_result.run_outputs),
            self._language_signal(request, output_text),
            self._task_alignment_signal(request, output_text),
            self._scenario_signal(request, blueprint, workflow_result, output_text),
        ]
        signals.extend(
            self._contract_signals(
                route=route,
                workflow_result=workflow_result,
                output_text=output_text,
            )
        )
        complex_signal = self._complex_capability_signal(blueprint=blueprint, output_text=output_text)
        if complex_signal is not None:
            signals.append(complex_signal)
        heuristic_score = self._weighted_score(signals)
        issues = [signal.detail for signal in signals if not signal.passed]
        actions = self._recommended_actions(signals, blueprint)

        evaluation_source = QUALITY_EVALUATION_HEURISTIC
        openclaw_review = None
        final_score = heuristic_score
        summary = self._build_summary(
            score=heuristic_score,
            threshold=request.quality_threshold,
            signals=signals,
            output_text=output_text,
        )

        if self._should_use_openclaw_review(
            request=request,
            evaluation_mode=evaluation_mode,
            heuristic_score=heuristic_score,
            workflow_result=workflow_result,
        ):
            openclaw_review = self._request_openclaw_review(
                request=request,
                route=route,
                blueprint=blueprint,
                workflow_result=workflow_result,
                output_text=output_text,
            )
            has_valid_openclaw_verdict = (
                openclaw_review.used
                and openclaw_review.error is None
                and (openclaw_review.score is not None or openclaw_review.passed is not None)
            )
            if has_valid_openclaw_verdict and openclaw_review.score is None:
                evaluation_source = QUALITY_EVALUATION_OPENCLAW
            if openclaw_review.score is not None:
                final_score = round((heuristic_score * 0.7) + (openclaw_review.score * 0.3), 4)
                evaluation_source = QUALITY_EVALUATION_HYBRID
            if has_valid_openclaw_verdict and openclaw_review.summary:
                summary = openclaw_review.summary
            if openclaw_review.error:
                review_issue = f"OpenClaw 评审不可用：{openclaw_review.error}"
                if review_issue not in issues:
                    issues.append(review_issue)
                review_action = "先恢复 OpenClaw 评审，再决定是否发布复杂工作流。"
                if review_action not in actions:
                    actions.append(review_action)
            for issue in openclaw_review.issues:
                if issue and issue not in issues:
                    issues.append(issue)
            for action in openclaw_review.recommended_actions:
                if action and action not in actions:
                    actions.append(action)

        passed = self._passes_quality_gate(
            request=request,
            route=route,
            blueprint=blueprint,
            signals=signals,
            final_score=final_score,
            openclaw_review=openclaw_review,
            evaluation_mode=evaluation_mode,
        )
        failure_attribution = self._build_failure_attribution(
            request=request,
            route=route,
            blueprint=blueprint,
            signals=signals,
            final_score=final_score,
            openclaw_review=openclaw_review,
            evaluation_mode=evaluation_mode,
            release_passed=passed,
        )
        if not passed and summary.startswith("质量评估通过"):
            failure_reason = failure_attribution.root_cause_summary or ("；".join(issues[:3]) or "未满足发布门禁。")
            summary = f"质量评估未通过，分数 {final_score:.2f}。原因：{failure_reason}"
        if passed and summary.startswith("质量评估未通过"):
            summary = (
                f"质量门禁通过，分数 {final_score:.2f}，但仍存在可优化项："
                + "；".join(issues[:3])
            )
        if passed and openclaw_review is not None and openclaw_review.error and not summary.startswith("质量门禁通过"):
            review_note = failure_attribution.root_cause_summary or openclaw_review.error
            summary = f"质量门禁通过，分数 {final_score:.2f}，但 OpenClaw 评审状态={failure_attribution.review_status}：{review_note}"

        return ExpertQualityEvaluation(
            score=final_score,
            threshold=request.quality_threshold,
            passed=passed,
            summary=summary,
            issues=issues,
            recommended_actions=actions,
            signals=signals,
            evaluation_source=evaluation_source,
            output_excerpt=output_text[:1200],
            openclaw_review=openclaw_review,
            failure_attribution=failure_attribution,
        )

    def _execution_signal(self, workflow_result: WorkflowSpecResult) -> QualitySignal:
        passed = workflow_result.run_status == "succeeded"
        detail = "工作流执行成功。" if passed else f"工作流执行失败：{workflow_result.run_error or workflow_result.run_status or 'unknown'}"
        return QualitySignal(
            name="workflow_execution",
            score=1.0 if passed else 0.0,
            weight=0.35,
            passed=passed,
            detail=detail,
        )

    def _output_signal(self, output_text: str, run_outputs: dict[str, Any]) -> QualitySignal:
        has_output = bool(output_text.strip()) or bool(run_outputs)
        detail = "检测到有效输出。" if has_output else "输出为空，无法作为可复用工作流产物。"
        score = 1.0 if has_output and len(output_text.strip()) >= 2 else (0.6 if has_output else 0.0)
        return QualitySignal(
            name="output_presence",
            score=score,
            weight=0.15,
            passed=has_output,
            detail=detail,
            metadata={"output_length": len(output_text.strip())},
        )

    def _language_signal(self, request: ExpertTaskRequest, output_text: str) -> QualitySignal:
        preferred_language = request.preferred_language.strip().lower()
        if not preferred_language.startswith("zh"):
            return QualitySignal(
                name="language_alignment",
                score=1.0,
                weight=0.15,
                passed=True,
                detail="未要求中文输出。",
            )

        chinese_chars = len(self.CJK_RE.findall(output_text))
        english_tokens = self.EN_TOKEN_RE.findall(output_text)
        symbolic_short_answer = bool(output_text.strip()) and len(output_text.strip()) <= 24 and len(english_tokens) <= 2
        passed = chinese_chars >= 2 or symbolic_short_answer
        if chinese_chars >= 2:
            score = 1.0
            detail = "输出对中文用户友好。"
        elif symbolic_short_answer:
            score = 0.8
            detail = "输出是短答案或代码值，虽非中文句式但仍可接受。"
        else:
            score = 0.2 if output_text.strip() else 0.0
            detail = "输出没有体现明显的中文友好性。"
        return QualitySignal(
            name="language_alignment",
            score=score,
            weight=0.15,
            passed=passed,
            detail=detail,
            metadata={"preferred_language": request.preferred_language, "chinese_chars": chinese_chars},
        )

    def _task_alignment_signal(self, request: ExpertTaskRequest, output_text: str) -> QualitySignal:
        normalized_output = output_text.lower()
        compact_output = self._normalize_keyword_text(output_text)
        requested_sections = self._requested_sections(request)
        keywords = self._extract_keywords(f"{request.task}\n{request.validation_query}")
        matched_keywords = [
            item
            for item in keywords
            if self._keyword_matches_output(
                keyword=item,
                normalized_output=normalized_output,
                compact_output=compact_output,
            )
        ]
        matched_sections = self._matched_requested_sections(
            section_names=requested_sections,
            normalized_output=normalized_output,
            compact_output=compact_output,
        )
        refusal = any(marker in normalized_output for marker in self.REFUSAL_MARKERS)
        symbolic_short_answer = bool(output_text.strip()) and len(output_text.strip()) <= 24
        coverage_candidates: list[float] = []
        if keywords:
            coverage_candidates.append(len(matched_keywords) / len(keywords))
        if requested_sections:
            coverage_candidates.append(len(matched_sections) / len(requested_sections))
        coverage = max(coverage_candidates) if coverage_candidates else 0.0

        if refusal and coverage < 0.2 and not symbolic_short_answer:
            score = 0.0
            passed = False
            detail = "输出包含明显的拒答或信息不足表达。"
        elif not keywords and not requested_sections:
            score = 1.0 if output_text.strip() else 0.0
            passed = bool(output_text.strip())
            detail = "未提取到稳定关键词，按是否有实际输出评估。"
        else:
            score = max(coverage, 0.8 if symbolic_short_answer and output_text.strip() else 0.0)
            passed = coverage >= 0.2 or (symbolic_short_answer and bool(output_text.strip()))
            detail = (
                f"任务关键词覆盖 {len(matched_keywords)}/{len(keywords)}，"
                f"显式章节覆盖 {len(matched_sections)}/{len(requested_sections)}。"
                if requested_sections
                else f"关键词覆盖 {len(matched_keywords)}/{len(keywords)}。"
            )

        return QualitySignal(
            name="task_alignment",
            score=min(score, 1.0),
            weight=0.15,
            passed=passed,
            detail=detail,
            metadata={
                "keywords": keywords,
                "matched_keywords": matched_keywords,
                "requested_sections": requested_sections,
                "matched_sections": matched_sections,
            },
        )

    def _complex_capability_signal(
        self,
        *,
        blueprint: CapabilityBlueprint | None,
        output_text: str,
    ) -> QualitySignal | None:
        if blueprint is None or blueprint.build_strategy != "complex":
            return None

        lowered = output_text.lower()
        knowledge_markers = ["知识库", "检索", "文档", "资料", "dataset", "record", "records"]
        time_markers = ["当前时间", "时间工具", "上海时间", "北京时间", "timestamp"]
        http_markers = ["http", "状态码", "回显", "probe", "探针", "args", "请求参数"]

        matched_knowledge = self._matched_markers(output_text, lowered, knowledge_markers)
        matched_time = self._matched_markers(output_text, lowered, time_markers)
        matched_http = self._matched_markers(output_text, lowered, http_markers)

        knowledge_present = bool(matched_knowledge)
        time_present = bool(matched_time) or bool(self.DATE_RE.search(output_text)) or bool(self.TIME_RE.search(output_text))
        http_present = bool(matched_http)

        covered = [
            ("知识库依据", knowledge_present),
            ("时间证据", time_present),
            ("HTTP 检查", http_present),
        ]
        covered_count = sum(1 for _, present in covered if present)
        missing = [label for label, present in covered if not present]
        score = covered_count / len(covered)
        passed = not missing
        detail = (
            f"复杂能力证据覆盖 {covered_count}/{len(covered)}，已体现知识库依据、时间证据和 HTTP 检查。"
            if passed
            else f"复杂能力证据覆盖 {covered_count}/{len(covered)}，缺失：{'、'.join(missing)}。"
        )

        return QualitySignal(
            name="complex_capability_evidence",
            score=score,
            weight=0.20,
            passed=passed,
            detail=detail,
            metadata={
                "knowledge_present": knowledge_present,
                "time_present": time_present,
                "http_present": http_present,
                "matched_knowledge_markers": matched_knowledge,
                "matched_time_markers": matched_time,
                "matched_http_markers": matched_http,
            },
        )

    def _scenario_signal(
        self,
        request: ExpertTaskRequest,
        blueprint: CapabilityBlueprint | None,
        workflow_result: WorkflowSpecResult,
        output_text: str,
    ) -> QualitySignal:
        strategy = "" if blueprint is None else blueprint.build_strategy
        requested_sections = self._requested_sections(request)
        if requested_sections:
            matched = self._matched_requested_sections(
                section_names=requested_sections,
                normalized_output=output_text.lower(),
                compact_output=self._normalize_keyword_text(output_text),
            )
            score = len(matched) / len(requested_sections)
            passed = len(matched) == len(requested_sections)
            return QualitySignal(
                name="scenario_alignment",
                score=score,
                weight=0.20,
                passed=passed,
                detail=f"显式章节命中 {len(matched)}/{len(requested_sections)}。",
                metadata={"expected_sections": requested_sections, "matched_sections": matched},
            )

        if strategy == "complex":
            expected_sections = default_complex_response_sections()
            matched = [item for item in expected_sections if item in output_text]
            score = len(matched) / len(expected_sections)
            passed = len(matched) == len(expected_sections)
            detail = (
                f"复杂工作流结构命中 {len(matched)}/{len(expected_sections)}。"
                if expected_sections
                else "复杂工作流未要求额外结构。"
            )
            return QualitySignal(
                name="scenario_alignment",
                score=score,
                weight=0.20,
                passed=passed,
                detail=detail,
                metadata={"expected_sections": expected_sections, "matched_sections": matched},
            )

        if strategy == "advanced-suite":
            required_keys = {"iteration", "loop", "native_knowledge"}
            keys = set(workflow_result.run_outputs.keys())
            score = len(required_keys & keys) / len(required_keys)
            passed = required_keys <= keys
            detail = f"高级节点结果键覆盖 {len(required_keys & keys)}/{len(required_keys)}。"
            return QualitySignal(
                name="scenario_alignment",
                score=score,
                weight=0.20,
                passed=passed,
                detail=detail,
                metadata={"required_keys": sorted(required_keys), "actual_keys": sorted(keys)},
            )

        if strategy in {"http-service", "tool"} and output_text.strip():
            return QualitySignal(
                name="scenario_alignment",
                score=1.0 if request.preferred_language.lower().startswith("zh") else 0.8,
                weight=0.20,
                passed=True,
                detail="HTTP/工具工作流已产出可消费结果。",
            )

        passed = bool(output_text.strip()) or workflow_result.run_status == "succeeded"
        return QualitySignal(
            name="scenario_alignment",
            score=1.0 if passed else 0.0,
            weight=0.20,
            passed=passed,
            detail="场景级检查通过。" if passed else "场景级检查未通过。",
        )

    def _contract_signals(
        self,
        *,
        route: TaskRouteDecision,
        workflow_result: WorkflowSpecResult,
        output_text: str,
    ) -> list[QualitySignal]:
        profile = route.feasibility_profile
        if profile is None:
            return []

        signals: list[QualitySignal] = []
        if profile.requires_grounding:
            signals.append(self._grounding_evidence_signal(workflow_result.run_outputs, output_text))
        if profile.requires_verification:
            signals.append(self._verification_evidence_signal(workflow_result.run_outputs, output_text))
        if profile.requires_structured_output:
            signals.append(self._structured_output_signal(workflow_result.run_outputs, output_text))
        if profile.requires_side_effect_execution:
            signals.append(self._side_effect_evidence_signal(workflow_result.run_outputs, output_text))
        return signals

    def _grounding_evidence_signal(self, run_outputs: dict[str, Any], output_text: str) -> QualitySignal:
        lowered = output_text.lower()
        markers = self._matched_markers(
            output_text,
            lowered,
            [
                "证据",
                "依据",
                "来源",
                "引用",
                "知识库",
                "检索",
                "dataset",
                "citation",
                "source",
                "document",
                "record",
            ],
        )
        output_keys = self._matched_output_keys(
            run_outputs,
            {
                "citation",
                "citations",
                "source",
                "sources",
                "document",
                "documents",
                "record",
                "records",
                "retrieval",
                "dataset",
                "datasets",
                "hits",
            },
        )
        document_anchor_markers = self._document_anchor_markers(run_outputs, output_text)
        evidence_count = len(markers) + len(output_keys)
        if evidence_count == 0 and len(document_anchor_markers) >= 2:
            evidence_count = len(document_anchor_markers)
        passed = evidence_count > 0
        score = min(1.0, 0.45 + (0.2 * evidence_count)) if passed else 0.0
        detail = (
            "Detected grounding evidence in workflow output."
            if passed
            else "Task requires grounded evidence, but the workflow output does not expose citations, sources, or retrieval results."
        )
        return QualitySignal(
            name="grounding_evidence",
            score=score,
            weight=0.12,
            passed=passed,
            detail=detail,
            metadata={
                "matched_markers": markers,
                "matched_output_keys": output_keys,
                "matched_document_anchors": document_anchor_markers,
            },
        )

    def _document_anchor_markers(self, run_outputs: dict[str, Any], output_text: str) -> list[str]:
        has_structured_output = isinstance(run_outputs.get("structured_output"), dict)
        has_sectioned_text = output_text.count("**") >= 4 or "### " in output_text
        if not has_structured_output and not has_sectioned_text:
            return []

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
            for match in pattern.finditer(output_text):
                candidate = match.group(0).strip()
                normalized = candidate.lower()
                if not candidate or normalized in seen:
                    continue
                seen.add(normalized)
                anchors.append(candidate)
                if len(anchors) >= 8:
                    return anchors
        return anchors

    def _verification_evidence_signal(self, run_outputs: dict[str, Any], output_text: str) -> QualitySignal:
        lowered = output_text.lower()
        markers = self._matched_markers(
            output_text,
            lowered,
            [
                "验证",
                "验证结果",
                "核验",
                "校验",
                "审核",
                "审计",
                "一致",
                "一致性",
                "完整性",
                "有效性",
                "缺失项",
                "异常",
                "verify",
                "validation",
                "audit",
                "consistency",
                "integrity",
                "checked",
                "pass",
                "fail",
            ],
        )
        output_keys = self._matched_output_keys(
            run_outputs,
            {
                "verification",
                "verification_status",
                "verified",
                "validation",
                "validation_result",
                "audit",
                "checks",
                "anomalies",
                "issues",
                "errors",
            },
        )
        evidence_count = len(markers) + len(output_keys)
        passed = evidence_count > 0
        score = min(1.0, 0.45 + (0.2 * evidence_count)) if passed else 0.0
        detail = (
            "Detected verification or audit evidence in workflow output."
            if passed
            else "Task requires verification, but the workflow output does not show any validation, audit, anomaly, or consistency-check evidence."
        )
        return QualitySignal(
            name="verification_evidence",
            score=score,
            weight=0.12,
            passed=passed,
            detail=detail,
            metadata={"matched_markers": markers, "matched_output_keys": output_keys},
        )

    def _structured_output_signal(self, run_outputs: dict[str, Any], output_text: str) -> QualitySignal:
        parsed_json = self._parse_json_like_text(output_text)
        has_nested_payload = self._has_nested_structure(run_outputs)
        markdown_table = output_text.count("|") >= 4 and "\n" in output_text
        passed = parsed_json is not None or has_nested_payload or markdown_table
        detail = (
            "Detected machine-readable structured output."
            if passed
            else "Task requires structured output, but the workflow result is not JSON-like, table-like, or a nested structured payload."
        )
        return QualitySignal(
            name="structured_output_contract",
            score=1.0 if passed else 0.0,
            weight=0.12,
            passed=passed,
            detail=detail,
            metadata={
                "json_like": parsed_json is not None,
                "markdown_table": markdown_table,
                "nested_payload": has_nested_payload,
            },
        )

    def _side_effect_evidence_signal(self, run_outputs: dict[str, Any], output_text: str) -> QualitySignal:
        lowered = output_text.lower()
        markers = self._matched_markers(
            output_text,
            lowered,
            [
                "调用成功",
                "已提交",
                "已同步",
                "已创建",
                "已更新",
                "状态码",
                "request id",
                "response",
                "status code",
                "submitted",
                "updated",
                "created",
                "synced",
                "http",
                "tool",
            ],
        )
        output_keys = self._matched_output_keys(
            run_outputs,
            {
                "status_code",
                "response",
                "request_id",
                "result_id",
                "success",
                "http",
                "tool",
                "service",
                "webhook",
                "created",
                "updated",
                "submitted",
            },
        )
        evidence_count = len(markers) + len(output_keys)
        passed = evidence_count > 0
        score = min(1.0, 0.45 + (0.2 * evidence_count)) if passed else 0.0
        detail = (
            "Detected side-effect execution evidence in workflow output."
            if passed
            else "Task requires real side effects, but the workflow output does not expose service responses, tool results, status codes, or execution receipts."
        )
        return QualitySignal(
            name="side_effect_evidence",
            score=score,
            weight=0.12,
            passed=passed,
            detail=detail,
            metadata={"matched_markers": markers, "matched_output_keys": output_keys},
        )

    @staticmethod
    def _weighted_score(signals: list[QualitySignal]) -> float:
        total_weight = sum(item.weight for item in signals) or 1.0
        return round(sum(item.score * item.weight for item in signals) / total_weight, 4)

    def _required_signal_names(
        self,
        *,
        request: ExpertTaskRequest,
        route: TaskRouteDecision,
        blueprint: CapabilityBlueprint | None,
        signal_map: dict[str, QualitySignal],
    ) -> list[str]:
        required_names = ["workflow_execution", "output_presence", "task_alignment"]
        if request.preferred_language.lower().startswith("zh"):
            required_names.append("language_alignment")

        strategy = "" if blueprint is None else blueprint.build_strategy
        if self._requested_sections(request) or strategy == "advanced-suite":
            required_names.append("scenario_alignment")

        profile = route.feasibility_profile
        if profile is not None:
            if profile.requires_grounding:
                required_names.append("grounding_evidence")
            if profile.requires_verification:
                required_names.append("verification_evidence")
            if profile.requires_structured_output:
                required_names.append("structured_output_contract")
            if profile.requires_side_effect_execution:
                required_names.append("side_effect_evidence")

        if blueprint is not None and blueprint.build_strategy == "complex":
            if signal_map.get("complex_capability_evidence") is not None:
                required_names.append("complex_capability_evidence")

        deduped: list[str] = []
        for name in required_names:
            if name not in deduped:
                deduped.append(name)
        return deduped

    def _openclaw_review_blocks_release(
        self,
        *,
        request: ExpertTaskRequest,
        blueprint: CapabilityBlueprint | None,
        signal_map: dict[str, QualitySignal],
        final_score: float,
        openclaw_review: OpenClawQualityReview | None,
        evaluation_mode: str,
    ) -> bool:
        if blueprint is None or blueprint.build_strategy != "complex":
            return False
        if not request.enable_openclaw_evaluation or evaluation_mode != "build":
            return False

        review_ok = (
            openclaw_review is not None
            and openclaw_review.used
            and openclaw_review.error is None
            and openclaw_review.passed is True
        )
        if review_ok:
            return False
        return not self._allows_complex_heuristic_fallback(
            signal_map=signal_map,
            final_score=final_score,
            threshold=request.quality_threshold,
        )

    def _build_failure_attribution(
        self,
        *,
        request: ExpertTaskRequest,
        route: TaskRouteDecision,
        blueprint: CapabilityBlueprint | None,
        signals: list[QualitySignal],
        final_score: float,
        openclaw_review: OpenClawQualityReview | None,
        evaluation_mode: str,
        release_passed: bool,
    ) -> QualityFailureAttribution:
        signal_map = {item.name: item for item in signals}
        required_names = self._required_signal_names(
            request=request,
            route=route,
            blueprint=blueprint,
            signal_map=signal_map,
        )
        blocker_signals = [name for name in required_names if not signal_map.get(name) or not signal_map[name].passed]
        blocker_details = [
            signal_map[name].detail
            for name in blocker_signals
            if signal_map.get(name) is not None and signal_map[name].detail
        ]
        review_status = self._review_status(openclaw_review)
        review_gate_blocked = self._openclaw_review_blocks_release(
            request=request,
            blueprint=blueprint,
            signal_map=signal_map,
            final_score=final_score,
            openclaw_review=openclaw_review,
            evaluation_mode=evaluation_mode,
        )

        primary_category = "passed"
        tuning_focus: list[str] = []
        for signal_name in self.FAILURE_CATEGORY_PRIORITY:
            if signal_name not in blocker_signals:
                continue
            primary_category, focus = self.FAILURE_CATEGORY_MAP[signal_name]
            tuning_focus.append(focus)
            break
        for signal_name in blocker_signals:
            mapping = self.FAILURE_CATEGORY_MAP.get(signal_name)
            if mapping is None:
                continue
            focus = mapping[1]
            if focus not in tuning_focus:
                tuning_focus.append(focus)

        if review_gate_blocked and "stabilize_openclaw_review" not in tuning_focus:
            tuning_focus.append("stabilize_openclaw_review")
        if not release_passed and final_score < request.quality_threshold and "raise_quality_score" not in tuning_focus:
            tuning_focus.append("raise_quality_score")

        if review_gate_blocked and not blocker_signals:
            primary_category = "review_gate_blocked"
        elif not release_passed and not blocker_signals:
            primary_category = "score_below_threshold"
        elif release_passed and review_status not in {"not_requested", "valid"}:
            primary_category = "review_unreliable"

        if release_passed:
            if review_status not in {"not_requested", "valid"}:
                root_cause_summary = (
                    "结果质量已经通过，但 OpenClaw 评审链路未提供可靠判定，当前以本地结果评估为准。"
                )
            else:
                root_cause_summary = "结果质量通过，未发现阻断发布的质量缺口。"
        elif blocker_signals:
            labels = [self.FAILURE_LABELS.get(name, name) for name in blocker_signals]
            root_cause_summary = "阻断发布的结果问题：" + "、".join(labels)
        elif review_gate_blocked:
            root_cause_summary = "复杂工作流结果接近可用，但 OpenClaw 评审链路不可用或返回了无效评审协议。"
        else:
            root_cause_summary = f"综合质量分数 {final_score:.2f} 低于门禁阈值 {request.quality_threshold:.2f}。"

        metadata = {
            "required_signal_names": required_names,
            "evaluation_mode": evaluation_mode,
            "final_score": final_score,
            "threshold": request.quality_threshold,
        }
        if openclaw_review is not None and openclaw_review.metadata:
            metadata["openclaw_review_metadata"] = dict(openclaw_review.metadata)

        return QualityFailureAttribution(
            release_blocked=not release_passed,
            primary_category=primary_category,
            blocker_signals=blocker_signals,
            blocker_details=blocker_details,
            review_status=review_status,
            review_gate_blocked=review_gate_blocked,
            root_cause_summary=root_cause_summary,
            tuning_focus=tuning_focus,
            metadata=metadata,
        )

    @staticmethod
    def _review_status(openclaw_review: OpenClawQualityReview | None) -> str:
        if openclaw_review is None or not openclaw_review.used:
            return "not_requested"
        if openclaw_review.error:
            return openclaw_review.review_status or "unavailable"
        if openclaw_review.score is not None or openclaw_review.passed is not None:
            return "valid"
        return openclaw_review.review_status or "invalid_schema"

    def _passes_quality_gate(
        self,
        *,
        request: ExpertTaskRequest,
        route: TaskRouteDecision,
        blueprint: CapabilityBlueprint | None,
        signals: list[QualitySignal],
        final_score: float,
        openclaw_review: OpenClawQualityReview | None,
        evaluation_mode: str,
    ) -> bool:
        signal_map = {item.name: item for item in signals}
        required_names = self._required_signal_names(
            request=request,
            route=route,
            blueprint=blueprint,
            signal_map=signal_map,
        )
        required = [bool(signal_map.get(name)) and signal_map[name].passed for name in required_names]
        if self._openclaw_review_blocks_release(
            request=request,
            blueprint=blueprint,
            signal_map=signal_map,
            final_score=final_score,
            openclaw_review=openclaw_review,
            evaluation_mode=evaluation_mode,
        ):
            return False
        if openclaw_review is not None and openclaw_review.used and openclaw_review.passed is False:
            return False
        return all(required) and final_score >= request.quality_threshold

    @staticmethod
    def _allows_complex_heuristic_fallback(
        *,
        signal_map: dict[str, QualitySignal],
        final_score: float,
        threshold: float,
    ) -> bool:
        critical_names = (
            "workflow_execution",
            "output_presence",
            "task_alignment",
            "scenario_alignment",
            "grounding_evidence",
            "verification_evidence",
            "complex_capability_evidence",
        )
        if not all(signal_map.get(name) is not None and signal_map[name].passed for name in critical_names):
            return False
        structured_signal = signal_map.get("structured_output_contract")
        side_effect_signal = signal_map.get("side_effect_evidence")
        if structured_signal is not None and not structured_signal.passed:
            return False
        if side_effect_signal is not None and not side_effect_signal.passed:
            return False
        return final_score >= max(threshold + 0.15, 0.85)

    def _recommended_actions(self, signals: list[QualitySignal], blueprint: CapabilityBlueprint | None) -> list[str]:
        actions: list[str] = []
        signal_map = {item.name: item for item in signals}
        if not signal_map["workflow_execution"].passed:
            actions.append("先修复工作流执行错误，再考虑发布或注册。")
        if not signal_map["language_alignment"].passed:
            actions.append("强化中文输出约束，必要时增加结果总结节点。")
        if not signal_map["task_alignment"].passed:
            actions.append("提高任务对齐度，补足验证问题中的关键要素。")
        grounding_signal = signal_map.get("grounding_evidence")
        if grounding_signal is not None and not grounding_signal.passed:
            actions.append("Expose retrieval evidence, citations, or source snippets in the final output.")
        verification_signal = signal_map.get("verification_evidence")
        if verification_signal is not None and not verification_signal.passed:
            actions.append("Add an explicit verification or audit result section instead of only giving a conclusion.")
        structured_signal = signal_map.get("structured_output_contract")
        if structured_signal is not None and not structured_signal.passed:
            actions.append("Return machine-readable JSON, a table, or another stable structured payload.")
        side_effect_signal = signal_map.get("side_effect_evidence")
        if side_effect_signal is not None and not side_effect_signal.passed:
            actions.append(
                "Expose real tool/service execution receipts such as status codes, request ids, or service responses."
            )
        if blueprint is not None and blueprint.build_strategy == "complex":
            complex_signal = signal_map.get("complex_capability_evidence")
            if complex_signal is not None and not complex_signal.passed:
                actions.append("复杂工作流必须显式输出知识库依据、当前时间和 HTTP 检查结果。")
        if not signal_map["scenario_alignment"].passed:
            if blueprint is not None and blueprint.build_strategy == "complex":
                actions.append("强制输出“结论、证据、运行检查”三段结构。")
            elif blueprint is not None and blueprint.build_strategy in {"knowledge-native", "knowledge-api"}:
                actions.append("优化知识检索策略或切换检索模式。")
            else:
                actions.append("根据蓝图补齐缺失的场景输出结构。")
        return actions

    def _build_summary(
        self,
        *,
        score: float,
        threshold: float,
        signals: list[QualitySignal],
        output_text: str,
    ) -> str:
        failed = [item.name for item in signals if not item.passed]
        if not failed:
            return f"质量评估通过，分数 {score:.2f}，高于阈值 {threshold:.2f}。"
        excerpt = output_text[:160].replace("\n", " ").strip()
        if excerpt:
            return f"质量评估未通过，分数 {score:.2f}，失败信号：{', '.join(failed)}。输出摘录：{excerpt}"
        return f"质量评估未通过，分数 {score:.2f}，失败信号：{', '.join(failed)}。"

    def _should_use_openclaw_review(
        self,
        *,
        request: ExpertTaskRequest,
        evaluation_mode: str,
        heuristic_score: float,
        workflow_result: WorkflowSpecResult,
    ) -> bool:
        if not request.enable_openclaw_evaluation or self._openclaw is None:
            return False
        if evaluation_mode == "reuse":
            return heuristic_score < request.quality_threshold or workflow_result.run_status != "succeeded"
        return True

    def _request_openclaw_review(
        self,
        *,
        request: ExpertTaskRequest,
        route: TaskRouteDecision,
        blueprint: CapabilityBlueprint | None,
        workflow_result: WorkflowSpecResult,
        output_text: str,
    ) -> OpenClawQualityReview:
        prompt = self._build_openclaw_prompt(
            request=request,
            route=route,
            blueprint=blueprint,
            workflow_result=workflow_result,
            output_text=output_text,
        )
        probe, payload = self._openclaw.run_agent_json(
            message=prompt,
            agent_id="quality-review",
            thinking="low",
            timeout_seconds=90,
            session_scope="quality-review",
        )
        if probe.status.value == "error" or payload is None:
            return OpenClawQualityReview(
                used=True,
                review_status="unavailable",
                error=probe.detail,
            )

        text = self._extract_openclaw_text(payload)
        review = self._parse_openclaw_review(text)
        review.used = True
        if review.error is None:
            review.metadata["run_status"] = payload.get("status")
            review = self._normalize_expected_rebind_review(
                request=request,
                route=route,
                workflow_result=workflow_result,
                output_text=output_text,
                review=review,
            )
        return review

    def _build_openclaw_prompt(
        self,
        *,
        request: ExpertTaskRequest,
        route: TaskRouteDecision,
        blueprint: CapabilityBlueprint | None,
        workflow_result: WorkflowSpecResult,
        output_text: str,
    ) -> str:
        acceptance_rules = self._acceptance_rules()
        payload = self._build_openclaw_review_payload(
            request=request,
            route=route,
            blueprint=blueprint,
            workflow_result=workflow_result,
            output_text=output_text,
        )
        return (
            "你是 OCDE 工作流结果质量评审器。请优先根据任务目标、最终输出、真实运行结果和验收规则，"
            "判断这次产出是否真的解决了用户问题、证据是否充分、是否适合作为可复用产物。"
            "评审重点是最终结果，不是节点数量、图结构是否花哨，除非这些直接影响结果质量。"
            "注意：当前是发布前的草稿验证阶段，run_source=draft 本身是预期现象，不应单独作为失败理由。"
            "If route_reason mentions dataset rebinding for uploaded sample reuse, treat it as expected when the final output clearly cites the new uploaded sample and source evidence."
            "你不是路由规划器，也不是调优顾问。禁止输出蓝图推荐、复用决策、策略规划字段。"
            "必须始终输出 score 和 passed 两个评审字段。只返回 JSON，不要附加解释。\n\n"
            "JSON schema:\n"
            '{"score": 0.0, "passed": false, "summary": "", "issues": [], "recommended_actions": []}\n\n'
            "Forbidden fields:\n"
            f"{json.dumps(sorted(self.REVIEW_OFF_TASK_KEYS), ensure_ascii=False)}\n\n"
            "验收规则:\n"
            f"{acceptance_rules}\n\n"
            "待评审数据:\n"
            f"{json.dumps(payload, ensure_ascii=False, indent=2)}"
        )

    def _build_openclaw_review_payload(
        self,
        *,
        request: ExpertTaskRequest,
        route: TaskRouteDecision,
        blueprint: CapabilityBlueprint | None,
        workflow_result: WorkflowSpecResult,
        output_text: str,
    ) -> dict[str, Any]:
        structured_output = self._review_structured_output(workflow_result.run_outputs)
        output_keys = (
            sorted(str(key) for key in workflow_result.run_outputs.keys())
            if isinstance(workflow_result.run_outputs, dict)
            else []
        )
        payload = {
            "task": request.task,
            "validation_query": request.validation_query,
            "preferred_language": request.preferred_language,
            "quality_threshold": request.quality_threshold,
            "route_action": route.action,
            "route_reason": route.reason,
            "blueprint_id": None if blueprint is None else blueprint.blueprint_id,
            "build_strategy": None if blueprint is None else blueprint.build_strategy,
            "required_capabilities": [] if blueprint is None else blueprint.required_capabilities,
            "run_status": workflow_result.run_status,
            "run_error": workflow_result.run_error,
            "run_source": workflow_result.run_source,
            "outputs_excerpt": output_text[:1200],
            "outputs_text": output_text,
            "output_keys": output_keys,
            "structured_output": structured_output,
            "structured_output_section_names": self._review_structured_output_section_names(structured_output),
            "structured_output_missing_sections": self._review_structured_output_missing_sections(structured_output),
            "feasibility_profile": None if route.feasibility_profile is None else route.feasibility_profile.to_mapping(),
            "forbidden_output_fields": sorted(self.REVIEW_OFF_TASK_KEYS),
        }
        return payload

    def _acceptance_rules(self) -> str:
        if self._acceptance_rules_cache is not None:
            return self._acceptance_rules_cache
        if self._acceptance_rules_path is not None and self._acceptance_rules_path.exists():
            self._acceptance_rules_cache = self._acceptance_rules_path.read_text(encoding="utf-8").strip()
        else:
            self._acceptance_rules_cache = (
                "1. 至少有一次真实执行成功。\n"
                "2. 优先评估最终输出是否解决任务，而不是工作流图本身是否复杂。\n"
                "3. 如果任务要求知识、时间、HTTP 或其他证据，输出必须明确体现这些结果或缺失原因。\n"
                "4. 中文用户场景优先评估中文可读性和可用性。\n"
                "5. 只有通过结果质量门禁的工作流才能标记为可复用。"
            )
        return self._acceptance_rules_cache

    @staticmethod
    def _extract_openclaw_text(payload: dict[str, Any]) -> str:
        result = payload.get("result")
        if not isinstance(result, dict):
            return ""
        payloads = result.get("payloads")
        if not isinstance(payloads, list):
            return ""
        texts = [
            str(item.get("text") or "").strip()
            for item in payloads
            if isinstance(item, dict) and str(item.get("text") or "").strip()
        ]
        return "\n".join(texts)

    def _parse_openclaw_review(self, text: str) -> OpenClawQualityReview:
        raw = text.strip()
        if not raw:
            return OpenClawQualityReview(
                review_status="empty",
                error="OpenClaw review returned an empty response.",
            )

        candidate = raw
        if not candidate.startswith("{"):
            match = re.search(r"\{.*\}", raw, re.DOTALL)
            if match:
                candidate = match.group(0)
        try:
            payload = json.loads(candidate)
        except json.JSONDecodeError as exc:
            sanitized_candidate = re.sub(r",(\s*[}\]])", r"\1", candidate)
            try:
                payload = json.loads(sanitized_candidate)
            except json.JSONDecodeError:
                fallback = self._parse_openclaw_review_fallback(candidate, raw)
                if fallback is not None:
                    return fallback
                planner_like_fields = self._planner_like_fields_in_text(candidate)
                if planner_like_fields:
                    return OpenClawQualityReview(
                        review_status="off_task",
                        raw_text=raw,
                        error=(
                            "OpenClaw review returned planner-style fields instead of a quality verdict: "
                            + ", ".join(planner_like_fields)
                        ),
                        metadata={"planner_like_fields": planner_like_fields},
                    )
                return OpenClawQualityReview(
                    review_status="parse_error",
                    raw_text=raw,
                    error=f"OpenClaw review JSON parse failed: {exc}",
                )

        if not isinstance(payload, dict):
            return OpenClawQualityReview(
                review_status="invalid_schema",
                raw_text=raw,
                error="OpenClaw review payload is not a JSON object.",
            )

        score = payload.get("score")
        passed = payload.get("passed")
        issues = payload.get("issues") if isinstance(payload.get("issues"), list) else []
        actions = (
            payload.get("recommended_actions") if isinstance(payload.get("recommended_actions"), list) else []
        )
        normalized_score = self._normalize_review_score(score)
        normalized_passed = passed if isinstance(passed, bool) else None
        planner_like_fields = self._planner_like_fields(payload)
        if planner_like_fields and normalized_score is None and normalized_passed is None:
            return OpenClawQualityReview(
                review_status="off_task",
                summary=str(payload.get("summary") or "").strip(),
                issues=[str(item).strip() for item in issues if str(item).strip()],
                recommended_actions=[str(item).strip() for item in actions if str(item).strip()],
                raw_text=raw,
                error=(
                    "OpenClaw review returned planner-style fields instead of a quality verdict: "
                    + ", ".join(planner_like_fields)
                ),
                metadata={"planner_like_fields": planner_like_fields},
            )
        if normalized_score is None and normalized_passed is None:
            return OpenClawQualityReview(
                review_status="invalid_schema",
                summary=str(payload.get("summary") or "").strip(),
                issues=[str(item).strip() for item in issues if str(item).strip()],
                recommended_actions=[str(item).strip() for item in actions if str(item).strip()],
                raw_text=raw,
                error="OpenClaw review payload did not include a valid score or passed verdict.",
            )
        return OpenClawQualityReview(
            review_status="valid",
            score=normalized_score,
            passed=normalized_passed,
            summary=str(payload.get("summary") or "").strip(),
            issues=[str(item).strip() for item in issues if str(item).strip()],
            recommended_actions=[str(item).strip() for item in actions if str(item).strip()],
            raw_text=raw,
            metadata={"planner_like_fields": planner_like_fields},
        )

    def _normalize_expected_rebind_review(
        self,
        *,
        request: ExpertTaskRequest,
        route: TaskRouteDecision,
        workflow_result: WorkflowSpecResult,
        output_text: str,
        review: OpenClawQualityReview,
    ) -> OpenClawQualityReview:
        if request.sample_path is None or not route.artifact_record_id:
            return review
        if workflow_result.run_status != "succeeded" or review.error is not None or review.passed is not False:
            return review
        route_reason = (route.reason or "").lower()
        if "dataset rebinding" not in route_reason and "rebinding" not in route_reason and "重新绑定" not in route.reason:
            return review
        sample_name = Path(request.sample_path).name.strip().lower()
        if sample_name and sample_name not in output_text.lower():
            return review
        retained_issues = [item for item in review.issues if not self._is_rebind_false_negative_text(item)]
        retained_actions = [
            item for item in review.recommended_actions if not self._is_rebind_false_negative_text(item)
        ]
        if retained_issues:
            review.issues = retained_issues
            review.recommended_actions = retained_actions
            return review
        review.passed = True
        review.score = max(review.score or 0.0, 0.85)
        review.summary = (
            "Uploaded sample reuse completed through the expected dataset-rebinding path, "
            "and the final output correctly cites the new knowledge source."
        )
        review.issues = []
        review.recommended_actions = retained_actions
        review.metadata["normalized_rebind_reuse"] = True
        return review

    @staticmethod
    def _is_rebind_false_negative_text(text: str) -> bool:
        lowered = (text or "").lower()
        return any(
            marker in lowered
            for marker in (
                "rebind",
                "rebinding",
                "route_reason",
                "knowledge source",
                "source mismatch",
                "知识库绑定",
                "重新绑定",
                "知识源",
                "可解析",
                "人工干预修复",
            )
        )

    def _parse_openclaw_review_fallback(
        self,
        candidate: str,
        raw: str,
    ) -> OpenClawQualityReview | None:
        score_match = re.search(r'"score"\s*:\s*(-?\d+(?:\.\d+)?)', candidate)
        passed_match = re.search(r'"passed"\s*:\s*(true|false)', candidate, re.IGNORECASE)
        summary = self._extract_json_string_field(candidate, "summary")
        issues = self._extract_json_string_list(candidate, "issues")
        actions = self._extract_json_string_list(candidate, "recommended_actions")

        if score_match is None and passed_match is None and not summary and not issues and not actions:
            return None
        if score_match is None and passed_match is None:
            planner_like_fields = self._planner_like_fields_in_text(candidate)
            if not planner_like_fields:
                return None
            return OpenClawQualityReview(
                review_status="off_task",
                summary=summary,
                issues=issues,
                recommended_actions=actions,
                raw_text=raw,
                error=(
                    "OpenClaw review returned planner-style fields instead of a quality verdict: "
                    + ", ".join(planner_like_fields)
                ),
                metadata={"planner_like_fields": planner_like_fields},
            )

        score = float(score_match.group(1)) if score_match is not None else None
        passed = None
        if passed_match is not None:
            passed = passed_match.group(1).lower() == "true"

        return OpenClawQualityReview(
            review_status="valid",
            score=self._normalize_review_score(score),
            passed=passed,
            summary=summary,
            issues=issues,
            recommended_actions=actions,
            raw_text=raw,
        )

    @staticmethod
    def _planner_like_fields(payload: dict[str, Any]) -> list[str]:
        return sorted(str(key) for key in payload.keys() if str(key) in ExpertQualityEvaluatorService.REVIEW_OFF_TASK_KEYS)

    def _planner_like_fields_in_text(self, text: str) -> list[str]:
        matched: list[str] = []
        for field_name in sorted(self.REVIEW_OFF_TASK_KEYS):
            if re.search(rf'"{re.escape(field_name)}"\s*:', text):
                matched.append(field_name)
        return matched

    @staticmethod
    def _normalize_review_score(score: Any) -> float | None:
        if not isinstance(score, (int, float)):
            return None
        normalized = float(score)
        if 0.0 <= normalized <= 1.0:
            return normalized
        if 1.0 < normalized <= 100.0:
            return round(normalized / 100.0, 4)
        return None

    @staticmethod
    def _extract_json_string_field(candidate: str, field_name: str) -> str:
        match = re.search(
            rf'"{re.escape(field_name)}"\s*:\s*"((?:\\.|[^"\\])*)"',
            candidate,
            re.DOTALL,
        )
        if match is None:
            return ""
        try:
            return json.loads(f'"{match.group(1)}"')
        except json.JSONDecodeError:
            return match.group(1).strip()

    def _extract_json_string_list(self, candidate: str, field_name: str) -> list[str]:
        match = re.search(
            rf'"{re.escape(field_name)}"\s*:\s*\[(.*?)\]',
            candidate,
            re.DOTALL,
        )
        if match is None:
            return []
        values: list[str] = []
        body = match.group(1)
        for line in body.splitlines():
            for item in re.findall(r'"((?:\\.|[^"\\])*)"', line):
                try:
                    normalized = json.loads(f'"{item}"').strip()
                except json.JSONDecodeError:
                    normalized = item.strip()
                if normalized and re.search(r"[\w\u4e00-\u9fff]", normalized):
                    values.append(normalized)
        return values

    @classmethod
    def _json_safe_review_value(cls, value: Any) -> Any:
        if value is None or isinstance(value, (str, int, float, bool)):
            return value
        if isinstance(value, dict):
            normalized: dict[str, Any] = {}
            for key, item in value.items():
                key_text = str(key).strip()
                if not key_text:
                    continue
                normalized[key_text] = cls._json_safe_review_value(item)
            return normalized
        if isinstance(value, (list, tuple)):
            return [cls._json_safe_review_value(item) for item in value]
        return str(value).strip()

    def _review_structured_output(self, run_outputs: dict[str, Any]) -> dict[str, Any] | list[Any] | None:
        if not isinstance(run_outputs, dict):
            return None
        structured = self._json_safe_review_value(run_outputs.get("structured_output"))
        if not isinstance(structured, (dict, list)):
            return None
        if isinstance(structured, dict):
            meta = structured.get("_meta")
            if isinstance(meta, dict) and "raw_answer" in meta:
                stripped_meta = dict(meta)
                stripped_meta.pop("raw_answer", None)
                stripped_meta["raw_answer_omitted"] = True
                structured = dict(structured)
                structured["_meta"] = stripped_meta
        return structured

    @staticmethod
    def _review_structured_output_section_names(structured_output: dict[str, Any] | list[Any] | None) -> list[str]:
        if not isinstance(structured_output, dict):
            return []
        meta = structured_output.get("_meta")
        if not isinstance(meta, dict):
            return []
        section_names = meta.get("section_names")
        if not isinstance(section_names, list):
            return []
        return [str(item).strip() for item in section_names if str(item).strip()]

    @staticmethod
    def _review_structured_output_missing_sections(structured_output: dict[str, Any] | list[Any] | None) -> list[str]:
        if not isinstance(structured_output, dict):
            return []
        meta = structured_output.get("_meta")
        if not isinstance(meta, dict):
            return []
        missing_sections = meta.get("missing_sections")
        if not isinstance(missing_sections, list):
            return []
        return [str(item).strip() for item in missing_sections if str(item).strip()]

    def _extract_output_text(self, payload: Any) -> str:
        preferred = self._preferred_output_text(payload)
        if preferred:
            return preferred
        parts: list[str] = []
        self._collect_output_parts(payload, parts)
        deduped: list[str] = []
        seen: set[str] = set()
        for item in parts:
            if not item or item in seen:
                continue
            seen.add(item)
            deduped.append(item)
        return "\n".join(deduped).strip()

    def _preferred_output_text(self, payload: Any) -> str:
        if not isinstance(payload, dict):
            return ""
        for key in ("text", "answer", "result", "output"):
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        body = payload.get("body")
        if isinstance(body, str) and body.strip():
            return body.strip()
        return ""

    def _collect_output_parts(self, payload: Any, parts: list[str]) -> None:
        if payload is None:
            return
        if isinstance(payload, str):
            text = payload.strip()
            if text:
                parts.append(text)
            return
        if isinstance(payload, dict):
            text_value = payload.get("text")
            parsed_text = self._parse_json_like_text(text_value) if isinstance(text_value, str) else None
            for key in ("text", "answer", "result", "output", "body"):
                value = payload.get(key)
                if isinstance(value, str) and value.strip():
                    parts.append(value.strip())
            for key, value in payload.items():
                if (
                    key == "structured_output"
                    and parsed_text is not None
                    and self._payloads_equivalent(parsed_text, value)
                ):
                    continue
                self._collect_output_parts(value, parts)
            return
        if isinstance(payload, list):
            for item in payload:
                self._collect_output_parts(item, parts)

    def _extract_keywords(self, text: str) -> list[str]:
        normalized = text.strip().lower()
        if not normalized:
            return []
        items: list[str] = []
        seen_compact: set[str] = set()

        def add_candidate(token: str) -> None:
            candidate = token.strip()
            if len(candidate) < 2 or candidate in self.STOPWORDS:
                return
            compact = self._normalize_keyword_text(candidate)
            if len(compact) < 2 or compact in seen_compact:
                return
            seen_compact.add(compact)
            items.append(candidate)

        for token in self.DOMAIN_HINTS:
            if token in normalized:
                add_candidate(token)
        for match in self.KEYWORD_RE.finditer(normalized):
            add_candidate(match.group(0))
        return items[:8]

    def _keyword_matches_output(
        self,
        *,
        keyword: str,
        normalized_output: str,
        compact_output: str,
    ) -> bool:
        lowered_keyword = keyword.lower()
        if lowered_keyword in normalized_output:
            return True
        compact_keyword = self._normalize_keyword_text(keyword)
        return bool(compact_keyword) and compact_keyword in compact_output

    def _normalize_keyword_text(self, text: str) -> str:
        normalized = text.strip().lower()
        if not normalized:
            return ""
        compact = self.KEYWORD_CLEAN_RE.sub("", normalized)
        for fragment in self.KEYWORD_NOISE_FRAGMENTS:
            compact = compact.replace(fragment, "")
        return compact

    def _requested_sections(self, request: ExpertTaskRequest) -> list[str]:
        explicit_sections = normalize_response_sections(request.response_sections)
        if explicit_sections:
            return explicit_sections[:8]
        return extract_explicit_response_sections(f"{request.task}\n{request.validation_query}")

    def _matched_requested_sections(
        self,
        *,
        section_names: list[str],
        normalized_output: str,
        compact_output: str,
    ) -> list[str]:
        return [
            section
            for section in section_names
            if self._keyword_matches_output(
                keyword=section,
                normalized_output=normalized_output,
                compact_output=compact_output,
            )
        ]

    @staticmethod
    def _matched_markers(output_text: str, lowered_text: str, markers: list[str]) -> list[str]:
        matched: list[str] = []
        for marker in markers:
            haystack = lowered_text if marker.isascii() else output_text
            needle = marker.lower() if marker.isascii() else marker
            if needle in haystack and marker not in matched:
                matched.append(marker)
        return matched

    def _matched_output_keys(self, payload: Any, candidate_keys: set[str]) -> list[str]:
        normalized_candidates = {item.lower() for item in candidate_keys}
        keys = sorted(self._collect_output_keys(payload))
        return [item for item in keys if item.lower() in normalized_candidates]

    def _collect_output_keys(self, payload: Any) -> set[str]:
        keys: set[str] = set()
        if isinstance(payload, dict):
            for key, value in payload.items():
                keys.add(str(key))
                keys.update(self._collect_output_keys(value))
        elif isinstance(payload, list):
            for item in payload:
                keys.update(self._collect_output_keys(item))
        return keys

    @staticmethod
    def _has_nested_structure(payload: Any) -> bool:
        if isinstance(payload, dict):
            return any(isinstance(value, (dict, list)) for value in payload.values())
        if isinstance(payload, list):
            return any(isinstance(value, (dict, list)) for value in payload)
        return False

    def _parse_json_like_text(self, text: str) -> Any | None:
        candidate = text.strip()
        if not candidate:
            return None
        if candidate.startswith("```"):
            candidate = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", candidate)
            candidate = re.sub(r"\s*```$", "", candidate)
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            decoder = json.JSONDecoder()
            for index, char in enumerate(candidate):
                if char not in "{[":
                    continue
                try:
                    parsed, _ = decoder.raw_decode(candidate[index:])
                except json.JSONDecodeError:
                    continue
                return parsed
            return None

    @staticmethod
    def _payloads_equivalent(left: Any, right: Any) -> bool:
        if isinstance(left, (dict, list)) and isinstance(right, (dict, list)):
            return left == right
        return False
