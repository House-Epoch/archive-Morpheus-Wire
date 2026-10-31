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
4. Price and approve through the `references` wave, then prepare, submit and collect through
   `morpheus_provider_execution` (Nano Banana 2.1; GPT Image 2.5 flare medium as fallback). The input is the identity or
   base media item; the service sends its tagged copy.
5. Review the result against the state's differences before the person sees it; flag anything else that changed (a
   different face, a moved wall).
6. The result is linked to the state's node with `role: "state"` (or `reference` for an age identity), its slot, the
   workspace and the time points it covers; a tagged copy is kept for generation.

## Invariants
- Never state-from-state. Never a later image of a subject from text alone.
- A rebuilt identity makes every state edited from it stale; Story Atom lists them and the REBASE FORM asks the person.
- If the identity or base is missing, make that first (`morpheus_base_references`); never improvise one.
- Report exactly which states are stored, linked and reviewed, and which are waiting for APPROVE.


## Saved-wave approval options

The person approves a frozen saved wave by default, with the existing APPROVE button or by explicit contextual chat/voice yes/no through Story Atom `story_atom_approval`. Call action `present` with owned project_id/workspace_id/wave_id; show or speak its exact canonical estimate/question, then WAIT for the person’s actual current answer. Call action `confirm` with the exact returned presentation_id, channel chat|voice, verbatim person_quote, and in_reply_to_presented_estimate:true only for that response. A preview, provider connection, blanket permission, silence, unrelated or ambiguous yes never approves. A no declines that presentation and starts nothing; the wave is not cancelled. After explicit reconsideration, freeze a fresh wave and present it; do not erase a prior decision. First decision wins; after uncertainty use action `status` with the same presentation, never retry approval or provider submission blindly. Evidence is authenticated-caller, agent-attested person text, not independently authenticated speech or widget proof. Confirm only the frozen manifest; honor current person-requested scope and explicit pauses/stops. Widget approval remains available; single-job chat confirmation is unsupported—use a properly prepared saved wave where applicable. If the person told you in chat that you may approve on their behalf, you may call action `approve` with delegated_in_chat:true yourself for that frozen wave; nothing about the delegation is stored, and every approval returns the price and items. The person can withdraw this any time in chat; then go back to present and confirm.
