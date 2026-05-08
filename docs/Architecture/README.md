# Architecture Workflow

`docs/Architectural_Report.md` is the stable architecture snapshot entrypoint
for agents and reviewers. After major code changes or architectural decisions,
refresh it with:

```bat
docs\Architecture\run_architecture_reports.bat
```

```bash
bash docs/Architecture/run_architecture_reports.sh
```

The generated snapshot must include representative codebase context and
instruction material such as `AGENT_READ_HERE_FIRST/`, while excluding `.env`,
`.env.*`, secrets, generated runtime artifacts, and media outputs.

Local parity rule: local usage is deprecated as a product runtime.
`bin/local-dev.sh` exists only to mirror the Railway web/worker split and
defaults to queue execution, but local workers do not claim configured Supabase
queue jobs unless explicitly enabled. Set
`SCREENWIRE_LOCAL_ALLOW_QUEUE_CLAIMS=1` only when intentionally testing live
deploy-parity claims; those claims are stamped with
`SCREENWIRE_WORKER_NAME=local-...` and `SCREENWIRE_WORKER_ORIGIN=local-dev`.
Direct non-hosted worker starts are passive unless
`SCREENWIRE_ALLOW_QUEUE_CLAIMS=1` is set.
Authenticated project routes must treat Supabase ownership/project rows as the
source of truth; local project directories are cache only after cloud
authorization succeeds. The old flat `PROJECTS_ROOT/{project_id}` layout is
blocked by default and requires `MORPHEUSWIRE_ALLOW_LEGACY_LOCAL_PROJECTS=1`.
Read paths must not backfill missing Supabase Storage rows from local disk by
default. The only supported compatibility overrides are
`MORPHEUSWIRE_ALLOW_LOCAL_ASSET_BACKFILL_ON_READ=1` and
`MORPHEUSWIRE_ALLOW_LOCAL_MEDIA_BACKFILL_ON_READ=1`; deployed web execution
should leave both unset.

Pipeline snapshot rule: the active story-to-graph contract is the Phase 1
hermetic manifest writer, which produces `creative_output/manifest.md` from a
skeleton pass plus per-beat frame waves. Retired outline/prose artifacts are
compatibility data only and should not be described as the active graph source
in refreshed architecture reports.
