# Window-tool cleanup: verified scope and preparatory migration

Status: draft implementation only. The public MCP window surface is **not sealed yet**. Nothing from this cleanup branch has been merged or deployed. User review and explicit OK are required before main.

Base: merged Story Atom parity PR #62, `8fd5c736ad3d41a7fb5691d696f3a06faf9de002`. Related Studio receipt work is merged at `f34c81f273f5c8a49c4abd39dab74cb5df838fe1`.

## Verified callers and boundaries

- `service/sa/tools.mjs` originally registers and dispatches `story_atom_next` and `story_atom_submit`. Its host policy hides them except for Studio and permits an unknown host. Hiding is not removal.
- `service/sa/pregraph_runs.mjs` originally looked up every engine operation in public `TOOLS` before calling `callTool`. Its final canonical completion read also used the next-tool adapter. These background dependencies are now migrated to private functions in this draft.
- `House-Epoch/cloud-studio/studio/story-atom-build.mjs` already uses `story_atom_pregraph_start` / retry and `story_atom_run` polling. It does not call next/submit.
- `House-Epoch/cloud-studio/studio/pregraph.mjs` still contains a real legacy pregraph body that calls next/submit for reads, form writes, timeout recovery and close-out. The deployed selection conditions for this path remain to be traced before disabling its MCP access.
- Native MCP dispatch lives at `service/app.mjs`, not `service/sa/app.mjs`. It applies the host-dependent guard and then looks up public `TOOLS`.
- Current `story_atom_start` is source ingestion, not the retired window driver. It validates/uploads source, creates or reuses the project, and starts ingestion. Preserve that working functionality; do not delete it based on the pasted blanket deletion claim.

## Implemented in this draft

- Extract `readBuildJob` and `submitBuildForms` into `service/sa/graph-engine-access.mjs`. These are plain internal functions with no MCP descriptors.
- Retain ownership and project-ID normalization, interrupted-run sweeping, ingest failure/recovery, exclusion of the current engine run, the existing validated/idempotent graph writer and the optional proof recorder.
- The background engine calls those functions directly for cursor/form operations, independent of the public registry. Other operations retain their existing user-scoped tool adapter and transactional write behavior.
- Final canonical graph-status confirmation calls the internal cursor reader directly.
- Existing public next/submit handlers delegate to the same extracted functions for now. Their public catalog/host policy is deliberately unchanged while the Studio legacy caller still exists.
- Keep current source ingestion unchanged. No engine is copied into Studio.

## Validation

- Syntax checks pass for all changed JavaScript modules and the new regression test.
- New tests exercise internal cursor/form access with next/submit descriptors temporarily absent, owner rejection and exclusion of only the current active engine run.
- Repository contract CI is the full behavior regression gate; record its final result on the PR.
- No deployed graph build or refreshed-plugin graph run is claimed from this draft. Those are separate proof gates after the caller migration and reviewed deployment.

## Next exact source cohort

1. `House-Epoch/story-atom/pregraph/pregraph.mjs`: the actual canonical engine imported by the background runner; migrate its legacy adapter calls to an explicit internal interface.
2. `House-Epoch/cloud-studio/studio/server.mjs`: trace when the older `runPregraph` path is selected versus `runStoryAtomBuild`. Coordinate with the owner of the active Studio changes before editing.
3. `House-Epoch/story-atom/test/sa/host_tools.test.mjs`: current host-exception contract and the tests that must change with universal removal.

The current three-source-file inspection cohort is complete: background runner, Studio legacy pregraph, and native dispatcher. No full caller inventory is claimed.

## Remaining completion gates

- Migrate every supported live caller before removing obsolete MCP descriptors, dispatch branches and host exceptions.
- Update current instruction sources and retire obsolete window-only docs/tests without removing working engine behavior.
- Prove retired names are absent from every supported tool catalog and direct invocation is rejected even with Studio identity or an unknown remembered host.
- Prove source ingestion and graph build complete in the same project with canonical persisted graph readback.
- Refresh the plugin registration and execute representative current operations through the actual connection.
- Present the completed implementation, test results and exact remaining limits for user review. Wait for the user's OK before merging or deploying cleanup.
