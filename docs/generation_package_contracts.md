# Generation Package Contracts

## Northstar

Story Atom authors canonical graph truth. It does not generate media.

> **Packages are deterministic, generation-ready handoff views over already-authored graph truth. They gather, dereference, validate, order, and serialize. They never interpret, invent, summarize, rank, repair, restage, or make an artistic decision.**

When a package cannot be completed without choosing a creative fact, the compiler emits an explicit `Gap` and leaves that package non-provider-ready.

The authority chain is already settled upstream:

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

Provider prompts and reference metadata are separate concerns.

For final pictures and clips, structured metadata preserves the exact authored bindings required by Morpheus or another execution service:

- `{cast_id, age_id, state_id}`;
- manifested `xtr_` / `crd_`;
- `{prop_id, mode_id}`;
- location / sublocation;
- carried relationships where relevant;
- canonical `chr_`, `mov_`, `arc_`, dialogue, and trace provenance.

The compiler derives picture/clip binding sets only from **final authored manifestation**. It never walks raw Presence `applies[]` to resurrect a body that Frame or Panel chose not to show.

Once a visual reference exists, entity construction prose is not mechanically expanded into frame, panel, or video prompts. A reference plate and a second textual reconstruction are competing truths.

## Confirmed package family: Frame / Image

One package per authored `frame_`, globally sequenced while retaining canonical ids and graph relations.

The provider-facing visual prompt is limited to authored renderer-facing visual prose:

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

State, age, presence, prop mode, Movement, Arc, Chrono, dialogue, voice, SFX, and other provenance remain metadata/reference binding unless an upstream renderer-facing field already authored them as visual prose.

## Confirmed package family: Cast Base + Variants

```text
cast_base_package
  -> cast_variant_package(age)
       -> cast_variant_package(state)
```

### Base

`cast_base_package` establishes root visual identity.

- `source_mode: generated` may carry canonical permanent construction truth needed to establish the root image.
- `source_mode: supplied` treats supplied reference assets as physical truth and carries no competing body/face/hair/color reconstruction.
- voice is not part of the visual package.

### Age variant

Every declared `age_` becomes a stateless variant from the explicit base parent. It carries only the authored age-stage visual delta. Canonical voice variation is not serialized into the visual delta.

### State variant

Every `state_` derives from its explicitly authored `age_id` variant, never directly from the base. It carries only state-level visual delta such as wardrobe, grooming/temporary condition, and carried objects where authored.

A missing age node or missing parent relationship is a `Gap`, never an inferred variant.

## Confirmed package family: Clip / Video

One package per **Video Agent-authored clip**. Packaging never chooses the partition.

#44 remains authoritative for:

- `frames_consumed[]`;
- clip boundaries;
- primary duration;
- extension decision/duration;
- unified timeline;
- dialogue timing;
- camera/performance timing;
- tail-visible cast;
- Arc/Movement/presence continuity context.

The package compiler only:

1. validates the authored clip plan structurally;
2. replaces `dlg_` / `dlgx_` tokens with exact canonical text;
3. appends complete canonical `Speaker Voice Details`;
4. appends already-authored Audio FX in authored order;
5. gathers structured reference bindings from the clip's consumed final frames.

Conceptual provider prompt:

```text
<Video Agent-authored direction sheet with exact dialogue text>

Speaker Voice Details
<canonical pitch/timbre/tone/delivery>

Audio FX
<authored ordered FX / ambience>
```

If exact dialogue, canonical voice identity, or the structural clip plan cannot be resolved, the package remains inspectable but is marked `provider_ready: false`; no provider prompt is emitted. Raw dialogue ids are never handed to a provider as if they were spoken words.

## Confirmed package family: Comic Page

One `comic_page` package per authored `page_` in reading order.

Public ontology:

```text
page_
  -> panel_
```

`panel_` is the comic picture unit. Legacy comic `frame_` compatibility nodes are never exposed as a second public picture hierarchy.

### Page

Page metadata preserves authored layout/rhythm truth including:

- number / recto-verso / spread;
- required `tiling`;
- panel and balloon budgets;
- lettering count;
- turn hook/payoff;
- events, dialogue, Movement, disclosure provenance;
- structured reference-binding union derived from final panels.

`tiling` is authored by Page. Packaging never reconstructs it from `panel_budget` because equal counts can represent different layouts.

### Panel

Every ordered panel entry carries:

- id/order/size/shape;
- source events and location;
- exact final reference bindings;
- Movement and active Arc provenance;
- motion phase and gutter metadata;
- visual prompt;
- exact structured dialogue lettering;
- visual `sfx_lettering[]`.

The visual prompt is `panel.description` plus renderer-facing Blocking and Atmosphere only. Raw Arc, Movement, Chrono, dialogue, voice, ids, state descriptions, and auditory SFX are not mechanically expanded into it.

Comic dialogue is exact canonical lettering data, not audio. Missing text or speaker makes the page non-provider-ready and produces a `Gap`.

## Compiler output

The store-wide compiler emits one artifact:

```json
{
  "format": "storyatom.generation_packages.v1",
  "package_count": 0,
  "packages": [],
  "gaps": []
}
```

Successful packages and unresolved gaps live together so a partial compile cannot masquerade as a complete production handoff.

## Explicitly deferred

Not defined by this PR:

- standalone `sound_package`;
- location base/variant package family;
- prop base/variant package family;
- generation manifest/index beyond the current aggregate package artifact.

Do not invent these contracts inside the compiler merely because a downstream service may eventually want them.
