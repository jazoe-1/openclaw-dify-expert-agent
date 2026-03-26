---
name: dify-workflow-builder
description: Build, validate, run, publish, and package Dify workflows against a real Dify instance through the OpenClaw Dify Expert Agent. Use when Codex needs to create or modify Dify workflow apps, verify them with real execution, or reuse this capability as an OpenClaw skill instead of hand-authoring DSL.
---

# Dify Workflow Builder

1. Refresh or load cached exploration memory before designing the workflow.
2. Prefer reusing previously published workflows and registered blueprints before re-exploring Dify.
3. Prefer direct Dify control and validation over raw DSL generation.
4. Do not treat "workflow created successfully" as success. Run at least one real verification pass and keep the workflow unpublished until the quality gate passes.
5. For complex workflows, require explicit evidence for knowledge, time, and HTTP checks, and prefer Chinese `结论 / 证据 / 运行检查` output.
6. Persist successful workflows as reusable Dify assets and as reusable OpenClaw skill-backed artifacts.
7. If a published workflow fails reuse validation, prefer rebuilding from the recorded artifact context before asking the user for the original sample again.

Bundled helper scripts:

- `scripts/refresh_exploration_memory.py` refreshes the reusable exploration cache that records tools, datasets, and workflow block surface.
- `scripts/run_expert_task.py` is the preferred entrypoint. It loads cached exploration memory, plans a route, reuses published workflows when possible, or builds a new workflow from a registered blueprint.
- `scripts/run_expert_task.py` also exposes the quality loop flags from the main CLI, including language preference, quality threshold, auto-tuning rounds, and OpenClaw review.
- `scripts/build_minimal_workflow.py` wraps the project CLI and creates a real Dify workflow app.
- `scripts/validate_complex_workflow.py` wraps the project CLI and validates a multi-capability Dify workflow against a real sample knowledge base, builtin tool, external HTTP endpoint, and Dify service API.
- `scripts/validate_advanced_node_suite.py` wraps the project CLI and validates native advanced nodes, including iteration, loop, and a native knowledge-retrieval workflow.
- If automatic runtime discovery fails, set one of:
  - `OCDE_COMMAND` to a runnable helper command such as `ocde`
  - `OCDE_PROJECT_ROOT` to the project checkout root
  - `OCDE_PYTHON` to the Python interpreter that can run the helper project

Example:

```powershell
python .\skills\dify-workflow-builder\scripts\refresh_exploration_memory.py
python .\skills\dify-workflow-builder\scripts\run_expert_task.py --task "请优先复用已有能力，用简体中文回答项目代号" --app-name "OpenClaw Reusable Knowledge Workflow" --sample-path .\examples\knowledge\ocde-sample-zh.txt --validation-query "请用简体中文回答：这个项目的代号是什么？" --workflow-mode native --model-profile small_text --quality-threshold 0.72 --max-tuning-rounds 3 --enable-openclaw-evaluation
python .\skills\dify-workflow-builder\scripts\build_minimal_workflow.py --name "OpenClaw Test Workflow" --query "Say hello in one sentence." --publish
python .\skills\dify-workflow-builder\scripts\validate_complex_workflow.py --sample-path .\examples\knowledge\ocde-sample-zh.txt --app-name "OpenClaw Complex Validation" --query "请结合知识库、当前时间和 HTTP 检查结果，用简体中文回答项目代号，并按结论、证据、运行检查三段输出。"
python .\skills\dify-workflow-builder\scripts\validate_advanced_node_suite.py --sample-path .\examples\knowledge\ocde-sample-zh.txt --app-name-prefix "OpenClaw Advanced Nodes" --query "请用简体中文说明项目代号，以及迭代和循环节点会输出什么。"
```

Read `references/workflow-acceptance-rules.md` when validating whether a workflow is good enough to keep.
