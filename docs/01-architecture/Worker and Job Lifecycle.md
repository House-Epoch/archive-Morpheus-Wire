---
aliases: [worker, job lifecycle, queue, pipeline jobs]
tags: [type/concept, area/pipeline, project/morpheus-wire]
updated: 2026-09-10
source: workers/supabase_pipeline_worker.py · persistence/pipeline_jobs.py · supabase/migrations/20260817123000_storyatom_project_execution_fence.sql · 20260902010000_claim_rpc_rescue_when_dispatching_deploy_is_gone.sql
---
# Worker and Job Lifecycle

`morpheuswire_pipeline_jobs` is the only queue and the only claim authority.
The web service enqueues; the worker service claims. There is no Redis, no
in-process queue.

## The ladder (one namespace, one pipeline)

| Phase | Job key | Story Atom waves | Gate opened after |
|---|---|---|---|
| 1 | `atom_outline` | 1 … 3.5 | outline |
| 3 | `preproduction_build` | 4, 5 | entity |
| 4 | `reference_build` | — (renders cast / location / prop references) | references |
| 5 | `script_generation` | 6, 7, 8 (+ wiki) | script |
| 5 | `frame_generation` | 6, 7, 8 then `--render frames` | timeline (film) |
| 5 | `panel_generation` | 6, 7, 8 then panel images (comic; **designed**, code still uses `frame_generation` + `--render pages`) | pages |
| 5b | `page_direction` / `page_composition` | PagePlan then composer ([[ADR-012 Comic panel and page direction]]) | pages |
| 6 | `video_generation` | 9, 10, 11 then `--render clips` | video |
| 7 | `export` | `--render export` | — |

The v5 ladder that shared these integers is gone; `pipeline/phase_schedule.py`
is the single declaration. Rung 2 stays empty by design.

## One job, start to finish

```text
gateway enqueue ──▶ queued ──claim RPC──▶ running ──▶ complete
   payload:                │                 │           │
   dispatch_revision       │ heartbeat       │ error ──▶ requeue (retry_transient)
   worker_origin           │ every write     │        └▶ error terminal (needs_input)
   expected_authoring_rev  │ renews 5-min    │
                           ▼ fence           ▼
                       worker_bridge ─▶ python -m pipeline.storyatom --stage N
                                     ─▶ python -m pipeline.media.cli --render <stage>
```

1. **Claim** — `claim_morpheuswire_pipeline_job(worker, origin, revision)`:
   `FOR UPDATE SKIP LOCKED`, one project lease (`morpheuswire_project_execution_fences`,
   5-minute expiry), strict-revision first, then rows whose dispatching deploy
   has no heartbeating worker for 3 minutes, then `running` rows stale 30 minutes.
2. **Hydrate** — the worker pulls the project's durable files from Storage into
   its scratch dir (`hydrate_project_tree`), targeted by asset kind.
3. **Run** — `pipeline.ensemble.worker_bridge` builds the child command plan:
   the Story Atom stage, then the renderer. Only the renderer calls a paid
   provider, and only with an authorized spend plan ([[Media Layer]]). The
   renderer runs units one at a time; the planned director agents
   ([[ADR-009 Director agents steer prompts on the Morpheus side]], WP-10) sit inside
   that loop before each provider call, add one LLM call and never a second
   render.
4. **Sync** — media every 30 s mid-phase; `store.db` and production state at
   terminal sync; every returned Storage pointer is stamped into production
   state **before** any local file is removed.
5. **Complete** — stage completion is decided by durable facts
   (`pipeline/storyatom/recovery.py`: expected ids vs. production state), not
   by the child's exit code ([[Reliability Contract]] rule 5). The project
   status and gate are derived from those facts ([[Project Status Derivation]]).

## Restart tolerance

| Signal | Behaviour |
|---|---|
| SIGTERM (every deploy) | in-flight jobs are set back to `queued` within the 15 s drain; the fence releases in the same transaction |
| SIGKILL / OOM | nothing is written; the fence lapses after 5 min; `repair_stale_running_jobs` requeues at 10 min; the claim RPC's stale-running branch takes it at 30 min |
| Story Atom timeout (124) | requeued from the wave checkpoint; bounded per cause |

Worker names are minted per boot, so a new name in `worker_health_signals`
means a restart. The live census counted ~3 restarts a day; the design treats
restart as normal.

> [!todo] Close the store.db gap. The authored graph is uploaded only at
> terminal sync, so a hard restart mid-stage loses the wave's authored delta.
> WP-4 in [[Execution Plan]] uploads a closed store snapshot at every wave
> boundary and makes the checkpoint receipt durable.

## Terminal classes ([[Reliability Contract]] rule 3)

Every failure is classified by `_classify_failure_cause` into exactly one of:

- `retry_transient` — provider 5xx, Supabase 5xx, timeouts, exit 124. Auto
  requeued from the checkpoint with backoff, bounded per cause.
- `needs_input` — Story Atom exit 2, missing credentials, insufficient credits,
  non-renderable base identity. The job stops with a named action.
- `delivered_with_warnings` — verifier disagreements on paid work (dialogue,
  continuity). The job completes; the item carries the warning.

`unknown` and blank are defects. The census found 14 of 31 failures with no
class; the worker now persists the redacted stderr excerpt on every failed
row so the next occurrence can be classified.

## Repair sweeps (worker loop)

`repair_stale_running_jobs`, `repair_wedged_cancel_requested_jobs`,
`repair_orphaned_prelaunch_jobs`, orphaned-generating repair, the
`StuckProgressWatchdog`, `report_unclaimable_queued_jobs`,
`report_claim_prerequisites_if_due`, and the outbox publisher. They run on the
worker's own loop with env-tunable cadences ([[Environment Variables]]).

## Circuit breaker and dead letter

A stderr-signature breaker quarantines a job after N same-signature, N total,
or N distinct failures (`payload.circuit_breaker`), and dead-letters it
(`payload.dead_lettered`) so the claim RPC skips it. Retrying a dead-lettered
job requires `POST …/workers/{key}/clear-failure` first. Since the verifier
change ([[ADR-004 Verifiers are advisory]]) the breaker fires only on real
repeated crashes.

## Invariants

1. Exactly one worker owns a project at a time (fence + advisory lock).
2. A job never spends without a durable spend authorization for its authoring
   revision; a revision change mid-job replans once (exit 75) and never pays
   twice for the same item hash.
3. Paid artifacts are recorded delivered before any verifier runs.
4. A worker never reads a v5 or v3 graph. Story Atom's graph and production
   state are the only inputs.

Related: [[Story Atom Runner]] · [[Media Layer]] · [[Data Model]] · [[Reliability Contract]]
