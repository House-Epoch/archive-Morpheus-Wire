# SPOKE: CHARACTER IDENTITY & SCENE STATES
- **3-Tier Native Mapping:**
  1. **Core Identity (`characters` node):** Immutable physical traits (`appearance`, bone structure, eyes, skin, marks) and `identity_of` links for age/persona variants.
  2. **Scene States (`state` nodes via `story_atom_states`):** Per-scene wardrobe, injury, or condition overrides (`of_node`, `differences`, `time_points`).
- **References-First Law:** Ask for photos, actors, or drawings first. If the person has none, generate low-cost exploratory sketches (`fill_fields` `explore`, GPT Image 2 low) and link to the node only after explicit yes/no confirmation.
- **Two-Horizon Hook:** State what the story already establishes about the character, list open visual facets, and close with one question that settles both the current scene and downstream appearances.
