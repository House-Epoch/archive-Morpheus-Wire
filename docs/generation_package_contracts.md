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

Provider prompts and reference metadata are separate concerns. Structured binding metadata is the canonical manifest Morpheuse Wire uses to resolve real production assets.

Picture/clip bindings may contain:

- `{cast_id, age_id, state_id, condition_state_ids[]}`;
- manifested `xtr_` / `crd_`;
- `{prop_id, mode_id}` where an authored mode selection exists;
- location / sublocation;
- carried relationships;
- canonical `chr_`, `mov_`, `arc_`, dialogue, and trace provenance.

An empty `state_id` means no authored wardrobe state applies and the age/base reference is the visual binding. An empty `mode_id` means no authored event-level mode selection exists and Morpheus binds the base prop reference. Packaging never guesses either one.

The compiler derives picture/clip bindings only from **final authored manifestation**. It never walks raw Presence `applies[]` to resurrect a body Frame or Panel chose not to show.

### Current appearance-resolution authority

`state_tracker_agent` is retired. Appearance truth is authored by `states_agent` as canonical `state_` / `state_trigger_` nodes with event applicability. `storyatom.package.surface` resolves those authored states mechanically for a picture. Package compilation consumes that resolved surface; older nested `state` picture patches remain compatibility fallback only.

Once a visual reference exists, entity construction prose is not mechanically expanded into frame, panel, or video prompts. A reference plate and a second textual reconstruction are competing truths.

## Frame / Image package

One package per authored `frame_`, globally sequenced while retaining canonical ids and graph relations.

Provider-facing prompt is limited to renderer-facing authored visual prose:

```text
Shot: ...
Angle: ...

<frame.composition>

Focus:
...

Blocking:
...

Lighting:
Hour: ...
Light: ...
Shadow: ...
Temperature: ...
Air: ...
Mood: ...
Palette shift: ...

Weather:
...

<scene_condition / progression when authored>
```

Nested Atmosphere patches are unpacked field-by-field. Provenance such as `inherited_from` is never stringified into the provider prompt.

State, age, presence, prop mode, Movement, Arc, Chrono, dialogue, voice, SFX, and other provenance remain metadata/reference binding unless an upstream renderer-facing field already authored them as visual prose.

A frame with no usable renderer-facing prompt or no age binding for a manifested cast member remains inspectable but has `provider_ready: false`.

## Cast Base + Variants

```text
cast_base_package
  -> cast_variant_package(age)
       -> cast_variant_package(state)
```

`cast_base_package` establishes root visual identity.

- `source_mode: generated` carries canonical permanent construction truth needed to establish the root image.
- `source_mode: supplied` treats supplied reference assets as physical truth and carries no competing body/face/hair/color reconstruction.
- voice is excluded from visual package deltas.

Every declared `age_` becomes a stateless variant from the explicit base parent. Every canonical `state_` derives from its authored `age_id` variant and carries only state-level visual delta such as wardrobe, temporary condition, and carried objects.

A missing age node or parent is a `Gap`, never an inferred variant.

### Early deterministic cast checkpoint

Cast packages use the same compiler as the final manifest:

```python
compile_packages(store, scope=scope, families={"cast"})
```

`write_cast_checkpoint()` exposes this as an observable artifact once required entity/state truth is ready. This is a deterministic checkpoint, not a semantic wave or second compiler.

## Clip / Video package

One package per **Video Agent-authored clip**. Packaging never chooses the partition.

Issue `#44` remains authoritative for:

- `frames_consumed[]`;
- clip boundaries;
- primary duration;
- extension decision/duration;
- unified timeline;
- dialogue timing;
- camera/performance timing;
- tail-visible cast;
- Arc/Movement/presence continuity context.

The compiler only:

1. validates the authored clip plan structurally;
2. replaces `dlg_` / `dlgx_` tokens with exact canonical text;
3. resolves every dialogue token to its canonical speaker;
4. appends complete canonical `Speaker Voice Details`;
5. appends already-authored Audio FX in authored order without deduplicating;
6. gathers structured reference bindings from the clip's consumed final frames.

```text
<Video Agent-authored direction sheet with exact dialogue text>

Speaker Voice Details
<canonical pitch/timbre/tone/delivery>

Audio FX
<authored ordered FX / ambience>
```

If exact text, canonical speaker, complete voice, frame references, or the structural clip plan cannot be resolved, the package remains inspectable but has `provider_ready: false` and no provider prompt.

Scoped package compilation preserves the scoped store/view. Identical canonical ids in different media branches are never resolved by unscoped lookup.

## Comic Page package

One `comic_page` package per authored `page_` in reading order.

```text
page_
  -> panel_
```

`panel_` is the comic picture unit. Legacy comic `frame_` compatibility nodes are never exposed as a second public picture hierarchy.

Page metadata preserves number/side/spread, required `tiling`, budgets, lettering count, turn hook/payoff, event/dialogue/Movement/disclosure provenance, and the reference-binding union from final panels.

Every panel entry carries authored `delivery_order`, size/shape, source events/place, final reference bindings, Movement/active Arc provenance, motion phase/gutter metadata, visual prompt, exact structured dialogue lettering, and visual `sfx_lettering[]`.

Missing/duplicate panel order, orphan panels, malformed dialogue, missing canonical text/speaker, or an unusable panel prompt produce explicit gaps and keep the page non-provider-ready. Packaging never falls back to cid sorting as a substitute for authored order.

The visual prompt is `panel.description` plus renderer-facing Blocking and Atmosphere only. Raw Arc, Movement, Chrono, dialogue, voice, state descriptions, and auditory SFX are not mechanically expanded into it.

## Compiler and handoff output

The compiler supports the confirmed families:

```text
cast
frame
clip
comic
```

Default aggregation returns:

```json
{
  "format": "storyatom.generation_packages.v1",
  "families": ["cast", "clip", "comic", "frame"],
  "package_count": 0,
  "packages": [],
  "gaps": []
}
```

Successful packages and unresolved gaps live together so a partial compile cannot masquerade as a complete production handoff.

`storyatom.package.handoff` is the service-facing artifact API:

- `write_cast_checkpoint(...)` → early cast package artifact;
- `write_generation_handoff(...)` → final aggregate artifact.

These writers do **not** swallow exceptions. A missing handoff file cannot silently stand in for an empty package set. Legacy wiki/media rendering may remain soft-failure for optional presentation artifacts; Morpheus must consume the explicit handoff API.

## Explicitly deferred

Not defined here:

- standalone `sound_package`;
- location base/variant package family;
- prop base/variant package family.

Do not invent those contracts inside the compiler merely because a downstream service may eventually want them.
