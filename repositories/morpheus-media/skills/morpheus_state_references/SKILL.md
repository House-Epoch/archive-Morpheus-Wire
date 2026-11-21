---
permalink: luna-portal/repos/morpheus-media/skills/morpheus-state-references/skill
title: SKILL
type: note
---

# Morpheus State References

## Purpose
Make the confirmed states, age variants, wardrobe, conditions and modes of a subject that already has an identity or
base: always as an EDIT of that subject's own identity or base, never from text alone and never from another state.

## Activation
Activate inside GENERATE REFERENCES after CONFIRM STATES: Story Atom has read the state evidence out to the person, who
confirmed, swapped, added or dropped states, and the confirmed states are written there, pinned to time point ids. Story
Atom's `required_media` then lists the state slots (`cast_state`, `identity_variant`, `person_age`, `wardrobe`,
`condition`, `location_state`, `prop_mode`, `sublocation`, `place_landmark`, `tour`).

## What a state is
- Differences only, pinned to the time points where it holds. At a time point a subject is drawn in the state whose time
  points include it, else in its identity or base.
- An age variant is a NEW identity edited from the base; its own states are edited from it.
- Location states are physical only (a broken window, a flooded floor). Lighting and time of day are not states.

## Procedure
1. Read the state's node in Story Atom: `of_node`, `differences`, `time_points`.
2. Fill the template word for word (04 media wiring):
   - cast: `Edit image 1. Same person, same sheet layout and panels. Change only: [difference].` Image 1 is the cast
     member's OWN identity sheet (its tagged copy); the same dissect lines apply to the result.
   - location: `Edit image 1. Same layout seen from exactly 90° above. Change only: [difference].` Image 1 is the
     location's top-down.
   - prop: a mode is an edit of the prop's base cell.
3. Reuse a matching later look instead of making it twice.
4. Freeze and start the `references` wave, then prepare, submit and collect through
   `morpheus_provider_execution` (Nano Banana 2.1). The input is the identity or
   base media item; the service sends its tagged copy.
5. Review the result against the state's differences before the person sees it; flag anything else that changed (a
   different face, a moved wall).
6. The result is linked to the state's node with `role: "state"` (or `reference` for an age identity), its slot, the
   workspace and the time points it covers; a tagged copy is kept for generation.

## Invariants
- Never state-from-state. Never a later image of a subject from text alone.
- A rebuilt identity makes every state edited from it stale; Story Atom lists them and the person answers the rebase choices.
- If the identity or base is missing, make that first (`morpheus_base_references`); never improvise one.
- Report exactly which states are stored, linked and reviewed, and which are waiting for their wave to start.


## Starting a wave

Starting a frozen wave (owner decision 2026-11-11): nothing waits on a price or a button press. Call Story Atom `story_atom_approval` action `approve` with the owned project_id, workspace_id and wave_id (delegated_in_chat optional) to start it; your own call, or the person's contextual yes in words, is enough. Present then confirm is optional: use it when you want the person's words on record (action `present`, show the items, then action `confirm` with the returned presentation_id, channel chat|voice and their verbatim words). A no or a stop from the person starts nothing and pauses that work. After an uncertain result use action `status`; never resubmit blindly. Every start returns the items and any known cost, which is information only.