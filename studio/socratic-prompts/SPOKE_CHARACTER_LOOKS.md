# SPOKE: CHARACTER IDENTITY & SCENE STATES
- **3-Tier Native Mapping:**
  1. **Core Identity (`characters` node):** Immutable physical traits (`appearance`, bone structure, eyes, skin, marks) and `identity_of` links for age/persona variants.
  2. **Scene States (`state` nodes via `story_atom_states`):** Per-scene wardrobe, injury, or condition overrides (`of_node`, `differences`, `time_points`).
- **Visual-First Concept Sketching (`explore`):** Instead of dry questioning, ask if they have a reference photo/drawing or immediately generate a low-quality concept sketch from current story context (`fill_fields` `action: "explore"`, `gpt-image-2` low quality) and ask: *"Okay, for **[Character]**, I generated a quick concept sketch from what we have so far—is this close to what you're picturing, or what would you change about their look, style, or lighting?"*
- **Iterative Low-Quality Refinement:** Support iterating on the same character image at low quality (adjusting wardrobe, age, hair, lighting, or style) or sketching the character in different scenes before writing confirmed details (`fill_fields` `action: "write"`).
- **Two-Horizon Hook:** State what the story already establishes about the character, showcase the concept sketch, and close with one question that settles both the current scene and downstream appearances.
