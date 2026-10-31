# Window-tool cleanup: verified scope

Status: inspection only; draft inventory. No cleanup implementation, merge or deployment is claimed. Cleanup must receive the user's review and explicit OK before main.

Base: merged Story Atom parity PR #62, `8fd5c736ad3d41a7fb5691d696f3a06faf9de002`. Related Studio receipt work is merged at `f34c81f273f5c8a49c4abd39dab74cb5df838fe1`. No shared implementation files change in this draft.

## Evidence

- `House-Epoch/story-atom/service/sa/tools.mjs` blob `f5ca4885ad062a2911c9886321cc52dd2e146e8d` still registers and dispatches `story_atom_next` and `story_atom_submit`.
- The catalog hides those names except for `morpheuswire-studio`; the host guard permits an unknown host. This is host-dependent hiding, not removal.
- Their underlying operations already exist as `issueJob` and `submitJob` imports from `service/sa/pass.mjs`. The next-handler wrapper also sweeps interrupted runs, waits for active ingestion, and reports ingest recovery. These behaviors must remain in the internal engine interface.
- `story_atom_start` currently performs source ingestion only. It validates the source, creates/reuses the project and starts ingestion. This is not the retired window driver. Preserve its current source-ingest functionality; do not delete it merely because the pasted cleanup report grouped start with next/submit. Any future naming migration must be justified separately and migrate every live consumer before a callable name is removed.
- `House-Epoch/cloud-studio/studio/story-atom-build.mjs` blob `7599cd7556a1c89b72fadea5de9dcee77658d0f5` already starts/retries Story Atom background builds and polls `story_atom_run`. It does not call the window tools. It preserves interruption resume, outage handling and canonical saved-graph readback.
- Story Atom `AGENTS.md` directs hosts to ingest once, start the background pregraph and poll canonical state. It expressly forbids external/manual next/submit windowing.

## Next exact pointers

1. `House-Epoch/story-atom/service/sa/pregraph_runs.mjs`: trace the actual background engine calls and imports.
2. `House-Epoch/cloud-studio/studio/pregraph.mjs`: trace the legacy/fallback runner and determine supported remaining callers.
3. `House-Epoch/story-atom/service/sa/app.mjs`: trace native MCP dispatch, host/session behavior and service-authenticated internal boundaries.

The current three-source-file inspection allowance is exhausted. No broader inventory is claimed.

## Implementation and proof gates

- This draft branch starts at the merged parity commit. Coordinate shared-file edits with any concurrent Studio or Story Atom work.
- Preserve source extraction/segmentation, owner checks, interruption and ingest recovery, durable task receipts, normal forms, idempotent writes and canonical graph readback.
- Migrate live callers to an internal engine interface before deleting registry descriptors and dispatch branches.
- Remove obsolete host exceptions and aliases, update current instruction sources and remove tests/docs that only preserve the retired MCP surface.
- Prove each retired name is absent from all supported tool catalogs and rejected on direct invocation even with the Studio client name or no remembered host.
- Prove supported source ingestion and background graph build still complete in the same project and persist the graph. A metadata check is not graph-build proof.
- Refresh the plugin's tool registration and execute representative current operations through that actual connection.
- Present a concrete PR with test results and any genuine blockers. Wait for user approval before merging cleanup to main.

