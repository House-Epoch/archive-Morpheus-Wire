# Working in this repository

## Sequential Director collaboration: current owner instruction

Owner follow-up on 2026-09-13 authorizes this task's agent to continue repairs
and bypass the absent leads' workflow STOPs. The verifier-only restriction
below no longer blocks implementation in this task. Preserve concurrent work,
saved request contracts, cloud authority, ownership and spending safeguards.
This reassignment does not itself authorize protected-main merge, production
migrations/deployment, or paid live canaries.

For the sequential-director effort in #788 / StoryAtom #136, read
`docs/03-runbooks/Lead Implementation and Local Verification.md` first.
The chat technical lead owns all implementation and PR corrections. Local agents
pull exact candidates, independently test and report without silently changing
candidate code, prompts, migrations, pins, dependencies or tests to obtain a pass.
This supersedes earlier A/B/C/D coding assignments, not product or Q01-Q22
requirements. Preserve unpublished work and report its branch/diff. Protected-main
merge, production migrations/deployment and paid live proof still require separate
exact-operation clearance under #786. A local test pass is not release approval.

Read `docs/README.md` first. The `docs/` folder is an Obsidian vault and the
only documentation surface; every architectural fact, runbook and decision
lives there. Do not generate or commit concatenated repository snapshots.

Rules that bind every change:

1. Story Atom is the only story model (`docs/04-decisions/ADR-001 …`). Never add
   a reader or writer for `narrative_graph*.json`.
2. Supabase is the only durable state (`ADR-002`). Nothing a second request or
   pod must see may live only on disk.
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

## Cloud-only execution and storage contract

Morpheus Wire is operated as a **stateless cloud-execution system**. This is
mandatory for every feature, repair, test, migration, and operational tool:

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

## One runtime architecture (ADR-011)

Local is not a second product. It is the same application on loopback.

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
