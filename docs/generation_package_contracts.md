# Generation Package Contracts

This document is the evolving northstar for Story Atom's deterministic package layer.

## Core boundary

Story Atom does **not** generate media. Media generation belongs to separate service providers.

The package layer is not a semantic wave and not an agent wave. It is a deterministic compile/organization step over the finished authored graph.

Northstar:

> **The graph is authored truth. Packages are deterministic, generation-ready handoff views that gather and organize already-authored graph fields without interpretation, invention, summarization, or artistic decision-making.**

If packaging would need to decide an emotion, movement, composition, visibility choice, clip boundary, duration, dialogue performance, wardrobe state, or any other authored fact, that is an upstream graph gap. Packaging must report the missing dependency rather than repair it creatively.

## Entity identity rule

Generation packages do not mechanically expand entity descriptions into frame prompts.

Once a cast, location, prop, extra, or crowd has an associated reference image/asset, that visual reference is generation truth. Canonical entity names/labels link the prompt to those references.

Therefore frame prompt compilation uses entity names only where names naturally occur in authored prose. It must not inject:

- cast physical descriptions;
- genotype or `spc_` prose;
- `age_` body descriptions;
- face/build/hair/permanent-colour descriptions;
- `xtr_` appearance descriptions;
- `crd_` appearance descriptions;
- location architecture/material descriptions;
- prop construction/material descriptions;
- `state_` description expansion;
- `mode_` description expansion.

Those facts remain graph/entity/reference concerns, not frame-prompt ingredients.

# Confirmed package: image/frame package

## Ownership and ordering

The image package is organized one entry per authored `frame_`.

All delivered frames are additionally assigned one global sequential package order `1..X` across the finished piece, while retaining their canonical chunk-local frame ids and container relationships.

Each frame entry keeps structured metadata for graph/application use and one plaintext visual prompt string for handoff to an image-generation service.

## Frame metadata

Metadata should carry at least:

- global sequence number;
- `frame_id` / canonical frame `cid`;
- container id;
- scene id where applicable;
- beat id where applicable;
- event / panel / shot linkage as applicable;
- underlying `chr_` linkage where available;
- location id;
- sublocation id where applicable;
- `view`;
- subjects, by canonical ids;
- cast `age_id` assignments;
- cast `state_id` assignments from state tracker;
- `xtr_` / `crd_` subject ids where represented;
- props, by canonical ids;
- prop `mode_id` assignments from state tracker;
- state-tracker carried relationships;
- movement / motion-phase provenance;
- palette-role provenance;
- other canonical references useful for trace/debugging.

Metadata is sufficient for entity identity and asset lookup. Do not redundantly print these identity fields into the prompt string unless an upstream authored prose field already naturally names the entity.

## Exact frame prompt-string inputs

The frame prompt string is deliberately small. It compiles only renderer-facing authored visual instruction.

### From `frame_agent`

Include:

1. `shot`
2. `angle`
3. `composition` — this is the **main image prompt body**
4. `focus`

Do not separately print location, view, subjects, props, motion phase, dialogue, or palette roles. Those remain metadata/provenance.

### From `blocking_agent`

Include all renderer-facing per-frame blocking/staging details for that frame, including visible body/prop placement, pose, body orientation to camera, gaze, relative placement, visible fixture relationships, and frame-specific stage-relative/crop-grounded staging. Do not inject hidden/offscreen tracking. Chunk bearing is metadata/internal geometry unless already expressed in staging prose.

### From `atmosphere_agent`

Include `hour`, `light`, `shadow`, `temperature`, `air`, `mood`, `palette_shift`, `weather`, and `scene_condition` / `progression` only where materially applicable. Do not include `inherited_from`.

### From `state_tracker_agent`

No state-tracker fields are mechanically printed into the frame string. State tracker is metadata/reference resolution only: subject age/state, prop mode, carried, and continuity assignments.

## Frame prompt shape

```text
Shot: <frame.shot>
Angle: <frame.angle>

<frame.composition>

Focus:
<frame.focus>

Blocking:
<complete per-frame renderer-facing blocking prose>

Lighting:
Hour: <hour>
Light: <light>
Shadow: <shadow>
Temperature: <temperature>
Air: <air>
Mood: <mood>
Palette shift: <palette_shift>

Weather:
<weather>

<scene_condition / progression only when materially applicable>
```

Never mechanically inject entity physical descriptions, genotype/species, age/body prose, state/mode descriptions, location/prop descriptions, Arc/Chrono/thematic prose, dialogue/voice/SFX/ambience/music, or internal provenance fields.

# Confirmed package family: cast base + cast variants

```text
cast_base_package
  -> cast_variant_package(age)
       -> cast_variant_package(state)
```

`cast_base_package` defines the root visual identity; `cast_variant_package` defines one derived visual variant. Every variant is stateless and names an explicit parent reference.

Common cast base fields: `package_id`, `package_kind: cast_base`, `cast_id`, canonical name, `source_mode: generated|supplied`, exactly one `primary_age_id`, child age-variant ids, provenance/reference metadata. Voice fields are excluded from cast visual packages.

Generated base includes the full canonical visual construction truth needed to establish the character: applicable genotype/species baseline, permanent build/body, face, hair, permanent coloration/surface, permanent marks/features, broad visual bearing, and primary age selection.

Supplied base treats user reference asset(s) as physical truth and must not serialize competing genotype/species/body/face/hair/color reconstruction prose.

`cast_variant_package` common fields: `package_id`, `package_kind: cast_variant`, `variant_kind: age|state`, `cast_id`, canonical name, `parent_package_id`, explicit parent reference/output binding, `target_age_id`, optional `target_state_id`, deterministic delta prompt/instructions, provenance metadata.

Age variants contain parent visual reference + only canonical age-specific differences. State variants always derive from the relevant age variant and contain parent age reference + target state + wardrobe/grooming/temporary appearance delta. Do not re-expand the full physical identity after a parent visual exists.

Every variant must execute independently with its declared parent reference. No hidden provider state, conversational memory, or implicit prior prompt is allowed.

# Confirmed package: clip / video package

The video package is organized one entry per authored Video Agent clip. Frame images are the visual anchors; the Video Agent prompt is the motion/performance glue that explains how those referenced frame images live, move, speak, react, and transition through time.

## Ownership and ordering

- one package entry per authored clip;
- global clip sequence `1..X`;
- retain `clip_id` plus container/scene/beat/`chr_` relations;
- structured metadata plus one plaintext primary prompt and optional extension prompt;
- referenced frame images/assets supplied separately in `frames_consumed[]` order.

## Clip metadata

Carry global sequence, clip id, container/scene/beat ids, represented `chr_`, `frames_consumed[]`, primary duration, extension required/duration/tail metadata, extension-required-visible cast, visible/referenced cast with active age/state, represented `xtr_`/`crd_`, visible props with modes, location/sublocation, dialogue + speaker ids, movement ids, arc ids as provenance/context, SFX/ambience ids, and trace/debug refs.

## Plaintext prompt assembly

Take the Video Agent primary/extension prompt exactly as authored. Do not rewrite or summarize it. It is the temporal direction sheet and may carry camera style/behavior, dialogue timeline refs, detailed motion/performance breakdown, facial expression/gaze, reactions, choreography/performance notes, continuity instructions, and frame transition/reach instructions.

Packaging adds only deterministic transformations:

1. Replace every authored `dlg_` / `dlgx_` tag with exact canonical dialogue text while preserving timing/speaker. Keep ids in metadata.
2. Append `Speaker Voice Details` for every speaker, resolving canonical pitch/timbre/tone/delivery and legitimate age-stage variation.
3. Append `Audio FX` at the bottom using already-authored SFX/ambience in authored temporal order.

Conceptual order:

```text
<Video Agent prompt with dlg_/dlgx_ replaced by exact text>

Speaker Voice Details
<canonical voice blocks>

Audio FX
<authored SFX / ambience>
```

Apply the same deterministic rules to an authored extension prompt while preserving extension duration/local timeline and continuity semantics.

Never mechanically inject cast/body/species/genotype/age physical prose, state prose, extra/crowd appearance prose, location/prop construction prose, raw Arc/Chrono/thematic prose, or any new restaging instructions. The provider receives referenced frame images/assets separately.

Packaging may gather/order/resolve/validate. It may not choose clip boundaries, durations, extensions, frame order, camera/movement/performance, dialogue timing, voice performance, SFX, or staging.

# Remaining package work

Confirmed:
- image/frame package;
- cast base + cast variant package family;
- clip/video package.

Next package requiring real collaborative design:
- `comic_package`.

Lower priority and safe to defer until needed:
- `sound_package`;
- location base/variant family;
- prop base/variant family;
- generation manifest/index.
