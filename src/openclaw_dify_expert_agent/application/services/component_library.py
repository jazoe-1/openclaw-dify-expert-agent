from __future__ import annotations

import json
import shutil
from pathlib import Path

from openclaw_dify_expert_agent.application.services.http_service_workflow import HttpServiceWorkflowService
from openclaw_dify_expert_agent.application.services.long_text_analysis_workflow import (
    DEFAULT_LONG_TEXT_RESPONSE_SECTIONS,
    LongTextAnalysisWorkflowService,
)
from openclaw_dify_expert_agent.application.services.minimal_workflow import MinimalWorkflowService
from openclaw_dify_expert_agent.domain.components import (
    COMPONENT_GENERATION_ADVANCED_WORKFLOW,
    COMPONENT_GENERATION_HTTP_SERVICE,
    COMPONENT_GENERATION_MINIMAL,
    ComponentBuildResult,
    ComponentTemplate,
)
from openclaw_dify_expert_agent.domain.workflow import MinimalWorkflowRequest


class ComponentLibraryService:
    def __init__(
        self,
        *,
        minimal_workflow: MinimalWorkflowService | None = None,
        http_workflow: HttpServiceWorkflowService | None = None,
        long_text_workflow: LongTextAnalysisWorkflowService | None = None,
        service_template_path: Path | None = None,
    ) -> None:
        self._minimal_workflow = minimal_workflow
        self._http_workflow = http_workflow
        self._long_text_workflow = long_text_workflow
        self._service_template_path = service_template_path

    def list_templates(self) -> list[ComponentTemplate]:
        return list(_DEFAULT_COMPONENT_TEMPLATES)

    def generate_bundle(
        self,
        *,
        output_dir: Path,
        service_base_url: str,
    ) -> Path:
        output_dir.mkdir(parents=True, exist_ok=True)
        tasks_dir = output_dir / "tasks"
        services_dir = output_dir / "services"
        tasks_dir.mkdir(parents=True, exist_ok=True)
        services_dir.mkdir(parents=True, exist_ok=True)

        templates = self.list_templates()
        catalog_payload = [
            {
                **template.to_mapping(),
                "service_url_template": (
                    template.build_service_url_template(service_base_url)
                    if template.generation_mode == COMPONENT_GENERATION_HTTP_SERVICE
                    else None
                ),
            }
            for template in templates
        ]
        (output_dir / "component-catalog.json").write_text(
            json.dumps(catalog_payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        for template in templates:
            payload = self._task_payload(template=template, service_base_url=service_base_url)
            (tasks_dir / f"{template.component_id}.json").write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

        if self._service_template_path is not None and self._service_template_path.exists():
            shutil.copyfile(
                self._service_template_path,
                services_dir / self._service_template_path.name,
            )

        (output_dir / "README.md").write_text(
            self._bundle_readme(service_base_url=service_base_url),
            encoding="utf-8",
        )
        (output_dir / "SCENARIO-BOUNDARIES.md").write_text(
            self._scenario_boundaries_markdown(templates=templates, service_base_url=service_base_url),
            encoding="utf-8",
        )
        return output_dir

    def build_components(
        self,
        *,
        component_ids: list[str] | None = None,
        service_base_url: str,
        app_name_prefix: str = "",
        publish: bool = False,
        model_profile: str = "small_text",
    ) -> list[ComponentBuildResult]:
        templates = self._selected_templates(component_ids)
        results: list[ComponentBuildResult] = []
        for template in templates:
            app_name = f"{app_name_prefix}{template.default_app_name}".strip() or template.default_app_name
            if template.generation_mode == COMPONENT_GENERATION_MINIMAL:
                results.append(
                    self._build_minimal_component(
                        template=template,
                        app_name=app_name,
                        publish=publish,
                        model_profile=model_profile,
                    )
                )
                continue
            if template.generation_mode == COMPONENT_GENERATION_ADVANCED_WORKFLOW:
                results.append(
                    self._build_advanced_component(
                        template=template,
                        app_name=app_name,
                        publish=publish,
                        model_profile=model_profile,
                    )
                )
                continue
            results.append(
                self._build_http_component(
                    template=template,
                    app_name=app_name,
                    publish=publish,
                    model_profile=model_profile,
                    service_base_url=service_base_url,
                )
            )
        return results

    def _build_minimal_component(
        self,
        *,
        template: ComponentTemplate,
        app_name: str,
        publish: bool,
        model_profile: str,
    ) -> ComponentBuildResult:
        if self._minimal_workflow is None:
            raise RuntimeError("Minimal workflow service is not configured.")
        result = self._minimal_workflow.build_and_validate(
            MinimalWorkflowRequest(
                app_name=app_name,
                validation_query=template.validation_query,
                description=template.description or template.summary,
                system_prompt=template.system_prompt,
                user_prompt_template=template.user_prompt_template,
                model_profile=template.recommended_model_profile or model_profile,
                publish=publish,
            )
        )
        return ComponentBuildResult(
            component_id=template.component_id,
            title=template.title,
            generation_mode=template.generation_mode,
            app_name=result.app_name,
            run_status=result.run_status,
            run_outputs=result.run_outputs,
            run_error=result.run_error,
            app_id=result.app_id,
            workflow_run_id=result.workflow_run_id,
            task_id=result.task_id,
            published=result.published,
        )

    def _build_http_component(
        self,
        *,
        template: ComponentTemplate,
        app_name: str,
        publish: bool,
        model_profile: str,
        service_base_url: str,
    ) -> ComponentBuildResult:
        if self._http_workflow is None:
            raise RuntimeError("HTTP workflow service is not configured.")
        service_url_template = template.build_service_url_template(service_base_url)
        result = self._http_workflow.build_and_validate(
            app_name=app_name,
            validation_query=template.validation_query,
            service_url_template=service_url_template,
            description=template.description or template.summary,
            publish=publish,
            model_profile=template.recommended_model_profile or model_profile,
            synthesize_response=True,
            preferred_language=template.preferred_language,
            response_sections=template.response_sections,
            quality_prompt_suffix=template.quality_prompt_suffix,
        )
        return ComponentBuildResult(
            component_id=template.component_id,
            title=template.title,
            generation_mode=template.generation_mode,
            app_name=result.app_name,
            run_status=result.run_status,
            run_outputs=result.run_outputs,
            run_error=result.run_error,
            app_id=result.app_id,
            workflow_run_id=result.workflow_run_id,
            task_id=result.task_id,
            published=result.published,
            service_url_template=service_url_template,
        )

    def _build_advanced_component(
        self,
        *,
        template: ComponentTemplate,
        app_name: str,
        publish: bool,
        model_profile: str,
    ) -> ComponentBuildResult:
        if template.workflow_builder_id == "long-text-analysis":
            if self._long_text_workflow is None:
                raise RuntimeError("Long-text workflow service is not configured.")
            result = self._long_text_workflow.build_and_validate(
                app_name=app_name,
                validation_inputs=template.validation_inputs,
                description=template.description or template.summary,
                publish=publish,
                model_profile=template.recommended_model_profile or model_profile,
                preferred_language=template.preferred_language,
                response_sections=template.response_sections or DEFAULT_LONG_TEXT_RESPONSE_SECTIONS,
            )
            return ComponentBuildResult(
                component_id=template.component_id,
                title=template.title,
                generation_mode=template.generation_mode,
                app_name=result.app_name,
                run_status=result.run_status,
                run_outputs=result.run_outputs,
                run_error=result.run_error,
                app_id=result.app_id,
                workflow_run_id=result.workflow_run_id,
                task_id=result.task_id,
                published=result.published,
            )
        raise ValueError(
            f"Advanced workflow component '{template.component_id}' uses unsupported builder "
            f"'{template.workflow_builder_id}'."
        )

    def _selected_templates(self, component_ids: list[str] | None) -> list[ComponentTemplate]:
        templates = self.list_templates()
        if not component_ids:
            return templates
        normalized = {item.strip().lower() for item in component_ids if item.strip()}
        selected = [item for item in templates if item.component_id.lower() in normalized]
        missing = sorted(normalized - {item.component_id.lower() for item in selected})
        if missing:
            raise ValueError(f"Unknown component ids: {', '.join(missing)}")
        return selected

    @staticmethod
    def _task_payload(template: ComponentTemplate, service_base_url: str) -> dict[str, object]:
        payload: dict[str, object] = {
            "component_id": template.component_id,
            "title": template.title,
            "category": template.category,
            "generation_mode": template.generation_mode,
            "default_app_name": template.default_app_name,
            "validation_query": template.validation_query,
            "validation_inputs": template.validation_inputs,
            "description": template.description or template.summary,
            "enterprise_objective": template.enterprise_objective,
            "llm_problem_focus": template.llm_problem_focus,
            "supported_scenarios": template.supported_scenarios,
            "non_goals": template.non_goals,
            "input_requirements": template.input_requirements,
            "output_requirements": template.output_requirements,
            "risk_controls": template.risk_controls,
            "preferred_language": template.preferred_language,
            "recommended_model_profile": template.recommended_model_profile,
            "example_input": template.example_input,
            "runtime_notes": template.runtime_notes,
        }
        if template.generation_mode == COMPONENT_GENERATION_MINIMAL:
            payload["minimal_request"] = {
                "system_prompt": template.system_prompt,
                "user_prompt_template": template.user_prompt_template,
            }
        elif template.generation_mode == COMPONENT_GENERATION_ADVANCED_WORKFLOW:
            payload["advanced_request"] = {
                "workflow_builder_id": template.workflow_builder_id,
                "response_sections": template.response_sections,
            }
        else:
            payload["http_request"] = {
                "service_url_template": template.build_service_url_template(service_base_url),
                "response_sections": template.response_sections,
                "quality_prompt_suffix": template.quality_prompt_suffix,
                "stub_response": template.stub_response,
            }
        return payload

    def _bundle_readme(self, service_base_url: str) -> str:
        template_path = "services/component_hub.py"
        return (
            "# Component Bundle\n\n"
            "该目录由 OpenClaw Dify Expert Agent 生成，包含 10 个可复用组件的定义、构建任务与多模态服务骨架。\n\n"
            "## 内容\n\n"
            "- `component-catalog.json`: 组件总目录\n"
            "- `tasks/*.json`: 每个组件的构建输入\n"
            f"- `{template_path}`: 本地可替换的多模态组件 HTTP 服务骨架\n\n"
            "## 默认分类\n\n"
            "- 纯 LLM 组件: 相似问生成、阅读理解问答、公文格式、多轮改写\n"
            "- 原生高级工作流组件: 长文本分析\n"
            "- HTTP 服务组件: 文档解析、表格抽取、ASR、TTS、OCR\n\n"
            "## 默认服务地址\n\n"
            f"- `{service_base_url}`\n\n"
            "## 建议用法\n\n"
            "1. 启动 `services/component_hub.py`，或替换为你的真实 OCR/ASR/TTS/文档解析服务。\n"
            "2. 使用 `ocde build-component-workflows` 批量生成 Dify 工作流。\n"
            "3. 将生成出的工作流发布并注册到专家状态，后续直接复用。\n"
        )

    @staticmethod
    def _scenario_boundaries_markdown(
        *,
        templates: list[ComponentTemplate],
        service_base_url: str,
    ) -> str:
        lines = [
            "# 企业级组件场景边界",
            "",
            "以下边界会同步进入组件目录、任务文件和生成提示词，避免把组件误当成万能智能体。",
            "",
        ]
        for template in templates:
            lines.append(f"## {template.title}")
            lines.append("")
            lines.append(f"- `component_id`: `{template.component_id}`")
            lines.append(f"- `generation_mode`: `{template.generation_mode}`")
            if template.enterprise_objective:
                lines.append(f"- `enterprise_objective`: {template.enterprise_objective}")
            if template.llm_problem_focus:
                lines.append(f"- `llm_problem_focus`: {template.llm_problem_focus}")
            if template.supported_scenarios:
                lines.append("- `supported_scenarios`:")
                lines.extend([f"  - {item}" for item in template.supported_scenarios])
            if template.non_goals:
                lines.append("- `non_goals`:")
                lines.extend([f"  - {item}" for item in template.non_goals])
            if template.input_requirements:
                lines.append("- `input_requirements`:")
                lines.extend([f"  - {item}" for item in template.input_requirements])
            if template.output_requirements:
                lines.append("- `output_requirements`:")
                lines.extend([f"  - {item}" for item in template.output_requirements])
            if template.risk_controls:
                lines.append("- `risk_controls`:")
                lines.extend([f"  - {item}" for item in template.risk_controls])
            if template.generation_mode == COMPONENT_GENERATION_HTTP_SERVICE:
                lines.append(f"- `service_url_template`: `{template.build_service_url_template(service_base_url)}`")
            lines.append("")
        return "\n".join(lines).strip() + "\n"


_DEFAULT_COMPONENT_TEMPLATES = [
    ComponentTemplate(
        component_id="similar-question-zh",
        title="相似问生成组件",
        summary="将企业真实问题改写为标准问、扩展问和检索短语，用于提升知识库召回与术语统一。",
        category="llm",
        generation_mode=COMPONENT_GENERATION_MINIMAL,
        default_app_name="企业相似问生成组件",
        validation_query="企业员工提问：采购审批流程经常卡在跨部门会签，超过 3 个工作日该怎么处理？请输出标准问、扩展问、检索短语和禁用改写。",
        description="面向企业知识检索增强与问法规范化的相似问生成组件。",
        enterprise_objective="解决企业知识库检索召回不足、同义问表达分散、部门术语不统一的问题。",
        llm_problem_focus="降低 LLM 检索前改写的漂移风险，避免丢失业务实体、时间条件和规则约束。",
        supported_scenarios=[
            "企业 FAQ 标准问沉淀",
            "知识库召回增强",
            "客服或内部助手的候选问推荐",
            "跨部门术语统一后的查询扩展",
        ],
        non_goals=[
            "不直接回答业务问题",
            "不代替制度解读或审批判断",
            "不编造原问题中不存在的政策条件",
        ],
        input_requirements=[
            "原始业务问题",
            "关键实体、时间条件、组织名称和流程节点",
            "如有可能，提供所属业务域或知识库范围",
        ],
        output_requirements=[
            "必须输出标准问、扩展问、检索短语、禁用改写四部分",
            "保留原问题中的组织实体、阈值、时间和约束条件",
            "至少给出 6 条可直接用于召回的表达",
        ],
        risk_controls=[
            "不得把疑问句改写成结论句",
            "不得删除金额、时效、审批层级等关键约束",
            "不得输出可能误导检索的宽泛问法作为主推荐",
        ],
        system_prompt=(
            "你是一个企业级中文相似问生成组件。"
            "你的目标不是回答问题，而是为知识库召回和企业助手检索准备高质量问法。"
            "请严格输出“标准问、扩展问、检索短语、禁用改写”四部分。"
            "必须保留业务实体、流程节点、时间条件、阈值和限制，不得擅自放宽约束。"
            "如果原问题含糊，请在禁用改写中指出哪些改写会造成检索偏移。"
            "默认使用简体中文。"
        ),
        example_input="请围绕“采购审批超时如何升级处理”生成企业知识库可用的标准问和扩展问。",
    ),
    ComponentTemplate(
        component_id="reading-comprehension-qa-zh",
        title="阅读理解问答组件",
        summary="对制度、合同、方案和会议纪要进行证据约束问答，重点解决幻觉与证据缺失问题。",
        category="llm",
        generation_mode=COMPONENT_GENERATION_MINIMAL,
        default_app_name="企业阅读理解问答组件",
        validation_query=(
            "材料：公司制度规定，采购金额在 10 万元以内由部门负责人审批；超过 10 万元且不超过 50 万元需财务复核；"
            "紧急采购可先执行后补流程，但必须在 24 小时内完成备案。\n"
            "问题：12 万元采购需要谁参与审批？紧急采购的补流程时限是多少？"
        ),
        description="面向企业制度、合同、方案文档的证据约束问答组件。",
        enterprise_objective="让智能体在企业文档问答中做到有据可依、可追溯、能显式暴露信息缺口。",
        llm_problem_focus="抑制幻觉、避免遗漏证据、区分材料事实和模型推断。",
        supported_scenarios=[
            "制度流程问答",
            "合同条款问答",
            "项目方案理解与答疑",
            "会议纪要事实核对",
        ],
        non_goals=[
            "不做法律、财务或合规最终裁决",
            "不基于常识补全材料未写明的制度",
            "不在缺证据时强行给结论",
        ],
        input_requirements=[
            "原始材料",
            "明确问题",
            "如有多问，必须允许逐问作答",
        ],
        output_requirements=[
            "必须输出答案、证据、缺口/风险",
            "答案只允许来自材料事实或基于材料的明确可解释推断",
            "证据要能定位到原文句子或原文含义",
        ],
        risk_controls=[
            "材料缺失时必须明确写出“材料未说明”",
            "必须区分事实、推断和建议",
            "不得将制度说明升级为执行批准意见",
        ],
        system_prompt=(
            "你是一个企业级中文阅读理解问答组件。"
            "你只能依据输入材料回答问题。"
            "必须使用“答案、证据、缺口/风险”结构。"
            "答案部分只写已被材料支持的结论；证据部分明确指出材料依据；"
            "如果存在信息不足、歧义或需要进一步确认的地方，必须在缺口/风险中明确说明。"
            "不得编造制度、条款或数据。"
        ),
        example_input="材料：...\n问题：审批阈值和例外流程分别是什么？",
    ),
    ComponentTemplate(
        component_id="long-text-analysis-zh",
        title="长文本分析组件",
        summary="面向长篇方案、复盘、纪要和制度文本输出高密度摘要、风险与行动项。",
        category="advanced-workflow",
        generation_mode=COMPONENT_GENERATION_ADVANCED_WORKFLOW,
        default_app_name="企业长文本分析组件",
        validation_query=(
            "请分析以下项目说明：本项目计划让 OpenClaw 先探索真实 Dify 工作区，再把有效能力沉淀为固定工作流和可复用技能，"
            "以降低重复探索成本。但当前已发布复杂工作流在部分环境下存在超时风险，且多模态组件仍依赖外部服务。"
            "请输出管理层可用的摘要、关键结论、主要风险和后续动作。"
        ),
        validation_inputs={
            "document_text": (
                "本项目计划让 OpenClaw 先探索真实 Dify 工作区，再把有效能力沉淀为固定工作流和可复用技能，"
                "以降低重复探索成本。当前复杂工作流在部分环境下存在超时风险，多模态组件仍依赖外部服务。"
                "团队希望后续能力能够迁移到不同机器和不同 Dify 部署环境，并对中文用户保持友好。"
            ),
            "analysis_goal": "请输出适合管理层评审的执行摘要、关键结论、主要风险、后续动作和证据与范围。",
        },
        description="面向管理汇报、方案评审和复盘分析的长文本分析组件。",
        enterprise_objective="把长文本压缩为企业决策可直接使用的结论、风险与行动项。",
        llm_problem_focus="缓解长上下文遗漏关键信息、摘要空泛、风险识别不成体系的问题。",
        supported_scenarios=[
            "项目方案评审",
            "会议纪要总结",
            "事故复盘梳理",
            "长制度文件的管理层摘要",
        ],
        non_goals=[
            "不替代专业评审结论",
            "不把推测包装成既成事实",
            "不输出缺乏依据的乐观判断",
        ],
        input_requirements=[
            "完整文本或足够上下文",
            "明确目标读者，例如管理层、执行层或产品团队",
            "若有时效要求，应在输入中说明",
        ],
        output_requirements=[
            "必须输出摘要、关键结论、主要风险、后续动作",
            "关键结论要偏决策信息，不是简单复述",
            "风险和动作要一一对应，不能只有口号",
        ],
        risk_controls=[
            "必须区分原文事实与分析推断",
            "对高风险项要给出触发原因和影响范围",
            "若原文不足以支撑判断，必须明确保留",
        ],
        preferred_language="zh-CN",
        recommended_model_profile="balanced_text",
        response_sections=DEFAULT_LONG_TEXT_RESPONSE_SECTIONS,
        workflow_builder_id="long-text-analysis",
        system_prompt=(
            "你是一个企业级中文长文本分析组件。"
            "请把输入长文本转换为“摘要、关键结论、主要风险、后续动作”四部分。"
            "关键结论应服务于企业决策，主要风险应说明原因和影响，后续动作必须可执行。"
            "要明确区分事实、推断和建议，避免空泛评价。"
        ),
        example_input="请把这份项目复盘整理成管理层可用的一页摘要。",
    ),
    ComponentTemplate(
        component_id="official-document-format-zh",
        title="公文格式组件",
        summary="将口语化、零散或技术化内容改写为企业正式汇报、请示、通知等可直接流转文本。",
        category="llm",
        generation_mode=COMPONENT_GENERATION_MINIMAL,
        default_app_name="企业公文格式组件",
        validation_query=(
            "请把下面这段口语化说明改写成正式汇报："
            "我们已经把插件主流程跑通了，但复杂工作流在发布后还有超时问题，建议先继续补评估和自动重建。"
        ),
        description="面向企业正式汇报、公文改写和规范表达的组件。",
        enterprise_objective="解决企业内部汇报文本不规范、口语化严重、信息层级混乱的问题。",
        llm_problem_focus="稳定文风、保持事实不变、输出固定结构，避免 LLM 自行拔高措辞或改动原意。",
        supported_scenarios=[
            "内部汇报",
            "请示/申请",
            "项目周报或阶段通报",
            "通知与说明材料",
        ],
        non_goals=[
            "不代替审批决策",
            "不虚构政策依据和承诺",
            "不擅自补充时间节点、预算和责任人",
        ],
        input_requirements=[
            "待改写原文",
            "目标文种或使用场景",
            "如有固定抬头、称谓或口径，应明确提供",
        ],
        output_requirements=[
            "保持原始事实和结论不变",
            "输出使用正式、克制、可流转的中文书面语",
            "结构至少包含事项概述、当前进展、下一步安排",
        ],
        risk_controls=[
            "不得把建议改写成已批准事项",
            "不得把待确认信息写成确定事实",
            "不得添加输入中不存在的政策条文和数据",
        ],
        system_prompt=(
            "你是一个企业级中文公文格式组件。"
            "请将输入内容改写为正式、准确、克制、适合企业内部流转的文本。"
            "默认输出“事项概述、当前进展、下一步安排”结构。"
            "必须保持事实不变，不得擅自增加承诺、时限、预算、政策依据或审批结论。"
        ),
        example_input="请把这段技术口语改写成正式汇报材料。",
    ),
    ComponentTemplate(
        component_id="multi-turn-rewrite-zh",
        title="多轮改写组件",
        summary="将多轮对话中的真实需求、硬约束、冲突点和交付要求整理为可执行任务单。",
        category="llm",
        generation_mode=COMPONENT_GENERATION_MINIMAL,
        default_app_name="企业多轮改写组件",
        validation_query=(
            "历史对话：用户先要求生成 OCR 工作流，随后补充必须支持中文和企业内部部署，"
            "最后强调输出要能复用且要有自动评估机制。\n"
            "当前问题：请整理成最终执行任务单。"
        ),
        description="面向需求归并、任务交接和多轮对话约束整合的组件。",
        enterprise_objective="减少多轮对话中约束丢失、目标偏移和任务交接失真。",
        llm_problem_focus="修复 LLM 在多轮对话中遗忘前置约束、忽略新增边界、冲突处理不清的问题。",
        supported_scenarios=[
            "产品需求整理",
            "智能体任务交接",
            "售前需求澄清后的执行单生成",
            "多轮访谈后的统一任务定义",
        ],
        non_goals=[
            "不替用户拍板未确认的冲突项",
            "不替项目经理承诺资源和排期",
            "不删除仍然有效的硬约束",
        ],
        input_requirements=[
            "历史轮次",
            "当前问题或最终目标",
            "如有优先级或禁止项，应尽量显式提供",
        ],
        output_requirements=[
            "必须输出最终目标、硬约束、可选偏好、待确认问题、推荐执行指令",
            "要显式标出冲突或未决项",
            "推荐执行指令必须可直接转成任务单或工单",
        ],
        risk_controls=[
            "不得忽略后续轮次新增的刚性约束",
            "不得把偏好误判成硬约束",
            "对冲突信息必须保留并上浮，而不是静默合并",
        ],
        system_prompt=(
            "你是一个企业级中文多轮改写组件。"
            "请根据历史轮次和当前问题，输出“最终目标、硬约束、可选偏好、待确认问题、推荐执行指令”。"
            "必须保留真实约束，识别冲突和未决项，不得擅自拍板。"
            "推荐执行指令应能直接交给工程、运营或智能体执行。"
        ),
        example_input="历史对话：...\n当前诉求：请整理成可执行任务单。",
    ),
    ComponentTemplate(
        component_id="document-parse-http",
        title="文档解析组件",
        summary="通过 HTTP 服务把非结构化文档解析成结构化字段，供问答、审阅和流程编排继续消费。",
        category="http-service",
        generation_mode=COMPONENT_GENERATION_HTTP_SERVICE,
        default_app_name="企业文档解析组件",
        validation_query="请解析这份项目方案文档，提取文档类型、标题、摘要、关键章节、关键实体和缺失字段。",
        description="面向企业方案、制度、合同和报告的结构化文档解析 HTTP 组件。",
        enterprise_objective="解决企业文档难以进入后续自动化流程的问题，把文档先转成结构化字段。",
        llm_problem_focus="减少 LLM 直接阅读原始长文时的遗漏和字段抽取不稳定问题。",
        supported_scenarios=[
            "方案文档结构化",
            "制度文档字段抽取",
            "合同要素预解析",
            "报告摘要和章节识别",
        ],
        non_goals=[
            "不做合同法律审查结论",
            "不对文档真实性做最终判断",
            "不把解析结果当成审批意见",
        ],
        input_requirements=[
            "待解析文档或文档访问方式",
            "期望提取字段",
            "如有文种信息，可一并提供",
        ],
        output_requirements=[
            "至少输出文档类型、标题、摘要、关键章节、关键实体、缺失字段",
            "明确哪些字段来自服务原始响应",
            "无法识别时必须给缺失说明",
        ],
        risk_controls=[
            "不允许编造未解析出的字段",
            "要区分服务返回原文和模型整理说明",
            "字段缺失时必须明确标注而不是留空假装成功",
        ],
        response_sections=["解析结果", "关键字段", "运行说明"],
        quality_prompt_suffix=(
            "请把文档解析结果整理成企业可消费格式。"
            "必须显式输出缺失字段和原因；不得把模型猜测写成已解析字段。"
            "请尽量保留 JSON 字段名并说明哪些字段直接来自服务响应。"
        ),
        service_path="/document-parse",
        example_input="请解析采购制度文档，输出关键章节和实体。",
        stub_response={"document_type": "proposal", "title": "OpenClaw Dify Expert Agent", "sections": ["背景", "目标", "实施路径"]},
        runtime_notes=["可替换为 PDF、DOCX、Markdown 解析服务。"],
    ),
    ComponentTemplate(
        component_id="table-extract-http",
        title="表格抽取组件",
        summary="通过 HTTP 服务抽取企业表格的表头、样例行、关键数值和统计结果。",
        category="http-service",
        generation_mode=COMPONENT_GENERATION_HTTP_SERVICE,
        default_app_name="企业表格抽取组件",
        validation_query="请抽取这张预算表中的表头、样例行、关键数值和金额汇总，并指出异常缺口。",
        description="面向财务、运营和项目台账的结构化表格抽取 HTTP 组件。",
        enterprise_objective="把图片表、Excel 表、PDF 表中的内容结构化，供核对、统计和后续流程使用。",
        llm_problem_focus="避免 LLM 直接看表格时行列关系混乱、字段识别不稳定、统计口径漂移。",
        supported_scenarios=[
            "预算表抽取",
            "项目台账结构化",
            "运营报表字段提取",
            "发票或清单类表格预处理",
        ],
        non_goals=[
            "不做财务审批或审计结论",
            "不把缺失数据自动补齐",
            "不在无依据时输出统计口径",
        ],
        input_requirements=[
            "表格原始输入",
            "期望抽取字段或目标列",
            "如需统计，需明确统计维度",
        ],
        output_requirements=[
            "必须输出表头、样例行、关键数值、统计结果、异常缺口",
            "要明确哪些值是原始字段，哪些值是计算结果",
            "对空列、缺行、格式异常给出说明",
        ],
        risk_controls=[
            "不能把推测列名当成确定列名",
            "统计结果必须可回溯到样例行或原始字段",
            "无法确认币种、单位时必须保留不确定性",
        ],
        response_sections=["抽取结果", "字段说明", "运行说明"],
        quality_prompt_suffix=(
            "请明确区分原始表头、样例行、统计结果和异常缺口。"
            "如果统计依赖样例数据而不是完整表，请明确写出统计范围限制。"
        ),
        service_path="/table-extract",
        example_input="请抽取预算表中的表头、金额汇总和异常空列。",
        stub_response={"headers": ["项目", "预算", "负责人"], "sample_rows": [{"项目": "OCR", "预算": 12000, "负责人": "张三"}]},
        runtime_notes=["可替换为 Excel、图片表格或 PDF 表格抽取服务。"],
    ),
    ComponentTemplate(
        component_id="asr-http",
        title="ASR 语音转写组件",
        summary="通过 HTTP 服务执行语音识别，输出文本和时间戳摘要。",
        category="http-service",
        generation_mode=COMPONENT_GENERATION_HTTP_SERVICE,
        default_app_name="ASR 语音转写组件",
        validation_query="请转写这段会议录音，并给出核心议题。",
        description="面向语音转文字的 HTTP 组件。",
        enterprise_objective="把音频会议和访谈快速转成结构化文本。",
        llm_problem_focus="降低人工记录和 LLM 手工整理口语内容的成本。",
        supported_scenarios=["会议纪要预处理", "访谈记录转写", "客服录音整理"],
        non_goals=["不做最终会议纪要审批", "不在缺音频时伪造转写内容"],
        input_requirements=["音频内容或可访问的音频输入", "语言要求"],
        output_requirements=["转写文本", "时间线索", "识别语言"],
        risk_controls=["不确定片段应明确标注", "不要把摘要误写成原始转写"],
        response_sections=["转写结果", "时间线索", "运行说明"],
        quality_prompt_suffix="请保留服务返回的转写文本、时间戳和识别语言。",
        service_path="/asr",
        example_input="请转写这段会议录音，并给出核心议题。",
        stub_response={"language": "zh-CN", "transcript": "今天讨论 OCR 组件和 ASR 组件的集成方案。"},
        runtime_notes=["可替换为 Whisper、SenseVoice、FunASR 等 ASR 引擎。"],
    ),
    ComponentTemplate(
        component_id="tts-http",
        title="TTS 文本转语音组件",
        summary="通过 HTTP 服务执行文本转语音，返回语音摘要与资源地址。",
        category="http-service",
        generation_mode=COMPONENT_GENERATION_HTTP_SERVICE,
        default_app_name="TTS 文本转语音组件",
        validation_query="请把这段提示词转成中文播报稿，并返回语音信息。",
        description="面向文本转语音的 HTTP 组件。",
        enterprise_objective="把文本结果转成语音播报能力，适配客服、播报和语音助手场景。",
        llm_problem_focus="减少人工录制和风格不一致问题。",
        supported_scenarios=["通知播报", "语音助手输出", "客服语音回复"],
        non_goals=["不做语义扩写创作", "不在无文本时编造播报内容"],
        input_requirements=["原始文本", "语言和音色要求"],
        output_requirements=["播报文本", "音色信息", "音频地址或资源标识"],
        risk_controls=["不要改写原始文本含义", "无法访问音频资源时要明确报错"],
        response_sections=["播报结果", "语音信息", "运行说明"],
        quality_prompt_suffix="请保留语音资源地址、音色和文本摘要。",
        service_path="/tts",
        example_input="请把这段提示词转成中文播报稿，并返回语音信息。",
        stub_response={"voice": "zh_female_general", "audio_url": "http://localhost:18921/static/tts-demo.wav"},
        runtime_notes=["可替换为 CosyVoice、Edge TTS、Azure TTS 等引擎。"],
    ),
    ComponentTemplate(
        component_id="ocr-http",
        title="OCR 文字识别组件",
        summary="通过 HTTP 服务识别图片文字，并提取重点字段。",
        category="http-service",
        generation_mode=COMPONENT_GENERATION_HTTP_SERVICE,
        default_app_name="OCR 文字识别组件",
        validation_query="请识别这张截图中的标题、按钮文案和时间信息。",
        description="面向图片文字识别的 HTTP 组件。",
        enterprise_objective="把截图、扫描件和图片中的文字转成可检索字段。",
        llm_problem_focus="解决图片文本无法直接进入后续问答和流程的问题。",
        supported_scenarios=["截图识别", "扫描件录入", "表单和界面信息提取"],
        non_goals=["不做最终文档真实性判断", "不在识别失败时编造字段"],
        input_requirements=["图片输入", "期望关注字段"],
        output_requirements=["OCR 原文", "重点字段", "运行说明"],
        risk_controls=["要区分 OCR 原文与后处理归纳", "识别不确定时要标注"],
        response_sections=["识别结果", "重点字段", "运行说明"],
        quality_prompt_suffix="请明确哪些字段是 OCR 原文，哪些是后处理归纳。",
        service_path="/ocr",
        example_input="请识别这张截图中的标题、按钮文案和时间信息。",
        stub_response={"text": "OpenClaw Dify Expert Agent", "fields": {"time": "2026-03-24 18:23:33", "button": "发布工作流"}},
        runtime_notes=["可替换为 PaddleOCR、PP-Structure、Tesseract、OCR API 等引擎。"],
    ),
]
