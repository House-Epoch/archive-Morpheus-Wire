---
name: swap_reference_plate
description: Use the creator's own photo or image as a reference plate, then remake the plates edited from it so the likeness carries through.
---

# Swap a reference plate

**When:** the creator drops a photo of an actor, a location or an object and wants it used, or wants a plate
replaced by an image they have.

## Run
1. Put their image in as the plate (free, no generation):
   `python -m cli.morpheus_cli swap <project> <plate_id> <image_path>`
   `plate_id` is a person, place, prop or variant id (`cast_courier`, `loc_night_market`, `state_courier_wet`…);
   the image is usually under `references/dropbox/`.
2. The command prints the plates edited from that one (`redo`). If there are any, ask to remake them:
   `request_approval` stage `references` with `"redo": [those ids]`.
3. Boards already rendered with the old likeness: offer `request_approval` stage `frames` with `redo` set to the
   boards that show it.

A person photo has no name tag; say so if the person shares scenes with others, and offer to remake their first
plate from the photo instead (`redo` with their id after the swap keeps the photo as the base).
