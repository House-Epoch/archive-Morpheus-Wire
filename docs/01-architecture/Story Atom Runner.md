
## Pin eefaf48 (2026-09-24)

Story Atom #148 repairs the next live canary boundary: wave 4 `page_agent`
emitted exact grid row labels such as `r0001` in edge `span` endpoints, while
the writer expected JSON integers. Page Emit now requires an integer row pair.
The writer accepts existing exact fixed-width row labels as the same row
numbers without shifting or inventing source evidence. Malformed and reversed
spans still fail. Morpheus reads the preserved run report and classifies this
failure separately from generic incomplete authorship, preserving the first
wave, agent and edge path for system repair.

## Pin 1b006f5 (2026-09-24)

Story Atom #147 binds source extent owners to the current normalized grid row
count in the final ask. Choreography's Emit contract distinguishes exact
source citations from constructed journeys and removes runtime-owned `tags`
from its worked output. The strict source validator and single-call policy
remain. The production Orchids Outline had a 1,382-row source and nine
choreography extents above that bound; the worker now classifies this exact
refusal from the preserved run report with wave, agent and node path. This pin
prevents the prompt from treating worked example coordinates as source facts;
only a fresh live run can establish whether the provider obeys it.

## Pin 98ac152 (2026-09-24)

Story Atom #146 repairs the featured-cast wardrobe handoff. States Agent's
Role/Thinking/Emit contract now marks minimally inferred clothing as `inferred`
when the source gives no dress, and requires `stated` dress to cite source words
about dress rather than merely the character's appearance. A bare upper or lower
body is refused by the agent write boundary and produces a typed, non-provider-ready
package gap if present in an existing graph. No media provider call is made for
that malformed state. This responds to the live Blue Lantern canary where a
source about lighting a lantern produced `top: bare` and `bottoms: bare` and
the cast-state image was safety-filtered. Waves, commands, and exit codes are
unchanged. An already-authored graph retains its original state; fresh authoring
uses the new contract.

## Pin d2ef296 (2026-09-21)

Story Atom main deletes `has_more` and thematic `extent` from the instructions, schemas, and examples a model sees. A source coordinate range stays on dialogue, on a source-backed chrono happening, and on stated or implied choreography. Waves, subcommands, and exit codes are unchanged.

## Pin 0fceb83 (2026-09-21)

Story Atom main includes the merged `storyatom.director_content/v2` contract:
assignment-owned identity and locked design fields are removed from the model
response schema and composed from the frozen assignment after validation. The
change is additive; existing `storyatom.director_content/v1` requests remain
unchanged, and installing this pin does not upgrade saved requests. Morpheus
must retain the exact provider response and the returned composition receipt,
not only the effective decision. New v2 selection remains an explicit consumer
policy decision and is not activated by the pin alone.

## Pin 47f9912 (2026-09-15)

Story Atom #144: `prepare_visual_development` accepts Morpheus `ms.visual_owner_catalog/v1` PDF + panel JSON as the attached visual survey when `reference_artifact_ids` match panel plate IDs in order and `reference_images` is empty. Classic N-plate path unchanged. Unblocks Harbor Glass–scale visual owner prepare after MW #843.

## Pin 853a300 (2026-09-14)

Story Atom #140: `working_set.ids_in` strips list-form `authored_by/...` slash tags as well as dict `authored_by` keys. Prevents `beat_agent` context_preflight from treating agent names as required `cast_`/`prop_` CIDs.
---
aliases: [story atom runner, vendor subprocess, storyatom adapter]
tags: [type/concept, area/pipeline, project/morpheus-wire, project/story-atom]
updated: 2026-09-21
source: pipeline/storyatom/adapter.py · pipeline/ensemble/worker_bridge.py · vendors/STORY_ATOM_REF · scripts/restore_story_atom.sh
---
# Story Atom Runner

The current integration pins merged Story Atom main
`787a53c7f3ef28c6f7ade028511525cacbe37fbe` (closed page tiling emit and writer contract,
page edge span contract, source grid bounds in source-owner asks and source-safe wardrobe handoff;
model-facing `has_more` and thematic `extent` remain removed;
assignment-owned Director content v2 from `0fceb83` remains).
Morpheus runs its ordinary CLI
through the cloud submission journal: exact request/checkpoint persistence before
POST, acknowledgement before deferred retrieval, and raw response before semantic
validation. Existing unresolved legacy attempts stay blocked. Global Viewer gets
one 1,800-second provider window and a measured output-capacity check. See
[[Semantic Submission Recovery]] for provider limitations and cold-restore proof.

Morpheus invokes the vendor with the explicit `morpheus` consumer profile. The
vendor roster still registers `viewer_agent` for standalone Story Atom and other
consumers, but `agents_for` excludes it from Morpheus dispatch at wave 3.5; the
wave remains active for movement, states and Presence. Morpheus readiness likewise
ignores only unfinished Viewer calls, so legacy Viewer work cannot block the
outline while unfinished required authorship remains a hard failure.

Source-authority recovery uses the audited `Store.retire_source_dialogue`
operation introduced in Story Atom `6a9c9d2ad162a2c8fcbead985dd1cd0894fed90a`.
It preserves historical nodes and paid receipts and refuses locked or changed
records. It does not change wave order, model selection or Chrono's complete
replacement contract. The host must prove and publish the canonical source,
grid and checkpoint together; see [[Pipeline Integrity]] and
[[2026-09-12 Orchid Source Authority Reconciliation Audit]].

The preceding MS production integration pinned merged upstream main
`0cba3ca9962affcc482662c63aaa403a09910ea0` (Story Atom #127). It retains #126's
whole-source/graph semantic calls and bounded accepted-artifact recovery, removes
model completion flags, and compacts Chrono's output contract. Runtime owns
execution tags and derived relationship edges; the scope policy owns grain once.
An empirical capacity gate blocks unaffordable output shapes before submission.
Morpheus projects that stop as system-owned contract repair, without a Retry action.
See [[2026-09-12 Orchid Release Verification and First Recovery]] for release
and live proof status; a repository pin is not evidence of a deployed build.

The shared subprocess adapter defaults `OPENAI_REQUEST_TIMEOUT_SECONDS` to 1,800
seconds and its idle-since-semantic-progress deadline to 2,040 seconds, including
two minutes each for durable preparation and response persistence. The default
outline watchdog adds two minutes for worker save/recovery (2,160 seconds).
Explicit timeout settings remain honored
and must be configured together. This changes waiting time, not submission count:
semantic authoring still makes one transport attempt. Orchid's first 41,394-token
response took about 420 seconds; the estimated complete 80k-token replacement
cannot safely rely on the vendor's 540-second default. These defaults apply to
both local and cloud execution.

## Semantic authority and derived artifacts

A semantic artifact change may invalidate its semantic dependents. A stale derived
mechanical artifact must instead be reconciled from its current semantic authority;
it must not automatically regenerate its semantic parent.

For speech, accepted Dialogue remains authoritative. Mechanical speech children
are reconciled from its current text, mode, and speaker. Obsolete children retire
with retained versions and audit, unchanged children remain unchanged, and accepted
Dialogue receipt fingerprints remain intact. Changed speech children can require
Chrono replacement because Chrono depends on them; they do not justify a new
Dialogue purchase. Cloud checkpoint persistence must preserve this distinction
through upload, scratch deletion, and restoration by a replacement worker.
An explicit reviewed source repair also retains its audited reason on semantic
dependents after speech reconciliation. The existing recovery frontier uses that
reason to resume the affected suffix without replaying completed source work.

## Historical integration at the preceding pin

The preceding pin was `cb2d530a925207399036ee53aa3b7d855b1a05ae`. Coverage authoring opts into
`storyatom.server_owned_coverage/v1`; its model schema excludes four immutable
assignment fields. The pure `compose_coverage_content` contract restores them
from the frozen server assignment and then runs full acceptance validation.
It also accepts retained legacy response bytes through this explicit composition
path; legacy strict acceptance remains unchanged. See [[Coverage Identity Ownership]].

Story Atom #125 adds explicit `storyatom.director_semantics/v2` types through
the existing subprocess operations. Default schemas and existing objects remain
legacy. New coverage/clip objects must opt in when authored; saved requests carry
that selection through recovery. Story Atom owns fixed timing or the delegated
legal envelope. Morpheus must validate provider duration before paid reservation.
This published pin alone does not activate the new consumer contract or prove
native execution. See [[Director Semantics V2]].

This includes the Story Atom #123
integration and validates every extent-bearing node before canonical writes.
Choreography coordinates beyond the original source grid are refused without
clamping; missing performable-dialogue extents remain invalid. Frame and Video
Director calls cache the complete scoped graph at `graph_sha256` and send a
narrow `target_slice` of assigned `chr_` ids. Story-time walks use the `chr_`
mint ordinal as the only global clock (`story_seq` may only repeat that ordinal).
Viewer reuse is keyed by the effective request hash, so a changed `prior_holds`
cannot replay an old packet. Truncated provider answers commit nothing, and
Viewer assignments that hit the output ceiling split into smaller `chr_`
packets instead of writing a partial lens. Semantic emit schemas
are unchanged.
It still includes exact source/grid wrappers, canonical catalog projection, draft
visual development, whole-source coverage and separate clip planning/performance
contracts. The v2 video director wrapper preserves the shared inner handoff
schema. These mechanical operations run through the pinned subprocess; they do
not submit provider calls or approve generated media. See [[MS Director Integration Continuation]].

Clip performance may reference the immediately preceding accepted frame with
the `previous_frame` role for continuity. It cannot substitute that image as
the current opening anchor, bind a future frame, or invent an artifact. This
allows the already-paid Paper Boat performance response to validate without
altering its request, result or authored clocks.

Clip director context includes the accepted cloud clip plan and its exact
artifact reference. Plan-owned duration and selected-frame locks resolve only
after hash, stable revision and target binding validation. Board revisions may
advance as clips are accepted; source and authorization revisions must match.
The four saved Paper Boat intents pass this pure context replay without new
provider calls. This is automated replay evidence, not live video proof.

The current pin excludes only `tags.authored_by` from required-story-ID traversal.
Agent names such as `prop_agent` and `scene_agent` overlap canonical ID prefixes
but are writer provenance, not story dependencies. Other tag values and all
story fields retain complete-context validation. This fixes the hosted Paper
Boat script preflight without changing its stored graph or buying prior work again.

Source preparation excludes unrelated legacy rendered products from canonical
source claims, while requiring every dependency explicitly named by a canonical
story record to be current. Reusing old W10 clocks also requires current timing.
The proposal-only `propose_dialogue_extent_repairs` operation locates unique
verbatim dialogue in the original source and emits exact coordinate changes and
hash/version preconditions. Applying one still requires the normal owner apply
path, a live cloud fence and a durable checkpoint; it does not clear staleness.

The vendor also records unfinished/interrupted authorship in checkpoint and graph projections,
returns exit 2 for failed authoring waves, blocks packages from incomplete
authorship, and resolves runtime required context beyond the old three-hop
cutoff. Morpheus rejects its `authoring_incomplete` gap before pricing or graph
recovery. Deployment and live paid quality are recorded separately from these
contract checks; see [[MS Handoff Takeover Audit]] for the earlier foundation evidence.
This pin also treats refused authored writes and invalid completion flags as
incomplete, with `blocking_problems` retained through cloud checkpoint and graph
recovery. Successfully stored content's advisory quality findings remain advisory.
See [[MS Authoring Refusal Proof]] for the latest cross-repository evidence.

Story Atom is the only story model. It is a separate private repository,
vendored as the git submodule `vendors/story_atom` and pinned by one file,
`vendors/STORY_ATOM_REF`. Morpheus Wire never imports it. It **spawns** it:

```text
python -m storyatom <subcommand> …      cwd = vendors/story_atom
env STORYATOM_SANDBOX_ROOT = <project_dir>/story_atom   (absolute)
env XAI_API_KEY, DEEPSEEK_API, OPENAI_API forwarded by name
```

`pipeline/storyatom/adapter.py` (`SubprocessStoryAtomEngine`) owns the spawn,
the streamed stdout/stderr, a heartbeat that emits `[ACTIVITY]` markers so the
worker's stall watchdog sees authoring progress, an idle-deadline timeout, and
the retry checkpoint that lets a timed-out run resume at the unfinished wave.

## Subcommands Morpheus uses

### Orchid recovery integration

Story Atom PR #126 now also restores all 23 global semantic agents to one
whole-source/graph call. Runtime source-row and Viewer event packet splitting
are removed. States receives the whole cast; DLGX is one authored-dialogue call
and STRICT does not dispatch it. Dialogue and Chrono use GPT-5.6 Sol / medium;
DLGX uses Grok 4.6 / high. Semantic attempts never silently switch provider or
continue a partial response. The merged pin above includes this behavior.

Dialogue remains source extraction. It retains verbatim `line` because current
speech-tag and media readers need it, omits unsupported interpretation fields,
and leaves `dlg_` to `spk_` segmentation to deterministic code. Chrono must claim
every `spk_` exactly once, one source speech unit per speech-bearing `chr_`.
Its raw response and effective graph are checked before downstream agents run.

`run --resume-incomplete` selects the cloud-hydrated unfinished frontier. Accepted
semantic results are reused only when the effective dependency request and
current owner-artifact digest match. Receipts preserve source/dependency hashes,
attempts, retry reasons, raw paid response, acceptance and metered cost evidence.
A semantic agent has at most three attempts per dependency revision and six per
source revision. Unresolved submissions require reconciliation before replacement.
A successful global result may supersede old partition obligations; historical
receipts remain in the cloud checkpoint and Morpheus ignores only explicitly
superseded obligations.

Morpheus owns adaptive media production. Its current `ms.director` path consumes
the accepted canonical story graph and runs its own Frame/Video Director flow.
The historical `run_stage4`/video adapter commands below remain compatibility
entry points for standalone Story Atom work, not authority for new Morpheus
Director media. No current `pipeline/directing` or `pipeline/production` call
site invokes them. New Studio run creation explicitly requests
`storyatom.director_semantics/v2`; existing run continuation preserves its saved
contract. The vendor pin alone never switches a run to v2.

Terminal incomplete authoring projects to a stopped story repair state. System
repair is identified by `requiresUserInput=false`, `recoveryMode=system`, and no
user retry action. `automatic` is reserved for explicitly reported automatic
recovery. Both suppress approval/retry; neither implies missing authoring was
accepted. Cloud recovery and deployed media continuation remain release proofs.

| Subcommand | When |
|---|---|
| `intake <files…> --name --project-id [--scope] [--expand-prompt]` | project creation: sources, pitch, reference images |
| `run --project <id> --waves <w…> --gate none` | every authoring stage |
| `package --project <id>` | produce the generation packages (render manifests) |
| `revision --project <id> [--scope]` | the authoring revision Morpheus fences paid work against |

The legacy adapter exposes **waves**, not the vendor's phase names:

```text
EXPAND_PROMPT_WAVE  0.5
STAGE1 (outline)    1, 2, 2.2, 2.5, 2.7, 3, 3.2, 3.4, 3.5   stops before the cut
STAGE3 (scenes)     4, 5           trailer: 4 only
STAGE4 (frames)     6, 7, 8        comic: 7, 8 (page_/panel_ grouping; Morpheus then runs panel_generation, not a whole-page image as the default)
VIDEO               9, 10, 11      clip planner · acting · motion
```

Wave 0.5 is the sole model exception in the roster: `expand_prompt_agent` uses
OpenAI `gpt-5.6-sol` at high reasoning effort. Every other agent keeps its
existing Grok or DeepSeek tier.

Since pin `f37dd00d` (story-atom #98) the `openai-sol` tier runs like Chrono's
lane: **one** continuous Sol attempt bounded by `OPENAI_REQUEST_TIMEOUT_SECONDS`
(default 540 s), then a recorded `grok-4.6` call at the same reasoning effort
under the ordinary transport retry, stamped into `usage.json` as
`fallback_from: openai`. The whole tree ends inside the adapter's 1,206 s
subprocess lease. Before that pin the tier ran the default 3 x 180 s tree with
no second provider, and live `Bauxum` (2026-09-04) died as a bare
`TimeoutError` that the worker filed `unknown`; the worker now classifies the
bare class name as `provider_transport_timeout` (checkpoint retry, budget 4).

Pin `5f7e2a9a` (story-atom #99): Chrono's recorded grok-4.6 fallback runs at
effort `high` (xAI's production default) instead of `low`. Live "The Orchid
and the Florist" (8,000-word source, 2026-09-04): Sol timed out at 540 s,
grok-4.6 low wrote five `chr_` events with `has_more: true`, 100+ speech tags
landed on no happening, and the outline shipped as a five-moment film with no
warning at the gate. Surfacing the vendor's `main.problems.json` count at the
outline gate is still open.

Pin `32b33f65` (story-atom #100): Acting's hard pace band no longer refuses an
over-long spoken span. `acting_pace_repair` clamps `end_s` to the word count
at 2.5 w/s, moves the surplus into `reaction_after_s`, keeps the original on
the row as `pace_repaired_from_end_s` and records a call note. Live "The
Orchid and the Florist" (2026-09-04): a five-word line at 2.7 s was refused on
three attempts and the video job ended `provider_output_invalid` after clip
planning had succeeded for every scene.

Scope decides which waves run (`_SCOPE_STAGE_WAVES` in the adapter):
feature-length / short-film, trailer, comic.

## The sandbox Morpheus reads

Inside `<project_dir>/story_atom/<slug>/`:

| Path | Role |
|---|---|
| `store.db` | **authoritative** authored graph (SQLite). Stages 3, 4 and video refuse to resume without it. Uploaded to Storage at terminal worker sync. |
| `graph/project_graph.json`, `project_graph.<scope>.json` | read projections of the store; the scope-suffixed file carries the media leaves |
| `graph/generation_packages*.json` | **the handoff**: what to render, with prompts, inputs and `provider_ready` flags |
| `graph/production_state.json` | **Morpheus-owned** render state keyed by Story Atom cid (never authored by the vendor); director decisions (authored vs submitted prompt, reference picks) are stamped here, [[ADR-009 Director agents steer prompts on the Morpheus side]] |
| `usage.json`, `agents/**/*.usage.json` | provider usage harvested into cost rows |
| `agents/`, `map/` | reasoning trail; never hydrated to the web tier |

The media leaves that handlers read are `image_<picture>`, `sound_<picture>`,
`video_<picture>` under `media_<picture>` for every `frame_`/`panel_`. See
[[Media Layer]] for the leaf → handler binding. Comic `page_` nodes are
grouping and later PagePlan/composition targets, not the default image
generation unit ([[ADR-012 Comic panel and page direction]]).

## Exit code contract ([[Reliability Contract]] rule 4)

| Exit | Meaning | Class |
|---|---|---|
| 0 | success | — |
| 2 | authoring problem the vendor named (`problem [agent] …` lines) | `needs_input`, message = the problem lines |
| 75 | authoring revision changed mid-job | replan and requeue once |
| 124 | subprocess watchdog | `retry_transient` from the wave checkpoint |
| other | crash; stderr excerpt persisted on the job row | classified, never "unknown" |

## Pin discipline

The handoff feature's published vendor pin `ff7eb982` adds a durable preflight
failure when a required authoring context ID is missing or out of scope, the
working set exceeds its bound, or the required target disappears. The runner
stops before the provider call and records exact missing IDs in its checkpoint.
Graph recovery and manual packaging preserve the same `authoring_incomplete`
blocker. No scene, cast, dialogue or other missing story content is invented.
These checks landed in Story Atom #101 and were deployed through Morpheus #675.
See [[MS Authoring Refusal Proof]] for the hosted checkpoint evidence.

Story Atom #103 landed on main as `51043b819dbd67cc40c7a8c0dea5d19b6fdf7907`.
This follow-up pin adds pure `preflight_look` validation before visual approval:
locked fields cannot be overridden, append operations require declared arrays,
and resolved values must satisfy the canonical visual schema. Rejected receipts
retain the exact raw response and a separate repair candidate; they never
approve the draft or alter its source. Prompt and schema bytes are unchanged.
The consumer must expose an explicit bounded repair decision for that candidate.
The pin is prepared for the next Morpheus release; the currently deployed #679
still uses `922733908295abfddccc1337b96aeb3da765567d`.

- `vendors/STORY_ATOM_REF` is the single source of truth. The submodule gitlink
  must equal it (`tests/test_story_atom_vendor_pin.py`).
- The image restores the pin at build time (`scripts/restore_story_atom.sh`),
  runs `compileall` under the image's interpreter, and stamps `.story_atom_ref`.
- `bin/start-service.sh` refuses to boot on stamp ≠ pin.
- `GET /version` reports `storyAtomRef`, `storyAtomPinnedRef`, `storyAtomPinMatches`.
- A Railway `STORY_ATOM_REF` variable overrides the file. Keep it unset.
- Python 3.12 everywhere; 3.11 rejects f-string syntax Story Atom uses.

Bumping: [[Vendor Pin Bump]].

## What was removed on 2026-09-03

The v5 `NarrativeGraphV5` copy, the `translate` bridge that wrote it, the v3
`GraphStore`, the in-process ensemble authoring engine, the Stage 0–7
orchestrator, and the SpatialLang / native3d previz lane. Story Atom's graph
is read directly through `pipeline/storyatom/graph_handle.py`; nothing
translates it into a second model. [[Deletion Ledger]] lists every file.

Related: [[Worker and Job Lifecycle]] · [[Media Layer]] · [[Vendor Pin Bump]]


Automatic visual development uses a separate prompt when the trusted runtime supplies automatic_clear. Compatible choices are resolved within the current owner instruction; remaining nonblocking uncertainty is retained in the decision summary. The model still emits a draft, and backend validation and machine evidence own promotion. Historical owner instructions remain byte-compatible for saved request recovery.

### Complete director-authored video prompt

New autonomous video requests carry ms.director_renderer_prompt_policy/v1.
The director receives the exact offered profile character caps and writes the
complete renderer text in selection.visual_guidance. No compiler-authored prose
is appended. The existing typed direction, canonical sources, approved look,
selected bindings and paid decision are retained alongside the request for
validation and audiovisual observation. Compiled request v4 records this
contract; historical v2/v3 requests keep their original instruction and prompt.
A bounded paid rewrite is recovery for an invalid direction, not the normal
prompt-authoring mechanism. Exact speech and technical constraints are checked
before submission; observed identity, story and media quality still determine
machine acceptance.

### Canonical body reference ownership (2026-09-07)

Orchid’s Gambit exposed dialogue and faction references to `cast_sister_wan`
while the actual roster declared `xtr_sister_wan`. Vendor `75d4eb91984c9bb0b06b2595bd6aa4e315452b79`
adds the extra/crowd registries required by those agents' contracts and repeats
the complete body roster beside their asks. Speaker, addressee and member IDs
must resolve at their authoring writer. Invalid output remains in the paid call
journal, but cannot enter canonical nodes or propagate into speech tags. The
writer records an incomplete call; it never guesses an alias or promotes an extra.

Independent authoring fan-outs resolve all target context before their first
provider submission. This prevents a known gap in a later scene from cancelling
already-submitted siblings. Chained calls still examine their predecessor's
output, and every call rebuilds and checks its context immediately before use.

The Morpheus CLI preserves vendor exit codes 2, 75 and 124 so the worker retains
authoring, revision and watchdog failure classes. Usage harvesting still runs
on failure. Historical graph correction and subsequent full live exports require
separate evidence; these checks alone do not prove production completion.

### Packaging recovery after complete script authorship (2026-09-07)

Orchid’s Gambit comic completed 10 pages and 50 panels before wiki rendering
failed on a 26-event legend taller than a physical PDF page. Vendor
`95658988d151f9cec3e9007417183e439658d633` permits that legend's tint wrapper to
split, sizes its table to the padded width, and retains every event row.

Stage-three recovery checks the actual hydrated checkpoint's latest authoring
ledger for the exact scope: the container author and every current container's
interior author must be complete, with no unfinished shared calls or stale
nodes. Alongside the existing script-shape check, this permits packaging alone
without paying for completed authorship again. Legacy, incomplete or changed
checkpoints cannot use this shortcut. Packaging must still succeed before the
stage reports success; the ledger is not substituted for the final artifact.

### Exact historical identity recovery

`scripts/ms_identity_repair.py` inspects an explicit missing/canonical body-ID
pair against the declared character label and original source. Application uses
the pinned Story Atom SDK under the project fence, corrects only exact dialogue,
speech-tag and faction reference slots, and publishes immutable before/after
checkpoints and a machine audit through the existing version-checked repair RPC.
It does not rename characters, mint cast nodes, rewrite dialogue or alter paid
request manifests. Scratch is discarded and the published cloud bytes are
rehydrated. Replaying the repair ID verifies the receipt rather than editing again.

Orchid video repair `04f7fe63-5302-4b1a-906f-2e737225053f` corrected
`cast_sister_wan` to the declared `xtr_sister_wan`. Live proof artifact
`07f58005-34ab-5cac-9056-39d48b1db015` records the 17 exact changes and retained
unfinished-call history. This proves checkpoint recovery, not final video export.

### Later-wave recovery and carried props

Vendor 8134d6eb465653f8371be21afbd12026ba653706 repeats the declared prop
roster beside wardrobe asks and rejects undeclared carried IDs at the state
writer. Orchid's existing prop_fan omission was repaired separately from its
exact original-source phrase, under repair ed5b0132-1d80-49fb-b6f6-970198323bd0.
The new declaration records machine:source_prop_recovery as its actor; existing
stored nodes and authoring history are checked unchanged. Read projections may
resolve the formerly missing name after this repair.

A failed later wave must not cause stage-three authorship to be bought again.
Recovery ignores later-wave failures when checking the completed stage-three
ledger and resumes the later stage. A completed frame-owner wave is reused only
when every current scene has a latest complete call and current outputs from
that paid run, with no stale context. Missing subjects or outputs prevent that
shortcut. The remaining lens/package waves still have to succeed.

The thin CLI forwards a current, project/wave/time-bound vendor status error as
an explicit error line so reconciliation logs cannot hide the actual failure.

### Exact dependency review after canonical identity recovery

Vendor pin `96c823a06f0cfafb8daac2f8674da196b3a1f66b` adds `Store.review_stale`.
A review compares the exact scoped node snapshot and records actor, evidence and
review run without changing original authorship, paid run, content, version or
locks. Canonical recovery binds these reviews to the original fenced repair
receipt and its invalidated dependents. Changed snapshots and unrelated stale
reasons are rejected. The current checkpoint and graph are published together
under the project fence and then verified after discarding scratch.

Content-addressed `ms/` artifacts are exclusively managed by `CloudArtifacts`.
The generic workspace hydrate and sync paths exclude them; direct workspace
uploads reject that namespace. Otherwise a hydrated receipt could be synced as
a mutable file, replacing its storage key and provenance. Historical repair
proofs can be validated against their fenced receipt's exact immutable URI,
deterministic UUID and checksum even when an old tree sync damaged the index.

## Dialogue source admission (2026-09-07)

Vendor `79fc0fd17c53381b6177725750e1129f78224e6c` checks verbatim dialogue against the original source grid before canonical writes. Quoted, thought, written and sung claims use the same strict source check as production preparation. The owner prompt requires original punctuation and separate segments for interrupted quotations. This prevents downstream authoring from consuming new false source claims; existing invalid claims require a separate audited source-owner recovery.

Validation: 29 focused tests and 7 subtests pass. The broad wave-runner comparison has the same 14 failures on unchanged upstream main and the change. This is producer validation evidence, not live media generation or export proof.

## Audited dialogue recovery and speech dependencies (2026-09-07)

Vendor `e8e5c0cb6220d215ca6a2df6d8f9ac8e480b00f8` records idempotent speech-to-source dependency edges and supports rebuilding only selected dialogue parents. Previously a speech chunk's field-only parent pointer was invisible to staleness propagation.

The operator recovery accepts exact, reviewed source extents and node versions, uses the existing strict source contract, and publishes through the existing fenced source-repair transaction. It retains source bytes and all prior authoring-call rows, records machine edits explicitly, restores mechanical speech chunks, and invalidates downstream authored content. A complete outline with those audited invalidations can use the normal authorized retry route; its execution starts at the invalidated suffix instead of replaying the completed source prefix. No database migration is required.

## Current-attempt progress (2026-09-07)

Vendor `0f95506d1347cf02a3bfb5cb2b338c9c8814211c` resets status to the first requested wave and updates phase/progress at wave start. A retry previously cleared its old error while retaining phase 8 and 100 percent, so an active wave-3 recovery looked like completed scripting. The source is corrected at the status writer; Studio does not clamp or conceal the old value.

Validation: 9 CLI diagnostic tests passed. Full CLI comparison has two identical pre-existing failures on unchanged main (42 passed) and the change (43 passed). Deployment must wait for the live paid authoring job to reach a safe boundary.

## Failed-primer barrier (2026-09-07)

Vendor `b44b164674c3b104b06c4e68cb8e5256c035dfa7` propagates a priming call's failure to waiting agents before they create authoring records or submit requests. The live chronology timeout exposed a teardown race that released three siblings immediately before cancelling them. Six focused tests pass; the broad wave suite has the same 14 baseline failures (125 passing baseline, 126 change, 9 subtests each).

## Dialogue Astra routing (2026-09-07)

Vendor `1bf5c67f16129316048c40df49de79c484d619e7` routes dialogue extraction to the dedicated `openai-astra` tier (`gpt-6-astra`, low reasoning), as requested. Other agents retain their routes. The OpenAI request-body regression confirms exact model/effort, JSON output, completion cap and omitted temperature. 54 vendor configuration/transport/routing tests pass. Morpheus adds Astra's published rate including the >272k-input surcharge; two pricing/component tests pass. No migration. This does not establish live extraction accuracy or resolve existing source-contract discrepancies.

Astra cost completion: cache-write tokens are harvested from the preserved native provider usage, retained in token-usage metadata, and priced as a 25-percent premium on their existing uncached-input charge. Additive migrations `20260907234132_rate_card_sync_2026_09_07.sql` and `20260907234239_astra_cache_write_cost.sql` synchronize the database rate card and extend the current cost trigger without changing its override/provenance behavior. A transaction-rolled-back live trigger test calculated USD 0.811193 for the real Astra evaluation's 40,328 input / 40,325 cache-write / 6,142 completion tokens. This is a rate-card estimate, not an invoice settlement claim.

### Dialogue tag authority and Astra accounting — 2026-09-07

Story Atom pin a2f7f259e538bd25effd6d0fff449255c8aab318 consumes authoritative dialogue extractions without requiring a contiguous substring of formatted source. Attribution and Markdown can interrupt speech; coordinate bounds, grid format and source identity remain enforced. Historical exact-source repair explicitly opts into strict text validation. No historical request is rewritten.

Astra low dialogue routing and standard Astra token accounting include cached reads, cache-write premium and long-context multipliers. Additive migrations 20260907234132 and 20260907234239 were applied to the live database without rewriting historical charges. The live dialogue replay's token estimate is $0.811193; this is a rate-card estimate, not invoice reconciliation or full production proof.

### OpenAI report estimates — 2026-09-08

Story Atom's own usage calculator now prices Astra and Sol, including cached reads, cache-write premiums, long-context multipliers and completion-token reasoning subsets. PDF cost summaries say estimated provider cost rather than charged. This fixes zero-dollar OpenAI rows exposed by the recovered Orchid comic wiki. The application and database Sol calculation now apply its documented cache/context multipliers too; additive migration20260908001804 preserves existing component overrides and historical charges. A rolled-back live trigger test matches the Python $2.08 long-context fixture.

## Sequential coverage boundary (2026-09-11)

Story Atom pin `f730347213ab966694a331fafb84c28e8f625e0d` adds the explicit
`ms.sequential_coverage/v1` owner policy for current spend-authorized runs.
The legacy BudgetPlan adapter remains wire compatibility only; its placeholder
one-frame allocations no longer constrain current coverage. Scene roster,
revisions, contiguous ordering, source completeness, omission permissions and
intent locks remain validated. Project frame count is pacing guidance under
[[ADR-013 Sequential Director production without creative budget plans]].
Legacy and archived requests without this policy retain exact allocation checks.
No wave, command or exit-code behavior changed.

## Approved look locks at frame handoff (2026-09-11)

Pin `bd93638d480f32a6b9d5c458dd88e0ff00d9acce` makes coverage acceptance and
target preparation resolve the same approved scene look snapshot. A snapshot
may authorize only `/look_snapshot_id`; story locks must still resolve to graph
objects. Lantern Relay's saved three-frame coverage passed all target handoffs
against its actual cloud graph, catalog and looks. A narrowly checked recovery
action resumes the pre-purchase failure only with matching revisions, valid
saved locks and no director or media attempts. No migration is required.

## Complete coverage output capacity (2026-09-11)

New current-contract Grok 4.6 coverage calls use a server-owned 32,768-token
output ceiling. The exact route and its full tariff reservation are persisted
before submission; archived 8,192-token requests retain their original bytes.
The [provider's model specification](https://docs.x.ai/developers/grok-4-6)
documents a 500,000-token context and no separate text output cap. This change
does not enlarge project spend authorization or remove the request fuse.

A settled, identity-matched coverage response explicitly truncated at the old
ceiling can create one deterministic contract-repair successor. The raw response
and its actual charge remain recorded; unknown failures and another truncation
at the new ceiling stay blocked. Blue Door exposed this boundary with its
37-moment coverage response ending mid-JSON. No migration is required.

Studio also waits at most twice for an explicit pending idempotent command,
using its original key and the server's bounded delay. Other conflicts retain
their existing recovery meanings. Lantern Relay exposed the race when its
resume queued successfully after a duplicate had already displayed an error.
# Preserved Chrono response publication

Story Atom main `e8b8dc7fcf9e3b3dbdb936840af29eeb88375d21` adds an explicit
publication operation for an already-delivered, exact Chrono replacement. It
records acceptance independently of unchanged paid-call history, preserves
retired node/edge history, and invalidates actual semantic dependents. Receipt
reuse checks the current semantic request and output fingerprint. Prompts,
models, semantic call topology and output allowances are unchanged.

Morpheus exposes the scoped operator in [[Preserved Chrono Publication]]. Both
cloud pointers publish in one fenced transaction; worker continuation requires
the durable cold-verification receipt. This is recovery of paid output, not retry.

## Viewer recovery input ownership (2026-09-13)

Story Atom `df2a148f4ed392f03664b559bf53633aac0eaf31` keeps Presence-owned
`applies` and `applies_by_scope` on body identities out of predecessor and
concurrent semantic request views. They remain durable graph outputs and
available downstream. Real source identity edits still invalidate requests.
This prevents later mechanical assignment fields from repurchasing accepted
Dialogue, Chrono, movement, or Presence during a Viewer repair.

Known-invalid compact Viewer results can supply bounded numeric diagnostics
only to an exact matching receipt/source/scope/target replacement. Original
responses and cost records remain immutable. Model topology, output ceiling,
and retry limits are unchanged. STRICT recovery ignores the intentionally
inactive DLGX wave when selecting the earliest incomplete authoring frontier.
