# MS Frame Acceptance

> [!warning] Historical contract
> This note documents the retired slot-based acceptance runtime and historical
> evidence. Current frame decisions and generated outputs use durable Morpheus
> selected moments; see [[MS Frame Director Runtime]]. Do not use the old slot
> APIs as the current frame execution contract.

Every logical frame requires direction, durable output, observation and a
durable slot commit. Generate, edit and reuse all occupy an authored slot. A
dependent frame cannot become accepted before the preceding slot; its director
input must include that exact accepted image and observation. Reuse needs fresh
direction and observation for its current intent but issues no image request.

`pipeline/production/board.py` implements the acceptance boundary.
`20260905140000_ms_frame_acceptance.sql` supplies its transactions, after the
production-budget migration. These migrations are on the feature branch and
have **not** been applied to the application's public production schema.

## Authority and transactions

The initial lane indexes one immutable Story Atom CoveragePlan from Storage,
retaining its array order and exact FrameIntent hashes. It cannot add, reorder
or replace coverage. Incomplete coverage and duplicate slots are refused; the
database enforces the run's frame cap. The trusted coverage owner must establish
authorship, coverage completeness and reference approval before registering it.
This index is execution state, not a second authored story model.

The acceptance service rehydrates the exact director input, checks the supplied
output through the pinned SDK, and verifies the actual cloud bytes. It checks
intent/revision identity, locked fields, actual attached reference IDs and roles,
the immediate accepted predecessor and its exact observation. It decodes the
produced clean frame, validates its observation, and refuses wrong-image,
wrong-intent or wrong-context evidence. The initial observer integration uses
the same pinned frame ContextManifest ID as direction, with the produced image
added to the observer input; the observer adapter remains to be implemented.

The SQL commit locks the existing production-budget row before the existing
execution fence. It checks the current full revision stamp, frame order, exact
predecessor, live job lease, tenant ownership, cloud asset identities and settled
director/image/observer attempts. Target IDs are `frame_id:director`, `frame_id`
and `frame_id:observer`. Their delivered artifact pointers bind the corresponding
cloud envelope/image/observation. A reuse take requires no image attempt and must
name an unchanged image in an earlier currently accepted slot.

Accepted takes form append-only history. The same transaction attaches the
accepted take, advances only `board_revision` in the run's full revision stamp,
clears later accepted pointers, records invalidated frame IDs and emits an outbox
event. Paid artifacts, receipts, settled charges and historical boards remain.
The budget submission CAS then refuses old unsubmitted reservations. Submitted
requests retain their original settlement/recovery path.

Replaying the same acceptance ID with identical evidence returns its historical
acceptance plus the **current** run revision. It never restores an old board or
emits another event. Changed evidence under an existing ID fails. A read-only
snapshot is one stable database statement: ordered slots, current accepted
records, revision stamp and first unaccepted frame. It does not mutate or launch
work. Browser roles cannot read/write these tables or call the service RPCs.

## Review and delivered artifacts

The initial lane freezes an explicit policy: `human_every_frame`,
`automatic_clear_after_scene_opening`, or `automatic_clear`. Under
`automatic_clear`, a successful paid frame take is committed and becomes the
current continuity authority immediately. Observation is retained for telemetry
and subsequent direction, but it does not require a machine verdict and its
differences do not block sequential frame production. The legacy policy retains
its scene-opening and clear-observation rules. Human mode remains an
authenticated owner's action.

Human mode is an authenticated owner's action at the future review endpoint,
never a field chosen by an LLM. The API integration must preserve that distinction.
Refusing acceptance retains the paid take as delivered and never changes its
billing outcome. The future scheduler must surface `awaiting_observation` or
`needs_input` review status instead of leaving the job generating indefinitely,
consistent with the Reliability Contract. It must not retry automatically merely
because an allowance remains.

## Proof and remaining integration

The actual migration suite passes 21 SQL cases (14 budget, 7 board). Cases cover
ordered dependencies, replay, accepted-take replacement, preserved payment
history, stale decisions, reuse accounting, human opening gates, foreign owners,
expired/wrong fences, missing settlement, annotated images and browser denial.
The focused SDK/media/acceptance suite passes 39 tests. These are structural and
transport tests, not model-quality evaluation.

All five hosted proof assertions passed using real Supabase Storage and an
isolated Postgres schema. A fresh Python process received only cloud identities,
restored all evidence and replayed the accepted first frame. Three synthetic
frames advanced with exact prior images and observations. Independent backend
sessions raced a first-frame replacement: one committed, the other failed its
revision CAS. Both dependent pointers were invalidated; four acceptances and all
12 synthetic delivered attempts remained. The owned test schema was removed;
the isolated project's immutable cloud artifacts were retained.

See [MS Frame Acceptance Evidence.json](../05-reports/MS%20Frame%20Acceptance%20Evidence.json)
for project/run IDs, backend PIDs, migration hashes and explicit limitations.
Run `scripts/ms_frame_acceptance_probe.py` with privately configured Supabase,
test-account and hosted database settings to reproduce it. It calls no provider
and represents no actual monetary charge or human/LLM quality approval.

Still open: canonical context/catalog/look producers, real budgeted director and
observer adapters, canonical render recipe/provider integration, worker scheduling
at every frame, pending-review UI, adaptive coverage revision, and full browser/
media-quality proof. The boundary alone does not enforce when the worker creates
a decision or submits an image request; the scheduler must use the snapshot and
the budget's current-revision/fence check. No complete adaptive loop or production
deployment is claimed. Main merges remain gated on the complete release proof.
