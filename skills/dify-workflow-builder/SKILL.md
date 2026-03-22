---
name: dify-workflow-builder
description: Build, validate, run, publish, and package Dify workflows against a real Dify instance through the OpenClaw Dify Expert Agent. Use when Codex needs to create or modify Dify workflow apps, verify them with real execution, or reuse this capability as an OpenClaw skill instead of hand-authoring DSL.
---

# Dify Workflow Builder

1. Discover real Dify resources before designing the workflow.
2. Prefer direct Dify control and validation over raw DSL generation.
3. Run at least one real verification pass after building.
4. Persist successful workflows as reusable Dify assets and as reusable OpenClaw skill-backed artifacts.

Bundled helper scripts:

- `scripts/build_minimal_workflow.py` wraps the project CLI and creates a real Dify workflow app.
- `scripts/validate_complex_workflow.py` wraps the project CLI and validates a multi-capability Dify workflow against a real sample knowledge base, builtin tool, external HTTP endpoint, and Dify service API.
- `scripts/validate_advanced_node_suite.py` wraps the project CLI and validates native advanced nodes, including iteration, loop, and a native knowledge-retrieval workflow.
- If automatic runtime discovery fails, set one of:
  - `OCDE_COMMAND` to a runnable helper command such as `ocde`
  - `OCDE_PROJECT_ROOT` to the project checkout root
  - `OCDE_PYTHON` to the Python interpreter that can run the helper project

Example:

```powershell
python .\skills\dify-workflow-builder\scripts\build_minimal_workflow.py --name "OpenClaw Test Workflow" --query "Say hello in one sentence." --publish
python .\skills\dify-workflow-builder\scripts\validate_complex_workflow.py --sample-path .\examples\knowledge\ocde-sample.txt --app-name "OpenClaw Complex Validation" --query "Use the knowledge base to identify the project codename, include the current Shanghai time, and report whether the HTTP probe echoed both the original request and the rewritten retrieval query."
python .\skills\dify-workflow-builder\scripts\validate_advanced_node_suite.py --sample-path .\examples\knowledge\ocde-sample.txt --app-name-prefix "OpenClaw Advanced Nodes" --query "What is the project codename, and what do the iteration and loop nodes produce?"
```

Read `references/workflow-acceptance-rules.md` when validating whether a workflow is good enough to keep.
