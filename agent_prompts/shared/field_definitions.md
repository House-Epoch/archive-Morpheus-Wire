# Field Definitions — Stage 2 authoring targets

Single source of truth for what each author-target field means. Agents
reading this should treat the definition as the contract for what
they're producing. Where a definition is empty, the field is still
defined by its name + type in the schema; expand here when authored.

See `pipeline/graph/schema.py` for the structural definitions
(active vs deprecated) and `pipeline/graph/schema_support.py` for
the sub-node shapes.

---

## Authoring posture (positive direction)

Every field below is a slot the renderer or downstream agent will read
on every relevant pass. Your job is positive — emit values that move
the render forward — not defensive. When a value is genuinely unknown,
infer from context rather than omitting; an honest concrete value
beats a missing field every time.

For each field:

- **YOU DO** populate the value with concrete, render-ready content
  that matches the type and scope the field describes.
- **YOU DO** prefer specifics over labels (`carved peony lattice door
  with iron rivets` over `a door`; `5'10" lean-muscular with
  forward-shouldered default posture` over `tall`).
- **YOU DO** lead descriptive fields with `material + color + scale +
  one era-anchoring detail` so the renderer has enough to compose
  from.
- **YOU DO NOT** invent fields not in the schema. Extra keys get
  dropped at deserialization.
- **YOU DO NOT** repeat world-level fields on entities — era,
  culture, technology, principles are inherited by cast / location /
  prop nodes automatically.
- **YOU DO NOT** leak subjects into atmospheric/style fields (see
  `WorldContext.era`, `culture`, `visuals` below). Subjects belong
  on their dedicated nodes.

When in doubt, emit the more-specific value and let downstream
validation flag drift. Missing values are the failure mode; over-
specific values are the recovery mode.

---

## Ownership hierarchy and composite IDs (read first)

Three nested ownership chains govern how the graph addresses everything
the renderer draws. Every nested entity has a canonical composite
identifier formed by joining its owner-chain tags with single
underscores — these composite IDs are **internal graph identifiers**
(see the helpers below), NOT authoring tokens. Every live authoring
schema expects the **bare root id** in id slots; never emit a composite
id where a `cast_id` / `prop_id` / location id is asked for.

| Owner chain | Tiers | Canonical ID format | Example |
|---|---|---|---|
| **Cast → Age → State** | 3 | `<cast_id>_<age_tag>_<state_tag>` | `cast_mei_default_base`, `cast_mei_child_8_travel_robe` |
| **Location → Sub-location → Landmark** | 3 | `<location_id>_<sublocation_tag>_<landmark_tag>` | `loc_kitchen_pass_window_warming_lamps` |
| **Prop → State** | 2 | `<prop_id>_<state_tag>` | `prop_lantern_lit`, `prop_lantern_broken` |

### Cast → Age → State

1. The **cast** owns the **age**. Every age period lives nested under its
   containing cast via `CastNode.age_variants[tag] = CastAgeVariant`.
2. The **age** owns the **state**. Every wardrobe / condition state lives
   nested under its containing age via
   `CastAgeVariant.states[tag] = CastStateVariant`.
3. The default age tag is the literal string `"default"`. States on the
   legacy `CastNode.state_variants` map belong to that synthetic age —
   a base state's canonical id is `<cast_id>_default_<state_tag>`.

When referring to a cast in any frame, beat, or context-pack output,
use the **bare `cast_id`** and pin which age and state are showing
through the bundle's dedicated fields: `active_age` (usually
`default`) and `active_state_tag`. The composite `cast_age_state`
form is how the graph layer indexes the variant internally — the live
strict schemas reject it in id slots, so never write
`cast_mei_default_base` where `cast_mei` is expected.

### Location → Sub-location → Landmark

1. The **location** owns the **sub-location**
   (`SubLocationNode.parent_location_id`).
2. The **sub-location** owns the **landmark**
   (`SubLocationNode.landmarks[]`).
3. Locations without an explicit sub-location use the synthetic
   sub-tag `"default"` — `<location_id>_default` is the implicit
   single-room sub-location identifier.

### Prop → State

1. The **prop** owns the **state**
   (`PropNode.state_variants[tag] = PropStateVariant`).
2. Props in their pristine / default condition use the state tag
   `"base"` — `<prop_id>_base` is the implicit baseline.

Composite-ID helpers live in `pipeline/graph/schema_support.py`:
`cast_state_composite_id`, `sublocation_composite_id`,
`landmark_composite_id`, `prop_state_composite_id`.

---

## WorldContext

The three aesthetic-only fields — **era**, **culture**, **visuals** —
are **style modifiers**, never subjects. The renderer concatenates
them into the world-grounding prompt that prefixes every reference and
frame prompt downstream. Anything you put in them rides on every
render — so they must describe the FEEL of the period and culture
(palette, lighting tendencies, ornament register, atmospheric quality),
never name people, occupations, animals, garments, props, signage,
vehicles, weapons, foods, or instruments. Concrete subjects and objects
belong on their dedicated nodes (`CastNode`, `CastStateVariant`,
`PropNode`, `LandmarkRecord`, `LocationNode`).

- **era** — aesthetic-only time anchor. Author the period's
  atmosphere, not its inventory.
  - ✓ `late-Tang dusk lantern light`, `1890s gaslit industrial chill`,
    `near-future neon dawn`, `Wessex pre-conquest hearth austerity`.
  - ✗ `late-Tang merchant`, `Victorian gas lamp`, `Edo samurai katana`
    — any of these risks the model drawing the named item as a frame
    subject.
- **culture** — aesthetic-only cultural grounding. Author the cultural
  register — formality, restraint, ornamentation, palette — not its
  catalogue of things or people.
  - ✓ `restrained imperial Han elegance`, `pre-Revolution Parisian
    salon refinement`, `post-Empire Wessex hearth austerity`.
  - ✗ `Tang court courtesan`, `Parisian baker with baguette`,
    `Wessex shield-bearer` — same subject-leak risk as `era`.
- **technology_level** — what tech is plausibly present (`Tang-era
  crafts only — no gunpowder, no clockwork`). A constraint on
  downstream prop / setting choices; itself never rendered.
- **world_description** — 2–3 sentence world summary the renderer reads
  as global vibe. Subjects, factions, and named people may appear here
  only as background context — never as visual targets.
- **architecture_style** — building / interior visual baseline
  (`traditional Tang wooden courtyard with paper screens`). Locations
  inherit this.
- **principles** — explicit world rules, magic systems, or societal
  norms that constrain story events.
- **species_records** — list of `SpeciesRecord`. Declare here whenever
  any cast carries `species` != `"human"`. Renderer reads each record's
  `anatomy` as the species biology baseline before applying wardrobe.

## ProjectNode

- **project_id** —
- **title** —
- **pipeline** —
- **creative_freedom** —
- **creative_freedom_permission** —
- **creative_freedom_failure_modes** —
- **dialogue_policy** —
- **frame_budget** —
- **output_size** —
- **output_size_label** —
- **frame_range** —
- **scene_range** —
- **media_style** —
- **media_style_prefix** —
- **aspect_ratio** —
- **extra_details** —
- **source_files** —

## VisualDirection

- **media_style** —
- **style_prefix** —

## CastNode

- **cast_id** — stable tag, lower_snake. Used as the primary handle in every downstream reference.
- **name** — display name as the audience hears it.
- **display_name** — what the studio UI shows (defaults to `name`).
- **source_name** — original spelling from the source script (kept for forensics).
- **entity_type** — always `cast` for `CastNode`.
- **species** — defaults to `"human"`; for non-human cast set this to a tag declared in `WorldContext.species_records` (e.g. `twilek`, `vulcan`, `dragon`). `CastIdentity.species` carries the same resolved tag so the renderer locks biology before any age or state pass.
- **age** — concrete age or age band (`16`, `mid_30s`, `young_adult`, `elderly`). This is the **default age** the composite renders and the active age every frame inherits unless a variant overrides.
- **age_variants** — `dict[tag → CastAgeVariant]`. The second tier of the cast→age→state ownership chain — every age period this cast steps through. The **cast owns the age**, the **age owns its states**, and every state is addressed by the composite ID `<cast_id>_<age_tag>_<state_tag>`. Declare a variant here whenever a flashback, time-skip, or parallel-lineage scene shows this cast at a non-default age; declare its `states` map so each age has its own wardrobe set. Phase 4 renders a CastIdentity image for each age first, then renders each age-owned CastStateVariant from that age identity lock.
- **identity** — `CastIdentity` sub-node. The detailed physical fields (head, eyes, hair, face, build, etc.). `age_descriptor` here is the legacy field; the top-level `age` above wins when both are present.
- **state_variants** — `dict[state_tag → CastStateVariant]`. The cast's default-age states (the synthetic age tag `default` in the composite id). Each entry is a **temporal slice of how the cast appears clothed** at a specific stretch of the story — wardrobe + condition + accessories at that moment. A cast at one age commonly has 1–5 states (base + work uniform + ceremony + injured + soaked, etc.). **The cast-state is the addressing primitive** — every frame's `cast_visible[*].state` references a tag here, and downstream context packs treat the composite `<cast_id>_<age_tag>_<state_tag>` as the unit, never a bare `cast_id`.

## CastIdentity

- **species** — resolved biological tag copied from `CastNode.species`; this is part of identity, not wardrobe or state.
- **age_descriptor** —
- **gender** —
- **ethnicity** —
- **head** — head shape description
- **eyes** — eye color and shape
- **hair** — hair description
- **face** — face shape and qualities / complexion
- **build** — overall body appearance and size
- **stature** — posture and poise
- **upperbody** — description of upper body measurements: shoulders, torso, chest
- **lowerbody** — description of lower body: length, thickness, general build
- **skin** — tone and quality of skin
- **hair_length** — length of hair compared to body
- **hair_style** — style description
- **hair_color** — hair color

## CastStateVariant

A **CastStateVariant is a temporal slice of the cast's visible look** —
how the cast appears clothed during a specific stretch of the story.
The third tier in the cast→age→state ownership chain. Every state is
addressed by the composite id `<cast_id>_<age_tag>_<state_tag>`; the
synthetic age tag `default` holds the cast's default-age states.

A cast at one age commonly has 1–5 states: a base (most-common
appearance), plus one per visibly distinct look the cast takes through
the story (work uniform during a shift, ceremony attire, injured,
soaked, etc.). States are not personalities or moods — they are
*outfit + condition + accessory at a specific time*.

- **parent_node_id** — cast_id this state belongs to.
- **state_tag** — lower_snake tag uniquely identifying this state on the cast (`base`, `work_grill`, `injured`, `ceremony_dais`, `arrival_robe`).
- **description** — 1–2 sentences: **when in the story** this state applies and what the audience sees that's distinct from the cast's base look. E.g. "On-shift line cook; sweat-streaked apron over kitchen tee", "Wedding day; red silk bridal robe with phoenix embroidery at the hem", "After the fall; left sleeve torn, blood streaking forehead".
- **clothing** — full wardrobe roll-up for this state (specific material + color + cut, comma-joined when summarising).
- **top** — torso garment **as worn in this state**. Be specific: `red_silk_bridal_robe`, not `robe`.
- **bottom** — legwear in this state (skirt, trousers, etc.) — specific material + cut.
- **headwear** — hat, hood, hairpiece, or `none`.
- **footwear** — shoes / boots / barefoot — specific.
- **accessory** — what's worn or carried that pins this appearance to its context (apron, name tag, dance bag, work-belt, lantern).
- **condition** — overall state of the look (`clean`, `wet`, `bloodied`, `ash_streaked`, `sweat_damp`, `dust_streaked`) plus accessory notes. This is the time-bound texture layer.
- **derived_from** — parent state if this one is a delta off another (defaults to `base`).
- **trigger_frame** — the frame_id where this state begins to apply (cast continues in this state until another state's trigger fires).

## CastAgeVariant

An age period of a cast member — the **second tier** in the
cast→age→state ownership hierarchy. The cast owns the age; the age
owns its states. Canonical state ID inside this variant is
`<cast_id>_<this.tag>_<state_tag>`.

Declare an age variant when the source shows the cast at a non-default
age (flashback, time skip, parallel-lineage epilogue). The variant's
own `states` then describe **how the cast appears clothed at different
times within that age** — a child variant might carry an
`arrival_robe` state and a `lesson_robe` state distinct from anything
the adult-default cast wears.

- **tag** — lower_snake age tag (`default`, `child_8`, `elder_70`, `mid_career`). The default-age states (those that currently live on `CastNode.state_variants`) belong to the synthetic age tag `default`.
- **owner** — optional cross-cast owner. Leave empty (`""`) in the overwhelming common case — the variant belongs to its containing cast by virtue of nesting. The field stays available only for the narrative edge case where another cast in the project is the authoritative owner of this age period; agents do NOT need to populate it.
- **summary** — 1–2 sentences identifying the variant: when in the story it applies and what's visually distinct.
- **height** — `short | medium | tall` (or specific cm).
- **build** — `slim | average | stocky | muscular | gaunt | round`.
- **hair_length** — `bald | short | medium | shoulder | long | floor_length`.
- **hair_color** — concrete color word.
- **states** — `dict[state_tag → CastStateVariant]`. The **third tier** of the ownership chain — the wardrobe/condition slices this cast steps through *while at this age*. Each state's canonical addressable identifier is `<cast_id>_<this.tag>_<state_tag>`. Declare states here whenever the cast wears something distinct at this age (a child variant in child-sized travel robes, an elder variant in mourning whites, etc.).

## SpeciesRecord

A non-human species declared under `WorldContext.species_records`. Cast
members reference one of these by tag via `CastNode.species`.

- **tag** — lower_snake species tag (`twilek`, `vulcan`, `dragon`).
- **anatomy** — concrete anatomical baseline (`head tendrils replacing hair, baseline humanoid stature`, `pointed ears + raised brow ridge, baseline humanoid stature`). The renderer reads this as the biology lock before applying state-specific wardrobe.

## LocationNode

The **first tier** of the location→sublocation→landmark ownership
hierarchy. Sub-locations live in the flat `NarrativeGraph.sublocations`
registry but parent-link to this location via
`SubLocationNode.parent_location_id`. Each landmark inside a
sub-location is addressable via the composite ID
`<location_id>_<sublocation_tag>_<landmark_tag>`.

- **location_id** — stable lower_snake tag (`loc_kitchen`, `loc_courtyard`). Used as the root prefix in every composite ID rooted at this location.
- **name** — display name.
- **entity_type** — always `location`.
- **description** — 2–3 sentences: what's here, how big, what the camera sees on arrival.
- **size** — `small | medium | large` plus a 1-phrase descriptor.
- **structures** — notable landmark-grade features (beds, dressers, doorways) the renderer must include even when no specific frame names them.
- **appearance** — visual baseline: materials, color palette, lighting feel.
- **northfacing** — what is visible looking north from the default vantage.
- **southfacing** — what is visible looking south from the default vantage.
- **eastfacing** — what is visible looking east from the default vantage.
- **westfacing** — what is visible looking west from the default vantage.
- **exterior_view** — what the location looks like FROM OUTSIDE (only meaningful for interior locations).
- **era** (world-lifted) — inherited from `WorldContext.era`; do not author here.
- **culture** (world-lifted) — inherited from `WorldContext.culture`.
- **technology_level** (world-lifted) — inherited from `WorldContext.technology_level`.
- **world_description** (world-lifted) — inherited from `WorldContext.world_description`.
- **architecture_style** (world-lifted) — inherited from `WorldContext.architecture_style`.

## SubLocationNode

The **second tier** of the location→sublocation→landmark hierarchy.
Each sub-location is addressable via the composite ID
`<location_id>_<sublocation_tag>` (where `sublocation_tag` is this
node's `location_id` field — locations within locations share the
field name).

Same fields as `LocationNode`, plus:

- **parent_location_id** — `location_id` of the parent root location. Required — this is the ownership link upward to the location tier.
- **landmarks** — list of `LandmarkRecord`. The **third tier** of the ownership chain. Each landmark's canonical addressable identifier is `<parent_location_id>_<this.location_id>_<landmark.tag>`. Treat landmarks as fixed scenic features the renderer must include and that downstream frame prompts can reference by tag without re-describing.

## LandmarkRecord

Architectural / scenic feature pinned to a sub-location. The renderer
treats each as a fixed visual anchor that must appear in the
location reference image and that frame prompts can reference by tag
without re-describing.

- **tag** — lower_snake landmark tag (`peony_door`, `pass_window`, `red_lantern_row`).
- **visual_description** — 1 sentence: material + color + scale (`carved peony lattice door with iron rivets`, `wide stainless pass window with warming lamps`).
- **wall_or_floor** — placement enum: `north_wall | east_wall | south_wall | west_wall | floor | ceiling | counter`.
- **fixed_or_movable** — `fixed` (architectural — cannot move between frames) | `movable` (furniture — can shift but persists).

## PropNode

The **first tier** of the prop→state ownership hierarchy. Every prop
state is addressable via the composite ID `<prop_id>_<state_tag>`. A
prop's pristine baseline uses the state tag `base` — `<prop_id>_base`.

- **prop_id** — stable lower_snake tag (`prop_lantern`, `prop_tea_set`).
- **name** — display name.
- **entity_type** — always `prop`.
- **description** — 1–2 sentences: what this prop is and why it matters to the story.
- **appearance** — visual baseline: material + color + scale + 1 era-anchoring detail.
- **use** — what the prop does or what it's used for.
- **states** — list of human-readable state labels this prop credibly takes (e.g. `["clean", "loaded", "empty"]`). Authoritative state shapes live in `state_variants`.
- **story_summary** — 1 sentence on narrative role.
- **state_variants** — `dict[state_tag → PropStateVariant]`. The **second tier** of the ownership chain. Each state's canonical addressable identifier is `<prop_id>_<state_tag>`.
- **era** (world-lifted) — inherited from `WorldContext.era`.
- **culture** (world-lifted) — inherited from `WorldContext.culture`.

## PropStateVariant

The **second tier** of the prop→state ownership hierarchy. Each
variant's canonical addressable identifier is `<prop_id>_<state_tag>`.

- **parent_node_id** — `prop_id` this state belongs to.
- **state_tag** — lower_snake state tag uniquely identifying this state on the prop (`base`, `lit`, `broken`, `bloodied`, `wrapped`).
- **name** — display name for the state.
- **description** — 1–2 sentences: when this state applies and what the audience sees that's distinct from base.
- **appearance** — visual delta from base: material change, color change, damage, light state.
- **operation** — what the prop is doing in this state (`actively lit`, `extinguished`, `mid-shatter`).
- **use** — what this state is used for narratively or visually.
- **states** — sub-state labels if the variant itself has further granularity (rare; usually empty).
- **derived_from** — parent state if this is a delta off another (`base`).

## BeatNode (derived from frames)

- **beat_id** —
- **time_of_day** —
- **cast_present** —
- **primary_location** —
- **props_present** —
- **frame_ids** —

## FrameNode

### Core identity

- **frame_id** —
- **scene_id** —
- **sequence_index** —
- **parent_beat_id** —

### Visibility / wiring

- **cast_visible** — list of FrameCastVisible
- **cast_ids** —
- **prop_visible** — list of FramePropVisible
- **prop_ids** —
- **location_id** —

### Dialogue

- **dialogue** — list of FrameDialogueTurn
- **dialogue_ids** —
- **is_dialogue** —
- **text_coordinate** —
- **speaker_tag** —
- **tone_delivery** — how do they say it?
- **dialogue_environment** — medium of the dialogue: in person, over phone, radio, etc.

### Atmosphere + shot

- **background_visual** — the transient HAPPENINGS and atmosphere inside the fixed room ONLY: crowds / background extras, time-of-day light quality, weather / season, ambient motion, and transient aesthetic (haze, dust, festival banners, steam, falling leaves). Authored via the `/:background_visual_description::<sfx>::<atmosphere>=<happenings>` manifest marker and composed on top of the locked location view at prompt-assembly time. It must NEVER name the room itself — walls, windows, doors, architecture, fixtures, furniture, room scale, and which wall/vista is seen are owned by the location reference image. Empty-room test: if it would still be true of the empty room, it does NOT belong here.
- **sfx_description** — what sound can be heard
- **atmospheric_sound_description** — ambient sound description (crowd in cafeteria, birds chirping, etc.)
- **shot_description** — the driving visual prompt for this frame: overall composition, visible action, camera relationship to cast/props/location, screen geography, shot size, lens feel, movement, blocking, eyeline, depth layers, and why this shot was selected.

### Location override (per-frame deviations from base LocationNode)

- **location_condition_modifiers** —
- **location_atmosphere_override** —
- **location_lighting_override** —
- **location_damage_level** —

### Prose origin + timing

- **narrative_beat** —
- **source_text** —
- **time_of_day** — enum: dawn / morning / midday / afternoon / dusk / night
- **framing_tier** — enum: beginning / mid / end

### Reciprocal Keyframe Model + video direction

The frame is a held pose (state); the video clip is the reciprocal motion that
discharges a `rise` or settles a `resolve` and lands on the next frame's pose.

- **frame_state** — the held pose the still depicts; posture/weight/gaze, no
  motion verbs. Feeds the image prompt's HELD POSE section.
- **transition_action** — the single motion the clip carries out of this pose
  toward the next frame's pose. Feeds `rep_video_prompt`. Must start at
  `frame_state`, land on the next frame's `frame_state`, and carry only motion.
- **anchor_role** — `rise` (loaded pose the clip discharges) or `resolve`
  (settled pose whose clip is the coda).
- **rationale** — the agent's reasoning for the role and why the transition is
  physically reachable from this pose and lands on the next pose (cite a physics
  axis). The rationalization step.
- **action_summary** — back-compat alias of `transition_action` (kept in sync).
- **video_optimized_prompt_block** — keyword-dense scene+cast+light line the
  renderer consumes.
- **suggested_duration** — integer seconds (1–10); times the *transition*, not
  the held pose.
- **emotional_arc** — enum rising/falling/static/peak/release; surfaced
  (operational) and aligned with `anchor_role`.

### REP video prompt

- **rep_video_prompt** —

### Advisory continuity hints (inter-frame)

- **sensitivity_hints** — optional `FrameSensitivityHints`. Soft graph
  telemetry the worker may emit alongside its sensitivities for review and
  measurement. Frame prompt assembly does not surface prior-frame hints; the
  authoritative blocking on `cast_visible[*]` remains the only frame-to-frame
  control surface.

### Misc

- **remake** —
- **status** —

## FrameSensitivityHints

Advisory hints for keeping inter-frame transitions clean. Adopted from
PR-86's `FrameSensitivityPack` and reduced to an advisory channel —
the existing per-cast blocking on `FrameCastVisible` remains the
authoritative source.

- **delta_summary** — how this frame differs from the prior frame in one short sentence.
- **suggest_to_next_frame** — what the next frame's agent could do to smooth the transition (`ease distance from full to mid before the dialogue beat lands`). Empty when no nudge is needed.
- **suggest_to_next_kind** — enum: `angle_change | distance_change | focus_shift | cut | none`. Use `none` when no suggestion (the common case).
- **suggest_to_prev_frame** — emit ONLY when this frame's blocking is physically unreachable from the prior frame's choice or breaks a 180-line without a declared cut. Aesthetic preferences are not directives.
- **suggest_to_prev_kind** — enum: `revise_position | revise_facing | add_cut | none`. Default `none`.

## Graph-level

- **NarrativeGraph.cast_to_cast_relations** — `dict[frame_id → list[str]]`. Carved by the context-pack assembler from each frame's broader `spatial_relations`: any prose relation that mentions ≥2 cast tags from CAST_PRESENT gets promoted into a frame-keyed list (beat-keyed entries are read only as a legacy-snapshot fallback). Frame agents read this section as an advisory constraint on which cast appears together in a frame and how they face each other.

## FrameCastVisible (per cast appearance, post-deprecation)

- **cast_id** —
- **frame_id** —
- **position** — what part of the screen are they on?
- **depth** — what ground are they in (front, middle, back, far)?
- **head_facing** — which way is their head turned?
- **body_facing** — which way is their body facing?
- **state** — matches the active state tag under the selected age owner:
  `CastNode.state_variants` when `active_age` is empty/default, or
  `CastNode.age_variants[active_age].states` when a non-default age is pinned.
- **interaction_document** —
- **action** — what are they doing in general?
- **movement** — how do they move?
- **acting_cue** — micro-tuning of their acting
- **posture** — how do they hold themselves?
- **eye_direction** — which way are their eyes facing / looking at
- **clothing_state** —
- **clothing_current** —
- **injury** —
- **hair_state** —
- **active_state_tag** —
- **active_age** — optional age-variant tag for this appearance. Empty/default
  means use the cast's default-age state map.
- **props_held** —
- **props_interacted** —
- **prop_relations** —

## FramePropVisible (per prop appearance)

- **prop_id** —
- **frame_id** —
- **holder_cast_id** —
- **condition_or_action** —
- **condition** —
- **condition_detail** —
- **spatial_position** —
- **screen_position** —
- **visibility** —
- **size_hint** —
- **frame_role** (enum) —
- **interacting_cast** — dict[cast_id → relation]

## FrameDialogueTurn (per spoken line)

- **speaker_tag** —
- **cast_id** —
- **tone_delivery** —
- **text** —
- **text_coordinate** —

## FrameDialogueEnvironment

- **medium** —
- **intensity** —
- **atmosphere** —
