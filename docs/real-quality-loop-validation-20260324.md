# Real Quality-Loop Validation, March 24, 2026

## Scope

This note records the first end-to-end validation of the stricter expert quality loop:

- complex workflow quality gate
- OpenClaw build-time review
- automatic rebuild fallback from registered artifact context
- Chinese-friendly structured output

## Command 1: complex build with quality gate

```powershell
F:\AI\openclaw-dify-expert-agent\.venv\Scripts\python -m openclaw_dify_expert_agent.interfaces.cli run-expert-task `
  --task "请构建一个复杂工作流，结合知识库、HTTP 探针和时间工具，用简体中文输出结论、证据和运行检查，并回答项目代号。" `
  --app-name "OCDE 质量门禁复杂工作流 20260324E" `
  --sample-path examples/knowledge/ocde-sample-zh.txt `
  --validation-query "请结合知识库、当前时间和 HTTP 检查结果，用简体中文回答项目代号，并按结论、证据、运行检查三段输出。" `
  --model-profile small_text `
  --no-prefer-reuse `
  --json
```

Observed result:

- route selected `complex-capability-zh`
- real Dify draft execution succeeded
- workflow was published only after the quality gate passed
- workflow was registered as `complex-capability-zh-5bce4857-7822-404d-b5bc-a55bc6648c12`
- OpenClaw review was used and returned `passed=true`
- output stayed in Chinese and preserved `结论 / 证据 / 运行检查`

Representative output characteristics:

- knowledge evidence cited the matched segment id
- runtime check included raw current time
- HTTP probe result was surfaced explicitly, including missing status-code explanation

## Command 2: reuse path with real fallback rebuild

```powershell
F:\AI\openclaw-dify-expert-agent\.venv\Scripts\python -m openclaw_dify_expert_agent.interfaces.cli run-expert-task `
  --task "请优先复用已有复杂能力，用简体中文结合知识库、HTTP 探针和时间工具回答项目代号，并按结论、证据、运行检查三段输出。" `
  --app-name "OCDE 复杂复用验证 20260324E" `
  --validation-query "请结合知识库、当前时间和 HTTP 检查结果，用简体中文回答项目代号，并按结论、证据、运行检查三段输出。" `
  --model-profile small_text `
  --json
```

Observed result:

- the executor first evaluated an older published reusable artifact
- that published artifact failed the quality gate in real execution
- the executor rehydrated rebuild inputs from the stored artifact context instead of requiring the original sample file again
- the rebuild reused the registered dataset id and produced a new passing complex workflow
- the rebuilt workflow was published and registered as `complex-capability-zh-c318b14e-1382-4897-9516-59abcbdb5631`

This validation proved that reuse failure no longer collapses into an empty-path crash.

## Bugs fixed during this validation

1. Reuse fallback previously rebuilt from blueprint without checking whether the request still had the required inputs. This caused empty-path failures when no `sample_path` was provided.
2. Complex rebuild through `dataset_id` previously required explicit `model_provider` and `model_name` arguments, even though the service is designed to auto-select a model when those values are omitted.
3. Long Chinese task prompts previously produced weak keyword coverage in heuristic task-alignment scoring. Domain-aware keyword extraction was added for terms such as `知识库`, `项目代号`, `结论`, `证据`, and `运行检查`.

## Remaining limitation

The expert layer is now resilient when a published complex workflow becomes unreliable, but the local Dify deployment still shows a draft-vs-published stability gap for some complex apps. Draft validation can succeed while published execution later times out. The plugin now records the failing artifact and avoids reusing it blindly, but the Dify-side runtime difference should still be investigated separately.
