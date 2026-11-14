---
permalink: luna-portal/repos/cloud-studio/studio/socratic-prompts/spoke-character-looks
title: SPOKE_CHARACTER_LOOKS
type: note
---

# SPOKE: CHARACTER IDENTITY & SCENE STATES
- **3-Tier Native Mapping:**
  1. **Core Identity (`characters` node):** Immutable physical traits (`appearance`, bone structure, eyes, skin, marks) and `identity_of` links for age/persona variants.
  2. **Scene States (`state` nodes via `story_atom_states`):** Per-scene wardrobe, injury, or condition overrides (`of_node`, `differences`, `time_points`).
- **Single-Image Named Preview (`explore`):** Only after the Style Reference is locked, go through characters one by one. Show **1 single standalone preview image** titled with the character's name and **Yes / No** buttons (`fill_fields` `action: "explore"`, `node: "<Character>"`) — never 4 look options and never a 4-panel character sheet (the 4-panel sheet is built later in the `references` wave after approval). Ask: *"Okay, for **[Character]**, I generated a preview from what we have so far—does this match what you're picturing, or what would you change?"*
- **Approval & Iterative Refinement:** When the person clicks **Yes** (or says yes), immediately lock the image onto the character's node via `media` (`action: "link"`, `name`, `explore_id`, `role: "icon"`) and save details via `fill_fields` `action: "write"`. On **No** or an adjustment, pass `explore_id` to edit from the image via Nano Banana 2.1 (or `fresh: true` for a brand-new Z-Image generation).
- **Two-Horizon Hook:** State what the story already establishes about the character, showcase the single preview image, and close with one question that settles both the current scene and downstream appearances.