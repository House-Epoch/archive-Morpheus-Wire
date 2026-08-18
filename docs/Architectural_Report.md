# Architectural Report

- Generated at: `2026-08-18T02:17:32.726009+00:00`
- Repo root: `REPO_ROOT`
- Canonical artifact directory: `docs/Architecture`
- Files scanned: `2187`
- Text files embedded in snapshot: `2187`
- Binary files summarized in snapshot: `0`
- Python modules indexed: `1273`
- Internal dependency edges: `3329`
- Repo snapshot parts: `3`
- Repo snapshot max part size: `26214400` bytes

## Scope

- Includes the codebase and instruction folders such as `docs/AGENT_READ_HERE_FIRST`.
- Excludes secrets and sensitive materials such as `.env` and `.env.*` values.
- Excludes generated or non-representative runtime artifacts such as `projects/`, `logs/`, `dispatch/`, generated media under `frames/`, `video/`, `audio/`, and generated `docs/Architecture/` outputs.

## Canonical Artifacts

- `docs/Architecture/00_architecture_summary.md`
- `docs/Architecture/10_repo_snapshot.md`
- `docs/Architecture/10_repo_snapshot_part_001.md`
- `docs/Architecture/10_repo_snapshot_part_002.md`
- `docs/Architecture/10_repo_snapshot_part_003.md`
- `docs/Architecture/20_python_dependency_report.md`
- `docs/Architecture/21_python_dependency_graph.mmd`

## Notes

- This file is the mandatory stable entrypoint required by the repo instructions.
- Re-run the architecture report script after major code changes or architectural decisions so this entrypoint stays current.
- The full concatenated snapshot lives in the sharded `10_repo_snapshot_part_NNN.md` artifacts so very large repos stay readable and diffable.
