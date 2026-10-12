---
name: generate_references
description: Render every reference plate the story needs, once and deterministically: people with their ages and wardrobe states, props with their modes, places with their sublocations and a shot-spectrum tour.
---

# Reference plates

**When:** after the moodboard is approved. Ported from the Story-Atom-native reference workflow (commit 69853a1c)
onto the local Higgsfield CLI.

**The full prompt structures** — every plate type's exact template, model, aspect and fallback — are in
`prompt_templates.md`, transcribed from `pipeline/media/reference_plates.py`. Read it before directing plates.

## Run
`request_approval` with stage `references`. Plates already on disk (decodable, over 10 KB) are never made again.
To remake chosen plates after feedback: `"redo": ["cast_courier", "state_courier_wet"]` (or `"all"`).

## How each plate is made
- **First images from text alone.** People and places with Soul 2 (`text2image_soul_v2`, 2k): people full-body 3:4
  on plain grey, places as a wide empty establishing view, 16:9. Props with Z Image (`z_image`), 1:1.
- **Every later image of the same person, prop or place is edited from its first image** with GPT Image 2.5 Flare
  (`gpt_image_2_5`, quality medium; Nano Banana 2.1 if it fails), with the moodboard attached as style only:
  - ages (`age_*`) and wardrobe or condition states (`state_*`) of a person;
  - modes of a prop (`mode_*`: docked, active, broken…);
  - places inside a place (`subloc_*`);
  - each place's **shot-spectrum tour**: one 3×3 sheet (rows wide, medium, close; columns high, eye, low), cut into
    nine views.
- **Name tags.** Every person plate is generated with the name in the image, so video models can tell people
  apart; the prompt ends with
  `, top right corner, black text, written in apostrophes, '<Name>', with white background label`.
- Every prompt leads with the project's media-style sentence and its power words.
- **Shared landmarks.** A place whose name names another place (the rocks *below the lighthouse*) is edited from
  that place's plate, so the landmark is identical in both.
- **People are always upright and clothed**: their story wardrobe, or practical clothes that suit them.

**Directing a plate.** Write what should change into `references/notes.json` (plate id → direction); the note is
added to that plate's prompt. Then `request_approval` stage `references` with `redo` set to those ids.

After the stage, `references/catalog.pdf` is rebuilt. Show the plates in chat and ask what to change.
To use the creator's own photo for a plate, see `swap_reference_plate`.
