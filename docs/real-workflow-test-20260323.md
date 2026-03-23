# Real Workflow Test Report

Date: 2026-03-23

This report records a full real workflow test matrix executed against:

- real local OpenClaw runtime and gateway
- real local Docker Dify deployment
- real workflow creation, draft execution, and publish operations

## Health

Command:

```powershell
F:\AI\openclaw-dify-expert-agent\.venv\Scripts\python -m openclaw_dify_expert_agent.interfaces.cli health --json
```

Result:

- OpenClaw repo: reachable
- OpenClaw workspace: reachable
- OpenClaw gateway: reachable
- Dify sign-in: reachable
- Dify console login: succeeded
- Dify apps API: succeeded
- Dify datasets API: succeeded

## Test Matrix

### 1. Minimal workflow

Command:

```powershell
F:\AI\openclaw-dify-expert-agent\.venv\Scripts\python -m openclaw_dify_expert_agent.interfaces.cli build-minimal-workflow `
  --name "Real Workflow Test Minimal 20260323" `
  --query "用一句中文说明这个工作流已经通过真实 Dify 运行。" `
  --publish `
  --json
```

Result:

- `app_id`: `4f061036-6c0b-4d1a-b2a5-252308197e07`
- `workflow_run_id`: `a78f05d1-16a1-46b5-9b32-a12f0147cf32`
- `run_status`: `succeeded`
- `published`: `true`
- `output`: `工作流已通过真实 Dify 运行。`

### 2. Builtin tool workflow

Command:

```powershell
F:\AI\openclaw-dify-expert-agent\.venv\Scripts\python -m openclaw_dify_expert_agent.interfaces.cli build-tool-workflow `
  --name "Real Workflow Test Tool 20260323" `
  --query "current shanghai time" `
  --provider-id time `
  --provider-type builtin `
  --provider-name time `
  --tool-name current_time `
  --tool-label "Current Time" `
  --tool-description "Get current Shanghai time" `
  --tool-parameters-file F:\AI\openclaw-dify-expert-agent\examples\tools\time-current-time.json `
  --publish `
  --json
```

Result:

- `app_id`: `95f13053-bbc6-4630-bc7c-a9a4dce86507`
- `workflow_run_id`: `2ad67ff4-711e-4ab4-9552-117427791466`
- `run_status`: `succeeded`
- `published`: `true`
- `output`: `2026-03-23 11:58:44`

### 3. Native knowledge workflow

Command:

```powershell
F:\AI\openclaw-dify-expert-agent\.venv\Scripts\python -m openclaw_dify_expert_agent.interfaces.cli validate-sample-knowledge-base `
  --sample-path F:\AI\openclaw-dify-expert-agent\tmp\knowledge_bugfix_sample.txt `
  --app-name "Real Workflow Test Native Knowledge 20260323" `
  --query "What is the safety token?" `
  --workflow-mode native `
  --publish-workflow `
  --json
```

Result:

- temporary dataset id: `706bbcb4-17b3-43eb-9aa5-f7e163123fe1`
- `app_id`: `b288a6ea-7834-4ffd-b0ea-852d3d89b43e`
- `workflow_run_id`: `b2e23607-f5f5-4717-87ee-2d178674bbf2`
- `run_status`: `succeeded`
- `published`: `true`
- hit testing returned the expected segment containing `ORBIT-DELTA-42`
- workflow output correctly answered `ORBIT-DELTA-42`

### 4. Complex capability workflow

Command:

```powershell
F:\AI\openclaw-dify-expert-agent\.venv\Scripts\python -m openclaw_dify_expert_agent.interfaces.cli validate-complex-capability-workflow `
  --sample-path F:\AI\openclaw-dify-expert-agent\tmp\knowledge_bugfix_sample.txt `
  --app-name "Real Workflow Test Complex 20260323" `
  --query "Use the knowledge base to identify the safety token, include the current Shanghai time, and report whether the HTTP probe echoed the original request." `
  --publish-workflow `
  --json
```

Result:

- temporary dataset id: `89ceb87b-0807-4edd-8827-3b8c941dd325`
- `app_id`: `1fc410b9-f60a-41af-a376-4d43ad64f000`
- `workflow_run_id`: `5d60207f-c14a-48ae-8077-92172fc64771`
- `run_status`: `succeeded`
- `published`: `true`
- knowledge hit testing succeeded
- external HTTP probe succeeded
- workflow execution completed successfully

Observed limitation:

- the generated answer in this run was conservative and only explicitly asserted the HTTP echo result
- this is a prompt/orchestration quality issue, not a runtime or workflow execution failure

### 5. Advanced node suite

Command:

```powershell
F:\AI\openclaw-dify-expert-agent\.venv\Scripts\python -m openclaw_dify_expert_agent.interfaces.cli validate-advanced-node-suite `
  --sample-path F:\AI\openclaw-dify-expert-agent\tmp\knowledge_bugfix_sample.txt `
  --app-name-prefix "Real Workflow Test Advanced 20260323" `
  --query "What is the safety token, and what do the iteration and loop nodes produce?" `
  --publish-workflow `
  --json
```

Result:

- iteration workflow app: `bb780546-f7db-45d1-bf4f-c0f0023c6c0a`
- loop workflow app: `cea8ea3b-ec0d-4b09-8172-fd57abe7e7f5`
- native knowledge advanced workflow app: `ee15bcae-cdab-45ec-a83d-6ec1fe84b2b2`
- all three runs succeeded
- all three workflows were published

Detailed outputs:

- iteration output:
  `["iteration item: 1", "iteration item: 2", "iteration item: 3"]`
- loop output:
  `{"num": 5}`
- native knowledge advanced summary:
  - knowledge result contains the `ORBIT-DELTA-42` segment
  - iteration output is present
  - loop result is present

## Overall Conclusion

Real workflow testing passed for the current plugin and local environment.

Confirmed working on March 23, 2026:

- real app creation in Dify
- draft workflow syncing
- real draft workflow execution
- workflow publishing
- builtin tool workflow generation
- native knowledge workflow generation and execution
- advanced node execution including `iteration`, `loop`, and native `knowledge-retrieval`
- complex multi-node workflow execution

Current remaining quality gap:

- the complex workflow can execute end to end, but its final answer prompt should be tightened so the LLM consistently reports all validated artifacts instead of only the most conservative subset

## Expert reuse validation

Additional real expert-layer validation was executed on March 23, 2026 with reusable routing and registry:

### 6. Expert knowledge workflow with reuse

Commands:

```powershell
F:\AI\openclaw-dify-expert-agent\.venv\Scripts\python -m openclaw_dify_expert_agent.interfaces.cli run-expert-task `
  --task "请优先复用已有能力，用简体中文回答项目代号" `
  --app-name "OCDE 中文知识工作流 20260323D" `
  --sample-path F:\AI\openclaw-dify-expert-agent\examples\knowledge\ocde-sample-zh.txt `
  --validation-query "请用简体中文回答：这个项目的代号是什么？" `
  --workflow-mode native `
  --model-profile small_text `
  --json

F:\AI\openclaw-dify-expert-agent\.venv\Scripts\python -m openclaw_dify_expert_agent.interfaces.cli run-expert-task `
  --task "请优先复用已有能力，用简体中文回答项目代号" `
  --app-name "OCDE 中文知识工作流 20260323D Reuse 2" `
  --validation-query "请用简体中文回答：这个项目的代号是什么？" `
  --workflow-mode native `
  --model-profile small_text `
  --json
```

Result:

- first run built and published `OCDE 中文知识工作流 20260323D`
- the workflow answered in Chinese with `这个项目的代号是 OCDE`
- second run reused the published workflow instead of rebuilding it
- published reuse also answered in Chinese and incremented the workflow reuse counter

### 7. Expert complex workflow

Command:

```powershell
F:\AI\openclaw-dify-expert-agent\.venv\Scripts\python -m openclaw_dify_expert_agent.interfaces.cli run-expert-task `
  --task "请构建一个复杂工作流，结合知识库、HTTP 探针和时间工具，用简体中文输出结论、证据和运行检查，并回答项目代号。" `
  --app-name "OCDE 复杂编排工作流 20260323E" `
  --sample-path F:\AI\openclaw-dify-expert-agent\examples\knowledge\ocde-sample-zh.txt `
  --validation-query "请结合知识库、当前时间和 HTTP 检查结果，用简体中文回答项目代号，并按结论、证据、运行检查三段输出。" `
  --model-profile small_text `
  --json
```

Result:

- route selected `complex-capability-zh`
- real workflow build succeeded
- published artifact was registered
- output contained Chinese sections for `结论 / 证据 / 运行检查`

### 8. Expert advanced-node suite

Command:

```powershell
F:\AI\openclaw-dify-expert-agent\.venv\Scripts\python -m openclaw_dify_expert_agent.interfaces.cli run-expert-task `
  --task "请构建一个包含知识库、迭代、循环等高级节点的工作流，并用简体中文说明这些节点会输出什么。" `
  --app-name "OCDE 高级节点套件 20260323F" `
  --sample-path F:\AI\openclaw-dify-expert-agent\examples\knowledge\ocde-sample-zh.txt `
  --validation-query "请用简体中文说明项目代号，以及迭代和循环节点会输出什么。" `
  --model-profile small_text `
  --json
```

Result:

- route selected `advanced-node-suite-zh`
- iteration output: `["迭代项：1", "迭代项：2", "迭代项：3"]`
- loop output: `{"num": 5}`
- native advanced workflow returned combined knowledge, iteration, and loop outputs
- all generated workflows were published and written into the reusable artifact registry
