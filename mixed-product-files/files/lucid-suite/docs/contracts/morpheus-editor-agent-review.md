# Morpheus production editor and media agent

**Class:** current product semantics with candidate editor schemas.
**Authority:** [LS-DEC-0036](../authority/decision-register.md#ls-dec-0036), [LS-DEC-0037](../authority/decision-register.md#ls-dec-0037), [implementation gate](../authority/implementation-freeze-gate.md).
**Exact-contract work:** A07/S01 and [LS-GAP-0002](../planning/gaps.md#ls-gap-0002-morpheus-wire-production-document-and-editor-depth).

## Change log

| Date | Scope | Decision |
|---|---|---|
| 2026-09-27 | Current-context wording; active-cut workflow retained | [LS-DEC-0040](../authority/decision-register.md#ls-dec-0040) |

## 1. Product and agent

Morpheus Wire is a full editable video/media production workspace. A human operates it directly. One specialized Morpheus agent plans and operates its admitted inspection, editing, generation, assembly and rendering tools within the user's goal, permissions and budget.

The Morpheus agent works on the **active cut**. Human and agent share the same accepted production document and typed operation contracts. One media controller can use multiple model calls, deterministic editor services, render workers and provider adapters; service contracts own their concurrency and lifecycle.

The agent consumes authorized WORLD/context and exact production/editor state. Lucid Lines writing agents and Roll Ignition GM/character controllers have their own scoped responsibilities over shared protocols.

## 2. State and persistence

| Domain | Meaning and owner | Mutation boundary |
|---|---|---|
| WORLD/chronology | Fictional facts, occurrences and applicability | Existing admission and Commit Service |
| Morpheus Wire production | Authored arrangement, cuts, timing, selected takes and treatments | Shared typed editor commands through an authorized local persistence boundary; exact writer mapping open |
| Execution/artifacts | Job attempts, receipts, verified media, assessments and lineage | Operational job/asset/adoption contracts |
| Interface | Selection, playhead, zoom and view preferences | UI contract; exact persistence policy open |

Production arrangement is durable authored work. Its accepted revision is consumed by UI, agent, preview and exporter and survives reopening under the persistence contract.

Presentation order and WORLD chronology are separate axes. A source asset and each placed clip instance have separate identities. Multiple instances may use one immutable source with different source intervals and sequence placements. Editing a placement creates a production revision while preserving source bytes and other instances.

## 3. Operation families

| Family | Purpose | Capability-review examples |
|---|---|---|
| Interface/query | View/control state and inspection | Select, scrub, zoom, inspect |
| Editor command | Authored production change at an exact base | Trim, split, move, replace, adjust volume/property |
| Generation job | New or transformed media bytes | Generate image/video, edit a target with ingredients |
| Render/export job | Output from a pinned production snapshot | Render preview artifact, export sequence |

The first-release capability inventory and exact commands remain open. Supported ordinary manual playback/editing use their deterministic services.

```text
Human action OR Morpheus decision
    -> typed operation with exact production revision and target IDs
    -> capability / scope / reference / permission validation
    -> owning editor service or admitted job executor
    -> durable outcome and revision correspondence
    -> shared agent, UI, preview and export views
```

The producer declares the operation. The system validates its admitted meaning. Equivalent manual and agent operations use equivalent grants and contracts.

## 4. Candidate assignment and selection

An assignment captures production/sequence identities, objective, scope and granted capabilities. Each mutation binds the observed production revision and affected object identities. Contextual phrases resolve through an explicit captured selection of stable IDs and revision.

Changing UI selection preserves already-submitted command bindings. Changing the assignment target requires an explicit scope update. Ambiguous selection and unsupported operations return structured results. The candidate agent loop is observe, plan, declare, inspect durable result, assess and continue within grant. A concise rationale is optional operational explanation.

## 5. Capability review inventory

| Family | Detail to specify |
|---|---|
| Browser/import | Formats, metadata, identity, provenance, file availability, relinking and reference binding |
| Storyboard/shot planning | Exact scene/beat/event mappings, shots/panels/takes and applicability |
| Timeline | Sequences, tracks/layers, instances, source intervals, trim/split/move/replace, gaps, overlaps and grouped edits |
| Inspector/preview | Properties, playback/scrub, audio synchronization, proxy quality and revision correspondence |
| AI/API tools | Image/video creation and editing, other supported media tools, capability negotiation, jobs, cost and approvals |
| Sound/text/effects | Audio/voice, titles/captions, transitions, transforms, effects, keyframes and nested sequences; exact timing and release scope |
| Agent surface | Objective/selection, direct-operation grants, outcomes, review display, pause/cancel/takeover |
| Export/reopen | Pinned snapshot, dependency closure, profile, progress, verification, save and recovery |

Each included function requires input/output/error schemas, producer, semantic owner, writer, versioning, persistence, invariants and failure/retry/recovery. Record included/deferred release scope and exact behavior per capability while retaining the full workbench product requirement.

## 6. Candidate concurrency and recovery

Commands bind exact production bases and affected IDs. Stale commands return a rejection with current revision correspondence; the producer re-observes and explicitly submits new work. Preview-only edits, grouped atomicity, concurrency granularity and undo/redo remain exact-design tasks.

Repeat delivery with the same identity/fingerprint returns durable correspondence or its unresolved state. Changed meaning is a newly admitted declaration. Agent pause, assignment cancellation and provider-job cancellation have distinct lifecycle contracts.

Generated media is collected as an asset. Insertion/replacement is a separate editor command against the exact production revision and destination. Delegation may authorize that command within current grants and budgets.

If the destination changes or is deleted during generation, retain verified output and lineage under the asset-retention policy, reject the stale insertion/replacement, and return conflict. The current accepted production remains intact. The agent may re-observe and submit another permitted command. Retention and conflict-result fields remain open.

Persist production revisions, command outcomes, asset dependencies and job links in the declared local store. Recovery classifies durable records; provider uncertainty follows [media-job reconciliation](media-job-review.md).

Preview/export bind exact production snapshots and dependencies. Later editing creates later revisions while an existing export keeps its original inputs. Specify timebase/frame rate, source timing, WORLD-time mapping, precision, variable-frame-rate behavior, audio sync and proxy/final correspondence explicitly.

## 7. Authored acceptance requirements

| Case | Required result |
|---|---|
| Authorized active-cut assignment | Shared accepted production and command boundary |
| User switches sequence during pending work | Captured assignment/command bindings remain stable |
| Equivalent manual/agent trim | Equivalent validation and production meaning |
| Source used twice | One placement's edit preserves the other and source bytes |
| New manual edit follows agent read | Stale-write rejection preserves the newer revision |
| Selection changes during a command | Explicit target remains stable |
| Duplicate command delivery | Recorded outcome prevents duplicate application |
| Destination changed during generation | Asset collection and insertion validation remain separate |
| Destination deleted during generation | Retained verified asset/lineage; stale insertion rejected |
| Shot order changes | Production order revised; established WORLD chronology preserved |
| Agent/network unavailable | Supported local manual editor continues; external uncertainty represented |
| Application closes after edit | Reopen restores committed production and outcomes |
| Export concurrent with editing | Original export snapshot/dependencies retained |
| Playhead scrub | Interface-state operation under its own contract |

Exact fixtures and executed runtime evidence follow the implementation gate.

## 8. Next specification step

Define production/sequence/track/clip records, source range versus placement, timing and source bindings using one source asset in two instances. Trim one instance, save its revision/receipt, and specify reopening. Resolve writer/persistence mapping and command outcomes before implementation.

Then detail the capability inventory, conflicts/takeover, undo/redo, saving, generation-result insertion, preview/export, cancellation and recovery. Continue Lucid Lines and Roll Ignition exact-contract work through their owning gaps. Current product decisions remain established while this field-level work proceeds.
