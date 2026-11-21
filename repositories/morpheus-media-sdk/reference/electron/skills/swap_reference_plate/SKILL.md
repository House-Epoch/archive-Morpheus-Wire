---
name: swap_reference_plate
description: Use the creator's own photo or image as a reference plate, then remake the plates edited from it so the likeness carries through.
---

# Swap a reference plate

**When:** the creator drops a photo of an actor, a location or an object and wants it used, or wants a plate
replaced by an image they have.

## Run
1. Put their image in as the plate (free, no generation, works both **before** and **after** Story Atom runs):
   - In `morpheus-actions`: `{"type": "swap_plate", "cid": "cast_mei", "path": "references/dropbox/cast_mei_ref.png"}` (or pass `"reference_image": "references/dropbox/..."` on `graph_node`).
   - Or in the terminal: `python -m cli.morpheus_cli swap <project> <plate_id> <image_path>`
   `plate_id` is a person, place, prop or variant id (`cast_courier`, `loc_night_market`, `state_courier_wet`…);
   the image is usually under `references/dropbox/`.
   **Always also describe the image's visual traits in text** in `source_files/pitch.md` and `graph_node` fields so Story Atom (which is text-only) knows how the person, place, or prop looks.
2. The swap installs `references/<kind>/<plate_id>.png` (stamped with the entity's name tag) and saves an untagged identity copy at `references/<kind>/<plate_id>_source.png`. It also lists any plates edited from that one (`redo`). If there are any, ask to remake them:
   `request_approval` stage `references` with `"redo": [those ids]`.
3. If the creator wants the uploaded face used as a likeness reference but dressed in story/period clothing, write the wardrobe direction into `references/notes.json` (or `graph_node` `wardrobe`) and ask for `request_approval` stage `references` with `"redo": ["<plate_id>"]` — Morpheus automatically uses `<plate_id>_source.png` as the identity base image!
4. Boards already rendered with the old likeness: offer `request_approval` stage `frames` with `redo` set to the
   boards that show it.

