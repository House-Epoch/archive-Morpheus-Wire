# Extracted v1.2 northstar contracts

This checked artifact records exact implementation inputs extracted from the authoritative `Story Atom (3).mmap`. Topic paths are stable semantic references; the `.mmap` archive remains the authority.

## Creative policy bundles

Map topic: `Story Atom > Main Idea > TARGET v1.2 — Creative Freedom Bundle Resolver`.

| Permission | Strict | Balanced | Creative |
|---|---|---|---|
| descriptive_inference | limited | allowed | allowed |
| environmental_expansion | limited | allowed | allowed |
| character_depth_expansion | limited | allowed | allowed |
| dialogue_polish | forbidden | allowed | allowed |
| dialogue_invention | forbidden | limited | allowed |
| connective_action | limited | allowed | allowed |
| new_scenes | forbidden | limited | allowed |
| new_characters | forbidden | forbidden | allowed |
| new_locations | forbidden | limited | allowed |
| event_reordering | forbidden | limited | allowed |
| theme_amplification | limited | allowed | allowed |
| plot_outcome_changes | forbidden | forbidden | allowed |
| visual_stylization | source_faithful | interpretive | transformative |

Advanced values are `forbidden | limited | allowed | review_required`, except `visual_stylization`, whose values are `source_faithful | interpretive | transformative`. Any changed permission retains the selected preset and sets `customized: true`. `mandatory_anchor_ids[]` and explicit locks override every preset.

## Independent scope dimensions

Map topic: `Story Atom > Agent Pipeline > TARGET v1.2 — Deterministic Scope Compiler and Enforcement System`.

- `narrative_span`: `excerpt | selected_arc | complete_source | original_plan`
- `deliverable`: `trailer | cinematic_sequence | short_film | episode | feature_film | comic_issue | short_story`
- `medium`: `cinematic_storyboard | animation_board | live_action_board | comic | prose`
- `story_density`: `sparse | standard | dense | custom`
- `event_granularity`: `anchor_only | standard | detailed`
- `coverage_density`: `keyframes | standard | dense | custom`
- `dialogue_coverage`: `minimal | speaker_only | speaker_and_reaction | exhaustive`
- `review_mode`: `automatic | phase_checkpoints | user_selection`
- `target_length` and `generation_budget` are typed objects, not enum labels.

## Deliverable grammar defaults

Map topic: `Story Atom > Agent Pipeline > TARGET v1.2 — Deliverable Presets compile into different storytelling grammars`.

| Deliverable | Default target/range | Required grammar |
|---|---|---|
| Trailer | 90 seconds; hard 75–105; 8–16 selected moments; 18–32 frames; 3–8 dialogue fragments | hook -> world/character promise -> escalation -> climax montage -> final button/title; withhold resolution |
| Comic issue | 24 pages; hard 20–28; 3–7 panels per standard page | opening image, progression, page-turn reveals, issue climax, closing hook; art without text; exact balloon metadata |
| Short film | 12 minutes; hard 5–20; 4–12 scenes | complete central arc: setup, escalation, climax, resolution; sufficient reaction/consequence coverage |
| Episode | adjustable 22/30/45/60 minutes | teaser/cold open, acts or sequences, climax, resolution, optional tag; complete episode promise |
| Feature film | 100 minutes; hard 80–130 | primary and declared secondary arcs; act/sequence allocation; long-range setup/payoff |
| Short story | 5,000 words; hard 1,500–10,000 | prose viewpoint/tense/section progression and complete central arc; cinematic projection optional |
| Cinematic sequence | explicit target required when no product default applies | selected contiguous or thematic sequence using film runtime grammar |

Explicit user targets replace defaults before compilation. `complete_source` is a narrative span; `feature_film` is a deliverable. They are never aliases.

## Geometry and authority locks

Map topics: `COARSE GEOMETRY CONTRACT — six-sector 360° view system` and `TARGET ARCHITECTURE — continuity, cinematic coverage, REP coordination, and prompt projection`.

- Legal view headings are exactly `0, 60, 120, 180, 240, 300` degrees with `300 -> 0` wrap.
- Geometry is relational and coarse: sector, `foreground | midground | background`, screen position, facing, and adjacency.
- REP may patch camera/staging/pacing variables only. It may never patch ids, dialogue, event order/outcome, snapshots, cast/prop state, holder, canonical location, evidence, explicit constraints, or the coarse sector solution.
