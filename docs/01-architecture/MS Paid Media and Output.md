---
tags: [type/contract, area/media, project/morpheus-wire]
updated: 2026-09-06
---
# MS Paid Media and Output

The opt-in director run uses [[MS Frame Acceptance]], [[MS Video Renderer Profiles]]
and [[MS Paid Director]]. Supabase owns requests, provider identities, wallet
bindings, accepted slots and derived exports. Scratch files are disposable.
The older media paths remain compatible for projects without an active run.

The image profile is `replicate_nano_banana_2_lite_16x9_jpeg_v3`. An authenticated
read of [the official model API](https://api.replicate.com/v1/models/google/nano-banana-2-lite)
on 2026-09-05 returned schema version
`8bd4298c0f1887a53a351a0b01d46c92ac8aceff14a16c743f958b291d5e5b40`.
The canonical OpenAPI bytes are retained in [MS Nano Banana Lite Schema.json](../05-reports/MS%20Nano%20Banana%20Lite%20Schema.json)
with SHA-256 `832b0107a2e08bd45027d1d437d58ae34d0983ab0ff138ac3837b3180264f3cd`.
The exact request has only `prompt`, ordered `image_input`, `aspect_ratio=16:9`
and `output_format=jpg`. There is no resolution field: the former `1K` setting
was unsupported by this model's schema and was removed. Dimensions are measured
from the returned image. The runtime advertises `provider_default` resolution
and refuses executor evidence with a different schema hash. The named model
endpoint remains mutable; its observed schema version is evidence, not a
provider guarantee that a later named-model call uses an immutable release.

The first real wallet canary requested PNG but returned decodable JPEG. Its
$0.034 charge was settled once, and its format failure remains durable history;
that PNG profile did not pass its canary. Existing immutable PNG v2 requests
remain valid for GET recovery and settlement, but new reservations and POSTs
must use JPEG v3. The separate JPEG generation and image-edit canaries both
returned the requested format and settled $0.034 each against the real wallet.
Those transport fixtures are not story or visual-quality acceptance.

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
and paid bytes are saved as neutral `application/octet-stream` before decoding
or settlement. A separate immutable artifact records the actual decoded MIME
type. A different valid format still settles its measured cost, while a durable
contract diagnostic prevents an unqualified delivered result or canary pass.
Replaying a completed attempt retains the same warning. Missing invoices,
unmeasured billable units and unverified additional fees retain the reservation
and bought evidence. No failure is assumed free and no reservation ceiling is
substituted for an actual charge. Known invoice ticks or independently observed
units at an authorized fee-inclusive tariff provide the charge basis.

The real xAI opening and reference canaries returned a 24fps motion stream
with an embedded cover thumbnail. Decoding excludes only `attached_pic`
streams and still rejects multiple motion tracks. Their API requests and
provider duration fields were 4000ms; decoded duration was 4042ms. Their exact
provider invoice ticks settled $0.33 and $0.34. The original run retains its
duration discrepancy. Future xAI compiled requests declare
`xai_24fps_full_output_v1`, reserving up to 42ms above the unchanged API target
and delivering the entire measured output. This is a finite observed allowance,
not a guarantee of all future provider frame rates. Longer or shorter output
retains its cost and a contract warning; it is not trimmed or accepted silently.
Immutable older compiled requests retain their original exact timing contract.

The separate complete-context Grok 4.6 canary returned an SDK-valid image
direction and settled its $0.069698 provider invoice against the real wallet.
The three Seedance canaries returned a sensitive-input/output rejection and no
video. Their receipts and $1.2336 aggregate cost holds remain for billing
reconciliation, and those profiles have no successful transport attestation.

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
clip and observation, current required frame takes, and settled director and
renderer attempts. Under `automatic_clear`, the exact sampled evidence and
measured delivery interval commit directly without a paid observer attempt or
machine verdict; the record explicitly retains that full motion and audio were
not inspected. Historical machine and owner-review records retain their stricter
provenance contracts. Replacing a source frame
invalidates dependent clips and their successors while retaining paid history.
Accepted delivered intervals, rather than returned extension-source duration,
consume the delivered-duration cap.

`pipeline/production/output.py` reads one database snapshot of the active run,
authored lane identities and current accepted pointers. It checks the complete
ordered intents, predecessor lineage and still-current frame dependencies.
Pending, rejected, superseded or stale outputs have no preview URL. Preview
reads validate immutable artifact metadata without downloading every MP4 on
each Studio poll. Exports read and hash-check the complete Storage bytes.
Generated clips carry the measured media properties and complete delivery
interval alongside the immutable video sample manifest. Earlier generated-media
facts that stored only `timing` and `video_samples_reference` remain readable:
the output projection recovers their measurement from that exact cloud manifest,
checks its source clip identity and duration, and never substitutes the requested
duration. Once every generated slot and provider attempt is durably complete, a
failed assembly may resume from the same output projection without submitting
another media request.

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

MS final-film assembly uses `ms.native_source_export/v1`: its canvas is the
largest accepted source width and height, with no source downsampling or crop.
A 1920×1088 accepted clip stays 1920×1088, rather than being reduced to the
legacy 1280×720 delivery. Smaller clips fit the canvas with their aspect ratio
preserved and padding recorded; upsampling does not create new source detail.
The exporter compares the existing accepted measurements, then derives extra
24fps motion-frame and audio/track timing evidence from the same hash-verified
bytes. This export-only evidence never changes the accepted record or sample
manifest. Attached cover thumbnails are excluded from motion tracks.
When accepted audio outlasts picture, the exporter explicitly holds the final
picture to carry the entire accepted interval, adding at most one frame of
quantization beyond that interval. The added frames and source timings are
recorded as a hold transform; audio is never silently trimmed to picture.
Policy, encoder settings, source acceptances and per-clip transforms are bound
into the cache signature and durable cloud export manifest, so an older 720p
export cannot satisfy this policy. Legacy export defaults remain unchanged.
This is a native-resolution H264 CRF18/AAC delivery, not a lossless master; the
clip ZIP retains the original bytes. Real FFmpeg tests cover mixed 720/1088
sources, one-pixel detail, ordered audio/picture, 97-frame delivery, audio-tail
holds, the real acceptance decoder shape, and cloud
rehydration. Those synthetic tests do not claim live accepted-film quality.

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
its output. Seedance profiles without successful transport evidence and
unsupported xAI edit/extension contracts remain explicitly ineligible;
documentation is not account evidence. [[MS Executor Renewal]] records the
actual installed release, cloud canary proofs, expiry and renewal procedure.

`20260905190000_ms_media_contract_acceptance.sql` is also required before new
frame or clip acceptance. The paid executor verifies the immutable decoded
media diagnostic and records its exact attempt, request, output and warnings
before settlement. Acceptance transactions require this proof and reject any
contract warning, including a requested PNG delivered as JPEG. An owner's
general review reason does not waive the provider contract. Reuse inherits the
original paid artifact's proof. Completed requests created before this check
may register their existing diagnostic through recovery; this performs no new
provider submission or debit. Missing proof fails closed. Visual uncertainties
remain in the observation and machine verdict; compatible nonblocking differences
inform later prompts under `automatic_clear`. Historical review policies remain readable.


## Original usage attribution and cold output recovery

The first live frame on the context-32 release exposed a split settlement:
the provider JPEG and exact decoded contract were stored in Supabase and the
media wallet settled once, but the renderer subprocess had not activated the
worker's usage context. The wallet and attempt therefore lacked the original
usage-job reference required by the budget settlement. The paid image remains
unaccepted; generating it and settling its invoice do not establish visual quality.

The repair activates the validated current usage context only around new claimed
execution. Recovery stays outside that scope. Additive migration
`20260907040000_ms_media_usage_attribution.sql` supplies an audited, null-only
repair for a settled wallet: original pipeline job, original usage job, provider
identity, request digest, indexed output, saved response and contract diagnostic
must agree under a current owned recovery fence. The journal retains complete
before rows. This operation changes neither the invoice nor wallet credits or
budget totals; the existing idempotent settlement then records the original
usage and settles the held budget. A new provider submission requires its usage
binding before the irreversible submission marker.

A fresh worker restores the typed output and original bytes from Storage,
verifies both exact references and hashes, and reproduces the decoded contract
before settlement. A valid archive needs no provider GET, POST or delivery URL
fetch. Corrupt or conflicting archive evidence fails closed. Structured SQLSTATE
`55P03` and `40001` during saved-result settlement return a bounded same-receipt
retry; other database failures retain the operator reconciliation path. Only
validated five-character ASCII database codes cross that diagnostic boundary.

The focused tests discard executor/scratch state, restore cloud bytes, forbid
all provider methods, and assert one wallet charge and one budget settlement.
Actual-migration tests cover the original attribution, replay, ownership and
fence rejection and hosted-default privilege restrictions. These are repair
implementation checks; deployment, native Resume and actual observer/owner
acceptance are separate live gates recorded in [[MS Production Workflow Proof]].


Before deployment, the exact migration also passed a public-schema DDL rollback:
the original live usage linkage matched, the new journal and RPC privileges were
restricted, the old settlement and claim definitions remained unchanged, and
all 14 tracked production and financial digests matched after rollback. This
check made no business RPC, provider call or Storage write. Central evidence is
`20260906-media-usage-hosted-rollback.json`; implementation evidence is
`20260906-ms-media-usage-repair.log` (76 Python checks) and
`20260906-media-attribution-postgres.log` (24 PostgreSQL checks).

An actual Resume reused the pipeline-job UUID and replaced its payload usage ID.
Additive `20260907041000_ms_original_media_usage_lineage.sql` is therefore also
required: attribution resolves the original usage from its recorded execution
lifetime, not the current queue payload. The owner, project, pipeline-job ID,
`pipeline_run` type and frame/video stage must match. Exactly one execution may
intersect the closed interval from reservation to the exact indexed response
archive, and that execution must cover the whole interval. Missing timestamps,
overlap, a foreign response index or a request crossing executions fail closed.
The response's hash, URI, production namespace and observation role are checked.
New journal entries retain the original usage snapshot; existing entries remain
unchanged. Provider submission, settlement and claim functions retain their
existing definitions and permissions.

The historical regression uses three usage lifetimes on one queue job and its
newest payload, then restores the saved cloud output without provider methods.
It attributes only the original lifetime, preserves the one existing wallet
charge, and settles the held budget once. Focused backend and PostgreSQL evidence
is recorded in `20260906-ms-original-usage-lineage.log` and
`20260906-media-usage-lineage-postgres.log`. The separate hosted read/DDL rollback
proof is `20260906-usage-lineage-hosted-rollback.json`; deployment and native
recovery remain separate from these implementation checks.

New media must not need that historical reconstruction. Additive
`20260907042000_ms_media_creation_usage.sql` binds the original usage ID in the
same transaction that creates each new image/video attempt and its budget hold.
The owned running job, exact stage and current fence authorize a service-only
reservation RPC. Its immutable creation record keeps the original job/fence and
usage snapshot; the attempt receives its usage ID before it becomes visible.
Generic reservation and direct INSERT cannot create unbound media, and neither
the attempt nor its wallet may change that usage ID later. Existing agent and
historical media paths remain distinct.

After a restart or same-job retry, a wallet not yet created uses the attempt's
saved original usage, even when the current execution has another usage ID.
The current claim still controls submission. Creation does not populate the
existing submission job/fence fields: their null state remains the installed
owner-Stop proof that no POST began. A Stop may release a proven unsubmitted
reservation; submitted or uncertain attempts preserve their original liability.
Transient SQL lock/serialization conflicts return a bounded same-identity wait
before renderer execution. Install042000 before deploying this caller; older
callers fail closed when trying to create unbound media after the migration.

Creation-specific tests exercise actual PostgreSQL reservation, Stop,
attribution and settlement functions, plus fresh executor restoration through
Storage and the real item-reservation adapter. They verify original usage across
same-job retries and opaque provider uncertainty. The broader interruption chain
through observation and accepted next-context construction is a separate test
surface; these checks do not claim new live frames or owner acceptance.

Transient reservation SQLSTATE `55P03`/`40001` now produces a distinct `awaiting_reservation` worker outcome. The cloud diagnostic binds the attempted identity, saved request, run, revision and original current fence. The worker verifies that the attempt is absent or still unsubmitted and unpaid, then requeues the same job after 60 seconds. Submitted, paid, changed or stale claims cannot use this path; no provider request is implied by a reservation wait.

## Generated previews and accepted output

The active workspace also displays completed, delivered image/video attempts
for the exact current run and board revision before acceptance. A reused image
is resolved from its immutable review candidate instead. These previews carry
separate artifact/attempt/review identity and an explicit generated, awaiting
review, repair-requested or approval-recorded status. A newer repair replaces
the old preview; stale revisions and other runs cannot fill current slots.
Desktop and mobile display the original cloud preview with its status. The
workspace's existing refresh cadence renews five-minute signed preview URLs.

Preview visibility grants no acceptance: accepted artifact pointers, ordered
continuity, complete-lane export checks and export fingerprints remain separate.
Studio disables production image exports until the full frame lane is accepted.
Candidate reads fetch bounded immutable metadata/manifests, not image/video
payloads or graph state on the workspace request path. Exports never consult
candidate previews.

The focused cloud/export suite passes 34 checks, and Studio's TypeScript/Vite
build passes. A read-only production projection recovered the existing first
JPEG identity and checksum into the grid payload with zero acceptances and no
provider calls or state writes (`20260906-172225_generated-preview-readonly.json`).
Deployment and native browser proof are separate from this read-only evidence.
