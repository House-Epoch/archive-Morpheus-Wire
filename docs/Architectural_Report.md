# Architectural Report

- Generated at: `2026-04-26T06:30:53.345298+00:00`
- Repo root: `/home/ubuntu/repos/morpheuse-wire`
- Canonical artifact directory: `docs/Architecture`
- Files scanned: `443`
- Text files embedded in snapshot: `408`
- Binary files summarized in snapshot: `35`
- Python modules indexed: `105`
- Internal dependency edges: `260`
- Repo snapshot parts: `7`
- Repo snapshot max part size: `1048576` bytes

## Scope

- Includes the codebase and instruction folders such as `AGENT_READ_HERE_FIRST`.
- Excludes secrets and sensitive materials such as `.env` and `.env.*` values.
- Excludes generated or non-representative runtime artifacts such as `projects/`, `logs/`, `dispatch/`, generated media under `frames/`, `video/`, `audio/`, and generated `docs/Architecture/` outputs.

## Canonical Artifacts

- `docs/Architecture/00_architecture_summary.md`
- `docs/Architecture/10_repo_snapshot.md`
- `docs/Architecture/10_repo_snapshot_part_001.md`
- `docs/Architecture/10_repo_snapshot_part_002.md`
- `docs/Architecture/10_repo_snapshot_part_003.md`
- `docs/Architecture/10_repo_snapshot_part_004.md`
- `docs/Architecture/10_repo_snapshot_part_005.md`
- `docs/Architecture/10_repo_snapshot_part_006.md`
- `docs/Architecture/10_repo_snapshot_part_007.md`
- `docs/Architecture/20_python_dependency_report.md`
- `docs/Architecture/21_python_dependency_graph.mmd`

## Notes

- This file is the mandatory stable entrypoint required by the repo instructions.
- Re-run the architecture report script after major code changes or architectural decisions so this entrypoint stays current.
- The full concatenated snapshot lives in the sharded `10_repo_snapshot_part_NNN.md` artifacts so very large repos stay readable and diffable.
