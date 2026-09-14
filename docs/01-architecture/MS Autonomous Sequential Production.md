---
tags: [type/contract, area/media, project/morpheus-wire]
updated: 2026-09-14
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
observation telemetry, and commits each successful frame or clip directly under
`automatic_clear`. `accepted` continues inside the worker loop; there is no
paid observer, machine verdict, or browser call between media targets. The
existing durable continuation intent dispatches video after frame completion
when the original budget includes video attempts.

Frame context retains the rolling scene storyboard, original accepted images,
observations, entity tags, remaining coverage, approved visual direction and
eligible provider operations. Clip context transports only deliberate opening,
closing or action anchors, at most one Chronicle board, and the optional exact
previous frame. Other accepted frames remain in Chronicle JSON lineage. Prior
clip continuity remains prior-clip-only, with remaining timing budget intact.
Prompts are built after examining the previous result.

Automatic-clear clip acceptance binds sampled evidence and independently
decoded duration to the exact clip bytes, original director and renderer
requests, run, revision, selected delivery interval, required accepted frames,
provider identity and settled usage. Sparse samples retain their explicit
audio and temporal limitations. The pre-submit observer and legacy full-AV
allocations remain money-safety guards for paid dispatch, then are released
atomically when direct acceptance proves those calls were not dispatched.
Historical machine-reviewed clip records retain their full-AV contract.

Observation differences and uncertainties remain durable telemetry. Artifact,
identity, and provenance validation still cannot be waived, but an observer
blocking difference is not an acceptance decision under `automatic_clear`.
Direct clip acceptance does not fabricate a machine actor or verdict; historical
machine actors retain a null `reviewer_user_id`.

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
