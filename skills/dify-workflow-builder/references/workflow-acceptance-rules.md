# Workflow Acceptance Rules

Only treat a workflow as successful when all conditions below hold:

1. The workflow exists in the real Dify instance, not just as a local draft.
2. All required models, datasets, and tools are resolvable in the target Dify workspace.
3. At least one real execution path completes without structural or runtime errors.
4. Final output is inspected against the original task goal, not just against node-level success.
5. The workflow is saved with reusable metadata so it can be rediscovered later.

If any condition fails, repair before marking the workflow reusable.

