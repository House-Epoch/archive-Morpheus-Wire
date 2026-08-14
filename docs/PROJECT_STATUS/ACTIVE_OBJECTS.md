# Active Project Objects

This page is the compact status index for contributors. Detailed product and
runtime authority remains in the active architecture documents.

## Active

- Product contract: `docs/morpheus_wire_v0.2.1.md`
- Authored project graph: the vendored Story Atom package under
  `story_atom/<sandbox>/graph/project_graph*.json`
- Morpheus production state: `graph/production_state.json`, keyed by authored
  Story Atom CIDs and durably mirrored through Postgres/Object Storage
- Native Story Atom media/runtime entrypoints: `pipeline/storyatom/` and
  `pipeline/media/`
- Native spatial runtime: `pipeline/spatial/`
- Hosted queue worker: `workers/supabase_pipeline_worker.py`
- Gateway and sidecar: `web/gateway_app.py`, `web/sidecar_app.py`
- Workflow integrity: `pipeline/kernel/`, `observability/`, and
  `docs/Architecture/WORKFLOW_LEDGER_OBSERVABILITY.md`

## Compatibility

The Stage 0-7 renderer, narrative-graph v3/v4/v5 readers, manifest language,
and phase-2 node-REP path remain only for projects that do not contain a Story
Atom graph package. Active Story Atom projects do not author, hydrate, snapshot,
restyle, generate references from, or project Studio media through
`graph/narrative_graph.v5.json`.

## 2026-08-12 production-readiness checkpoint

- Comic artifact reconciliation reports the existing three pages plus ZIP/PDF
  export as complete, independent of its historical failed queue row.
- Film reconciliation reports partial video generation rather than timeline or
  final review: two canonical MP4 files exist, one of which is flagged
  `dialogue_incomplete` by its Whisper audit, against 34 authored clip units.
- Story Atom Wave 9 now authors a distinct prompt plan per frame/shot: a local
  0–10 second primary clip, timestamped action/dialogue beats, ordered tail-frame
  extension prompts, and exact per-clip durations when dialogue/action overflows.
  The agent receives the full container, every ordered frame and edge, all media
  leaves, and movement/action performance/phases. Morpheus consumes that plan
  directly and applies the same dialogue floor to older packages.
- Whisper extension outcomes are transcript-gated. No-progress, unavailable,
  and failed verification no longer stamp a canonical clip complete. Each retry
  uses the matching Story Atom continuation preprompt while Whisper supplies only
  the words still missing; a verified replacement preserves the original take.
- Studio bootstrap has bounded recovery UI, stable local-development auth, and
  stable chat-focus synchronization across workspace polling. Durable clips and
  comic pages/outputs are available on desktop, tablet, and mobile surfaces.
- Project credit use is now read from the complete immutable wallet ledger,
  including every reservation debit and refund/release transaction attributed
  to the project. The current durable records total 35 net credits for the film
  and 14 for the comic; the Usage view assigns retry holds to exact attempts
  instead of attaching an older charge to the newest retry.
- Worker settlement now carries the exact usage-attempt and hold identifiers.
  Successful attempts settle their canonical provider costs, while a failed
  attempt charges only calls whose outputs are present in Object Storage and
  releases the remainder. This prevents both free durable media and charges for
  discarded work on future runs.
- Fresh comic canary `comic_test_1786534679061_01kztw7mgm6mkhb74z8psk3fr7`
  exposed an outline-to-script gate skip: Story Atom Wave 3.5 movement nodes
  were being treated as proof that the scope-specific Stage 3 pass had run.
  Readiness now requires film beats, comic pages plus panels, or trailer cuts;
  comic Timeline/Page Layout Review additionally waits for Wave-8 image leaves.
  Active Story Atom approvals fail closed when a stale client attempts to skip
  earlier human gates.
- The same canary proved Story Atom usage rows could be dequeued by a temporary
  event loop and cancelled before persistence, causing a successful outline to
  settle at zero credits. Synchronous usage submissions now enqueue and drain
  durably on one loop and stamp the Morpheus project id explicitly.
- `20260812120000_project_accounting_integrity.sql` was applied to the shared
  Supabase backend on 2026-08-12. The project-spend RPC reports this canary's
  immutable ledger as zero net credits. A production redeploy reclaimed the
  stale reference job four more times before the circuit breaker stopped it;
  every 87-credit hold was released because no authorization or provider
  artifact existed. The later preproduction replay also settled at zero, so the
  current control totals are 538 debited, 538 credited, and zero net credits.
- The credentialed canary repair revoked the false Skeleton-through-Script
  approvals through the workflow ledger and correctly returned the workspace
  to `skeleton_review`, then `entity_review` after the sole Skeleton approval.
  It also exposed two approval-cache overlay bugs: gateway hydration and worker
  hydration merged truthy database approvals into older local state, preserving
  explicitly revoked higher rungs. Both paths now replace the local cache with
  the exact durable approval map, including an empty map after full revocation.
  The project directory additionally refuses a stale numeric high-water mark
  that exceeds an active Story Atom project's durable approval frontier and
  clamps surviving downstream artifact summaries to the newly active review
  gate before displaying or persisting the repaired checkpoint.
- After the approval-reconciliation deploy, the canary's Entity approval wrote
  a durable reference authorization before the circuit-breaker retry. The run
  produced all 37 expected references (19 cast/age/state, 12 prop, 6 location),
  attributed 36 Replicate calls / $1.224 to the project, and settled the
  87-credit hold at 35 credits. Wallet and immutable project-ledger totals agree.
- That successful canary exposed a multi-pod Storage reconstruction gap: native
  age paths under `cast/variants/` and prop paths under `props/grids/` were not
  mapped back to their Story Atom CIDs, and the completion sync unlinked local
  media before stamping Storage pointers into production state. Cold replicas
  could therefore replace a 37-CID worker snapshot with 20 CIDs and keep the
  directory at `generating_references`. The asset overlay now recognizes both
  native path classes; Story Atom tree sync stamps every returned Storage
  pointer before unlink and republishes the converged production state last.
  Render saves, Storage stamping, and hydrate merge/write share an OS advisory
  lock, so separate processes cannot replace newer CID rows while reconciling.
- The deployed reconstruction fix recovered the canary to all 37 reference
  CIDs from existing Object Storage without another provider call, advanced
  the durable checkpoint to `reference_review` / 58, and left the wallet and
  project ledger unchanged at 4,173 available / 35 net spent. The workspace
  still received the older failed Phase-4 queue row as execution history; live
  worker UI now applies the same authoritative-checkpoint rule as the project
  directory, so a review or complete state suppresses that obsolete failure
  while diagnostics retains it.
- The canary's first Script run exposed a distributed Story Atom checkpoint
  failure. `store.db` is Story Atom v1.5's authored source of truth, while
  `graph/project_graph.json` is only a read projection, but generic database
  exclusion had omitted the Store from Object Storage between worker pods.
  The Script pod consequently opened an empty Store, paid for a Wave-4 call,
  packaged zero pages/panels, and passed through the absent v5 compatibility
  branch as a false success. Terminal worker sync now persists the closed
  Store explicitly, later waves require that durable checkpoint, comic Script
  requires both authored page and panel CIDs, and an empty native package can
  never fall through to v5. Native CLI runs harvest their invocation-local
  Story Atom usage delta on success or failure, preserve provider cost ticks,
  and the worker refuses success unless every new provider call has an
  attributed durable billing row. The canary is paused at this repair point;
  its lost Store was not recoverable from the prior worker pod or Storage.
- Completing the film or replacing its cut-off second clip remains separate
  work from this comic canary.

## Known follow-up

- Keep billing and economy policy changes separate from infrastructure cleanup.
- Replace intentional fail-open operational paths with explicit maintenance
  mode before enabling production billing.
- Keep the Postgres project-spend RPC and generated transaction attribution
  covered by migration drift checks; the 2026-08-12 shared-backend rollout is
  now complete.
- Review and reconcile the 156 historical active/stale holds separately. This
  checkpoint exposes all of them in pending totals but does not mutate user
  balances or retroactively charge the film's previously released video hold.
- Run credentialed live smoke and provider checks in a deployment canary.
