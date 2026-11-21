# Morpheus Wire workspace UX

**Document ID:** LS-SURFACE-SHOW
**Class:** established product role; **parked for product build** under [LS-DEC-0067](../authority/decision-register.md#ls-dec-0067) (no MW build work queued; semantics below remain recorded).
**Authority:** [active architecture](../authority/active-planning-reconciliation.md), [Morpheus editor](../contracts/morpheus-editor-agent-review.md), [media jobs](../contracts/media-job-review.md), [shared agent proposal review](../contracts/agent-proposal-review.md).
**Terminology:** This workspace is named **Morpheus Wire** in current user-facing prose; its stable internal ID remains LS-SURFACE-SHOW.
**Gap:** [LS-GAP-0002](../planning/gaps.md#ls-gap-0002-morpheus-wire-production-document-and-editor-depth).

## Change log

| Date | Scope | Decision |
|---|---|---|
| 2026-09-30 | Series knowledge inputs and required approved Spatial PNG gate | [LS-DEC-0057](../authority/decision-register.md#ls-dec-0057) |
| 2026-09-28 | Initial Morpheus Wire surface walkthrough | Left production viewport/navigation, NLE-style center workspace, asset drawer, timeline-first editing, Morpheus Agent context and recursive narrative/cut reconciliation direction |
| 2026-09-28 | Shared proposal review | Purple proposal flags open a review form with target, proposed fix and cost; Accept / Decline / Review Location / Chat use the suite-level proposal contract |
| 2026-09-28 | Content tab and Spatial previsualization | Content is the initial Morpheus production tab; narrative-derived text cards become structured production/event context, route through Spatial staging and an editable 3D scene/camera realization, then supply storyboard previews and pinned inputs for downstream image/video generation |
| 2026-09-28 | MW2 selective integration | [LS-DEC-0048](../authority/decision-register.md#ls-dec-0048); exact port/adapt/reference boundaries are maintained in the [MW2 port map](../planning/morpheus-mw2-port-map.md) |

## Established product role

Morpheus Wire is a full editable video/media production workspace, not a read-only viewing surface. The user and specialized Morpheus agent work on the same accepted production document and active cut. The agent operates admitted inspection, editing, generation, assembly and rendering capabilities within the user's objective, permissions and budget.

Production edits, Spatial realizations, generated assets, render/export jobs and WORLD truth have separate meanings and lifecycles. Generated media insertion into the production is an explicit editor operation. Lucid Lines remains authoritative for authored narrative and provides a versioned derived series-knowledge graph/reference layer with source provenance. Roll Ignition may also provide an explicitly selected independent Campaign graph/event snapshot, including its extension/runtime state provenance; it remains separate from Writer canon. Morpheus Wire owns the production adaptation and active cut. Spatial owns exact physical realization under its routed contract.

## Surface direction

### Left production viewport and navigation

The left panel provides production structure and viewport/navigation controls. It lets the user move through the production hierarchy and select the production scope being edited. The exact hierarchy, view-selector behavior, folding, selection rules and relationship to Lucid Lines narrative scopes remain open under LS-GAP-0002.

The left panel is a projection/control over the canonical production state; it does not independently determine the active production revision or selected media state.

### Center NLE workspace

The center is an NLE-style video/media editing workspace, directionally comparable to a professional editor such as DaVinci Resolve rather than a single shot-detail canvas. The timeline is a first-class control for arranging and editing media. Morpheus Wire separates the **Content Drawer** from the **Asset Drawer**: the Content Drawer contains production content such as generated or imported images, clips, takes and other media outputs, while the Asset Drawer exposes Bible/WORLD references and reusable source assets used to inform staging and generation.

The active cut, timeline edits and selected production state are shared with the Morpheus Agent through authorized production contracts. Moving, trimming, replacing or rearranging clips changes the production edit; it does not silently rewrite Lucid Lines narrative authority or WORLD truth.

Exact timeline tracks, edit operations, snapping, transitions, audio behavior, drawer taxonomy, preview/monitor layout, inspector behavior, undo/redo, revision semantics and keyboard controls remain open.

### Content tab

The first/default Morpheus Wire production tab is **Content**. It is where the user sees production content, creates or imports new content, reviews narrative-derived production cards, opens Spatial previsualization, and moves approved/generated media into the edit.

A story/event-derived card is not sent directly to an image or video provider. It begins as production intent bound to its source authority: a pinned Lucid Lines document/event/graph revision, or a separately selected Roll Ignition Campaign/Run graph/event revision with independent provenance. Before event-frame generation, Spatial reconstructs the event with exact actor/prop positions and poses in the production scene, and the user scrubs the source event, directly edits and approves the exact scene/camera state. Morpheus receives the approved camera PNG, source pins and needed character/prop/location ingredients. Source chronology position remains distinct from Morpheus production sequence time. Exact fields and machine schemas remain gated.

Until finished media exists, the timeline may display these narrative-derived production cards as placeholders at their intended production position. Generated or imported media can later occupy that production segment without erasing the card's source binding or provenance.

The Content tab provides explicit create affordances for new image and video content. A user-created generation can name/select Asset Drawer references and production context. For narrative/event images and video, Morpheus creates its expressive prompt and chooses ingredients only after the exact approved Spatial scene/camera PNG is available. It consumes the pinned source graph/event and PNG rather than independently reconstructing story or Spatial state. A missing, failed or stale PNG blocks that generation until Spatial repair, recapture and user re-approval; no direct-generation fallback is permitted. Standalone non-event media remains under its existing explicit media-job contract.

### Spatial previsualization and 3D scene editor

Structured production/event context routes to **Spatial** before finished image/video generation. Spatial resolves the relevant location realization, characters/subjects, props, placements, facings, states, relationships and camera into an exact production staging realization under Spatial authority. Where final representations do not exist, the viewport may use explicit stand-ins/blockouts. The intended user experience is a rough action-figure-like reenactment of the event rather than pretending the previsualization is finished media.

The Content tab includes a 3D view/editor for that staging. The user can enter the realization, scrub the source event, inspect the live spatial reenactment, directly edit positions, poses, objects and camera, and approve the exact staging through the supported deterministic controls. The same scene may also be edited conversationally: selecting the scene or an element and describing a desired change routes a scoped request through Morpheus, which produces the appropriate proposal/typed operation; Morpheus does not directly redefine Spatial geometry.

Spatial remains authoritative for exact geometry and physical realization. Morpheus owns production intent and orchestration. User or agent editing therefore follows the authority spine rather than storing a second independent notion of where a character, prop or camera is located.

Camera state is a first-class production input. Saved camera frames/shots over the staged scene supply storyboard/previsualization views. Those frames, plus later camera motion where applicable, can be used to assemble a rough storyboard or animatic before provider-generated media exists. The storyboard is therefore derived from pinned scene/camera realizations rather than being only a gallery of generated images.

Exact camera-shot identity, multi-camera behavior, frame capture semantics, camera motion, staging persistence, scene/camera revision binding, stand-in replacement, direct-manipulation controls and recovery remain open under LS-GAP-0002 and the Spatial/editor contracts. For narrative/event frames, one current user-approved scene/camera PNG is required and bound to every generation; stale source or staging requires re-review.

### Generation from pinned staging

Finished image/video generation occurs downstream of the structured event and Spatial staging layers. A generation request can consume the pinned narrative/production intent, exact staged scene/camera revision, selected Asset Drawer references, style/treatment, and operation-specific media inputs.

Spatial fixes and approves event staging (who/what is placed where, pose and camera); Morpheus then chooses expressive style/treatment and prompt ingredients without changing that staging. Morpheus is responsible for translating the user's creative intent plus those authoritative inputs into the admitted media-job contract, including provider-facing prompt construction when required. Generated outputs retain their own immutable provenance and do not replace the Spatial scene, narrative source, or prior takes. Selection/insertion into the production is a separate editor operation.

This lets the user regenerate or swap a shot while retaining the same staging/camera intent, or deliberately revise the staging/camera and generate a new media lineage from the new revision.

### MW2 architecture reference

The private `houseepoch/MW2` project is retained as implementation evidence for the current Morpheus Wire planning pass. The exact integration boundary is maintained in the [MW2 port and reference map](../planning/morpheus-mw2-port-map.md).

The reusable architecture is the separation between semantic production staging intent and deterministic Spatial compilation; one scene/camera evaluator shared by viewport, clean capture, saved shots, storyboard and animatic; immutable generated media separated from production adoption; typed reference applicability; and explicit source-closure for generation inputs. Those patterns are adapted to Lucid Suite's WORLD, Spatial, proposal review, local persistence and revision authority rather than copied as MW2 schemas.

MW2-specific provider routing, pricing, timing constants, persistence choices, named human gates, Astra naming and manual image-to-3D assumptions are not Suite requirements unless separately approved. Implementation agents may inspect MW2 code and evidence after loading the governing Lucid Suite contract; they may not treat MW2 as a second source of truth.

### Morpheus Agent

The Morpheus Agent operates against the same selected production scope and accepted production state as the user. It can inspect narrative-bound production intent, Spatial staging, storyboard/previsualization state, generated media and the active cut as admitted context. It can propose staging, camera, generation and edit changes within its granted objective, permissions and budget through the owning contracts.

The agent does not create an independent interpretation of the current cut or Spatial state. Production identity, active revision, timeline state, Spatial realization and selected artifacts come from their authoritative contracts.

### Proposal review

Morpheus Wire uses the [shared agent proposal review contract](../contracts/agent-proposal-review.md). A purple caution-sign flag means an agent-authored production proposal is awaiting review. Selecting the flag opens the proposal review surface; it does not execute the proposed fix.

The review shows the affected production target, the proposed change and its rationale, the source revision, relevant downstream effects, and the best available execution-cost estimate when the fix would consume metered generation, rendering, provider or compute resources. The primary actions are **Accept**, **Decline**, **Review Location** and **Chat**.

**Accept** authorizes the described production operation through the owning production mutation/execution contract. **Decline** dismisses the proposal without changing the cut. **Review Location** navigates to the affected timeline region, clip, segment or production object so the user can inspect or repair it manually. **Chat** continues scoped conversation with Morpheus so the user can clarify intent or request a revised proposal. Chat may refine or replace the proposal but never bypasses explicit acceptance.

Red and purple retain distinct meanings: red identifies a detected unresolved conflict; purple identifies an optional proposed correction. Declining a purple proposal does not by itself resolve or erase a corresponding red conflict.

### Media-derived context and adaptation review

The edited media timeline is useful context in its own right. After clips are moved, trimmed, replaced or otherwise changed, Morpheus may inspect the resulting media/cut and compare it against the narrative-bound production intent and Spatial/storyboard lineage.

A difference from the narrative is not automatically an error. Morpheus Wire is an adaptation surface, so editorial compression, expansion, reorder, substitution and presentation changes may be intentional. Meaningful unresolved contradictions can be surfaced as red conflicts; optional Morpheus-authored remediation is purple and acceptance-gated. Neither the cut nor Spatial staging silently rewrites Lucid Lines narrative authority.

Exact comparison inputs, affected-scope calculation, adaptation acknowledgement, recursive traversal, proposal representation, revision pinning, stale rejection, application, retry and recovery remain open under LS-GAP-0002 and the routed contracts.

## Production-state spine

Current surface direction assumes this conceptual flow:

`Lucid Lines authored series documents + versioned derived story graph/events -> source-pinned production intent -> Spatial proposal -> shared human/agent scene commands -> user-edited and approved exact scene/camera -> versioned camera PNG -> Morpheus prompt + selected ingredients -> image/video generation -> Content Drawer -> timeline edit/active cut -> media-derived adaptation review`

An explicitly selected Roll Ignition graph/event snapshot may enter the same production path with Campaign/Run provenance and never merges into Writer canon. Morpheus remains the expressive media-generation and production/editing workspace; Spatial remains the approved placement/camera authority.

This is a conceptual workflow, not approval of exact machine schemas. Each arrow crosses an explicit contract boundary. Narrative, production intent, exact Spatial realization, media generation attempts/results and timeline adoption retain separate authority/provenance. A later stage consumes pinned upstream revisions rather than reconstructing them independently.

## UI/UX status

The Morpheus Wire walkthrough now establishes Content as the first production tab; separate Content and Asset Drawers; narrative-derived text-card placeholders; structured event/production context before generation; Spatial staging and an editable 3D scene/camera realization; storyboard/previsualization frames derived from that realization; downstream generation from pinned staging/references; timeline-first NLE editing; a scoped Morpheus Agent; adaptation/conflict review; and the shared proposal-review lifecycle with visible proposal cost and explicit acceptance.

The [MW2 port map](../planning/morpheus-mw2-port-map.md) now supplies the selective-integration boundary and ordered next slices: production intent/event packet, semantic staging intent, shot/moment lineage, drawer records, timeline spine, generation source closure and recovery fixtures.

The following remain walkthrough work rather than inferred requirements: final panel arrangement; exact Content/Asset Drawer layout and taxonomy; production hierarchy; event-packet fields; timeline and track controls; monitors and inspector; 3D direct-manipulation controls; exact staging/camera edit commands; storyboard/moment identity; generation/take review; sound/text/effects; export/reopen; cancellation; exact proposal persistence; failure/retry/recovery; and exact cross-surface revision behavior.

Do not infer those open details from legacy Morpheus editor behavior, MW2 implementation details or another workspace. MW2 may supply evidence and candidate patterns, but Lucid Suite exact contracts remain governed here and by the routed authority documents.

## Walkthrough capture template

Record each confirmed workflow as: user goal; entry point and selected project/scope; visible state; user action; agent operation/grant; typed operation; upstream revision pins; Spatial/production revision and durable receipt; generation/import result; timeline adoption; failure/stale/pending state; retry/recovery; export or cross-surface effect; acceptance walkthrough.
