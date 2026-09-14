---
tags: [type/contract, area/media, project/morpheus-wire]
updated: 2026-09-06
---
# MS Autonomous Sequential Production

New Studio production uses `automatic_clear`. The budget/start transaction
authorizes sequential work; a media acceptance records a backend decision,
never an owner's approval. Historical human policies and review reads remain.
Stale human review writes against automatic frame or clip candidates fail in
both the API and the database.

The scene-based director applies to film and trailer scopes. Comic-primary
projects use Story Atom's page-package production route; the project mode
endpoint must not send them into a director that requires authored scenes.
Existing production-run audit reads remain available for historical records.

The worker recovers existing paid identities before preparing current work.
For each unfinished target it reads the durable board, builds the director's
current context, generates one result, stores and settles it, records
observation telemetry, and commits the successful frame directly under
`automatic_clear`. `accepted` continues inside the worker loop; there is no
machine verdict, creative repair, or browser call between frame targets. The
existing durable continuation intent dispatches video after frame completion
when the original budget includes video attempts.

Frame context retains the rolling scene storyboard, original accepted images,
observations, entity tags, remaining coverage, approved visual direction and
eligible provider operations. Clip context includes accepted source frames,
the chosen storyboard, preceding clip evidence and remaining timing budget.
Prompts are built after examining the previous result.

Clip machine acceptance additionally binds a complete video/audio observation
to the exact clip bytes, original director and renderer requests, run,
revision, selected delivery interval, measured constraints, required accepted
frames, provider identity and settled usage. Sparse samples retain their
explicit limitations. Full AV observation has separate production authority
inside the existing budget; the historical operator audit retains its
separate contract and does not itself authorize acceptance. Before a new
clip is submitted, its held renderer and regular observer reservations must
leave room for the finite full AV maximum and call allowance.

Observation differences and uncertainties remain durable telemetry. Artifact,
identity, and provenance validation still cannot be waived, but an observer
blocking difference is not a frame acceptance decision under `automatic_clear`.
Clip machine acceptance retains its separate contract and is outside this
frame-lane change. Machine actors have a null `reviewer_user_id`.

After the clip lane completes, the same fenced worker assembles the current
images, storyboard, clip archive and film through the existing cloud export
implementation. All scratch is disposable. A durable assembly manifest binds
the exact accepted snapshot and each export; the worker verifies it before
declaring completion.

Studio presents read-only media, observations, execution status and spending.
Start, stop and explicit recovery remain available. Closing or hiding the
browser stops only UI polling. `run.status == ready` describes prerequisites;
the consolidated execution projection describes actual jobs and accepted slots.

## Migration and existing runs

`20260907050000_ms_autonomous_sequential_media.sql` is additive and ordered
after `20260907045000_ms_automatic_production_policy.sql`. Replaced functions
were read from the live database before editing; existing accounting bodies
are retained. The migration adds clip evidence enforcement and AV production
authority and extends the existing version-checked policy amendment to clip
lanes. It does not update any project's policy by itself.

Convert an existing run through `AutomaticPolicy.amend`, with its exact version,
prior cloud context and budget. The amendment preserves policy history and
creates one durable dispatch. It does not edit immutable request manifests,
approve an old review, release unknown holds or recreate the paid first image.
The worker evaluates the pending saved frame and its original observation.

## Evidence

See [[MS Autonomous Production Verification]] for automated checks and the
separate hosted generation/deployment evidence. Synthetic DB, Storage and
provider tests are not live visual-quality proof.
