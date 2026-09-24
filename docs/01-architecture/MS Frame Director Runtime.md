# MS Frame Director Runtime

## Authority and decision contract

Story Atom remains the only story model. The worker reads chronology from the
immutable Story Atom graph and gives the Frame Director one exact chronology
context per turn. Version 2 returns either `render_frame` with a selected
chronology context, prompt, permitted reference IDs and configured image model,
or `sequence_complete`. Saved version 1 turns retain their frozen `finished`
branch. It cannot author chronology, invent references or select an
unconfigured model. Selection order follows chronology order; skipped context
does not create a synthetic omission record.

The worker persists the Director response and selected context before issuing a
renderer request. The selected decision ID is the identity for retries and the
generated-media target. A render is committed against that durable selected
moment, with the exact paid renderer input and settled attempt receipts checked
by the database transaction. Repeated turns resume from the durable snapshot;
they do not infer progress from worker files. The next turn receives prior
generated images as visual context. A stored completion decision or exhausted
frame budget closes the frame lane. Each paid input binds its prompt release,
response schema and contract version so recovery cannot reinterpret an earlier
response.

Worker progress verifies the number of generated media facts against the
selected-moment snapshot. While the lane is open, its expected count is the
authorized `production_guidance.desired_frame_count`, bounded by a legacy plan
ceiling when one exists. A fresh film run may have no legacy plan ceiling; its
first durable frame is therefore `1/2` when guidance requests two frames, not
`1/1`. Once the Director stores `finished`, the snapshot's selected count is
authoritative. A progress mismatch fails before the job reports completion,
while the already purchased frame and its receipt remain durable for retry.

The forward schema/RPC contract is in
`20260922190000_ms_frame_director_turn_state.sql`, after the selected-moment
and generated-media migrations. It adds the finish fact, an idempotent
selected-moment snapshot and append operation, and a fenced commit that binds
the decision to its exact renderer input and paid attempt. Applying this
migration to any database was outside this implementation work.

## Video decisions

Video starts only after the Frame Director has stored `finished` and every
selected moment has its exact generated-media fact. Authored clip intents retain
clip count, duration authority and creative brief. They no longer grant video
authority through their legacy required/eligible frame-slot IDs.

For each authored clip, Morpheus builds a complete labelled storyboard from the
durable selected moments. Story Atom chronology is read-only context. The Video
Director selects moment decision IDs and provider-reference roles from that
set; the worker hydrates only those exact full-resolution frame artifacts for
renderer compilation. Route capability, original duration authority and the
480p default remain enforced.

The worker persists one fenced video decision per clip before reserving its
renderer. That row binds the authored intent digest, exact input and response
references, selected moment IDs, source generated-media IDs and artifact hashes.
The renderer attempt and generated-media identity derive from that decision.
The generated-media commit rejects a clip without its matching durable video
decision. Output projection rechecks the current selected moments and video
decision snapshot before exposing a clip or export.

The selected-moment storyboard is immutable for an unchanged ordered moment
snapshot and board revision. A worker may reuse its cloud artifact during that
worker lifetime after rereading and matching the current durable snapshot; a
replacement worker rebuilds it from Supabase. This is an ephemeral performance
cache only and never a recovery authority.

Generated-media progressive events use the generated-media fact UUID as
`artifact_id`, because the Studio preview route resolves that UUID. The authored
frame/clip target stays in event metadata. A database insert trigger publishes
the event in the same transaction as the generated-media fact; websocket reads
are read-only and do not run reconciliation under a per-socket advisory lock.
Worker terminal reconciliation also emits an idempotent cost event for actual
token usage that was settled outside the live Director process. Media wallet
settlement remains a separately settled component and is never debited twice.

Model routing belongs to the Video Director. It receives project settings and
the selected visual context and should prefer Seedance for suitable animation,
3D, or shots without live-action people; it should choose xAI when live-action
people are present or Seedance is otherwise unsuitable. Project-wide style is
context, not a replacement for inspecting the actual shot. No runtime
people-detection rule is added.

Postpaid solvency is a start-minimum check followed by a positive-current-
balance check before each paid operation. It intentionally permits a single
operation to settle below zero; no subsequent paid request starts after that
settlement. The exact usage charge is idempotent, and a progressive summary of
an already settled media wallet item is informational only.

The forward schema/RPC contract is in
`20260922200000_ms_selected_moment_video_decisions.sql`. This migration has not
been applied to a database. Local contract checks and generated-media tests do
not establish live Supabase/provider behavior or browser completion.

## Verification scope

Focused local tests exercise chronology validation, selected-moment RPC
contracts, generated-media commit invariants and worker progress projection.
They do not exercise a live Supabase database, a live provider, or the browser.
See [[MS Frame Acceptance]] for historical slot-acceptance design and evidence;
that note does not describe the current frame authority.
