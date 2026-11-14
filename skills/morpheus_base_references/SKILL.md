---
permalink: luna-portal/repos/morpheus-media/skills/morpheus-base-references/skill
title: SKILL
type: note
---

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
4. Freeze and start the `references` wave (`request_wave_approval`, then `story_atom_approval` approve), then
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


## Starting a wave

Starting a frozen wave (owner decision 2026-11-11): nothing waits on a price or a button press. Call Story Atom `story_atom_approval` action `approve` with the owned project_id, workspace_id and wave_id (delegated_in_chat optional) to start it; your own call, or the person's contextual yes in words, is enough. Present then confirm is optional: use it when you want the person's words on record (action `present`, show the items, then action `confirm` with the returned presentation_id, channel chat|voice and their verbatim words). A no or a stop from the person starts nothing and pauses that work. After an uncertain result use action `status`; never resubmit blindly. Every start returns the items and any known cost, which is information only.