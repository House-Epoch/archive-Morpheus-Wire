---
tags: [type/report, project/morpheus-wire, quality, release-blockers]
updated: 2026-09-13
status: changes-required
---
# Director self-audit and release gaps

This addendum is required reading with [[Sequential Director Integration Handoff]].
It supersedes any implication that the first foundation patch or its 43 unit
tests establish a complete or production-ready application. The engineering
review includes defects in the director-authored patch itself.

Reviewed foundation: Morpheus #787 at
`d86e66ad99649113481569b344bd8bc77ac9d590`, based on #785 at
`aa801f2fe8629fe0175bcede6397af80421b16bc`.
Vendor #135 remains a separate draft dependency; no vendor pin was changed.

## Confirmed foundation defects corrected in this increment

### Q01. Reference ancestry was being treated as depicted state

The first `validate_selected_bindings` implementation counted all state IDs in
an artifact's `source_ids` toward visual-reference coverage. An image derived
from two characters' references does not necessarily depict both characters.
The old helper accepted a required Ada state when the selected variant was Ren
and Ada appeared only in source lineage. The original composite test encoded
that incorrect assumption.

The new state policy now requires a separate `depicted_states_by_artifact`
argument supplied by the trusted preparation boundary. Each selected state
variant must appear in the corresponding verified depiction binding; only that
artifact's depicted states count. Unselected artifacts and ancestry alone do
not satisfy the requirement. Composite references remain possible when their
actual depiction manifest supports them. Old no-policy requests keep their
historical behavior.

MANDATORY integration: populate this argument from authorized, immutable,
project/run-bound artifact evidence after exact media verification. Do not copy
it from a Director response, arbitrary API input, or the source-ID union. Update
the actual image/video preparation and decision callers before enabling the new
policy. They currently pass only two arguments. The new policy deliberately
fails closed without this evidence; this patch is not a complete visual
recognizer or authenticated artifact resolver.

### Q02. Progress metadata still invalidated the story prefix

After moving CATALOG, the initial v2 layout still included the whole PROJECT
object before the story. Changing PROJECT.progress/status changed the supposedly
stable story block. The v2 layout now retains the complete project metadata in
a separate block after the semantic story/look prefix. Project identity remains
in the semantic cache identity, so a different project still changes it.
Historical no-policy formatting stays unchanged.

MANDATORY integration: v2 is an unreleased foundation, not a deployed contract.
Any previously persisted experimental request must use its retained exact input;
never reconstruct paid input from the changed helper. Before activation, freeze
this layout with its prompt release. The change proves local byte stability,
not provider caching. Audit remaining mutable accepted-clip-plan/look content,
provider schema placement, tools, model routing, and TTL behavior separately.

### Q03. Incompatible simultaneous appearances passed validation

The initial appearance helper accepted two different wardrobe bases for the
same cast, event, lane, and overlapping clip interval. It now rejects overlapping
incompatible age/base/condition sets. Adjacent state changes, consistent repeated
appearances, and distinct lanes remain valid.

MANDATORY integration: this is not the graph-to-state resolver. Resolve state
triggers, age ownership, missing/competing bases, chronology placement, and
appearance completeness first. A deliberate multiple-instance/compositing case
needs explicit representation, not disabling the ambiguity check globally.

## Confirmed code/design gaps still open

### Q04. Director-authored renderer prompts conflict with the current v2 path

At #785, `pipeline/directing/decision.py::validate_image_direction` rejects
`renderer_prompt` when the Director semantics version is present.
`image_compile.py::compile_image_direction` builds a JSON renderer prompt for
those semantics releases instead of passing a Director-authored renderer prompt.
This conflicts with the approved responsibility of the Frame Director.

Acceptance: a new immutable prompt/schema/decision/compiler contract permits the
Director to author the exact complete generate/edit prompt; the actual submitted
prompt matches it. Preserve old prompt releases and saved request semantics.
Do not just remove the rejection without completing the contract and tests.

### Q05. The scene-independent runtime is not implemented by helper existence

The new policy is not selected by the real production scheduler, and existing
run bootstrap still has scene/look/CoveragePlan prerequisites. The foundation
helper does not remove them. New requests must persist their profile before any
purchase, forbid downgrade to legacy when a flag is omitted, and require the
correct source/graph/cast/reference revisions. A fake scene or padding plan is
not a solution. Prove real Studio -> API -> database -> worker -> vendor routing.

### Q06. Frame-budget and coverage checks are not production authority

The pure helper has no database transaction or lease. Two workers can each see
one remaining slot. Enforce frame-position admission and acceptance under the
existing run lock/fence; prove concurrent last-slot, stop, replay, and stale-worker
cases. Required story coverage must come from the trusted adaptation requirements,
not the same model's arbitrary declarations. Empty/shortened requirements must
not hide missing events. One still's declared dialogue IDs do not prove speech
was delivered, correctly timed, or assigned to the right voice in a video.

### Q07. Tool use and provider choice are not operational yet

The inspected image compiler has one fixed Lite profile/model. The prompt
assembler permits at most one image capability per operation in that path.
There is no complete new Director tool loop for material preparation, broad
model choice, reference inspection, and finishing in this foundation.

Acceptance: real eligible generate/edit/reuse/prepare-reference operations,
route-specific limits, total-cost comparisons, complete state references, and
no silent quality/model substitution. Material creation must stay within story
ownership and money authorization. Do not count research-only tools as installed.

### Q08. Combined opening-anchor and identity inputs need a real adapter

The inspected video catalog/compiler separates image and reference-array modes.
Current official xAI reference-to-video documentation allows `image` together
with references for `grok-imagine-video-1.5`; this does not prove the application's
account, SDK, compiler, or saved capability supports it. The older model differs.

Acceptance: a finite tested profile binds opening/ending anchor, all intended
visible cast states across the complete clip, and explicit reference aliases to
actual provider fields. Qualify storyboard-guidance behavior separately. Do not
put a collage in a first-frame field and assume a storyboard interpretation.
Official source checked: https://docs.x.ai/developers/model-capabilities/video/reference-to-video

### Q09. The stacked PR does not match the current CI trigger

`.github/workflows/ci.yml` only lists main/master/dev for pull_request targets.
#787 targets codex/pipeline-contract-alignment. Its inspected head had no returned
PR-triggered workflow runs. This trigger mismatch is separate from the earlier
Actions billing blockage. Review the final integrated SHA through an eligible
workflow or the explicitly approved equivalent evidence route. Do not report
checks as pending execution solely due to billing when the event is filtered out.
This increment does not modify CI or repository protections.

### Q10. Dependency audit findings do not currently block CI

The Python dependency-audit step uses `continue-on-error: true`. Therefore a
green overall workflow is not proof that the dependency scan is clean. No new
vulnerability count is asserted here. Resolve actual findings or document
explicit reviewed exceptions before release. Other security and authentication
acceptance remain independent of that scan.

### Q11. Broader prompt and documentation drift remains

The previous vendor fix corrected one philosophy statement, not every document,
agent emit, generated mandate, or fixture. Historical runner comments and schema
documentation still describe old continuation/fan-out behavior. Inventory the
actual enabled agents and assembled prompts. Test complete-call examples against
the real parser and installed runtime. Old comments alone do not establish live
behavior, and deleting the literal word has_more from audit history is not a fix.

## Required product and operational proofs not established

The items below are release requirements or unresolved risks, not assertions
that every feature is absent or that an exploit has been reproduced.

### Q12. End-to-end visual and narrative quality

Define an acceptance rubric and representative strict/creative fixtures for
story progression within budget, retained endings/payoffs/reveals, intentional
camera and composition, correct age/state/props, continuity, lighting/style,
and recognizable subjects. Metadata correctness is not image correctness.
Retakes must correct a specific issue, not fund an unlimited aesthetic loop.
An observer must not silently gain authority to rewrite story canon.

### Q13. Dialogue, audio, and time

Prove speaker identity and age-appropriate voice, audible words, timing and lip
sync where required, off-screen speech, entrances, silence, music/SFX behavior,
and continuity across clips. Explicitly distinguish chronological story time,
presentation order, clip time, and model output time. Shot duration and frame
budget cannot mechanically guarantee dialogue coverage. Listen to actual output;
a text manifest or transcript alone is not the entire quality test.

### Q14. Finishing, geometry, and final delivery

480p-to-1080p is a qualified cost preference, not a universal quality guarantee.
Verify actual raster/display aspect, codec alignment, permitted crop/pad policy,
audio duration, FPS and frame count, dropped/black/duplicated frames, seekability,
playback, and authenticated download. Preserve originals and finishing lineage.
Resume failed upscale or assembly without repurchasing generation. Do not
upscale failed takes indiscriminately. Prove large exports without unbounded
worker/browser memory use and with expired-link refresh.

### Q15. Progressive UI consistency and accessibility

The earlier inspection found same-project snapshot replacement without a durable
revision comparison at the central hydration boundary. No frontend fix is in
this foundation. Implement revision-safe snapshot/delta handling across polling,
sockets, chat, and reconnect; reject stale updates, preserve selection/scroll,
and distinguish omission from deletion. Prove two-client behavior, mobile,
keyboard navigation, focus, reduced motion, readable status/error/recovery copy,
and that useful completed work remains browsable while later work proceeds.
No browser click should be required between autonomous production steps.

### Q16. Editing and downstream invalidation

Changing source, cast age/state, a reference, frame, or clip during an active run
requires explicit immutable revisions. Fence late results from obsolete work,
retain paid history, invalidate only the affected descendants, and avoid new
semantic purchases for mechanical changes. Chat must not claim an edit happened
without a verified applied revision and a correct reflected project view.

### Q17. Security, uploads, and tenant isolation

Prove two-account API/database/storage isolation, JWT expiration/refresh, RLS,
privileged-RPC access, private asset delivery, signed URL expiry and redaction,
and sanitized error/log output. Earlier source includes bearer-in-media-URL
handling; token removal from local storage does not prove full URL safety.
Treat uploaded prose, documents, images, and their metadata as untrusted data.
Test prompt injection against tool selection, spending, filesystem/network
access, and secret exfiltration. Restrict remote fetches, redirects, file types,
archive expansion, file sizes, and decompression/resource use. This audit does
not establish a successful exploit or a security clean bill of health.

### Q18. Work admission, scaling, and total cost

Define and test maximum supported source/graph size, output tokens including
reasoning allowance, image counts/bytes, concurrent jobs, provider rate limits,
queue fairness, and cancellation responsiveness. Large context windows are not
unlimited output or a reliability proof. Model/cache availability and input
limits must be measured for the selected route. Cost accounting includes
reasoning, references, mandatory observations, retries, video, finishing, and
storage/egress, not only the advertised video generation rate. Enforce money and
frame-position limits independently.

### Q19. Durable recovery and data lifecycle

Run cloud-only restore after discarding worker scratch at submission, raw
response persistence, artifact upload, graph publication, selected-take
acceptance, and export. Reconcile ambiguous provider outcomes without duplicate
purchase; handle late receipts and cancellation without inventing refunds.
Test backup restore and compatibility with additive migrations. Define retention,
project deletion, orphan cleanup, and private source/media handling while
preserving required accounting evidence. A cleanup job must not delete an
in-flight artifact or the only retained paid response.

### Q20. Observability, alerts, and operator actions

The SQL script is a read-only snapshot, not a new telemetry pipeline, alerting
system, SLO dashboard, or continuous reviewer. Verify existing instrumentation
before adding more. Trace project/run/agent/wave/attempt/prompt/context/provider/
artifact/publication/finishing identities and actual cached tokens. Use distinct
states for waiting, rendering, retrying, blocked, canceled, and complete.
Provide stalled-run, reconciliation, budget, and failed-export alerting with
rate limits and privacy controls. Prove that an operator can locate one failure
through Railway and Supabase without guessing or reading another tenant's data.

### Q21. Scope and release criteria

This film-oriented sequential policy must not silently replace comic or mixed
project behavior, nor StoryAtom's other consumers. Declare and test supported
source types and output scopes. A before-scenes handoff with a 16:9 policy is
not proof of a comic/page pipeline. The evidence reviewed contains no explicit
agreed release date, numeric launch concurrency, supported long-form maximum,
or numeric quality/performance acceptance thresholds. Record them before making
a release commitment; do not invent dates or claim unknown thresholds passed.

### Q22. Validation independence and release provenance

The director authored the initial patch and its first tests; that allowed the
composite-reference misconception to exist in both. Require independent reviewer
and adversarial integration cases. Full supported Python 3.12, installed vendor,
actual PostgreSQL concurrency, frontend, browser, and bounded provider proofs
remain outstanding. CI uses Node 22 for frontend and Node 24 for its SQL job;
follow the actual locked environment rather than one generic Node assumption.

Reconcile reviewed consumer/vendor/prompt/migration/executor identities with
web and worker deployments. Preserve the exact-head/base director gate in #786.
Main merge, production migration, deployment, and paid canary are separate
operations. No new staging requirement, protection bypass, or background
monitoring is authorized by this audit.

## Executed self-audit evidence

The attached prior verification bundle was extracted and its 43 original
selected-module tests were rerun: 43 passed. The six original code/test blobs
were retained as a baseline, and exact remote file identities were consulted.

Seventeen new adversarial tests were run against the old foundation: 6 assertion
failures and 6 errors, exit 1. The errors are the old function not accepting the
new evidence argument, not six additional independent defects. The source-lineage,
progress-prefix, and overlapping-appearance problems also reproduced directly
using the old API. These are local helper findings, not live incidents.

After correcting the three modules and updating the affected tests: 60 tests
passed, zero failures/skips, on Linux/Python 3.13.5. Byte compilation passed.
No installed full repository, PostgreSQL, browser, provider, or production test
is represented by those counts. StoryAtom's earlier eight isolated tests are
not added to 60 as if they were one end-to-end suite.

Run the selected suite in a complete checkout:

```sh
python -m unittest discover -s tests -p 'test_sequential_direction_contract.py' -v
python -m unittest discover -s tests -p 'test_director_cache_layout_v2.py' -v
python -m unittest discover -s tests -p 'test_state_reference_closure.py' -v
python -m unittest discover -s tests -p 'test_director_foundation_self_audit.py' -v
```

The corresponding before/after logs and Git blob/SHA-256 manifest accompany the
self-audit download. Uploaded source/test blobs match the locally tested files.
This addendum records all findings recognized in this pass; it is not an
exhaustive-file or no-further-defects guarantee.

## Updated integration instruction

Read this report before continuing the older handoff. Implement Q04-Q22 as
applicable to the declared release scope; do not treat Q01-Q03's pure-helper
corrections as completed production wiring. Derive the new depiction argument
from verified media, freeze the new layout, and test actual prompt pass-through.
Return a requirement matrix identifying implemented, wired, tested, observed,
missing, and explicitly out-of-scope items with evidence for each. Do not
self-approve the director's work or advance production on a passing unit count.

Disposition: CHANGES_REQUIRED / RELEASE HOLD. No protected-main merge,
production mutation, paid generation, or deployment occurred in this pass.
