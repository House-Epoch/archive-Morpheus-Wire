# Phase 2 local Story Atom graph parity

Date: 2026-10-22 (America/Phoenix)  
Status: **INCOMPLETE; do not treat as accepted parity**  
Worktree: `morpheuswire-local-r0-recovery`  
Frozen Story Atom source: `7daa83ce17c476923e1b1dbf39bd0765e1af859b`  
Frozen Morpheus source: `83d73be9a99d84e2d70b49838d70aa1565026f98`

## Completed in this correction

- Added a schema snapshot for the 14 statically transcribed Story Atom tool schemas. Each resolved entry records the pinned source path and commit. Unresolved schemas are explicitly listed, and `tools/list` returns only schemas present in the snapshot.
- Added a tools/list regression comparing each advertised schema's property names and required list with the snapshot.
- Added submit revision guard coverage and made `story_atom_submit` reject calls without `expectedRevision`.
- Kept provider reads local and revision-neutral. The execution/provider discovery reads now query persisted graph record types instead of always returning an empty list.
- Existing graph import, path containment, atomic replacement, recovery, revision, and media link tests remain in the focused test set.

## Verification run

- `python -B -m pytest -q tests/test_local_story_atom.py tests/test_local_mcp_contract_runtime.py` — **43 passed**.
- `python -B -m pytest -q` — running at report preparation; final result to be appended after process exit.
- `npm test -- --reporter=dot` (`apps/morpheus-studio`) — **11 files, 62 tests passed**.
- `npx tsc -b tsconfig.app.json --noEmit --incremental false` — **passed**.
- `npx tsc -b tsconfig.node.json --noEmit --incremental false` — **passed**.
- `npm run build -- --write false` — **passed; Vite transformed 1,753 modules**. Note: this command invoked the project's regular build script and generated `dist`; it is not a no-write build.

## Acceptance gaps

- The schema snapshot is incomplete: the `unresolved` array names schemas that still need static extraction, and the pinned inventory contains additional Morpheus/native aliases not represented in the snapshot. The requested source-text extractor was not completed.
- `story_atom_next` still uses a generic `requiredFields: ["response"]`; it is not derived from pinned stage form definitions. Submit therefore does not validate pinned stage fields.
- Mutating tool handling remains partially generic. The corrective request's operation-specific semantics and pinned return shapes have not been established for every listed handler.
- The stale submit revision test passes. No dedicated invalid/missing external submit lease test exists; local mutation currently grants its coordinator lease internally.
- The pinned tool inventory has not been exercised operation by operation, the checklist is not 100% PASS, and dispatch evidence has not been regenerated.
- Bulk import roundtrip and graph persistence/recovery have test evidence, but no retained disposable project folder artifact or per-operation run evidence was produced.
- No independent Sol validation was performed or claimed.

The pinned Story Atom and Morpheus source checkouts were only read. No commits, pushes, deployments, provider jobs, or paid operations were run. Existing dirty worktree state predates this correction; inspect `git status --short` for the full preserved state.
