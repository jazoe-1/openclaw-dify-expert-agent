# Chinese Output Validation - 2026-03-23

## Scope

This validation pass checks that the plugin now generates Dify workflows that are friendlier for Chinese users:

- default LLM prompts prefer Simplified Chinese
- generated node titles and descriptions are Chinese where the plugin owns them
- complex workflow outputs are Chinese and keep a readable structure

## Code changes

The following areas were updated:

- `src/openclaw_dify_expert_agent/domain/workflow.py`
- `src/openclaw_dify_expert_agent/interfaces/cli.py`
- `src/openclaw_dify_expert_agent/application/services/knowledge_validation.py`
- `src/openclaw_dify_expert_agent/application/services/complex_capability_workflow.py`
- `src/openclaw_dify_expert_agent/application/services/advanced_node_validation.py`
- `src/openclaw_dify_expert_agent/infrastructure/dify/advanced_graphs.py`

## Real validation

Environment:

- OpenClaw gateway reachable at `http://127.0.0.1:18789`
- Dify console reachable at `http://127.0.0.1`
- Validation date: March 23, 2026

### Task 1: Native knowledge workflow with pure-Chinese query

Command:

```powershell
.venv\Scripts\python -m openclaw_dify_expert_agent.interfaces.cli validate-sample-knowledge-base --sample-path examples/knowledge/ocde-sample.txt --app-name "OCDE 中文知识校验 20260323" --query "请用简体中文回答：这个项目的代号是什么？" --workflow-mode native --json
```

Observed result:

- Workflow run status: `succeeded`
- Workflow output: `知识库中没有足够信息。`
- Hit testing returned no records

Interpretation:

- Chinese output enforcement is working.
- Retrieval recall did not match because the sample document is English and the validation retrieval mode is `keyword_search`.

### Task 2: Native knowledge workflow with mixed-language query

Command:

```powershell
.venv\Scripts\python -m openclaw_dify_expert_agent.interfaces.cli validate-sample-knowledge-base --sample-path examples/knowledge/ocde-sample.txt --app-name "OCDE 中文知识命中校验 20260323" --query "请用简体中文回答：Project codename 是什么？" --workflow-mode native --json
```

Observed result:

- Workflow run status: `succeeded`
- Hit testing returned the expected segment containing `Project codename: OCDE`
- Workflow output: `项目代号是 OCDE。`

Interpretation:

- Retrieval can still hit correctly when the query contains terms aligned with the indexed content.
- The final answer remains Chinese.

### Task 3: Complex workflow with knowledge, tool, and HTTP probe

Command:

```powershell
.venv\Scripts\python -m openclaw_dify_expert_agent.interfaces.cli validate-complex-capability-workflow --sample-path examples/knowledge/ocde-sample.txt --app-name "OCDE 中文复杂工作流 20260323" --query "请用简体中文告诉我项目代号，并说明运行检查包含哪些结果。" --json
```

Observed result:

- Workflow run status: `succeeded`
- Final output stayed in Chinese
- The answer kept Chinese sections such as `结论`, `证据`, and `运行检查`

Excerpt:

```text
**结论**
无法提供项目代号及运行检查结果。知识库无相关记录，外部探针未返回有效数据。
```

Interpretation:

- The complex workflow prompt stack now drives Chinese structured output.
- When evidence is weak, the workflow still answers conservatively in Chinese instead of fabricating details.

## Conclusion

The plugin now defaults to Chinese-friendly workflow generation and Chinese final answers. The remaining issue observed in validation is not output language but retrieval recall when `keyword_search` is used against English-only sample content.
