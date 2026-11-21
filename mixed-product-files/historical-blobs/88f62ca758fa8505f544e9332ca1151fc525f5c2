# Morpheus Wire MW2 port and reference map

**Class:** planning evidence and selective-integration map.
**Authority:** [Morpheus Wire workspace UX](../surfaces/show-workspace-ux.md), [Morpheus production editor](../contracts/morpheus-editor-agent-review.md), [media jobs](../contracts/media-job-review.md), [Spatial relational delta resolution](../contracts/spatial-relational-delta-review.md), and the [implementation gate](../authority/implementation-freeze-gate.md).
**Evidence source:** private `houseepoch/MW2` repository, reviewed September 28, 2026.
**Status:** MW2 is implementation evidence. It is not Lucid Suite authority and is not a schema source to copy wholesale.

## Purpose

MW2 contains a useful vertical slice of the production path now being designed for Morpheus Wire. The goal of this record is to identify exactly what should be carried forward, what must be adapted to Lucid Suite contracts, what may be used only as implementation evidence, and what must not be inherited.

The governing rule is contract-first: Lucid Suite owns the canonical contracts, persistence, authority boundaries, revision semantics, failure/retry/recovery behavior and user-facing workflow. MW2 can prove that a pattern is practical; it cannot redefine those owners.

## Authority spine

The intended Morpheus Wire path is:

`Lucid Lines narrative revision -> narrative-bound production intent -> structured event/production context -> Spatial relational resolution -> production staging intent -> deterministic Spatial realization -> editable scene/camera -> saved shot/moment -> storyboard/animatic -> media declaration -> generated/imported immutable asset -> Content Drawer -> explicit timeline adoption -> active cut -> adaptation/conflict review`

Authority remains separated:

- **Lucid Lines / WORLD** own authored narrative, chronology, identity and accepted relational facts.
- **Spatial** owns exact geometry, relational-delta composition, transforms, collision/visibility constraints and physical realization.
- **Morpheus Wire** owns production intent, shot/camera intent, staging requests, production arrangement, active cut and adaptation decisions.
- **Media jobs** own execution declarations, attempts, provider correspondence, immutable outputs and lineage.
- **The production editor** owns adoption of media into the active cut.
- **The UI** may project and manipulate these states through authorized contracts but does not become a second authority.

## Port directly as architectural patterns

These MW2 patterns align with the current Suite direction and should be represented in Lucid Suite contracts, with Suite-owned names and schemas.

### 1. Semantic staging operations

MW2 has the agent describe staging in semantic operations rather than directly writing raw world coordinates: place a subject relative to an area, landmark or other subject; place/attach props; specify facing/posture; declare camera shot/angle/side. A deterministic compiler then resolves those requests against the scene/blockout.

**Port:** the separation between semantic production staging intent and deterministic Spatial realization.

**Lucid Suite owner:** Morpheus produces typed staging intent; Spatial validates and resolves it against accepted WORLD/Spatial facts and the relational-delta solver.

**Invariant:** Morpheus never becomes an alternate geometry engine.

### 2. One scene/camera evaluator shared by viewport and capture

MW2 uses the same scene/camera state for its interactive 3D view, clean observation frame, saved moments, storyboard and animatic rendering.

**Port:** one authoritative scene/camera realization must feed interactive viewport, clean still capture, storyboard/shot previews and animatic rendering. No subsystem independently rebuilds a visually similar scene.

**Invariant:** a saved shot references an exact scene/camera revision. Reopening or rendering the same accepted revision must not silently resolve a different camera or staging state.

### 3. Render-inspect-adjust as bounded proposal behavior

MW2 demonstrates a useful loop where the agent proposes staging, the renderer produces a clean camera observation, and the agent may issue one materially different adjustment after inspecting the result.

**Port:** observation of a deterministic preview can be an admitted validation/proposal step.

**Adaptation:** in Lucid Suite an agent adjustment is still a proposal governed by the shared proposal-review contract when it would mutate accepted user-visible production state. Observation may detect occlusion, framing or staging problems, but it cannot silently rewrite accepted staging.

### 4. Saved moments / shots pinned to revisions

MW2 stores saved moments with scene state/revision and capture correspondence and then builds storyboard state on top of those moments.

**Port:** saved shot/moment identity and exact revision pinning between staged scene/camera and storyboard entry.

**Adaptation:** the final Lucid Suite vocabulary remains open. Whether the durable object is named Shot, Moment, Frame or another term must be decided once against the existing narrative L5 Frame vocabulary so two different concepts do not accidentally share one label.

### 5. Storyboard and animatic as derived production artifacts

MW2 demonstrates that storyboard panels and animatics can be derived from pinned scene/camera state before finished provider media exists.

**Port:** storyboard and animatic are production artifacts derived from accepted/pinned scene/camera inputs, not a gallery that requires generated images first.

**Invariant:** changing staging or camera creates a new lineage; existing storyboard/animatic artifacts retain the revisions they were built from.

### 6. Explicit generation from pinned upstream inputs

MW2 records exactly what a video provider receives and what is intentionally not sent, including pinned references and animatic inputs.

**Port:** every Morpheus media declaration must expose its exact source closure: narrative/production intent revision, Spatial/shot revision, selected references, style/treatment, previous media when applicable, and operation-specific inputs. Inputs that cannot be represented by the selected executor must be surfaced rather than silently discarded.

**Invariant:** provider adapters translate admitted declarations; they do not independently reconstruct narrative, staging or reference selection.

### 7. Immutable media outputs separate from production adoption

MW2 distinguishes produced media from later timeline use.

**Port:** generated/imported media is an immutable asset with provenance. Inserting, replacing or selecting it in the production is a separate editor command against the current production revision.

**Invariant:** a failed or stale insertion does not destroy a successfully produced asset.

### 8. Typed reference hierarchy and applicability

MW2 separates core identity from age presentation and temporary/appearance state and uses typed slots to assemble generation references.

**Port:** generation references must retain entity identity, applicable age/state/presentation and source revision instead of collapsing everything into one unstructured prompt.

**Adaptation:** Bible/WORLD contracts remain authoritative for these concepts. MW2 field names are evidence only.

### 9. Fresh-run verification discipline

MW2 records the useful rule that verification proves a contract through a fresh run rather than manually repairing produced evidence until a test passes.

**Port:** implementation verification for Morpheus slices must preserve failed evidence, fix the producer/contract cause, and rerun from the relevant source boundary. Do not patch outputs or weaken assertions to manufacture acceptance.

## Adapt before adoption

The following MW2 ideas are useful, but their exact implementation must change for Lucid Suite.

| MW2 concept | Lucid Suite adaptation |
|---|---|
| Astra agent owns semantic staging proposals | Morpheus agent produces the proposal; suite-level proposal review governs mutation and cost disclosure |
| MW2 blockout anchors drive placement | Spatial consumes accepted WORLD/relational-delta facts plus production staging intent; underdetermined geometry remains explicit |
| MW2 scene records can carry concrete scene state | Lucid Suite must define one authoritative Spatial/production binding instead of duplicating canonical WORLD placement in editor storage |
| MW2 explicit reference generation/upload actions | Confirmed Bible identities may automatically prepare their 3D staging representation under the Suite lifecycle; paid/media generation still requires the appropriate cost/approval contract |
| MW2 static timeline approval gate | Lucid Suite must decide whether pinning a storyboard/animatic is an explicit user approval, an ordinary accepted production revision, or a release/export gate; do not inherit G3 by name |
| MW2 observation can publish an adjusted scene revision | In Lucid Suite an agent-authored adjustment that changes accepted production state remains preview/proposal until explicitly accepted unless the assignment grant explicitly permits direct operation under the same shared contract |
| MW2 provider-specific video planning | Replace with capability-driven media declarations; provider/model mappings are adapters under a declared capability contract |
| MW2 24,000-tick timing profile | Reconcile with the Suite timebase contract before adoption; timing constants are not inherited from evidence |
| MW2 PostgreSQL UUID persistence | Use Lucid Suite's local SQLite, UUIDv7/JCS revision and Commit Service rules where applicable |

## Reference as implementation evidence only

The following MW2 surfaces are useful to inspect during implementation but do not define Lucid Suite behavior:

- `packages/contracts` staging schemas and compiler shapes, to understand the proven semantic-ops/compiler split.
- `apps/api/src/staging.ts` and observation workers, to understand the render-inspect-adjust orchestration and checkpointing pattern.
- `apps/web/src/SpatialPanel.tsx`, to study one working 3D staging/review surface.
- saved scene, moment and storyboard records, to study revision-pinned previsualization lineage.
- motion/animatic rendering path, to study reuse of one scene/camera evaluator.
- `VideoPanel.tsx` and sequential-video planning, to study explicit sent/not-sent input disclosure and immutable clip lineage.
- owner-upload reference handling, to study imported/generated reference parity and content-hash duplicate handling.
- fresh-run verification records, to study proof discipline and preservation of failed evidence.

Implementation agents may use these as examples after loading the governing Lucid Suite contract. They must not copy an MW2 schema, state machine or provider route merely because it exists.

## Do not inherit

The following MW2 choices are explicitly non-authoritative for Lucid Suite unless separately approved:

- Astra naming or Astra-specific permissions.
- MW2's PostgreSQL storage model and UUID policy.
- MW2's four named human gates or their exact placement.
- Seedance/xAI/Replicate model routing, versions, provider pricing or fallback rules.
- MW2 pricing plans, credits, promotion, account/auth, Resend or Stripe behavior.
- MW2's specific 24,000-tick timing profile.
- Any assumption that image-to-3D must be a manual user action.
- Any scene copy that becomes a second independent source of canonical WORLD geometry.
- Any silent provider substitution, dropped input or recovery-specific reinterpretation.
- Any UI implementation detail that conflicts with the current Content Drawer / Asset Drawer / NLE direction.

## Contract consequences for current Morpheus planning

### Content tab

A narrative-derived content card should expose its source revision and resolved event context before generation. From that card the user can enter the Spatial previsualization, inspect the rough reenactment, adjust camera/staging through admitted controls or conversation, save production shots, build/inspect storyboard or animatic context, and create image/video declarations from the pinned result.

### 3D representations

When an accepted Bible identity has enough visual/structural definition for staging, the Suite may prepare a staging representation as a derived asset. That representation is not canonical identity truth; it is a production/Spatial representation with explicit source pins. Regeneration after an upstream identity change creates a new revision/lineage and invalidates stale dependent staging as defined by the owning contracts.

### Failure and recovery

- Missing required identity/reference data: return an explicit readiness blocker; do not invent a substitute identity.
- Underdetermined Spatial placement: surface the unresolved degrees of freedom and request/derive another admitted constraint; do not pick arbitrary coordinates.
- Conflicting required Spatial facts: surface a Spatial conflict with source pins.
- Stale narrative/Spatial/shot input at mutation time: reject the stale operation and re-observe before resubmission.
- Preview/observation render failure: retain the accepted staging revision and represent preview failure separately.
- Generation succeeds but timeline target changed: retain the immutable media result; reject stale adoption.
- Provider submission is uncertain: reconcile using the original dispatch identity; do not blindly resubmit.
- Application closes: committed production, shot/storyboard lineage, media jobs and adoption outcomes must restore deterministically from durable state.

## Next specification slices

1. **Production intent/event packet:** define the minimum structured contract between narrative-bound card and Spatial staging.
2. **Staging intent contract:** define Morpheus-authored semantic placement/camera operations and Spatial result/failure shapes.
3. **Shot/moment lineage:** settle naming and define saved scene/camera revision, clean capture, storyboard entry and animatic correspondence.
4. **Content/Asset Drawer records:** distinguish reusable references, derived staging representations, generated/imported content and production adoption.
5. **Timeline spine:** specify sequence/track/clip/source-instance identities, one source used twice, trim one instance, save/reopen.
6. **Generation declaration closure:** bind exact staging/shot/reference inputs, sent/not-sent capability disclosure, cost, attempts, results and adoption.
7. **Recovery fixtures:** close stale staging, failed preview, uncertain provider dispatch, successful generation with stale insertion, and reopen cases.

These slices remain under LS-GAP-0002 and the existing exact-contract gates. This record narrows what to borrow from MW2; it does not authorize implementation.