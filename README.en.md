# OpenClaw Dify Expert Agent

[简体中文](./README.md) | English

OpenClaw Dify Expert Agent is a new project that turns OpenClaw into a reusable
Dify workflow builder. The codebase is structured to keep planning, orchestration,
OpenClaw integration, and Dify integration loosely coupled.

## Goals

- Use a real OpenClaw workspace and install a reusable skill.
- Use a real Dify deployment for login, probing, and validation.
- Keep project code modular so adapters can be replaced without touching the application layer.
- Stay portable across machines, paths, and Dify instances.
- Make generated workflows Chinese-friendly by default, including node titles and Simplified Chinese answers.

## Structure

```text
src/openclaw_dify_expert_agent/
  domain/            # domain models and integration contracts
  application/       # orchestration and use cases
  infrastructure/    # OpenClaw and Dify adapters
  interfaces/        # CLI entrypoints
skills/
  dify-workflow-builder/
tests/
```

## Quick start

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -U pip
.venv\Scripts\python -m pip install -e .[dev]
.venv\Scripts\ocde bootstrap --install-skill
.venv\Scripts\ocde health
```

Copy `.env.example` to `.env` only when you need local overrides. The project prefers
environment variables first and then auto-discovers a reasonable OpenClaw layout.

## Portability model

- OpenClaw path resolution order:
  - Explicit project vars such as `OPENCLAW_REPO_PATH`, `OPENCLAW_WORKSPACE_PATH`, `OPENCLAW_CONFIG_PATH`
  - Official OpenClaw vars such as `OPENCLAW_HOME` and `OPENCLAW_STATE_DIR`
  - Auto-discovered repo-local state for local development when no standard `~/.openclaw/openclaw.json` exists
  - Official default layout under `~/.openclaw`
- OpenClaw runtime launch modes:
  - Repo mode via `OPENCLAW_REPO_PATH`
  - CLI mode via `OPENCLAW_CLI_COMMAND` or `openclaw` on `PATH`
- Dify target resolution:
  - `DIFY_BASE_URL`
  - Optional `DIFY_WORKFLOW_SERVICE_API_BASE_URL` when workflow HTTP nodes must reach Dify through a different host name from inside Docker. For the standard Docker Compose deployment, prefer `http://api:5001`
  - Optional `DIFY_WORKFLOW_HOST_ALIAS` when workflow HTTP nodes must reach host-side services such as a local OpenClaw gateway from inside Docker. The default is `host.docker.internal`
  - `DIFY_CONSOLE_TOKEN` or `DIFY_EMAIL` + `DIFY_PASSWORD`
  - Optional workflow block catalog extension via `DIFY_WORKFLOW_BLOCK_CATALOG_PATH` or `DIFY_EXTRA_WORKFLOW_BLOCK_TYPES`

## Real validation

```powershell
.venv\Scripts\ocde health --json
.venv\Scripts\ocde start-openclaw-gateway
.venv\Scripts\ocde build-minimal-workflow --name "中文问候工作流" --query "请用一句话向我问好。" --publish --json
.venv\Scripts\ocde inspect-workspace-resources --json
.venv\Scripts\ocde build-http-service-workflow --name "HTTP Service Validation" --service-url-template "https://postman-echo.com/get?query={{#start.query#}}" --query ping --json
.venv\Scripts\ocde build-tool-workflow --name "Builtin Time Validation" --query unused --provider-id time --provider-type builtin --provider-name time --tool-name current_time --tool-label "Current Time" --tool-parameters-file .\examples\tools\time-current-time.json --json
```

From March 23, 2026, internally generated workflow node titles, descriptions, and default
LLM prompts prefer Simplified Chinese so the produced workflows are more natural for Chinese users.

## Workspace resource discovery

Use a real Dify workspace to inspect what can actually be reused while building workflows:

```powershell
.venv\Scripts\ocde inspect-workspace-resources --json
```

This command inventories:

- Builtin tools
- API tools
- Workflow tools
- MCP tools
- Datasource plugins
- Datasets

If the current Dify workspace does not contain third-party or custom tools yet, discovery still works and returns zero counts for those tool kinds.

## Reusable expert layer

The expert layer is the OpenClaw supplement for "explore once, reuse many times". It persists:

- `exploration-memory.json`
  Real Dify workspace memory including datasets, tools, datasource plugins, and workflow block types.
- `workflow-artifacts.json`
  Published workflow metadata used for deterministic reuse routing.

From March 24, 2026, route planning is no longer heuristic-only:

- The router first asks the real OpenClaw runtime to produce a structured exploration strategy.
- The saved workflow artifact now persists `planning_summary`, `intent_tags`, and `strategy_hints`.
- Reuse matching can therefore depend on prior exploration intent and strategy signatures, not just keywords.

Core commands:

```powershell
.venv\Scripts\ocde refresh-exploration-memory --json
.venv\Scripts\ocde list-blueprints --json
.venv\Scripts\ocde list-registered-workflows --json
.venv\Scripts\ocde plan-task-route --task "请优先复用已有能力，用简体中文回答项目代号" --sample-path .\examples\knowledge\ocde-sample-zh.txt --workflow-mode native --model-profile small_text --json
.venv\Scripts\ocde run-expert-task --task "请优先复用已有能力，用简体中文回答项目代号" --app-name "OCDE 中文知识工作流" --sample-path .\examples\knowledge\ocde-sample-zh.txt --validation-query "请用简体中文回答：这个项目的代号是什么？" --workflow-mode native --model-profile small_text --json
.venv\Scripts\ocde export-expert-state --output-path .\runtime\expert-state-bundle.json
.venv\Scripts\ocde import-expert-state --input-path .\runtime\expert-state-bundle.json
```

## Component Library

The project now includes a reusable component library generator for the following component families:

- `相似问生成`
- `阅读理解问答`
- `文档解析`
- `表格抽取`
- `ASR`
- `TTS`
- `长文本分析`
- `OCR`
- `公文格式`
- `多轮改写`

Useful commands:

```powershell
.venv\Scripts\ocde list-component-templates --json
.venv\Scripts\ocde generate-component-bundle --output-dir .\runtime\component-bundles\default --service-base-url http://host.docker.internal:18921 --json
.venv\Scripts\ocde build-component-workflows --service-base-url http://host.docker.internal:18921 --app-name-prefix "OCDE 组件 " --publish --json
```

Generation model:

- Pure LLM components are built directly as Dify workflows through the minimal workflow service.
- Document parsing, table extraction, ASR, TTS, and OCR are scaffolded as replaceable HTTP services and then wrapped into Dify workflows by the plugin.
- The default local multi-modal service stub is provided at `examples/services/component_hub.py`.

Enterprise boundary model:

- Each component is a bounded enterprise task unit, not a general-purpose agent.
- Generated bundles now export `component-catalog.json`, `tasks/*.json`, and `SCENARIO-BOUNDARIES.md`.
- Each component definition carries `enterprise_objective`, `llm_problem_focus`, `supported_scenarios`, `non_goals`, `input_requirements`, `output_requirements`, and `risk_controls`.
- This framing is intended for enterprise release tasks where the component should either solve a concrete business problem or mitigate a known LLM-native failure mode.

Quality-gated expert execution:

- `run-expert-task` no longer publishes or registers a workflow before the quality gate passes.
- The quality gate is result-first: it primarily checks whether the final output solves the task, whether evidence is sufficient, and whether the answer is usable for Chinese users when `--preferred-language zh-CN` is used.
- Output format is secondary by default. It becomes a hard requirement only when the request explicitly requires fixed sections such as `结论 / 证据 / 运行检查`.
- Complex workflows add an extra hard requirement: the output must explicitly show knowledge evidence, time evidence, and HTTP-check evidence.
- When `--enable-openclaw-evaluation` is active, build-time expert review is requested from the real OpenClaw runtime. For complex builds, a timeout or explicit negative review blocks publication.
- Auto-tuning can re-run the build with stronger prompts, retrieval settings, or model profile upgrades before giving up.

Useful `run-expert-task` flags:

- `--preferred-language`
- `--quality-threshold`
- `--max-tuning-rounds`
- `--auto-tune/--no-auto-tune`
- `--enable-openclaw-evaluation/--disable-openclaw-evaluation`

Real expert validation completed on March 23, 2026:

- `knowledge-native-zh`
  Real build, publish, registry write, and later published-workflow reuse all succeeded with Simplified Chinese output when the indexed sample was Chinese.
- `complex-capability-zh`
  Real build succeeded with knowledge retrieval, HTTP probing, builtin `time/current_time`, multi-stage LLM synthesis, and Chinese output sections.
- `advanced-node-suite-zh`
  Real build succeeded for `iteration`, `loop`, and combined native knowledge workflow, and all generated workflows were registered for reuse.

Current local Dify workspace discovery on March 23, 2026:

- builtin tools: `6`
- API tools: `0`
- workflow tools: `0`
- MCP tools: `0`

The tool workflow builder already supports builtin, API, workflow, and MCP tools. In this specific workspace, only builtin tools were available for real execution.

Additional real expert validation completed on March 24, 2026:

- `OCDE 质量门禁复杂工作流 20260324E`
  Real complex build succeeded with the stricter quality gate, published, registered, and passed OpenClaw review while keeping Chinese `结论 / 证据 / 运行检查` output.
- `OCDE 复杂复用验证 20260324E`
  Reuse first detected an older published artifact that no longer met the gate, then rebuilt from the recorded dataset binding instead of crashing on missing inputs. The rebuilt workflow passed and was registered as a new reusable artifact.

## Knowledge-base validation

There are two knowledge workflow modes:

- `native`
  Uses Dify's native `knowledge-retrieval` node.
- `api-retrieval`
  Uses Dify workflow nodes to call `POST /v1/datasets/{dataset_id}/retrieve` through an HTTP request node and then answer with an LLM node.

Example:

```powershell
$env:DIFY_WORKFLOW_SERVICE_API_BASE_URL="http://api:5001"
.venv\Scripts\ocde validate-sample-knowledge-base --sample-path .\examples\knowledge\ocde-sample.txt --app-name "知识库中文校验工作流" --query "请用简体中文回答：Project codename 是什么？" --workflow-mode api-retrieval --publish-workflow --json
```

The separate `DIFY_WORKFLOW_SERVICE_API_BASE_URL` is important when Dify is deployed in Docker and workflow HTTP nodes cannot reliably call the same hostname used by the desktop-side console client. On the standard local Docker deployment, `http://api:5001` is the preferred in-cluster address. Use `http://host.docker.internal` only when your own deployment topology actually requires it.
When the workflow runtime must call host-side services, the runtime URL rewrite uses `DIFY_WORKFLOW_HOST_ALIAS`. The default is `host.docker.internal`, but Linux hosts or custom Docker networks may need a different alias.
The default answer prompts now prefer Simplified Chinese, and the expert-layer knowledge graphs
rewrite user queries into retrieval-oriented Chinese/English mixed search queries before calling
the native knowledge node or the dataset retrieve API. Retrieval recall still depends on the
retrieval mode and the language of the indexed content. In the March 23, 2026 local validation,
the Chinese sample document `examples/knowledge/ocde-sample-zh.txt` produced stable Chinese
answers, while the English-only sample remained limited by Dify-side retrieval recall.

## Complex workflow validation

The project can also build a more demanding validation workflow that combines:

- Sample knowledge-base upload and retrieval
- Dify dataset retrieve service API through an HTTP node
- Builtin tool execution with `time/current_time`
- External HTTP probing
- Multi-stage LLM orchestration

Example:

```powershell
$env:DIFY_WORKFLOW_SERVICE_API_BASE_URL="http://api:5001"
.venv\Scripts\ocde validate-complex-capability-workflow --sample-path .\examples\knowledge\ocde-sample.txt --app-name "复杂能力中文校验" --query "请用简体中文告诉我项目代号，并说明运行检查包含哪些结果。" --json
```

If you need to force a specific model, pass both `--model-provider` and `--model-name`.
By default, the command selects the first non-multimodal chat model exposed by the current
Dify workspace so text-only workflow validation does not accidentally land on a vision-heavy
local model.

## Advanced node suite

The project can also validate native advanced workflow nodes directly against the running Dify
deployment:

- `iteration`
- `loop`
- `knowledge-retrieval` inside a combined native advanced workflow

Example:

```powershell
.venv\Scripts\ocde validate-advanced-node-suite --sample-path .\examples\knowledge\ocde-sample.txt --app-name-prefix "Advanced Node Suite" --query "What is the project codename, and what do the iteration and loop nodes produce?" --json
```

Validated on the local Dify `2.0.0-beta.2` deployment on March 23, 2026:

- `iteration` succeeded and returned `["迭代项：1", "迭代项：2", "迭代项：3"]`
- `loop` succeeded and returned `{"num": 5}`
- the combined native workflow with `knowledge-retrieval + iteration + loop` is available again after fixing the backend `dataset_queries.created_by=''` bug in the local Dify deployment

## Current validation notes

On March 23, 2026, the local Dify deployment validated native `knowledge-retrieval`, dataset API
retrieval, and the complex multi-capability workflow end to end after fixing the backend
`dataset_queries.created_by=''` issue in the local Dify source and containers.

On March 24, 2026, the expert layer also validated the new quality loop end to end:

- complex build quality now depends on explicit capability evidence, not just "there is some answer"
- long Chinese tasks now score better in task-alignment heuristics because domain keywords such as `知识库`, `项目代号`, `结论`, `证据`, and `运行检查` are extracted explicitly
- when a published workflow fails reuse validation, the executor can rehydrate a rebuild from the registered artifact context, for example an existing dataset id, instead of requiring the user to provide the sample file again
- two real bugs found during this validation were fixed:
  - reuse fallback no longer crashes on an empty sample path
  - complex rebuild through `dataset_id` no longer requires explicit `model_provider/model_name` arguments

The main remaining practical limitation is published complex-workflow stability inside the current
local Dify deployment. In real March 24, 2026 validation, some already-published complex apps still
timed out when executed through the published app API, even though the same graph succeeded in draft
validation. The expert layer now records that failure and can rebuild from registered context, but
this still reflects a Dify-side runtime difference that should be investigated separately.

See [docs/real-quality-loop-validation-20260324.md](./docs/real-quality-loop-validation-20260324.md)
for the concrete commands and outcomes.

The main remaining practical limitation is retrieval recall rather than workflow execution:

- The sample validation currently uses `keyword_search`.
- If the indexed document is English-only, a pure-Chinese query can return zero hits.
- In that case the workflow still answers in Chinese, but it correctly reports that the knowledge base lacks enough information.

On the same March 23, 2026 deployment, complex workflow validation completed successfully with the
auto-selected local model `langgenius/ollama/ollama::qwen3:8b`. An explicit validation attempt with
`langgenius/gemini/google::gemini-2.0-flash-lite` had previously failed in that environment because
the running Dify container did not have outbound network access.

## Node discovery

Use a real Dify app to inspect the workflow node surface exposed by the current Dify version:

```powershell
.venv\Scripts\ocde list-workflow-block-types --app-id <app-id> --json
.venv\Scripts\ocde get-workflow-block-config --app-id <app-id> --block-type llm --json
.venv\Scripts\ocde snapshot-workflow-blocks --app-id <app-id>
```

If the Dify backend does not return a populated block-type list, the project falls back to
its built-in portable catalog of known workflow node types and then fetches each node's
default config individually. Snapshot output is written to `snapshots/` as a local runtime
artifact and is intentionally excluded from Git.

The fallback catalog stores canonical backend node types and normalizes common frontend
labels such as `http -> http-request` and `knowledge-base -> knowledge-index`.

You can extend the fallback catalog without changing code:

```powershell
$env:DIFY_EXTRA_WORKFLOW_BLOCK_TYPES="my-custom-node,another-node"
$env:DIFY_WORKFLOW_BLOCK_CATALOG_PATH="C:\path\to\workflow-blocks.json"
```

## Migration

When moving to another machine or another Dify instance:

1. Clone the project and create a fresh virtual environment.
2. Install dependencies with `pip install -e .[dev]`.
3. Set the new machine's OpenClaw and Dify environment variables.
4. If Dify runs in Docker and workflow HTTP nodes need a different reachable hostname, set `DIFY_WORKFLOW_SERVICE_API_BASE_URL`. Standard Compose deployments should prefer `http://api:5001`.
5. Run `ocde install-skill` again on that machine so the installed skill wrapper rewrites its local runtime manifest.
6. Optionally import a previously exported expert-state bundle to restore exploration memory and reusable workflow metadata.
7. Run `ocde health --json` and a real workflow build before relying on the deployment.

See [docs/MIGRATION.md](./docs/MIGRATION.md) for the full deployment matrix.
