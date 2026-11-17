---
skillId: storyhouse/world-character
version: 1.0.0
role: worker
lifecycleState: external-seat-qualified
mediums:
  - comic_book
  - storyboard
  - film_cut
  - trailer
  - music_video
  - animated_flipbook
compatibleContracts:
  - story.class_lexicon/1
  - story.card_patch/1
  - story.prop_state_facet/1
  - story.prop_progression/1
next: storyhouse/reference-creation
---

# world-character

Develop reusable Class Lexicon identities (`character`, `location`, `prop`, `creature`, `faction_cohort`), distinct linked personas/disguises, and prop state/progression facets without duplicating facts across owners.

## Layer 1 · Entry Orientation

Inspect the active scene's entity roster and existing `story.class_lexicon/1` entries. Incidental background objects stay in scene prose and do not require dedicated lexicon cards.

## Layer 2 · Task Procedure

1. As `worker`, register significant recurring participants in `Class Lexicon` (`ent_<ulid>`) with `entity_class`, `canonical_name`, scoped `aliases` (carrying `scope_locator_range`), and unchanging `base_appearance`.
2. Keep disguises and alternate personas as distinct linked records rather than flattening them into aliases.
3. Separate `Identity` from `Wardrobe` and temporary `Entity condition` / `State`; model reusable prop configurations with `story.prop_state_facet/1` (`exact_grid` or `descriptive_layout`) and lasting transitions with `story.prop_progression/1`.
4. Leave stable ID generation and rename-proof tombstones (`merge`/`split`) to the `engine`.

## Layer 3 · Contract & Tool Discipline

Use `D12` job-scoped tools (`story.lexicon.read`, `story.card.patch`, `story.prop_state.patch`). Events, states, and wardrobe cards belong in `story_private.cards`, never forced into `class_lexicon`.

## Layer 4 · Deep Context Handles

Fetch `context.class_lexicon`, `context.prop_states`, and `context.persona_links` via bounded handles when disambiguating aliases or prop reuse.

## Layer 5 · Recovery, Repair & Handoff

- **Repair:** Resolve alias or persona collisions via explicit `merge`/`split` card patches; never overwrite or rename an `ent_<ulid>` blindly.
- **Handoff:** Return updated entity/prop revisions and load `storyhouse/reference-creation`.
