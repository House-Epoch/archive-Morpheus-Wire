---
name: swap_reference_plate
description: Swaps or edits an entity's reference plate, updates tagged variants, and re-hydrates the reference catalog PDF without invalidating the Story Atom graph.
---

# Swap Reference Plate Skill

Allows the creator or agent to substitute or refine an actor, location, or prop plate directly.

## Workflow
1. Identify the target entity (`entity_id`, e.g. `cast_mei` or `loc_tea_house`).
2. Specify the replacement image file (e.g. from `references/dropbox/my_photo.png` or newly generated still).
3. If the entity is a character:
   - Burn the character name label onto `<name>.tag-<slug>.png` using `core.visual_references.render_name_label`.
4. Copy/move the new plate into the canonical path: `references/<kind>/<entity_id>.png`.
5. Update `graph/production_state.json` with the new image reference.
6. Re-hydrate `references/catalog.pdf` so vision models receive the updated actor likeness in active context.

## CLI Invocation
`python -m pipeline.media.cli --project-dir <project_dir> --render swap --only <entity_id> --new-reference <path>`
