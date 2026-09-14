---
tags: [type/architecture, project/morpheus-wire, handoff]
updated: 2026-09-10
---
# MS Production Run Approval

Studio starts sequential production from the Progress Approve click on the
references or timeline gate. There is no confirmation modal, budget form, or
Production settings popup. Chat Accept uses the same path. The script gate
wording below remains only for compatibility with legacy runs.

For the current references-through-wave-3.5 handoff, the final authoring gate
is the references approval. The `reference_build` worker renders reference
images and then completes Story Atom Stage 3 (waves 4 and 5, after the outline's
wave-3.5 foundation). That approval queues `frame_generation` directly; there
is no separate blocking `script_review` approval for new ensemble runs.
`script_generation` remains only as a compatibility route for legacy queue
rows and is not emitted by a new references approval.

## Owner approval

New runs default to sequential automatic production (`automatic_clear`). One authenticated start creates the run and its financial envelope together. There is no user production-budget form. Replaying a lost HTTP response returns that same authorization even after the worker advances. Existing review policies retain their behavior. An idle existing run can explicitly adopt the policy through `/production-runs/{run_id}/automatic-policy`; its append-only cloud proposal and SQL history preserve the old context, plan, paid requests, uncertain holds and human review facts. Only the context's review policy changes. Active or paused project work and live fences prevent the amendment.

Automatic look preparation records a separate machine verdict from the exact settled owner request, saved provider response, SDK receipt and draft. Semantic, renderer-capacity and unresolved-choice checks govern promotion; the approved bible changes only its approval field, and catalog promotion changes only present-asset approval and availability. Every planned scene receives an exact cloud look snapshot. Existing approved looks remain intact. A database guard requires the journaled promoted references before attaching a new automatic look; no human reviewer or decision is fabricated.

Automatic frames use the exact settled observer input and observation. Blocking differences request a bounded repair; nonblocking differences and uncertainty stay in the accepted observation for the next director. Scene openings have no additional human checkpoint under this policy. The older scene-opening policy retains its restriction. Optional review and Stop remain available.

Preparation and frame completion persist a continuation intent under their current fence. A worker advances it only after the current queue transition and actual usage finalization; the ordinary cloud sweep retries undispatched intents after a restart. Queue admission, exact source-job/context checks and immutable dispatch records prevent duplicate stage dispatch. Each stage keeps its own usage job and media grant. Automatic clip/export admission stays closed until the separate full audiovisual machine-observation and affordability contract is installed; this frame-stage implementation does not claim complete automatic video production.

`GET /api/projects/{project_id}/production-mode` reads the rollout flag without querying new tables. `/production-runs/current` reads the active owner run. `/production-runs/bootstrap` supplies the current authored revision, exact canonical medium scopes and scene IDs, and the server registry's tariff/capability revisions and missing prerequisites. Every project operation authorizes the authenticated owner.

`POST /production-runs` does **not** accept a client BudgetPlan. The server
builds `ms.spend_authorization/v1` from wallet remaining and authored scene IDs
([[ADR-013 Sequential Director production without creative budget plans]]).
Project `desired_frame_count` is Director pacing guidance, not a spend field.
The request binds the current authored revision and medium. Future
coverage/catalog/look/board IDs are assigned identities, never claims that those
outputs already exist. Run creation remains atomic in Supabase.

Visual framing permission preserves story, identities, dialogue and outcomes and authorizes no omitted chronology. A separate unchecked clip timing permission adds `target_duration_ms` only after the owner explicitly authorizes duration allocation within the numerical video caps. Server executor evidence and the exact owner consent artifact are created by the authenticated API; a browser cannot substitute them through artifact attachment.

The preparation instruction is the exact reason in that validated consent artifact. New visual, coverage, clip-planning and performance calls include it in their immutable owner context as a creative brief within the approved policies. It cannot expand story changes, spending or acceptance authority. Restoring older paid inputs preserves their original prompt bytes when no brief was included.

The displayed USD budget measures provider costs. Studio explains that the account's credit pricing determines the wallet charge, and shows the stored limits, committed costs and reservations before stage approval.

Retry uses one canonical policy (first attempt plus three retries). Reservation
counts noncanceled attempts per media target under the spend lock. Exhaustion
is explained as a retry limit, not a user allotment. Per-target spending,
replacement-lineage and worker-fence checks remain independent.

`POST /production-runs/{run_id}/stages` requires an explicit owner action, current authored revision and context version. Preparation, frames and clips use the durable queue. Frames/clips also receive the existing non-deferred media execution authorization at that exact revision. Clip approval requires all required cloud frames accepted and includes the metered clip planning/performance work needed to create its lane. It cannot render before the runtime has persisted that lane. Standard wallet solvency is checked using the remaining authorized run cap rather than legacy media leaves. Per-item billing and wallet reconciliation must be active.

## Durable inputs and human reviews

Progress Approve never opens a confirmation, budget, or recovery form. Saved-work and stage continuation go through `startFromProject` on that click. Optional look/frame inspection stays on the workspace surfaces; it is not a second accept dialog. When a review inspector is used, Studio checks owned run/review metadata every 15 seconds and on focus. The summary read does not download preview media or repeat look preflight. Changed durable state triggers a full read; unchanged signed access URLs are renewed after four minutes, before their five-minute expiry. Notes remain associated with the exact candidate hash and revision, and clip playback resumes at the previous playhead. Renewed media must load before either decision is enabled. A media error clears the inspection acknowledgment. Before sending a decision, Studio re-reads the current owned run and pending review and verifies the displayed immutable candidate and current media readiness again. These access protections do not add a production checkpoint or authorize new paid work.

Run references permit canonical source/graph, coverage, draft/final catalog, catalog sources, approved VisualBible and per-scene LookSnapshots, server executor configuration, owner authoring authorization, clip plan and clip lane. Each JSON artifact is read from Storage with exact ID/hash/role/type checks. Catalog pins bind project/story/look/catalog; the clip plan is validated against the pinned SDK schema, exact current revision and canonical coverage hash. Existing references are immutable. After frame-lane execution, only the clip plan/lane may be added.

Workers publish exact `ms.director_review/v1` candidate manifests under a live fence. A review row binds stage (`look`, `frames`, `clips`), target, candidate and revision. The owner API records a decision and reason; SQL rejects a stale revision or a conflicting replay. Models cannot mint the reviewer identity.

Look review displays the complete draft bible, locks, overrides and unresolved decisions, plus every catalog entry/variant/component and actual plate. Component names come from the exact canonical catalog-source manifest. Missing plates are explicit and receive no image approval. Approval re-reads every shown image's bytes/hash/dimensions, rechecks catalog pins and refuses an unresolved bible. The worker then publishes the approved snapshots. Frame/clip review displays the generated media and observation uncertainty; approval requires preview loading, an inspection acknowledgment and a reason. Full video/audio inspection is an explicit owner acknowledgment, not an inference from sampled observer output. The durable decision precedes a separately queued resume.

## Worker and recovery contract

Queue metadata uses `mode: ms.director` and the exact run/context identity. The worker verifies owner, current authored revision, usage job and the live Supabase fence, then invokes `python -m pipeline.directing.runtime --project-dir <disposable scratch>`. `MORPHEUSWIRE_MS_DIRECTOR_CONTEXT` carries identity only; the runtime re-reads Supabase. No old reference/video authoring or media command is selected for this job.

The typed terminal result is `ms.director_runtime_result/v1`, with run, stage, status and counts. Exit 0 requires `complete` and every required cloud acceptance; exit 75 represents `pending_review`, `awaiting_provider` or `needs_input`, backed by an actual review, submitted attempt or cloud diagnostic. These outcomes return before legacy completion/fallback logic. Accepted output projection feeds the existing Studio and export surfaces; unaccepted media cannot become final output.

Provider wait requeues the same pipeline job and preserves its original usage attribution. SIGTERM, ownership loss and watchdog recovery also keep that usage record available. A replacement claim can refresh an obsolete queue context only when Supabase contains immutable preparation additions with all old references/policy/pins preserved. Actual usage is reconciled incrementally with the wallet; media item leases are excluded from that job charge. Usage closes after the durable terminal queue transition so a failed transition cannot strand recovery.

An owner Stop first terminates the subprocess, then a live-fence SQL transaction cancels only reserved attempts with no submission job, provider ID, receipt or response. Exact unsubmitted wallet leases are refunded once and retained as canceled history. A typed `stopped_before_submission` marker allows a separately approved resume to choose a fresh deterministic attempt ID. Submitted or uncertain attempts keep their IDs, wallet reservations and original running usage attribution for recovery. After incremental reconciliation, SQL closes only usage jobs whose attempts and media invoices are all terminal; this includes recovered historical attribution. A terminal claim receipt and unchanged fence version permit completion after the queue transition releases its lease, and a newer claim prevents an older worker from finalizing.

The authenticated Stop transaction also queues a distinct `production_stop` job at phase 0, atomically with parking the original row. This handles a Stop on an already unclaimed/parked stage, which has no worker to drain it. The cleanup gets its own project fence and runs before scratch hydration, usage creation, executor/SDK validation or any provider call. It can only release proven unsubmitted reservations and reconcile existing usage; it never resumes rendering. Stage approvals wait while cleanup is queued/running. An expired original cancellation is finalized by the existing wedged-cancel repair before the cleanup can claim the project. Submitted and uncertain requests still require recovery of their original provider evidence.

## Ending and replacing a plan

The existing modal's End production plan action records an owner reason through `POST /production-runs/{run_id}/close` with the exact context version. The SQL transaction locks the same budget row as reservations and the old plan's stage grants before inspecting invoices. It refuses active project jobs or a live fence, nonterminal attempts, held budget, running attributed usage, pending/reserved media invoices and held credit invoices. On success it pauses the old budget, revokes its remaining stage grants and marks the run closed. All artifacts, reviews, receipts, costs and context remain intact. The owner can then authorize a new run with updated source/reference snapshots. Active plans reject legacy source/reference/style job dispatch, which could otherwise bypass the approved director context.

Stage grants bind the exact owner, project, authored revision, run and budget revision. Every explicit frame/clip stage approval receives a fresh grant identity, allowing a resumed canceled attempt to reserve a new wallet item without modifying its old terminal invoice. An old run's unused grant cannot authorize a new run even when the story revision is unchanged.

PostgreSQL tests exercise reserve-before-close and close-before-new-reserve ordering and preserve the old cost/history. PGlite supplies one PostgreSQL session, so these checks do not claim independent-session race coverage. New plan creation and closure require real database/browser verification before release.

See [[MS Production Approval Verification]] for test evidence and the live negative proof. Full generated-media approval and recovery still require deployment prerequisites and a separately authorized production run.
