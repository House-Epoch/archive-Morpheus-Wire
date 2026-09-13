---
tags: [type/handoff, project/morpheus-wire, sequential-director, integration]
updated: 2026-09-13
status: implementation-required
---
# Sequential Director Integration Handoff

You are the implementation and integration engineer for Morpheus Wire and its
StoryAtom dependency. Execute this handoff systematically. Preserve the owner's
product intent, prove behavior, and return an exact-revision report to the lead
engineering reviewer. This assignment is not a claim that the current patch set
already implements the complete product.

## Authority and operating boundaries

Read repository instructions, the current PR discussions, and Morpheus issue
#786 before acting. Use a new integration branch or owned worktree. You may
combine branches there, implement the missing wiring below, run isolated tests,
and open scoped PRs. Do not overwrite another agent's branch.

Do not merge into protected main, enable auto-merge, weaken protections, apply
production migrations, deploy, or purchase generations without the separate
exact-operation director clearance required by #786. Integrating code on an
owned non-production branch is not a production merge. Silence and passing tests
are not release approval. New commits or changed bases invalidate older approval.
No new staging environment is required; the recorded operational scope remains
production-only. Local/disposable test environments are appropriate. Keep real
provider and production credentials out of offline tests.

The owner approved the product direction below. Older statements that the frame
target is only advisory, or that new Morpheus runs need vendor scenes and a
preauthored coverage plan, must not override it. Apply this change through a new
saved contract; never reinterpret historical paid requests.

## Product intent that must survive implementation

StoryAtom does one pass through the global semantic waves ending at 3.5, before
Wave 4 scene construction. Each enabled semantic agent produces one complete
output from the complete relevant upstream context. No `has_more`, semantic
pagination, hidden continuation, automatic truncation, or scene fan-out for this
Morpheus profile. Streaming one response is permitted. An incomplete response is
preserved as failed execution evidence, not accepted as finished authorship.
Other StoryAtom consumers retain their later scene/frame/video pipelines.

Preserve symbolic source coordinates, immutable grid/source identity, canonical
IDs, original dialogue, provenance, and complete semantic context. Role and
thinking prompts guide reasoning; the emit is the representation contract.
Code may validate explicit structure and perform declared exact derivations,
but must not invent, clamp, paraphrase, or silently repair semantic content.

The Frame Director owns the whole visual adaptation within the initialization
frame budget. It chooses the next cinematic instant, camera, composition,
blocking, and exact provider prompt; retrieves or prepares reference materials;
generates/edits/reuses one still; examines the actual result; and adapts the
remaining work. A reference image, rejected take, inspection, or upscale is not
a new cinematic frame position. No fixed scene quotas, extra budget form, or
mandatory per-frame human review is introduced. One normal generation per
intent, with separately bounded exceptional corrections, remains the aim.

Featured cast resolves through cast -> age -> one wardrobe base state plus
applicable condition overlays, at the correct chronology event, lane, and
within-event instant. Include every intended visible character anywhere in a
video clip, including later off-screen entrants. Voice-only speakers retain
speaker/voice identity without forcing visual appearance. Extras/crowds keep
their separate contracts. A generic cast portrait cannot silently substitute
for a required state reference.

Directors choose among genuinely eligible tools using quality and total cost.
Opening frame, storyboard guidance, identity/state references, final anchor, and
previous-clip evidence are distinct roles. All cinematic frames and delivered
video are 16:9. Prefer qualified 480p generation plus selected-take 1080p upscale
when total cost and quality justify it. Never upscale every rejected take or
regenerate a good clip solely because finishing failed.

## Starting revisions and PR disposition

Re-fetch these references before integration; the values below identify the
reviewed snapshot, not a claim that branches cannot move.

| Item | Reviewed identity | Integration direction |
| --- | --- | --- |
| Morpheus main | `5cf1f70c5621ca9eed765035de5f22b6abc4340e` | Preserve protected-main history and applied compatible migrations. |
| Morpheus #785 | `aa801f2fe8629fe0175bcede6397af80421b16bc`, branch `codex/pipeline-contract-alignment` | Recovery/contract integration base. Retain useful tested fixes; it is not new-direction completion. |
| New Morpheus foundation branch | `director/sequential-contract-foundation-20260913`, implementation commit `df8d907765d5084098f7bbf1e99d161c1f0880a5` | Stacked on #785. Integrate its actual code and tests once, not as a competing release. Later commits add handoff/evidence. |
| StoryAtom main | `d050322f5b1fcf96f141b0a1b4e1cd1e837e0251` | Baseline vendor identity. |
| StoryAtom #134 | `76e52ba99bccf2b75fdc7e36dbc86c7ea93b2c9d` | Review single-summary composition independently; freeze policy before new requests and retain raw responses. |
| StoryAtom #135 | `a858b9baf11da2058c42bddf554f98d6e41b1a15` | Body-registry visibility fix and complete-call guidance. Test full installed vendor; combine with #134 only after review. |
| Morpheus #783 | Viewer literal-output work | Already absorbed into #785; verify ancestry/diff, do not integrate or purchase twice. |
| Morpheus #760 | Earlier cinematic Director prompt change | Port useful visual reasoning to a NEW immutable release; do not blindly restore its scene/beat prerequisites or conflicting release defaults. |
| Morpheus #762 | Export authentication and Project projection | Rebase/select useful fixes; test actual authenticated export and event identity. Its older staging assumptions do not control this assignment. |
| Morpheus #692 / #708 | AV/audit and observation admission | Compare SQL and runtime with installed/main implementations. Never apply duplicated historical migrations merely because a PR remains open. |
| Morpheus #780 / #784 | Reports | Preserve historical evidence as dated evidence, not current proof or runtime code. |

Before choosing merge order, produce a dependency/overlap table with exact heads,
bases, files, migrations, prompt releases, and decisions to keep/port/defer.
Inspect code and tests rather than trusting PR descriptions. Combine into one
candidate branch; maintain separate vendor and consumer histories and an exact
vendor pin. Recompute conflicts after every base change.

## What is already implemented in the foundation

`pipeline/directing/sequential_contract.py` contains pure, versioned policy and
validation functions: semantic-only wave selection, frame-position budgeting,
declared story coverage, clip-wide resolved appearance validation, and required
state-reference coverage. They do not dispatch, persist, infer state triggers,
authorize money, or provide concurrency control.

`director_cache.py` adds opt-in `CALL.context_layout =
ms.director_context_layout/v2`. The full media catalog moves after the stable
story/look prefix. No data is dropped. Absent selection retains the historical
three-block transport. Unknown versions fail rather than guess.

`reference_bindings.py` rejects duplicate hydrated artifact identities before a
dictionary can hide them. The opt-in `CALL.reference_policy =
ms.state_reference_closure/v1` checks that selected state-role references cover
`CALL.required_state_ids`, using exact scheduler-issued artifact/source bindings.
A catalog entry that was not selected cannot satisfy that requirement. This does
not prove what pixels show; original artifact verification remains mandatory.

None of those opt-ins is automatically activated for existing runs. The new
scene-free Studio-to-worker path, database frame-budget enforcement, new prompt
release, graph-to-appearance resolver, provider expansion, finishing, and UI
revision publication are still implementation work. Do not report them complete
because a pure helper exists.

## Ordered implementation and acceptance

### 1. Prove the baseline and dependency fixes

Use complete checkouts with their locked dependencies. Follow existing repo
setup/AGENTS instructions. Verify production-supported Python 3.12 and Node 22;
record exact package versions, platform, FFmpeg, vendor commit, and clean diff.
Run baseline and candidate suites separately. Keep failures classified as
introduced, pre-existing, environment-blocked, or unexecuted. Do not suppress
failures or turn unavailable CI into a pass.

Run the new Morpheus tests through the full installed repository:

```sh
python -m unittest discover -s tests -p 'test_sequential_direction_contract.py' -v
python -m unittest discover -s tests -p 'test_director_cache_layout_v2.py' -v
python -m unittest discover -s tests -p 'test_state_reference_closure.py' -v
```

In the full StoryAtom checkout, run:

```sh
python -m unittest tests.test_body_registry_visibility tests.test_prefix_stability tests.test_emit_syntax
```

Add a real SQLite Store and actual runner/context fixture proving xtr_/crd_
visibility in Dialogue, Choreography, Chrono, and Presence, and same-wave
isolation. Exercise the actual single-summary subprocess API if #134 is selected.
Run broader existing backend, frontend, SQL, browser, prompt/package, and vendor
suites using the commands defined by the candidate repository. These short
commands do not replace those suites.

### 2. Wire the semantic-only profile end to end

Persist the chosen source revision, creative freedom, expansion decision,
semantic-only profile, and output contract at intake. Derive expected calls from
the installed vendor roster and test conformance to `authoring_waves`; do not let
the consumer's wave list drift from the vendor. Strict skips authored dialogue
and expansion as specified. Count actual dispatches in the runner fixture.

Stop after completed Wave 3.5 and publish a complete semantic handoff. New
Morpheus production must not require `scene_`, `beat_`, vendor frames/videos,
scene-indexed looks, or a fixed preauthored CoveragePlan. Find and replace these
prerequisites in run bootstrap, context assembly, spend adaptation, schemas,
UI actions, and completion checks for the NEW profile only. Never satisfy them
with fake scenes or padding. Preserve old saved-run readers.

Test source/grid hashes, exact ID resolution, dialogue extents, graph closure,
complete-call response handling, and cold restoration. Keep source, semantic,
reference-catalog, and production revisions distinct. Regenerating a thumbnail
or publishing a new media artifact must not repurchase a semantic parent.

### 3. Wire the budgeted rolling Director

Persist a revisable whole-story visual treatment and durable production cursor,
without freezing a future renderer-prompt list. Supply remaining frame positions,
required/represented story coverage, exact references, and actual selected prior
media to the next call. Commit one next frame decision at a time. Frame/clip
inspection is visual working memory, not a second story author or an aesthetic
scoring loop.

Implement atomic selected-frame-position admission under the existing run lock
and fencing. Use the pure checks as preflight, not as a substitute for database
concurrency protection. Retakes replace a position; reuse can occupy a new
position; reference assets and finishing never consume cinematic positions.
Concurrent last-slot tests must admit only one new position. Exact reacceptance
must be idempotent. Do not silently increase the budget or declare completion
with missing story coverage. The helper's declared coverage is not proof of
spoken dialogue delivery or final export completeness; validate those separately.

### 4. Resolve and bind appearances and materials

Build the graph resolver using actual vendor records, not display names. Cast
`ages[]` plus age ownership edges establish lineage; age nodes need not have a
`cast_id` field. Resolve wardrobe, overlapping condition overlays, flashback
lanes, and `state_trigger_` before selecting the precise visual instant. Ambiguous
required state is a named input issue, not permission to use an arbitrary image.

Create/reuse needed prop, location, and state references as durable materials
with original source identity. Freeze scheduler-issued reference requirements
from the trusted run and story, not a user or model-provided flag. Wire
`required_visible_states` and selected-reference validation into the actual
frame/video preparation and compiler paths. Test a character entering after the
opening, two ages, a mid-event condition change, repeated subjects, and a
voice-only speaker. Preserve required references rather than trimming to slots.

### 5. Release provider-aware prompts, routing, and finishing

Create a new immutable prompt/schema release for the larger Director role.
Do not edit old releases or saved request bytes. Test complete emits through the
real assembler/parser/compiler, single-summary composition, and Docker prompt
packaging. Reuse useful #760 reasoning without restoring obsolete ownership.

Expose actual eligible image/video operations and cost/capability information.
Research current primary provider docs and installed account evidence; do not
activate a route merely because a name appears in a prompt. Test combined
first-frame plus identity references where supported. Keep storyboard guidance
separate from a clean opening image, preserving board-cell source mappings.
16:9 must be checked against actual geometry with an explicit codec-alignment or
crop/pad policy; never stretch an anchor or silently crop important composition.

Implement a separately resumable finishing step for the selected economical
video take. Compare total generation, inspection, upscale, and likely correction
cost against native delivery resolution. Preserve original/finished artifacts,
audio, duration, and frame rate. An upscale failure retries finishing, not the
original generation. All live provider calls need separate finite authorization.

### 6. Complete progressive Studio and observability

Publish completed coherent agent/artifact results as they become durable, without
changing still-running siblings' frozen inputs. Couple durable publication and
its event/outbox record. Studio reads snapshot plus a durable revision/cursor;
all polling, socket, chat, and recovery updates use the same ordering rule.
Test revision 12 arriving before 11, reconnect after missed events, project
switches, two clients, and worker replacement. Omission in a partial update is not
a deletion. Preserve current selection and completed content during refresh.

Keep Project/World/Frames/Video/Pages navigation. Show truthful authoring,
references, frame budget/coverage, video, and finishing progress. Only display
supported server-authorized recovery actions. Do not require the browser to
advance backend production or add a new user budget workflow.

Instrument the existing trace/run/attempt records rather than create a second
accounting system. Correlate source revision, semantic agent/wave, prompt hash,
context layout/hash, actual cached tokens, frame position, appearance states,
selected artifact IDs, provider request ID, reserved/settled money, publication
revision, and finishing lineage. Never log bearer tokens, signed URLs, raw image
base64, or private source text as operational metadata. Unknown cache metrics
remain unknown, not zero or an invented hit.

## Failure and release proof

Exercise interruption after reservation, ambiguous submission, response receipt,
artifact upload, semantic publication, selected-frame acceptance, and final
assembly. Restore from cloud after discarding worker scratch. Existing requests
must keep their exact contract/input and reuse retained output; unknown provider
outcomes must be reconciled before replacement. Stop prevents new dispatch while
retaining already incurred work. No duplicate debit or lost selected artifact.

For the final candidate, prove supported strict and creative journeys, multi-age
state continuity, late clip entrances, a meaningful long-form fixture, and final
playback/download. Test tenant isolation and private asset access. Use fixtures
and network denial first. Request a bounded live canary only after offline
acceptance and explicit director clearance. One successful toy clip is not
long-form production readiness.

## Read-only operational evidence

Use connected Railway and Supabase tools; do not expose credentials.

- Railway project: `20c05602-a62b-42ce-88a0-dddac63a07a2`.
- Production environment: `8a9f7113-32e4-427e-b0cb-b4e25b7a6cef`.
- Web service: `ece4b390-be9a-47b6-bc34-50c12e89c549`.
- Worker service: `b4c8904c-56be-440d-bfe0-4848aaa70980`.
- Supabase project: `ecemhjaqlfzbirxwtudc`.

Use Railway get-status, bounded get-logs, get-service-config and service metrics.
Use Supabase execute_sql with the companion `Sequential Director Read-only
Snapshot.sql`. Confirm schema before adding queries. That script reads current
state; it does not schedule monitoring or repair anything.

At 2026-09-13 09:52:17 UTC, the database showed 27 complete and 9 error job rows
in 72 hours. These include maintenance and mixed jobs, not a customer completion
rate. Latest frame diagnostics were blocked at `production_input_required`.
Railway web/worker deployments were SUCCESS, but the worker startup revision
was `3e69a425bb92`, not the integration head. Latest deployment IDs:
web `d80ef049-85f2-43d8-af9d-d50e9ff30e56`, worker
`fa9d4001-6508-4da2-a51a-2695b3af6ae3`. Re-read before making any operational
claim. Startup health and old incident records do not prove current product
behavior or establish that every historical bug remains present.

## Mandatory report back

Return `READY_FOR_DIRECTOR_REVIEW` only with the following evidence, or return a
specific `BLOCKED` report with completed work and the smallest unresolved issue:

- Exact consumer/vendor head and base SHAs; integration PR; prompt/schema/pin and
  migration manifest; full changed-file/contract list and PR disposition table.
- Test commands, environment, exit codes, pass/fail/skip counts, logs and fixture
  identity. Separate baseline, candidate, pure unit, real database, browser,
  hosted, provider, and manual visual evidence. Missing evidence is not a pass.
- A requirement matrix marking implemented, wired, tested, observed, or missing
  for every section above. List remaining work even when tests pass.
- Recovery/concurrency proof, cloud artifact and request lineage, and accounting
  reconciliation for any separately authorized canary. Preserve raw evidence.
- Risks, backward compatibility, rollout and rollback order, and exact operations
  requested from the director. No self-approval or weakening of release checks.

Continue scoped offline implementation until that report is meaningful. Do not
stop after simply combining the PRs: several of the required runtime paths do
not exist yet in the foundation. Do not claim production readiness until the
complete source-to-delivery journey and failure handling have been proved.
