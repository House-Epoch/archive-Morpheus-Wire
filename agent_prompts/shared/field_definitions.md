# Field Definitions — REP-overlay authoring targets

Single source of truth for what each author-target field means. Agents
reading this should treat the definition as the contract for what
they're producing. Where a definition is empty, the field is still
defined by its name + type in the schema; expand here when authored.

See `pipeline/graph/schema.py` for the structural definitions
(active vs deprecated) and `pipeline/graph/schema_support.py` for
the sub-node shapes.

---

## WorldContext

- **era** —
- **culture** —
- **technology_level** —
- **world_description** —
- **architecture_style** —
- **principles** —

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

- **cast_id** —
- **name** —
- **display_name** —
- **source_name** —
- **entity_type** —
- **identity** — → CastIdentity sub-node
- **state_variants** — dict[state_tag → CastStateVariant]

## CastIdentity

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

- **parent_node_id** —
- **state_tag** —
- **description** — what this state represents in general
- **clothing** —
- **top** —
- **bottom** —
- **headwear** —
- **footwear** —
- **accessory** —
- **condition** — is it damaged or soiled? description
- **derived_from** —
- **trigger_frame** —

## LocationNode

- **location_id** —
- **name** —
- **entity_type** —
- **description** —
- **size** —
- **structures** — notable landmarkable features (beds, dressers, doorways, physical objects maintained in the location)
- **appearance** — description of the visual
- **northfacing** —
- **southfacing** —
- **eastfacing** —
- **westfacing** —
- **exterior_view** —
- **era** (world-lifted) —
- **culture** (world-lifted) —
- **technology_level** (world-lifted) —
- **world_description** (world-lifted) —
- **architecture_style** (world-lifted) —

## SubLocationNode

Same as LocationNode, plus:

- **parent_location_id** —

## PropNode

- **prop_id** —
- **name** —
- **entity_type** —
- **description** — what is it
- **appearance** — what does it look like
- **use** — what does it do
- **states** —
- **story_summary** —
- **state_variants** — dict[state_tag → PropStateVariant]
- **era** (world-lifted) —
- **culture** (world-lifted) —

## PropStateVariant

- **parent_node_id** —
- **state_tag** —
- **name** —
- **description** —
- **appearance** —
- **operation** —
- **use** —
- **states** —
- **derived_from** —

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

- **background_visual_description** — what appears in the background visually
- **sfx_description** — what sound can be heard
- **atmospheric_sound_description** — ambient sound description (crowd in cafeteria, birds chirping, etc.)
- **shot_description** — composition of this shot: angle, level, depth, wideness / zoom
- **lighting** — consistent state of the lighting from near frames
- **emotion** — emotion tension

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

### REP video prompt

- **rep_video_prompt** —

### Misc

- **remake** —
- **status** —

## FrameCastVisible (per cast appearance, post-deprecation)

- **cast_id** —
- **frame_id** —
- **position** — what part of the screen are they on?
- **depth** — what ground are they in (front, middle, back, far)?
- **head_facing** — which way is their head turned?
- **body_facing** — which way is their body facing?
- **state** — matches a state_tag in CastNode.state_variants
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
