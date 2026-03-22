# Node Expansion

## Goal

Move from a fixed `start -> llm -> end` workflow builder to a Dify-native workflow
assembler that can cover the same block surface available in the Dify console.

## Current state

- The project can already create, sync, run, and publish real workflows.
- The current graph builder only emits a minimal three-node graph.
- The project can now inspect real Dify workflow block definitions through:
  - `ocde list-workflow-block-types`
  - `ocde get-workflow-block-config`
- When the Dify version returns an empty block list endpoint, the project falls back
  to a built-in portable catalog, normalizes common frontend aliases to backend
  node types, and still snapshots each block config independently.

## Recommended build order

1. Discovery layer
   - Enumerate block types from real Dify when available.
   - Fall back to the built-in catalog when the list endpoint is empty or unavailable.
   - Capture default config for each block type.
   - Persist sample payloads per Dify version.
2. Internal workflow model
   - Introduce typed node/edge definitions independent of one hardcoded graph.
   - Add a registry that maps internal node intents to Dify block payloads.
3. Node families
   - Retrieval and knowledge nodes
   - HTTP/tool integration nodes
   - Code and templating nodes
   - Branching, iteration, loop, and agent nodes
4. Validation
   - Add real smoke workflows per node family.
   - Verify not only sync success, but runnable end-to-end behavior.

## Immediate next milestone

Use the new block discovery commands to snapshot the real Dify node surface, then
replace the current hardcoded graph builder with a registry-driven workflow composer.
