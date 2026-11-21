# Generation Package Contracts

## Northstar

Story Atom authors canonical graph truth. It does not generate media.

> **Packages are deterministic, generation-ready handoff views over already-authored graph truth. They gather, dereference, validate, order, and serialize. They never interpret, invent, summarize, rank, repair, restage, or make an artistic decision.**

When a package cannot be completed without choosing a creative fact, the compiler emits an explicit `Gap` and leaves that package non-provider-ready.

```text
DIALOGUE
   ↓
THEMATIC 2.7      CHOREOGRAPHY 2.7
   └──────────┬──────────┘
              ↓
           CHRONO 3
              ↓
           ARC 3.4
              ↓
         MOVEMENT 3.5
         /    |     \
      FRAME  SFX   VIDEO
        \
       PANEL
              ↓
   DETERMINISTIC PACKAGE COMPILER
```

Packaging consumes those outputs. It does not reimplement them.

## Reference-binding rule

Provider prompts and reference metadata are separate concerns. Structured binding metadata is the canonical manifest **Morpheuse Wire** uses to resolve real production assets.

Picture/clip bindings may contain:

- `{cast_id, age_id, state_id, condition_state_ids[]}`;
- manifested `xtr_` / `crd_`;
- `{prop_id, mode_id}` where an authored mode selection exists;
- location / sublocation;
- carried relationships;
- canonical `chr_`, `mov_`, `arc_`, dialogue, and trace provenance.

An empty `mode_id` means no authored event-level mode selection exists and Morpheuse Wire binds the base prop reference. Packaging never guesses a mode.

`state_tracker_agent` is retired. Appearance truth is authored by `states_agent` as canonical `state_` / `state_trigger_` nodes with event applicability. `storyatom.package.surface` resolves those authored states mechanically for all events represented by a picture. Missing or conflicting manifested character surface makes the package non-provider-ready rather than selecting a state silently.

The compiler derives picture/clip bindings only from **final authored manifestation**. It never walks raw Presence applicability to resurrect a body Frame or Panel chose not to show.

## Frame / Image package

One package per authored `frame_`, preserving its explicit container-local `delivery_order` and the explicit authored order of its container. Missing/duplicate/non-contiguous positions block readiness; packaging does not make a scope-wide sequence.

Provider-facing prompt is limited to renderer-facing authored visual prose:

```text
Shot: ...
Angle: ...
<composition>
Focus: ...
Blocking: ...
Lighting: Hour / Light / Shadow / Temperature / Air / Mood / Palette shift
Weather: ...
<scene_condition / progression when authored>
```

Nested Atmosphere patches are unpacked field-by-field. Provenance such as `inherited_from` is never stringified into the provider prompt.

State, age, presence, prop mode, Movement, Arc, Chrono, dialogue, voice, SFX, and trace remain metadata/reference binding unless an upstream renderer-facing field already authored them as visual prose.

## Cast Base + Variants

```text
cast_base_package
  -> cast_variant_package(age)
       -> cast_variant_package(state)
```

Generated roots may carry canonical permanent construction truth. Supplied roots treat reference assets as physical truth and carry no competing reconstruction. Age variants contain authored age-stage visual deltas only. State variants derive from their authored age parent and contain only state-level visual delta.

For featured cast, an absent clothing description is not an undressed body. States Agent marks an ordinary inferred clothed base as `dress_source: inferred` when no stated clothing or cited culture/faction attire exists. `first_shown` cites `stated` wardrobe only when the cited source actually describes that dress. A provider-ready state variant requires garments in `wardrobe.top` and `wardrobe.bottoms`; an explicit bare upper/lower body yields `state_variant_uncovered_body_unsupported` before media dispatch. The package keeps the authored delta inspectable and does not silently dress the character.

`cast_.primary_age_id` is required to identify the base depiction; packaging never chooses `ages[0]`. Variant `delta` contains exact renderer fields authored on the target `age_`/`state_` node. Missing renderer fields block the variant; ids are never humanized into generic transformation instructions.

Supporting `xtr_` and `crd_` identities stay in the same cast reference family.
Their body-roster-authored `appearance` value is wrapped unchanged as the
generated-reference description. Packaging does not invent a primary age or
age/state derivatives for these roster identities.

## Reference contract v1

Every packaged cast, prop, and location base carries one
`storyatom.reference_contract.v1` object with two machine-readable branches:
`supplied_reference` and `gen_reference`. The supplied branch binds the exact
authored asset and declares the supplied image as identity authority. The
generated branch carries one complete renderer-facing `generation.description`
authored by the responsible Story Atom agent. Packaging does not assemble that
description from a field allow-list, and Morpheus must not reopen graph fields
to repair it.

When an asset binding is authored, `fallback_policy` is `none`: an unresolved
asset is a closed failure, not permission to generate a replacement identity.
With no supplied binding, Morpheus executes `gen_reference`. Both branches
converge on the same canonical base, and derivative packages name their exact
parent package. Cast bases also carry the authoritative `primary_age_id`;
props package only authored modes; locations package only complete authored
radial/orbital view cells.

Missing/orphan age or state parentage is a `Gap`.

### Early deterministic cast checkpoint

The same compiler powers the early entity checkpoint:

```python
compile_packages(store, scope=scope, families={"cast"})
```

`write_cast_checkpoint()` exposes it as an observable artifact. This is not a semantic wave or second compiler.

## Clip / Video package

One package per **Video Agent-authored clip**. Packaging never chooses the partition. #44 remains authoritative for clip ownership, frame order, duration/extension, timeline, dialogue/performance timing, tail visibility and Arc/Movement/presence continuity.

The compiler only validates that authored plan, substitutes exact canonical dialogue, resolves canonical speaker/voice, appends authored Audio FX in authored order, and mechanically resolves graph bindings explicitly named by consumed final Frames.

For Video v2, Clip Planner authors two distinct things. `frames[]` is the exhaustive, exact-once ownership partition; its first row is the semantic `opening_anchor`. Packaging mechanically copies the complete authored details of every owned frame into `anchor_contexts` and exposes the first as `opening_anchor_context`, so Morpheus always has the textual starting condition without requiring pixels. Separately, `references.required[]` and `references.optional[]` contain only image-conditioning references the Planner deliberately selected. Each reference row is exactly `{reference_id, role, required}` using the closed role vocabulary. Either list may be empty. Packaging preserves bucket membership/list order and never selects, ranks, assigns numeric priority, or fills a missing row.

If exact text, canonical speaker, complete voice, frame references, surface bindings, or structural clip truth cannot be resolved, the package remains inspectable but has `provider_ready: false` and no provider prompt.

Scoped package compilation preserves the scoped store/view. Identical canonical ids in different media branches are never resolved by unscoped lookup.

## Comic Page package

Public ontology:

```text
page_
  -> panel_
```

One `comic_page` package contains its authored Panels in explicit `delivery_order`. Panel `description` is the exact renderer field. Dialogue placement and lettering mode must be explicitly authored on that Panel. Missing/duplicate order, unplaced page dialogue, malformed lettering, unresolved text/speaker/surface, or unusable visual prompt becomes a `Gap` and keeps the page non-provider-ready. Packaging never substitutes cid/index sorting, injects a line into another panel, chooses `balloon`, or promotes another field into `description`.

## Compiler and handoff output

Confirmed families are `cast`, `frame`, `clip`, and `comic`. Default aggregation returns one `storyatom.generation_packages.v1` object containing `packages[]` beside `gaps[]`, so partial success cannot masquerade as a complete handoff.

`storyatom.package.handoff` is the service-facing artifact API:

- `write_cast_checkpoint(...)` → early cast package artifact;
- `write_generation_handoff(...)` → final aggregate artifact.

Scope names are validated before path construction. Writes are atomic. Handoff failures propagate rather than disappearing inside optional wiki/media error handling. The production Wave-8 `write_graph` entrypoint is read-only against the Store and invokes this mandatory handoff exactly once after optional projections.

`packages[]` list order is the executable wire order. For clips, it mechanically composes explicit authored container position with each Clip Planner's container-local sequence; package `sequence` is never renumbered into a compiler-owned global cut.

Graph-native renderer references expose exact authored fields: `prop_` / `loc_` / `subloc_` use `description`, `mode_` uses `appearance`, and a location tour uses the exact authored `radial[view]` or `orbital[view]` value. Missing fields are blockers. Packaging and Morpheus do not join aliases or synthesize cross-node prose.

## Explicitly deferred

Not defined here:

- standalone `sound_package`;
- location base/variant package family;
- prop base/variant package family.

Do not invent those contracts inside the compiler merely because a downstream service may eventually want them.
