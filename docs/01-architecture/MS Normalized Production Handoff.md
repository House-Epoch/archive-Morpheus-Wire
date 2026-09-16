---
tags: [type/contract, area/production]
updated: 2026-09-15
---
# MS Normalized Production Handoff

## Ownership and scope

Story Atom remains the narrative owner. Keep Scene Agent and Beat Agent, including
`chr_`, `beat_`, and `evt_` outputs. Morpheus directs frames and clips using those
outputs and accepted media. A source event is not a production slot, and a slot
is not an image artifact. Do not rename these identities into one namespace.

The implementation adds a mechanical `ms.production_assignment/v1` projection
to `LIVE_DIRECTOR_CALL` for both Frame and Video Directors. It is derived from
the validated canonical intent and context manifest, never authored by a model.
The original intent and full source graph remain unchanged. This projection is
an access vocabulary, not a second story model or additional spending authority.

MCP is a possible future access surface over these same contracts. This change
does not introduce an MCP server or another execution engine.

## Translation table

| Normalized field | Authority | Meaning |
|---|---|---|
| project | task PROJECT | Project and production-run identity |
| stage / target_id | FrameIntent.frame_id or ClipIntent.clip_id | Exact executable production unit |
| intent_sha256 | target intent hash | Immutable authored assignment |
| revision | ContextManifest.revision | Source, look, coverage, and execution pins |
| scene_id | intent.scene_id | Authored scene grouping, not a slot ID |
| source.chr_ids | intent.chr_ids | Chronology assigned to this production unit |
| source.beat_ids | intent.beat_ids | Authored beat lineage |
| source.evt_ids | intent.evt_ids | Beat Agent visual-event lineage |
| source.dialogue_ids | intent.dialogue_ids | Exact dialogue obligations |
| frame_inputs.required_frame_ids | ClipIntent | Required frame anchors |
| frame_inputs.eligible_frame_ids | ClipIntent | Additional permitted frame inputs |

Optional absent links project as empty arrays; that does not certify source
completeness. Story Atom schema and semantic validators still own completeness,
omission permissions, timing, locked fields and source integrity.

## Cached story and current assignment

`CACHED_STORY_CONTEXT` retains the full scoped Story Atom handoff. Scene look is
cached separately. `TARGET_SLICE`, `PRODUCTION_ASSIGNMENT`, canonical intent and
continuity are the live attention handle. Broad context is not an obligation to
generate a frame for every mentioned event or entity.

Scene `showcase_chr_ids` and `carried_chr_ids` retain their authored meanings.
An event unselected for visual depiction can still impose speech, state or reveal
constraints. Never translate context-only material into missing-frame work, and
never erase carried speech merely because its source receives no dedicated still.
This patch does not change Scene/Beat selection semantics or omission permissions.

Project frame target is pacing guidance under [[ADR-013 Sequential Director production without creative budget plans]].
No per-scene quotas or new budget forms are introduced. The vendor Scene Agent's
numeric selection policy remains a separate owner-boundary policy to reconcile;
this patch does not silently alter existing authored selections.

## Catalog inspection and renderer inputs

The director surveys approved references and prior accepted frames through tagged
PDF catalogs and their supported page-image transport. Each panel preserves the
original artifact reference and source links. Catalog page images are analysis
inputs, never clean identity plates or edit bases for the renderer.

Eligible originals are checked against immutable cloud references and made
available as binding candidates. Catalog-represented originals do not repeat in
the director's image transport. Only selected clean originals become renderer
inputs. Current implementation hydrates candidate originals under byte limits;
it does not yet fetch originals lazily after the director decision.

References represent subjects actually visible in the chosen shot. Presence in a
scene alone does not mandate visibility. Respect authored required subjects and
state constraints. An accepted prior frame can be a useful edit source when the
requested new composition is compatible. An edit describes what stays, what
changes, and what must not be inherited. Never use rejected takes as accepted
continuity or claim inspection of an image absent from the actual survey.

Vary camera distance, angle and composition according to dramatic purpose while
preserving spatial clarity and source truth. Two-shot, close-up, over-the-shoulder
and reaction shots are options, not a fixed cycle or an aesthetic retry policy.
Accepted frame metadata and observations retain exact lineage for Video Director.

## Retry identity and recovery

`pipeline/directing/frame_identity.py` provides one event-to-slot mapping used by
runtime and claim validation. It accepts modern `evt_ids` and historical singular
`evt_id` / `event_id` aliases. Multiple event IDs can resolve to one slot and are
deduplicated. Ambiguous mappings fail; unknown slot IDs fail as well.

Only exact run-bound cloud CoveragePlan bytes authorize translation at claim:
`ProductionRuns._json` validates ownership, immutable reference, bytes and schema;
claim checks coverage/budget revisions and the contract version. Existing fence,
source revision and usage ownership checks remain in place. No recursive scan of
a web or worker directory may choose coverage.

Discovery and failure journaling may lack that coverage. They retain unresolved
source IDs losslessly for later resolution. If any ID cannot be mapped, retain
the entire original scope rather than persisting a partially translated subset.
These deferred source IDs are not executable frame IDs. Strict claim/runtime
validation must finish the translation before paid dispatch.

`None` denotes unscoped continuation; explicit empty scope must not become None.
Unknown or missing mappings must never broaden a retry to all unfinished frames.
Original event IDs on failure records remain diagnostic provenance. Workflow
markers such as packages/handoff/gate are retained in failure diagnostics and
filtered from media retry lists at the workflow writer and web reader using one
shared vocabulary.

## Failure ownership

Director `needs_input` is a runtime stop, not proof a person must act. Queue
projection honors explicit user-input flags, actual pending review and
human-input repairability. Other contract failures retain a machine-owned class
and their specific reason. Provider/reservation waits remain bounded retries.
This does not automatically retry contract errors or manufacture recovery permission.

## Verification and limits

Regression tests cover Harbor's 28 events mapping to 16 slots, duplicate and
unmapped identities, lossless deferred persistence, frame/clip assignment lineage,
cloud coverage reconstruction after scratch removal, and error ownership.
Catalog tests exercise immutable storage restoration and selected original image
compilation. These are offline tests using the production cloud service interface
with a storage double; they do not prove production availability or visual quality.

New assignment and catalog transport behavior are explicitly marked in CALL.
Unmarked archived inputs keep their original message and observer attachment
behavior. Preserve existing paid request bytes and archived inputs. A merged PR is not a
deployment or permission to resume Harbor. Live release proof follows [[Deploy]].


A saved director response that omitted required inspection claims may now stop
for contract repair: runtime no longer fills those claims on behalf of the model.
Its paid response and settlement remain intact, and already accepted board history
is not rewritten. This is stricter response validation, not a new provider call.


## Consolidated source-owned response contract

New V2 frame/video requests save
`CALL.direction_content_contract = storyatom.director_content/v1`. After exact
cloud hydration, Story Atom `prepare_direction_content` supplies the response
schema and instruction. The model writes one summary. Morpheus retains the
existing authoritative locked fields, reference constraints and nested version
normalization before `compose_direction_content` validates and constructs the
complete envelope. Normal semantic validation and renderer compilation still run.

Absent policy retains historical V2 schema, instructions and replay semantics.
A new-policy response with the old duplicated summary is rejected, not silently
pruned. Preparation and restoration use the pinned Story Atom subprocess; no
second source schema or in-process narrative model is introduced.

New observer requests save `CALL.observer_evidence_contract = closed-artifacts/v1`.
Only delivered survey images, generated output and supported source-clip/sample
citations are allowed. Catalog metadata does not prove an omitted original was
inspected. Historical observer prompts/schemas restore unchanged. Invalid claim
citations, including mixed valid/invalid lists, now fail without rewriting the
stored observation. A malformed historical claim can therefore require repair;
its original artifact and settlement remain preserved.

## Project display and export

The existing server presentation boundary derives an additive `projectDocument`
from canonical CHR identity and explicit Beat/EVT lineage. Unknown or ambiguous
lineage stays visible and diagnostic; matching prose or ordinal numbers never
merges events. Dialogue is deduplicated by source identity, with explicit rewords
and silence respected. This is a read projection, not a second story store.
Studio prefers the same-project document, retains historical snapshot support,
and continues to use current execution state for activity labels.

The export wizard uses the existing authenticated download helper. The gateway
streams binary exports after authentication/ownership checks, retaining response
status and headers and releasing the upstream connection on completion or abort.
