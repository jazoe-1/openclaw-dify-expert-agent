# Migration

## Supported layouts

- Source checkout + local virtual environment
- Source checkout + OpenClaw repo checkout nearby
- Source checkout + globally installed OpenClaw CLI
- Any reachable Dify instance with console credentials or a console token

## Configuration order

OpenClaw settings resolve in this order:

1. `OPENCLAW_REPO_PATH`, `OPENCLAW_WORKSPACE_PATH`, `OPENCLAW_CONFIG_PATH`, `OPENCLAW_CLI_COMMAND`
2. `OPENCLAW_HOME`, `OPENCLAW_STATE_DIR`
3. Repo-local `.openclaw-state` during development when no standard `~/.openclaw/openclaw.json` exists
4. Official default layout under `~/.openclaw`

Dify settings resolve in this order:

1. `DIFY_CONSOLE_TOKEN`
2. `DIFY_EMAIL` + `DIFY_PASSWORD`
3. `DIFY_BASE_URL`
4. Optional `DIFY_WORKFLOW_SERVICE_API_BASE_URL` for workflow self-calls from inside Docker
5. Optional workflow block catalog extension through `DIFY_WORKFLOW_BLOCK_CATALOG_PATH`
   and `DIFY_EXTRA_WORKFLOW_BLOCK_TYPES`

## Move to another machine

1. Clone the repository to the new machine.
2. Create a new virtual environment and run `pip install -e .[dev]`.
3. Set the new OpenClaw and Dify environment variables for that machine.
4. If Dify workflows need to call Dify service APIs from inside Docker, set `DIFY_WORKFLOW_SERVICE_API_BASE_URL` to a hostname reachable from the container, for example `http://host.docker.internal`.
5. Run `ocde health --json`.
6. Run `ocde install-skill`.
7. Run a real workflow build and validation before handing the skill to users.

## Important note about the installed skill

`ocde install-skill` writes a local install manifest into the OpenClaw workspace skill directory.
That manifest stores the runtime path for the current machine. After moving the project, rerun
`ocde install-skill` so the manifest points at the new checkout and interpreter.

## Snapshot artifacts

`ocde snapshot-workflow-blocks` writes discovery output under `snapshots/` in the project
workspace. These files are local runtime artifacts for analysis and regression comparison and
are excluded from Git so they do not couple the repository to one machine or one Dify instance.

## Example commands

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -U pip
.venv\Scripts\python -m pip install -e .[dev]
.venv\Scripts\ocde health --json
.venv\Scripts\ocde install-skill
.venv\Scripts\ocde build-minimal-workflow --name "Smoke Test" --query "Say hello in one sentence." --json
$env:DIFY_WORKFLOW_SERVICE_API_BASE_URL="http://host.docker.internal"
.venv\Scripts\ocde validate-sample-knowledge-base --sample-path .\examples\knowledge\ocde-sample.txt --app-name "Knowledge API Validation Workflow" --query "What is the project codename?" --workflow-mode api-retrieval --publish-workflow --json
.venv\Scripts\ocde validate-complex-capability-workflow --sample-path .\examples\knowledge\ocde-sample.txt --app-name "Complex Capability Validation" --query "Use the knowledge base to identify the project codename, include the current Shanghai time, and report whether the HTTP probe echoed both the original request and the rewritten retrieval query." --json
.venv\Scripts\ocde validate-advanced-node-suite --sample-path .\examples\knowledge\ocde-sample.txt --app-name-prefix "Advanced Node Suite" --query "What is the project codename, and what do the iteration and loop nodes produce?" --json
```
