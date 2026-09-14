---
aliases: [gate flow, gate contract, progress button contract, gate to gate]
tags: [type/architecture, area/pipeline, area/web, project/morpheus-wire, status/active]
updated: 2026-09-03
implements: "[[Reliability Contract]] rules 3, 5, 10, 11 · lands inside [[WP-1 Derived Status and Terminal Classes]] and [[Sidecar Retirement]]"
---
# Gate Flow Contract

One state object, one writer, one approve call, no reads that mutate. This
note replaces the as-built gate machinery, which errors and stalls because it
was built as several overlapping systems that disagree.

## Why it stalls today (measured in the code)

| Layer | As built | Consequence |
|---|---|---|
| Server state | `web/workspace_snapshot.derive_workspace_execution_state` merges **four** sources with a priority table: a status-string→gate map, per-job `execution` candidates ranked `replanning 90 > failed 80 > generating 70 > queued 60 > blocked 50 > paused 45 > awaiting_user_gate 40`, a `pipeline_blocked` lane, and a `storyatom_recovery` lane | two sources can disagree; the higher-priority stale one wins and the Studio shows "blocked" or "failed" over an open gate |
| Client state | `progressButtonState()` in `src/lib/pipelineDisplay.ts` takes **ten** inputs (`status`, `projectProgress`, `workerProgress`, `canApprove`, `isExport`, `exportReady`, `hasFailed`, `forceRetry`, `isPaused`, `hasActiveWorkers`, `activeTargetPhase`, `subProgress`, `currentActivity`) and re-derives what the server already knows | "gate open" was computed three ways (button, `canApprove`, click handler); the approve dead-end shipped twice |
| Approve | `web/sidecar_app._continue_workflow_gate`: force-hydrate the project folder from Storage, refresh checkpoint state from Supabase, check the producer job (`409 approval_gate_producer_incomplete`), authorize spend (writes a voucher file), spawn the job under a prelaunch fence, then build a workspace snapshot under a timeout (`snapshotDeferred` on timeout) | seconds of latency, four distinct failure exits, and the client treats 409 as a "wait conflict" and re-polls |
| Reads | `GET /workspace` runs `_ensure_pipeline_catchup` which **enqueues jobs** when it thinks one is missing | a page view can start paid work; two tabs race; the stall watchdog and the catch-up fight |
| Progress | worker `JobProgressState` fills `currentActivity`/`subProgress` from `[ACTIVITY]`/`SUBSTAGE` markers; clips emit no lane counter | the Produce button reads `indeterminate` and says "waiting to start" for the whole clip render |
| Labels | `user_projects.status` is a cached string; the gate is inferred from it (`_STATUS_GATE`) | 68 projects said "generating" with no job ([[2026-09-03 Live Census]]) |

## The contract

### Current references-to-frames gate ladder

For the active Story Atom ensemble, the human authoring ladder is now:

`outline approve → entity/reference preparation → references approve → frame generation`

`reference_build` is the complete pre-frame handoff. It renders the reference
lane and then runs Story Atom Stage 3 (waves 4 and 5), which authors the scene,
beat, event, dialogue-binding and continuity facts consumed by frame direction.
The references review is not exposed until both the reference facts and the
scene/beat handoff are durable. Its single approval authorizes
`frame_generation`; a new `script_review` approval is not required.

`script_generation` remains a compatibility operation for already-created
queue rows and retained data. New references approvals do not enqueue it, and
new frame authorization is bound to `referencesApprovedAt`. This keeps the
entity/reference-upload park intact while removing the redundant post-reference
script babysitting gate.

### 1. One state object

The server computes `PipelineState` (see [[WP-1 Derived Status and Terminal Classes]]
for the function) and every surface renders it verbatim:

```json
{
  "state": "authoring | rendering | queued | review | needs_input | paused | complete | archived",
  "stage": "outline | preproduction | references | script | frames | video | export",
  "gate": "outline | entity | references | script | timeline | video | null",
  "progress": { "done": 17, "total": 26, "percent": 65, "etaSeconds": 140, "label": "Rendering frames" },
  "message": "17 of 26 frames rendered",
  "action": { "kind": "approve | retry_stage | add_credits | edit_outline | upload_reference | resume | export | none", "label": "Approve frames and continue" },
  "failure": { "cause": "storyatom_authoring_problem", "message": "…", "class": "needs_input" },
  "jobId": "…", "authoringRevision": "…", "updatedAt": "…"
}
```

Inputs, all durable: job rows for the project, production-state facts through
`pipeline/storyatom/recovery.py`, approvals. Nothing on disk, nothing from the
snapshot cache. `state` is decided in this order and no other:

1. `archived` if the row is `archived_v5`.
2. `needs_input` if the newest job for the current stage is `error` with
   `terminal_class = needs_input` (carry its cause and the one action).
3. `queued` / `authoring` / `rendering` if a non-terminal job exists for the
   stage (`queued` → position in queue; `authoring` for Story Atom waves;
   `rendering` for renders, with `done/total` from the lane counter).
4. `paused` if the job is user-paused.
5. `review` if the stage's durable facts are complete and its gate is not
   approved (rule 5: facts, not exit codes).
6. `rendering` with `progress.total` known and `done` short when facts are
   incomplete and a `retry_transient` requeue is pending (show "retrying in
   N s", never a retry button).
7. `complete` when the export artifact exists.

Retiring: `executionState`, `pipelineBlocked`, the `storyatom_recovery` lane
in the snapshot, `_STATUS_GATE`, `forceRetry`, `hasActiveWorkers`,
`activeTargetPhase`, `legacyTakeover`, `snapshotDeferred`.

### 2. One writer, one push

`PipelineState` is recomputed and written (`user_projects.status`,
`current_gate`, `progress`) by the single writer from WP-1 at exactly these
moments: job transition (claim, heartbeat with new counter, complete, error,
requeue), gate approval, upload of a reference plate, cancel. Each write also
publishes `pipeline_state` on the project's realtime channel
([[Sidecar Retirement]] §8), so the Studio flips within one event, not one
poll. Polling stays as the fallback at the idle cadence.

### 3. One approve call

`POST /bridge/projects/{id}/gates/{gate}` with an `Idempotency-Key` header
(the Studio sends `approve:{projectId}:{gate}:{authoringRevision}`):

1. Authorize the caller (`resolve_authorized_project_dir`).
2. Derive `PipelineState`. If `state != review` or `gate` differs → `409` whose
   body **is** the current `PipelineState`. The client renders it; there is no
   separate "producer incomplete" or "wait conflict" vocabulary.
3. In one transaction: write the approval row (`morpheuswire_approval_events`
   + `user_projects.<gate>_approved_at`), write the spend authorization for the
   next stage's plan (priced from the package, [[Media Layer]]), enqueue the
   job row (unique on `project_id, job_key, authoring_revision`).
   Insufficient credits → `402` with the shortfall and `action.kind = add_credits`.
4. Return the new `PipelineState` (`queued`, stage = next). Target p95 < 700 ms.
   No folder hydration, no snapshot build, no catch-up.

The same endpoint serves the Navigation button (`Navigation.handleContinue`),
the chat checkpoint card (`useCheckpointActions` `accept`) and the Morpheus
`approve` tool. The five per-gate branches in `_continue_workflow_gate` collapse
into `GATE_CONTRACTS` from `pipeline/ensemble/spec.py`, which already names
each gate's `continue_operation` and `requires_approved` chain.

### 4. Reads never mutate

Delete `_ensure_pipeline_catchup` and `_ensure_pipeline_catchup_bounded` from
every read path. A job that should exist but does not is a fact the WP-1
repair sweep detects (`state == review` with an approved gate and no job) and
enqueues, once, from the worker loop, with an event. A page view starts nothing.

### 5. Progress is measured, never guessed

- Every renderer emits `[ACTIVITY] kind=<lane> done=<n> total=<m>` per item
  (`pipeline/media/reference_workflow.py`, `workflow.py` frames and pages,
  and **clips** — the missing one — in `pipeline/storyatom/packages/execute.py`).
  Story Atom waves emit `kind=storyatom wave=<w>`; the server maps waves to a
  percent from the scope's wave list ([[Story Atom Runner]]).
- The worker heartbeats at most every 10 s while a job runs, carrying the
  counter. `progress.percent = done/total` when a counter exists, else the
  wave fraction, else `null`; the Studio renders motion for `null`, and the
  copy "waiting to start" is allowed only while `queued` or for the first 15 s
  of `authoring/rendering`. After that a missing heartbeat is `needs_input`
  with cause `worker_silent` and action `retry_stage`.
- `etaSeconds` comes from the running average of the lane (`(elapsed/done) × (total-done)`), or is omitted.

### 6. One failure, one action

`needs_input` carries exactly one `action.kind`, chosen by cause:

| Cause (worker classifier) | Action |
|---|---|
| `insufficient_credits` | `add_credits` |
| `storyatom_authoring_problem` | `edit_outline` (or the stage's edit surface) |
| `required_reference_missing`, base identity `provider_ready:false` | `upload_reference` |
| `authoring_revision_changed`, `provider_output_invalid`, `worker_silent` | `retry_stage` |
| `retry_transient` (not a terminal state) | none — the button shows "retrying in N s" |

There is no "refresh & retry", no "Investigating — project appears stalled",
no "Pipeline queue status unavailable" as a worker row. When the queue read
fails, the button keeps the last `PipelineState` and shows a small offline dot.

### 7. The button is a pure function

`progressButtonState(pipelineState)` in `src/lib/pipelineDisplay.ts`:

| `state` | mode | fill | label |
|---|---|---|---|
| `review` | `approve` | 100 | `continueButtonLabelForGate(gate)` (existing copy) |
| `queued` | `progress` | 0, motion | "Queued · position N" |
| `authoring` / `rendering` | `progress` | `progress.percent` | `progress.label` + counter |
| `paused` | `progress` | percent | "resume" |
| `needs_input` | `retry` | 100 | `action.label` |
| `complete` | `complete` | 100 | "export" on the Video tab, "complete" elsewhere |

`Navigation.getContinueGate`, `gateOpen`, `finalFramesReady` and
`isStagePaused` become reads of `pipelineState.gate`, `state == review`,
`state == paused`; the timeline-selection requirement moves server-side into
the review derivation for the `timeline` gate (facts, not UI).

## Timing guarantees (what "clean gate to gate" means)

| Transition | Bound |
|---|---|
| Worker marks a stage complete → Studio shows the gate | ≤ 1 realtime event (< 1 s), ≤ 3 s on the polling fallback |
| Approve click → button shows `queued` for the next stage | one round trip, p95 < 700 ms |
| Job claimed → first `authoring/rendering` heartbeat | ≤ 2 s after claim (claim poll is 2 s) |
| Counter update → button fill | next heartbeat (≤ 10 s) or realtime event |
| Any `needs_input` → single action visible | same event as the failure |
| Blank `progress` past 15 s of work | never; becomes `worker_silent` |

## Implementation order

1. WP-1: `PipelineState` function + single writer + sweep. Ship the object
   alongside the old `executionState` for one release; the Studio reads the
   new one behind a build-time flag.
2. Realtime push of `pipeline_state` (Sidecar Retirement §8) and the clip
   lane counter in `packages/execute.py`.
3. `POST /bridge/projects/{id}/gates/{gate}` on the gateway with the
   idempotency key; Navigation, checkpoint card and Morpheus `approve` switch
   to it; delete `_continue_workflow_gate`, `_gate_approve_response`,
   `_ensure_pipeline_catchup*`, `isPipelineWaitConflict`.
4. Replace `progressButtonState` inputs with `pipelineState`; delete
   `derive_workspace_execution_state`, `workerActivityState.fallbackWorkers`,
   `workerStatusUnavailable` rows, and the `_STATUS_GATE` map.
5. Remove the old fields from the workspace payload and the TypeScript types.

## Acceptance (canary, film scope, 6 frames)

- Six gate approvals, zero `409`, zero toasts.
- Button never reads "waiting to start" for more than 15 s while a job runs;
  clip rendering shows `n of m clips`.
- Gate appears within 3 s of the worker's completion event without a reload
  (the "script gate stays in progress until reload" defect is gone).
- `grep -rn "catchup" web/` returns nothing; no read handler enqueues a job.
- One `PipelineState` object is the only thing the button, the chat card and
  the worker strip read (`grep -rn "executionState" apps/morpheus-studio/src` = 0).

Related: [[Project Status Derivation]] · [[WP-1 Derived Status and Terminal Classes]] · [[Sidecar Retirement]] · [[Studio Frontend]] · [[Reliability Contract]]
