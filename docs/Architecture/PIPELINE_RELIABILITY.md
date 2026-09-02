# Pipeline Reliability Contract

Status: active runtime authority for how the Studio pipeline terminates,
recovers, and reports. Read after `PRODUCTION_OPERATIONS.md`; where the two
disagree about failure handling, this document wins.

## Why this exists

A live audit of `app.morpheuswire.io` on 2026-09-01 (21 days of
`morpheuswire_pipeline_jobs`, `morpheuswire_pipeline_events`, and Railway
logs) found the pipeline failing more often than it finished at the video
stage, and wedging earlier stages for reasons that were never the user's:

| Failure class (last 21 days)                     | Jobs / events | Root cause                                                                 |
|--------------------------------------------------|---------------|----------------------------------------------------------------------------|
| `dialogue_incomplete` / `dialogue_check_failed`   | 7 video jobs  | Whisper transcript gate failed the whole job after paid clips existed      |
| Circuit breaker tripped                          | 5 jobs        | Repeating a deterministic failure until quarantine                         |
| `reference_build` waiting-only / contract failed | 40 events     | Non-renderable variant packages counted as blocking the references gate    |
| `atom_outline` "exit 2, unknown"                 | 3 jobs        | Story Atom exit 2 (authoring problem) filed as an unclassified crash       |
| Story Atom `SyntaxError` (f-string backslash)    | 2 jobs        | Image ran Python 3.11 while the code is developed and tested on 3.12       |
| `export: missing complete clips`                 | 1 job         | Consequence of the dialogue gate                                           |

The common shape: a verifier or a packaging detail turned a delivered,
paid-for result into a terminal error, and the worker then retried the same
deterministic error until the breaker quarantined the job.

## The contract

1. **Paid work is durable and is never discarded.** A provider response that
   produced a durable artifact is recorded as delivered before any verifier
   runs. Settlement, verification, and packaging problems annotate the
   artifact; they never delete it or mark it failed.

2. **Verifiers are advisory.** Whisper dialogue verification, Story Atom
   problem reports, and continuity validators produce warnings on the
   deliverable, plus a per-item re-roll action. Bounded repair attempts
   (dialogue tail extensions, wrap re-authoring) still run inline, exactly
   once per attempt budget. After the budget, the unit is delivered with
   `status = complete_with_dialogue_verification_warning` (or the stage
   equivalent) and the job completes. The film exports with the warning
   visible. A verifier can never hold a project at `generating_*`.

3. **Every terminal state is one of three classes.** The worker's
   `failure_cause` vocabulary maps onto exactly one of:
   - `retry_transient` — worker auto-retries from the preserved checkpoint,
     bounded per cause (`_AUTOMATIC_CHECKPOINT_RETRY_LIMITS`), with backoff.
   - `needs_input` — the job stops with a message that names the thing the
     user or Morpheus must change, and the Studio offers the matching action
     (add credits, edit the outline, upload a reference, re-run a stage).
   - `delivered_with_warnings` — the job completes; warnings are attached to
     the items they concern.
   "unknown" is not a class. An unclassified failure must carry the redacted
   stderr/stdout excerpt on the job row so it can be classified next time.

4. **Vendor exit codes are a contract.** Story Atom exit `0` is success. Exit
   `2` is an authoring problem the vendor named (an empty namespace, a
   refused node, an unreadable argument); it is classified as
   `storyatom_authoring_problem`, its problem lines are the user message, and
   it is `needs_input`. Exit `124` is the subprocess watchdog and is
   `retry_transient` from the checkpoint. A vendor exit code is never filed
   as "unknown".

5. **Stage completion is decided by durable facts, not exit codes.** A stage
   whose durable fact is true (`references_complete`, `frames_rendered`,
   `rendered_clip_count == expected`) is complete even if the last attempt
   errored; a stage whose fact is false is not complete even if the last
   attempt exited 0. Recovery asks "what is the earliest genuinely incomplete
   operation for the current authoring revision" and nothing else.

6. **Non-renderable packages defer; they do not block.** A Story Atom package
   with `provider_ready: false` is a declaration that the vendor authored no
   renderable instruction for it. For a *variant* package (cast state, cast
   age, prop mode, location variant) whose parent identity is rendered, the
   gate grades it `deferred`: the references gate opens, the package is listed
   under `deferredItemIds` with the vendor's reason, and any frame that binds
   it resolves to the parent's still with a `fallback: parent` pointer. A
   leftover Video v2 clip (`leftover_video_v2_gap:*`) is the same class: ready
   siblings render, the job completes, the leftover is listed under
   `deferredIds` / `leftover`, and the video gate opens on the rendered set.
   A *base* package (cast, prop, location identity) with no renderable
   instruction and no supplied asset still blocks, because nothing downstream
   can stand in for it. A stage whose only remaining items are deferred
   completes; a deferred item is never counted by the circuit breaker.
   The clips spend voucher stays unbound until every current clip is
   provider-ready, so waves 9-11 can publish a new `authoring_revision`
   without a "re-approve before financing" stop.

7. **One interpreter everywhere.** The image, the worker, the sidecar, the
   Story Atom subprocess, and the local test suite run the same CPython
   minor version (3.12). A syntax that parses locally must parse in
   production.

8. **Diagnosability is not optional.** Every failed job row carries
   `payload.stderr_excerpt`: the last lines of stderr and stdout, secrets
   redacted, bounded to `FAILURE_EXCERPT_MAX_CHARS`. Operational logs stay
   content-free (line hashes only); the job row is the one place the excerpt
   lives, and it is visible only to the project owner and staff.

9. **Every authored line is spoken once, and a loss is named.** Story Atom
   tags each performable line on exactly one chronicle event. A numeric frame
   budget may leave events unwrapped, but never their speech: the vendor
   carries an unwrapped event's lines into the scene whose chronological
   span holds it (Story Atom PR #95), and Morpheus reads the packaged graph
   to say, at the script and video gates, how many lines were authored, how
   many are placed on frames or owned by clips, and exactly which ones nothing
   delivers (`pipeline/storyatom/dialogue_coverage.py`, shown in the Script
   tab). A spoken line that runs past a provider window is started inside
   that window and finished by the completion path, never omitted from every
   window. Live 2026-09-01: a six-line, six-frame film spoke two lines and
   reported nothing.

10. **Gate approve hydrates the worker graph before measuring facts.** The web
    pod's disk is not the worker's disk. Script and timeline approval read
    `beats_compiled` / `frames_rendered` from Story Atom on this pod. Those
    facts must be taken after a forced scaffold hydrate (`force=True`) so a
    completed producer job cannot 409 as `approval_gate_producer_incomplete`
    against the previous gate's files. Live 2026-09-02
    (`ops_ready_proof_20260902t065412z`): `script_generation` completed and
    `POST /approve` still 409'd because the web pod had last hydrated during
    references approve.

## Where the contract is enforced

| Rule | Code |
|------|------|
| 1, 2 | `pipeline/media/workflow.py` (`run_clip_generation`), `pipeline/storyatom/packages/execute.py` (clip execution), `pipeline/storyatom/production_state.py` (`reconcile_dialogue_audits`) |
| 3, 4, 8 | `workers/supabase_pipeline_worker.py` (`_classify_failure_cause`, failure handler) |
| 5 | `pipeline/storyatom/recovery.py`, `pipeline/storyatom/progression.py` |
| 6 | `pipeline/storyatom/packages/planner.py` (`deferrable_variant_placeholder`, `leftover_video_v2_clip_ids`), `pipeline/storyatom/recovery.py` (`_references`, `_clips_from_packages`), `pipeline/media/reference_workflow.py`, `pipeline/storyatom/packages/resolver.py` (parent fallback), `pipeline/media/workflow.py` (leftover clip delivery), `web/sidecar_queue_jobs.py` (clips spend defer), `pipeline/ensemble/spend.py` (`bind_spend_authorization_for_authoring_transition`) |
| 7 | `Dockerfile` (`python:3.12-slim`), `tests/test_runtime_interpreter_parity.py` |
| 9 | `pipeline/storyatom/dialogue_coverage.py`, `web/workspace_snapshot.py` (`_build_dialogue_coverage`), `pipeline/storyatom/packages/clip_runtime.py` (`format_v2_provider_prose`), vendor `storyatom/package/video_contract.py` (`unwrapped_chrono_ids_in_span`) |
| 10 | `web/sidecar_app.py` (`_continue_workflow_gate` forced scaffold hydrate) |

## What this deliberately changes

- The Whisper gate no longer fails clips. `docs/AGENT_READ_HERE_FIRST/README.md`
  says Whisper-gated extensions "cannot mark a clip complete without
  transcript evidence"; they still do not. They mark it
  `complete_with_dialogue_verification_warning`, which the timeline, the
  export, and the gate facts all treat as delivered, and which the user can
  re-roll per clip. The worker-level "extend from preserved tail" requeue
  loop is retired; the inline extension budget inside
  `complete_clip_dialogue` is the only repair loop.
- A references stage that rendered every renderable package and deferred the
  rest is complete. Previously it exited 1, the gate contract failed after a
  successful subprocess, and the orphan sweeper requeued it until the breaker
  tripped.
- `atom_outline` failures name the Story Atom problem instead of
  `exit 2, unknown`.
- Script and timeline approve force-hydrate the worker's Story Atom graph
  before reading gate facts, so a completed producer job cannot 409 against
  the previous gate's disk.

## Verification

- `pytest -q tests/test_media_workflow.py tests/test_storyatom_native_runtime.py tests/test_storyatom_recovery.py tests/test_supabase_pipeline_worker_ops.py tests/test_storyatom_packages.py tests/test_runtime_interpreter_parity.py tests/test_package_revision_authority.py tests/test_sidecar_queue_jobs.py tests/test_comic_frames_lane.py`
- Live: a fresh credit project driven through every gate on
  `app.morpheuswire.io` must reach `video_review` and export without a job
  entering `error`; warnings may appear on clips.
