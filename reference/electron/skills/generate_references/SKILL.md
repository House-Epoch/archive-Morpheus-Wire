---
name: generate_references
description: Render every reference plate the story needs, once and deterministically: people with their ages and wardrobe states, props with their modes, places with their sublocations and a six-view tour.
---

# Reference plates

**When:** after the moodboard is approved. The chat calls this whole skill with one action:
`request_approval` with stage `references`. It is entirely programmatic: it reads the Story Atom graph and builds
every plate's prompt with the same program Morpheus Wire used on Sep 1 2026 (the release that ran with this Story
Atom engine): the media-style sentence, the role's lead instruction (base plate, age, state, prop, mode, place),
then the fields the graph authored. `prompt_templates.md` is that program, plate by plate.

## Run
`request_approval` with stage `references`. Existing valid plates are preserved. A plate without a matching
prompt/source revision receipt is reported as stale and requires an explicit `redo` after review.
To remake chosen plates after feedback: `"redo": ["cast_courier", "state_courier_wet"]` (or `"all"`).

## How each plate is made
- **First images from text alone.** People and places use Soul 2 (`text2image_soul_v2`, 2k): people
  full-body 3:4 on plain grey, places as a wide empty establishing view, 16:9. If it fails, Z Image (`z_image`).
  Props use Z Image, 1:1.
- **Every later image of the same person, prop or place is edited from its first image** with GPT Image 2.5 Flare
  (`gpt_image_2_5`, quality medium; Nano Banana 2.1 if it fails), with the moodboard attached as style only:
  - ages (`age_*`) and wardrobe or condition states (`state_*`) of a person;
  - modes of a prop (`mode_*`: docked, active, broken…);
  - places inside a place (`subloc_*`);
  - each place's **tour**: its six authored 60° views (radial or orbital) on one 21:9 2×3 sheet, cut into six
    views named by bearing.
- **People base plates are identity plates** (safe undergarments, neutral pose); wardrobe comes from
  their state plates.
- **Name tags.** After rendering, Morpheus stamps a deterministic text label on cast, prop, location, and
  tour-view plates. The image model is not asked to draw labels.
- Every prompt leads with the project's media-style sentence and its power words.
- **Shared landmarks.** A place whose name names another place (the rocks *below the lighthouse*) is edited from
  that place's plate, so the landmark is identical in both.

**Directing a plate.** Write what should change into `references/notes.json` (plate id → direction); the note is
added to that plate's prompt. Then `request_approval` stage `references` with `redo` set to those ids.

After the stage, `references/catalog.pdf` is rebuilt. Show the plates in chat and ask what to change.
To use the creator's own photo for a plate, see `swap_reference_plate`.
