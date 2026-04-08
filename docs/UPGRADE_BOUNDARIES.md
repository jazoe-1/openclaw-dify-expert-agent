# Bounded Workflow Upgrade Policy

This project intentionally does not implement an unrestricted "edit any workflow into anything" model.

The expert agent may rebuild or upgrade a workflow only inside explicit, bounded rules:

1. Parameter and prompt tuning comes first.
2. Blueprint upgrades are one-hop only.
3. Blueprint upgrades must be declared in the current blueprint contract.
4. Blueprint upgrades must move to a strictly stronger orchestration rank.
5. Blueprint upgrades must stay on a compatible upgrade track.
6. A single execution may perform at most one blueprint upgrade.
7. If the task still needs more expansion after that point, create a new workflow intentionally instead of auto-growing the same lineage.

## How To Inspect The Active Policy

Use the CLI to inspect the current bounded-upgrade contracts:

```powershell
.venv\Scripts\ocde show-upgrade-boundaries --json
```

The `run-expert-task` command now also returns an `execution_trace` payload that shows:

- the initial route decision
- the final blueprint after tuning
- whether a bounded blueprint upgrade happened
- whether a reusable artifact was executed directly or only used as a rebuild template
- whether `reference_app_id` was used only for discovery

## Why

Without these rules, auto-tuning tends to create oversized workflows that are harder to validate, migrate, reuse, and debug.

The goal is to preserve the original value of the project:

- build workflows that are purpose-shaped
- keep capability escalation explicit
- prevent accidental "god workflow" growth

## Current Upgrade Tracks

- `direct-answer`
  - `minimal-chat-zh`
- `grounded-answer`
  - `knowledge-native-zh`
  - `knowledge-api-zh`
  - `advanced-node-suite-zh`
  - `complex-capability-zh`
- `iterative-analysis`
  - `long-text-analysis-zh`
  - `advanced-node-suite-zh`
- `service-execution`
  - `http-service-probe`
- `tool-execution`
  - `tool-execution`
- `execution-orchestration`
  - `complex-capability-zh`

## Allowed Automatic Blueprint Upgrades

- `knowledge-native-zh -> knowledge-api-zh`
- `knowledge-native-zh -> advanced-node-suite-zh`
- `knowledge-api-zh -> advanced-node-suite-zh`
- `knowledge-api-zh -> complex-capability-zh`
- `advanced-node-suite-zh -> complex-capability-zh`
- `long-text-analysis-zh -> advanced-node-suite-zh`

## Explicit Non-Goals

The agent must not automatically:

- downgrade a workflow to a weaker blueprint
- jump across unrelated tracks
- chain multiple blueprint upgrades in one execution
- treat `reference_app_id` as permission to patch arbitrary existing graphs in place

If a change would alter the workflow's main responsibility, build a new workflow instead of mutating the old one.
