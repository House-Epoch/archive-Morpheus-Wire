# Architectural Report

- Generated at: `2026-08-17T01:11:49.559821+00:00`
- Repo root: `REPO_ROOT`
- Canonical artifact directory: `docs/Architecture`
- Files scanned: `1982`
- Text files embedded in snapshot: `1939`
- Binary files summarized in snapshot: `43`
- Python modules indexed: `1156`
- Internal dependency edges: `3521`
- Repo snapshot parts: `2`
- Repo snapshot max part size: `26214400` bytes

## Scope

- Includes the codebase and instruction folders such as `docs/AGENT_READ_HERE_FIRST`.
- Excludes secrets and sensitive materials such as `.env` and `.env.*` values.
- Excludes generated or non-representative runtime artifacts such as `projects/`, `logs/`, `dispatch/`, generated media under `frames/`, `video/`, `audio/`, and generated `docs/Architecture/` outputs.

## Current Architecture Delta — Story Atom Video v2

The stable entrypoint records the Video-v2 boundary introduced by PR #458 even when the full generated snapshot artifacts above have not yet been rebuilt in a checkout:

- **Story Atom is the sole semantic authority** for logical clip partition, ordered frame-anchor roles, Acting/dialogue ownership and timing, Motion/directing intent, canonical entity/state bindings, voice cards, continuation intent, and `storyatom.video_generation.v2` package content.
- **Morpheus is a handler** for v2. It materializes Story Atom-declared references, expresses them in provider syntax, enforces factual provider capability limits, submits/downloads media, transports authored continuation windows, verifies output, persists aliases/audits, and exports. It does not repair, infer, regroup, restage, or reinterpret Story Atom agent output.
- `pipeline/storyatom/packages/registry.py` selects the active Story Atom package scope mechanically from project configuration; v2 execution does not reopen the Story Atom graph to reconstruct missing semantic fields.
- `pipeline/storyatom/packages/resolver.py` resolves typed required/optional references, including chronological anchors, cast state/identity, extra identity, props, and locations. Missing required references or provider-capacity overflow block execution rather than silently dropping Story Atom truth.
- `pipeline/storyatom/packages/execute.py` preserves authored Motion/Acting timing through provider transport. Multi-call logical extensions are segmented without changing their total authored budget, and long continuations require an authored Motion timeline rather than replaying a complete Motion instruction in every provider call.
- `pipeline/media/export.py` treats Story Atom v2 package `sequence` as final clip order. Frame aliases remain lookup conveniences for UI/Studio and are not export units.
- `pipeline/storyatom/video_context.py` is the only Video-stage feedback path into Story Atom in this scope: current rendered frame media is published as read-only realization context. It does not become canonical graph truth. The separate Morpheus agent editor remains outside this boundary.

This section is intentionally factual and hand-maintained. The generator-owned counts/timestamp above are not altered by hand; running `bash docs/Architecture/run_architecture_reports.sh` in a full repository checkout will refresh the generated snapshot artifacts while this architectural ownership remains the northstar.

## Canonical Artifacts

- `docs/Architecture/00_architecture_summary.md`
- `docs/Architecture/10_repo_snapshot.md`
- `docs/Architecture/10_repo_snapshot_part_001.md`
- `docs/Architecture/10_repo_snapshot_part_002.md`
- `docs/Architecture/20_python_dependency_report.md`
- `docs/Architecture/21_python_dependency_graph.mmd`

## Notes

- This file is the mandatory stable entrypoint required by the repo instructions.
- Re-run the architecture report script after major code changes or architectural decisions so this entrypoint stays current.
- The full concatenated snapshot lives in the sharded `10_repo_snapshot_part_NNN.md` artifacts so very large repos stay readable and diffable.
