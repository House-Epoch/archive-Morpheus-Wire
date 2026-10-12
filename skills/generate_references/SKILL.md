---
name: generate_references
description: Render every reference plate the story needs, once and deterministically: people with their ages and wardrobe states, props with their modes, places with their sublocations and a shot-spectrum tour.
---

# Reference plates

**When:** after the moodboard is approved. Morpheus owns the prompt program and templates; it does not
load a runtime from the Story Atom repository.

**Prompt construction is a program, not a paraphrase.** `pipeline/media/reference_prompts.py`
builds every plate prompt from the graph the way Morpheus did at the PR 596 merge: the media-style
sentence, then the matching section of `pipeline/prompts/R_templates/ref_cast.md`, `ref_loc.md` or
`ref_prop.md`, then the labeled fields that node actually authored (for a person: genotype, color,
and the primary `age_` build, height, face, hair and marks). `prompt_templates.md` describes that
program. Read the program before directing plates.

## Run
`request_approval` with stage `references`. Existing valid plates are preserved. A plate without a matching
prompt/source revision receipt is reported as stale and requires an explicit `redo` after review.
To remake chosen plates after feedback: `"redo": ["cast_courier", "state_courier_wet"]` (or `"all"`).

## How each plate is made
- **First images from text alone.** People and places use Soul Cinematic (`soul_cinematic`, 2k): people
  full-body 3:4 on plain grey, places as a wide empty establishing view, 16:9. If it fails, Z Image (`z_image`).
  Props use Z Image, 1:1.
- **Every later image of the same person, prop or place is edited from its first image** with GPT Image 2.5 Flare
  (`gpt_image_2_5`, quality medium; Nano Banana 2.1 if it fails), with the moodboard attached as style only:
  - ages (`age_*`) and wardrobe or condition states (`state_*`) of a person;
  - modes of a prop (`mode_*`: docked, active, broken…);
  - places inside a place (`subloc_*`);
  - each place's **shot-spectrum tour**: one 3×3 sheet (rows wide, medium, close; columns high, eye, low), cut into
    nine views.
- **Name tags.** After rendering, Morpheus stamps a deterministic text label on cast, prop, location, and
  tour-view plates. The image model is not asked to draw labels.
- Every prompt leads with the project's media-style sentence and its power words.
- **Shared landmarks.** A place whose name names another place (the rocks *below the lighthouse*) is edited from
  that place's plate, so the landmark is identical in both.
- **People are always upright and clothed**: their story wardrobe, or practical clothes that suit them.

**Directing a plate.** Write what should change into `references/notes.json` (plate id → direction); the note is
added to that plate's prompt. Then `request_approval` stage `references` with `redo` set to those ids.

After the stage, `references/catalog.pdf` is rebuilt. Show the plates in chat and ask what to change.
To use the creator's own photo for a plate, see `swap_reference_plate`.
