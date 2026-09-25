# Working in this repository

Read `docs/README.md` first. The `docs/` folder is an Obsidian vault and the
only documentation surface; every architectural fact, runbook and decision
lives there. Do not generate or commit concatenated repository snapshots.

Rules that bind every change:

1. Story Atom is the only story model (`docs/04-decisions/ADR-001 …`). Never add
   a reader or writer for `narrative_graph*.json`.
2. For the existing hosted pipeline, Supabase is the only durable state
   (`ADR-002`). For new Electron projects, the per-project SQLite database and
   project directory are durable authority (`ADR-015`). Never blend these
   authorities within one project.
3. The Studio design is frozen (`ADR-005`). Front-end changes are behavioural.
4. Failure handling obeys `docs/01-architecture/Reliability Contract.md`.
5. Money safety invariants in `docs/01-architecture/Media Layer.md` are not
   negotiable.
6. A deploy is not done until `python scripts/post_deploy_probe.py` passes
   against the live URL: gateway p95 under budget, zero `web-gateway`
   event-loop stalls in the logs, and the Playwright live smoke signed in and
   opened a workspace with the test account. "Both services SUCCESS" and
   `/ready` 200 are not proof; the site was unusable with both green on
   2026-09-02 and 2026-09-04 (`docs/03-runbooks/Deploy.md`).
7. Never open a Story Atom graph on a request path outside
   `story_atom_graph_read_scope()`; never call `open_story_atom_graph` on the
   gateway event loop (use `asyncio.to_thread`). When the site is slow, read
   `railway logs --service web | grep event_loop_stall` before theorising.

## Existing hosted execution and storage contract

The existing Railway pipeline remains a **stateless cloud-execution system**
until its projects are imported or archived. These rules bind changes to that
pipeline and its operational tools:

1. Supabase Postgres is the only durable authority for project records, job
   state, leases, retry/recovery decisions, and audit facts. Supabase Storage
   is the only durable authority for project inputs, Story Atom handoffs,
   checkpoints, and generated artifacts.
2. A worker's filesystem is disposable scratch space only. It may hydrate a
   per-job workspace from Supabase Storage to execute tools that require file
   paths, but it must persist every resumable input, checkpoint, output, and
   state transition to Supabase before relying on it.
3. No request, retry, deploy, worker restart, or failover may depend on a
   prior pod, local project directory, local cache, or developer machine. A
   replacement worker must be able to resume solely by reading Supabase and
   Storage.
4. Do not introduce local-only persistence, local queue truth, background
   state that cannot be rehydrated, or a fallback that treats disk as an
   authority. Local files may be fixtures or ephemeral test/worker scratch,
   never production truth.
5. At safe Story Atom and media wave boundaries, persist cloud checkpoints
   before advancing. Recovery must hydrate the latest durable checkpoint and
   use its durable fence/lease state; it must not infer progress from leftover
   files.
6. Tests and production verification for persistence or recovery must exercise
   this cloud path: create/hydrate from Storage, persist to Storage and
   Supabase, discard scratch, then rehydrate and resume. A test that resumes
   from an existing local directory does not prove the contract.

## Desktop project contract (ADR-015)

The downloadable Electron Studio owns the complete project experience: project
management, authoring, Story Atom, references, frames, video/comic pages,
recovery and export. The hosted site retains login/authorization and account,
subscription, wallet and transaction management. Project rows, queues and
artifacts for new desktop projects live in local SQLite and the selected
project directory; the server remains authoritative for identity and money.

1. A desktop process restart must recover from committed local SQL and verified
   local bytes, not in-memory state or uncommitted scratch.
2. No Supabase service-role or managed provider credential belongs in the
   renderer, installer, project directory or logs.
3. A paid managed-provider call requires an authorized server purchase intent
   and one-time settlement/recovery protocol. A client retry cannot mean a new
   purchase. Preserve paid output through the delivery escrow contract before
   claiming the media pipeline ready.
4. Keep the legacy cloud pipeline cloud-only during migration. Do not add a
   local path fallback to its production code to make desktop tests pass.
5. A local SQL test proves desktop durability only when it restarts the process,
   discards scratch and reopens the real project directory. A desktop UI test
   must exercise a real running Electron app and its local service.
6. The initial desktop project library and installer are a development slice,
   not proof that Story Atom, providers or the full media pipeline are available.
7. On Windows, default work files live under the signed-in account's
   `%USERPROFILE%\Documents\Media\Morpheus Wire` tree. Projects, assets and
   backups use separate account-scoped folders derived from the verified
   account ID; never put the raw ID in a filesystem path. Native pickers start
   in those folders, the project library reindexes valid direct child project
   folders, and malformed candidates remain visible with a diagnostic. Keep
   the Morpheus Wire logo in both the Studio window and Windows installer.

## Legacy one runtime architecture (ADR-011)

The old local development path is the hosted application on loopback. It is not
the new Electron desktop product.

1. Local paths are never durable application authority.
2. Do not add local-path fallbacks to fix tests.
3. Production and local must use the same service/repository interfaces.
4. Environment differences may configure endpoints, credentials, bind
   addresses, and worker origin only — not business semantics.
5. Any `if local_dev` branch affecting production workflow requires an explicit
   architectural justification in `docs/`. Prefer deleting the branch.
6. Tests must adapt to production contracts, never weaken production contracts
   to satisfy localhost fixtures.
7. Supabase/cloud artifacts remain canonical in local operation tests.
8. Story Atom / Morpheus authority boundaries are identical locally and hosted.

`bin/local-dev.ps1` / `bin/local-dev.sh` is the normal entrypoint. Point
`.env.local` at staging/test Supabase, not the live production project.

Local development: `docs/03-runbooks/Local Development.md`.
Deploying: `docs/03-runbooks/Deploy.md`. Vendor pin: `docs/03-runbooks/Vendor Pin Bump.md`.
