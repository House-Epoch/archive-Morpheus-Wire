# Morpheus Base References

## Purpose
Establish the first approved visual identity of a cast member, location or prop that has no identity or base yet. This
skill is the authority for **initial identity references**: the cast turnaround sheet, the location's three generations
and the prop grid. Age variants, wardrobe, conditions and other states are edits, owned by
`morpheus_state_references`.

## Activation
Activate inside GENERATE REFERENCES, after the workspace's media style is confirmed, when Story Atom's `required_media`
lists an identity or base slot for a subject (with 3D worlds on, a location starts from its world instead: see `morpheus-generate-references`) (`cast_turnaround`, `location_draft`, `location_icon`, `location_final`,
`prop_grid`). If the creator supplies a usable image, offer to promote it as the base instead of generating one.

## Procedure
1. Read the subject's node in Story Atom (its `appearance`, marks, contents, owner) and the workspace's media style. The
   graph owns the facts; the reference only realizes them.
2. Inventory the creator's uploads and the media already linked to the node (`list_node_media`). A promoted upload is
   linked with `link_node_media` (`role: "reference"`, the node, the slot) and counts as filled: nothing is generated.
3. **The service builds the prompt.** Send the graph fields (`graph`), never a prompt, for `cast_turnaround`,
   `location_draft`, `location_icon`, `location_final` and `prop_grid`; the templates live in code
   (`src/core/prompts/presets.js`). A prompt sent with these routes is refused (`preset_route_prompt`). STYLE LINE and
   CONTENTS are read from Story Atom when you do not send them.
   - cast: the turnaround sheet of NAME from `appearance`, `age`, `wardrobe` (and `mark` when there is one). Image 1 is the
     service template, shipped with the code and never sent by you; image 2 is the workspace STYLE REFERENCE, sent as
     `inputs: [{step: "style"}]` (required); an optional character photo goes as `{step: "photo"}` and is sent first, as image 1. Nano Banana 2.1
     edit at 2k, 16:9, 2048×1152. Code cuts the sheet at the template's lines: A front, B back, C icon, D eyes, and
     E1/E2/E3 profiles and back of head (or the mark strip).
   - location: the dollhouse draft from exactly 90° above (text only, unless the person picked an
     exploration picture of the place: it is then image 1, the visual reference), then the eye-level perspective icon from the
     draft, then the final top-down edited from the draft to the icon's quality (`inputs`: `step: "perspective"` as
     image 1, `step: "draft"` as image 2); all on Nano Banana 2.1.
   - prop: one grid of square cells, the base first then each state in order, on Nano Banana 2.1; cell 1 is the icon.
4. Price and approve through the `references` wave (`request_wave_approval`, then the person's approval in chat), then
   prepare, submit and collect through `morpheus_provider_execution`. No media is generated merely by reading this skill.
5. Review the result against the node before the person sees it (`morpheus_visual_review_and_refinement`); raise a flag
   for anything that contradicts the graph. A failed automatic check gets one retry, then a flag.
6. The stored result is linked to the node with its slot and workspace; the service keeps a tagged copy for generation
   (`morpheus_reference_identity_tagging`) and hands the link to Story Atom.

## Invariants
- An identity or base is the authority for every later edit of that subject, never replaced by an independent
  regeneration. A changed base marks its descendants stale in Story Atom; the person decides through the rebase choices.
- The story graph owns the facts; the base image owns their realized look.
- No unrelated external images and no silent stand-ins for the creator's media.
- If the source, a tool, the style or the approval is missing, say what is missing rather than manufacture completion.


## Saved-wave approval options

The person approves a frozen saved wave by explicit contextual chat/voice yes/no through Story Atom `story_atom_approval`. Call action `present` with owned project_id/workspace_id/wave_id; show or speak its exact canonical estimate/question, then WAIT for the person’s actual current answer. Call action `confirm` with the exact returned presentation_id, channel chat|voice, verbatim person_quote, and in_reply_to_presented_estimate:true only for that response. A preview, provider connection, blanket permission, silence, unrelated or ambiguous yes never approves. A no declines that presentation and starts nothing; the wave is not cancelled. After explicit reconsideration, freeze a fresh wave and present it; do not erase a prior decision. First decision wins; after uncertainty use action `status` with the same presentation, never retry approval or provider submission blindly. Evidence is authenticated-caller, agent-attested person text, not independently authenticated speech. Confirm only the frozen manifest; honor current person-requested scope and explicit pauses/stops. Single-job chat confirmation is unsupported; use a properly prepared saved wave where applicable. If the person told you in chat that you may approve on their behalf, you may call action `approve` with delegated_in_chat:true yourself for that frozen wave; nothing about the delegation is stored, and every approval returns the price and items. The person can withdraw this any time in chat; then go back to present and confirm.
