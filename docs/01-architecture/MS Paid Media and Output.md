---
tags: [type/contract, area/media, project/morpheus-wire]
updated: 2026-09-05
---
# MS Paid Media and Output

The opt-in director run uses [[MS Frame Acceptance]], [[MS Video Renderer Profiles]]
and [[MS Paid Director]]. Supabase owns requests, provider identities, wallet
bindings, accepted slots and derived exports. Scratch files are disposable.
The older media paths remain compatible for projects without an active run.

The image profile is `replicate_nano_banana_2_lite_16x9_png_v2`. An authenticated
read of [the official model API](https://api.replicate.com/v1/models/google/nano-banana-2-lite)
on 2026-09-05 returned schema version
`8bd4298c0f1887a53a351a0b01d46c92ac8aceff14a16c743f958b291d5e5b40`.
The canonical OpenAPI bytes are retained in [[MS Nano Banana Lite Schema.json]]
with SHA-256 `832b0107a2e08bd45027d1d437d58ae34d0983ab0ff138ac3837b3180264f3cd`.
The exact request has only `prompt`, ordered `image_input`, `aspect_ratio=16:9`
and `output_format=png`. There is no resolution field: the former `1K` setting
was unsupported by this model's schema and was removed. Dimensions are measured
from the returned image. The runtime advertises `provider_default` resolution
and refuses executor evidence with a different schema hash. The named model
endpoint remains mutable; its observed schema version is evidence, not a
provider guarantee that a later named-model call uses an immutable release.

`PaidImageExecution` and `PaidVideoExecution` share
`pipeline/production/media_execution.py`. `reserve` stores the complete compiled
request and reserves its exact provider/model/operation meters against the
authorized run revision. Image meters are `output_images`; currently implemented
video profiles price `generated_ms` and the complete `input_images` count.
New dispatch requires a current budget/fence and a live post-paid per-item wallet.
The stage grant must identify the exact actor, stage, authored revision,
production run and budget revision. Both the worker and the final SQL boundary
check those pins; an old same-story grant cannot authorize a new run. A new
explicit stage approval receives a fresh grant identity after a canceled stage,
so terminal canceled wallets are never reactivated or rebound.
The immutable binding includes the original item charge, lease, attempt and
request digest. Recovery never releases and reserves that wallet again.

`execute` begins submission in SQL before transport. There is at most one POST.
The transport persists the provider identity before returning control. Later
invocations GET that same identity; a submission without a durable identity
requires reconciliation. The raw terminal response is saved before download,
and paid bytes are saved before decoding or settlement. Missing invoices,
unmeasured billable units and unverified additional fees retain the reservation
and bought evidence. No failure is assumed free and no reservation ceiling is
substituted for an actual charge. Known invoice ticks or independently observed
units at an authorized fee-inclusive tariff provide the charge basis.

The wallet settlement and the production-budget/usage settlement are separately
idempotent. The latter inserts one usage row keyed by attempt ID and links the
wallet `billing_item_id`; the worker excludes this row from a second aggregate
debit. A crash between the two transactions reuses the settled wallet and
completes the same budget/usage record. Raw responses and artifact references
remain inspectable when decoding, delivery or accounting needs attention.

`pipeline/production/recovery.py` runs before current authoring, target
preparation or expiring executor configuration is loaded. Its SQL guard checks
the owner, project, running job and current unexpired fence. It only enumerates
nonterminal attempts that already have provider IDs, using bounded pages with
a stable cursor. This path never reserves or submits. Reasoning recovery saves
the original response and settles its invoice without claiming that the result
is a valid current direction. Acceptance still validates the original typed
input, decision, evidence and current revision. Closed or revised runs can keep
their purchased results without becoming eligible for new work.

`ClipAcceptance` indexes the complete authored `morpheus.clip_lane/v1` in its
array order. Its transaction requires the exact immediately previous accepted
clip and observation, current required frame takes, and settled director,
renderer and observer attempts. The observer request must bind the exact sample
evidence manifest. Sparse samples explicitly cannot establish complete motion
or audible dialogue; current video acceptance requires an authenticated owner
review. An LLM flag cannot stand in for that decision. Replacing a source frame
invalidates dependent clips and their successors while retaining paid history.
Accepted delivered intervals, rather than returned extension-source duration,
consume the delivered-duration cap.

`pipeline/production/output.py` reads one database snapshot of the active run,
authored lane identities and current accepted pointers. It checks the complete
ordered intents, predecessor lineage and still-current frame dependencies.
Pending, rejected, superseded or stale outputs have no preview URL. Preview
reads validate immutable artifact metadata without downloading every MP4 on
each Studio poll. Exports read and hash-check the complete Storage bytes.

Studio Frames, Timeline and Output use this projection after rollout is
enabled. The image ZIP, storyboard PDF, clip ZIP and final film require every
authored slot for their lane; they never fill missing slots with older media or
silently omit them. The final-export worker also selects this path for an active
run and cannot stamp the old production state as current output. Export inputs
are materialized only inside a temporary directory. The derived export and a
manifest binding all source acceptances are persisted to cloud before return,
and the accepted snapshot is checked again during export. A changed board
requires a fresh export. Silent AAC is preserved when integrated loudness is
not finite, rather than passed through a normalization that can emit NaNs.

Current generation profiles deliver their entire returned clip. An extension
or partial delivered interval is export-ineligible until an explicit verified
trim transform is installed. This prevents repetition of the source segment.
Forced replacement of an accepted take requires a revised retake authorization;
`only` never permits paying for an unrequested prerequisite target.

## Verification and rollout

[[MS Cloud Loop Verification]] records a separate hosted isolated SQL/Storage
probe, exact source hashes and fresh-process output recovery. Its twelve checks
passed without a provider call, real debit or production migration. Synthetic
clip records and bytes are explicitly not media-quality or shared-SDK proof.

The focused Python tests use intercepted providers and a synthetic Storage/DB
adapter; they include actual PNG/PDF writers and real FFmpeg assembly, discard
export scratch and rehydrate from the cloud adapter. PGlite runs the actual SQL
migrations for budgets, lanes, wallet bindings, output and recovery guards.
These are offline checks, not hosted migration, live recovery or generated
video-quality evidence. Native authenticated UI plus matching hosted DB/API
effects and explicitly budgeted provider canaries remain separate rollout gates.

Required migrations include `20260905160000_ms_clip_acceptance.sql`,
`20260905181000_ms_media_wallet_bindings.sql`,
`20260905182000_ms_output_snapshot.sql` and
`20260905183000_ms_paid_recovery_claim.sql`, alongside run and executor-registry
migrations. Deploy them before enabling the runtime/output projection. A known
active run must keep the projection enabled to avoid exposing legacy media as
its output. Unknown Seedance schema/versions and unsupported xAI edit/extension
contracts remain explicitly ineligible; documentation is not account evidence.
