# OpenClaw Dify Expert Agent

OpenClaw Dify Expert Agent is a new project that turns OpenClaw into a reusable
Dify workflow builder. The codebase is structured to keep planning, orchestration,
OpenClaw integration, and Dify integration loosely coupled.

## Goals

- Use a real OpenClaw workspace and install a reusable skill.
- Use a real Dify deployment for login, probing, and validation.
- Keep project code modular so adapters can be replaced without touching the application layer.
- Stay portable across machines, paths, and Dify instances.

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
  - `DIFY_CONSOLE_TOKEN` or `DIFY_EMAIL` + `DIFY_PASSWORD`
  - Optional workflow block catalog extension via `DIFY_WORKFLOW_BLOCK_CATALOG_PATH` or `DIFY_EXTRA_WORKFLOW_BLOCK_TYPES`

## Real validation

```powershell
.venv\Scripts\ocde health --json
.venv\Scripts\ocde start-openclaw-gateway
.venv\Scripts\ocde build-minimal-workflow --name "Hello Workflow" --query "Say hello in one sentence." --publish --json
```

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
4. Run `ocde install-skill` again on that machine so the installed skill wrapper rewrites its local runtime manifest.
5. Run `ocde health --json` and a real workflow build before relying on the deployment.

See [docs/MIGRATION.md](./docs/MIGRATION.md) for the full deployment matrix.
