---
name: frame_director
description: The frame director. Directs the story's frames as Director Boards that together cover the full span of the events: one 16:9 production-spec image per clip with six timed shots, a top-down map, character sheets, environment, props, lighting and constraints; each board inspected, tuned when needed, and its ending carried into the next.
---

# Frame director: Director Boards

**When:** next after Story Atom and the references: the references are approved and the cut is chosen
(`set_cut`). The boards cover every moment of the cut, in order, with no gaps (`story/coverage.json` proves it).
Check the plan first; it is free: `python -m cli.morpheus_cli boards <project>`.

**What a board looks like:** `example_director_board.webp` is the reference example: the header band, six timed
frames in two rows of three with camera and action captions, the top-down map with character and camera
positions and movement arrows, character sheets with expressions, the environment perspective, the prop
breakdown and the lighting swatch. Never attach it to a generation; it shows the layout, not content.

## The loop (the frame director harness)
For each board, in story order:
1. **Ingredients:** every reference its span uses (people in the state each moment calls for, props in their
   modes, the place, its tour and sublocations, the moodboard).
2. **Direct:** the frame director pack directs each of the six cells. It is handed `PREVIOUS_OBSERVATION`, what
   the previous board was seen to end on (who is where, wardrobe, props, light), and opens from it unless the
   story cuts away.
3. **Render:** one ChatGPT Image 2.5 Flare generation at 4K with every ingredient (Nano Banana 2.1 if it fails).
4. **Inspect:** the director looks at the board against the six tests (story, spatial, character, camera,
   environment, completeness) and writes what it sees and how it ends to `board_NN.inspection.json`.
5. **Tune:** if a test failed in a way one edit can fix, one image edit makes it while it is cheaper than a new
   board, then it is inspected again.
6. **Accept:** the six cells are cut out as the storyboard and `frames/storyboard.pdf` is rebuilt; the board's
   observed ending becomes the next board's memory. Boards already accepted are kept, and their inspection
   still carries forward.

## Run
`request_approval` with stage `frames`. Only boards with matching input and artifact receipts are kept.
Changed or legacy media is preserved for review; explicitly redo it to accept the new plan. To remake chosen boards:
`"redo": ["board_02"]` (a moment id remakes the board that holds it; `"all"` remakes every board).

## The full prompt pack

- `director_board_spec.md` — the complete Director Board specification: required panels, the A1/C1 map
  notation, the generation template, and the six validation tests. **Read it before planning or judging a
  board**; the summary below is only the map.
- `prompts/frame_director_agent/` — the frame director's full `1_role.md`, `2_emit.md`, `3_thinking.md` and
  `4_renderer_prompt.md` (folded in from the retired `agent_prompts/` release library). It governs how one
  frame is directed: sequential visual reality, model-aware generate/edit/reuse, and the emit contract.

## How boards are planned
- **One board = one contained scene clip (ideally a full 30-second span).** Consecutive moments of the cut share a
  board while they stay **contained**: the same place, the same story lane, no arc turn, and up to a **30-second span**.
  A board is **not** artificially capped at 6 `chr_` moments: any number of `chr_` moments that fit inside the 30-second
  window belong to the board, and the first natural seam ends the board.
- Each moment's time is its share of the agreed running time (`duration_sec` in the brief). Structure scenes so each
  board ideally covers a full 30-second dramatic unit.
- **Six anchoring-moment frames `S01`–`S06`** represent the 6 most sensitive visual anchoring points / cuts across the
  board's duration (`1. ESTABLISHING SHOT`, `2. APPROACH / MOVEMENT`, `3. DIALOGUE / ACTION - PART 1`,
  `4. ESCALATION / SHIFT`, `5. CLIMAX / DIALOGUE - PART 2`, `6. REACTION / LANDING`), with `[start–end]` timestamps,
  directed camera coverage (size, angle, lens intent, height, axis, composition, focus, performance, motion phase),
  camera IDs `C1`–`C6` (`Cam A`–`Cam F`), character positions `A1…`, dialogue (speaker, quoted line, delivery), and
  continuity tags (each person's wardrobe state for that moment). Every `chr_` beat in the board's window is also
  written out with its exact `[mm:ss.s–mm:ss.s]` timecode.

## How a board is rendered
One generation: ChatGPT Image 2.5 **Flare** (`gpt_image_2_5`, variant `flare`, quality high, 4k, 16:9; Nano
Banana 2.1 if it fails). Its prompt is, in order: the media style; the preset, `director_board_preset.md` (the full
Director Board specification, verbatim); this board in a fixed layout (header band with `"Same Scene. Multiple
Perspectives. Full Context."`, six anchoring-moment frames in two rows of three, then the top-down floor plan map,
character turnaround + expression sheets, environment perspective, prop breakdown, lighting & mood swatches, and global
constraints); then the board's 1–6 `chr_` moments exactly as the graph wrote them, each with its cast, locations and
props tagged to the attached image, row and panel that shows them. Every ingredient the moments touch goes in: each
person in the state the moment calls for (a condition such as rain over the outfit it lies on), each prop and the modes
shown, every place the moments reach with its sublocations and tour. They are stitched into one sheet per type
(`frames/director_boards/ingredients/`: cast, props, locations, one row each), so a board sends at most four images:
the three sheets and the moodboard. **For video generation, the rendered Director Board is ALWAYS Input 1 (`Image 1`),
followed by `Image 2+` (the same character, prop, location, and style ingredient sheets).** The program pins these
references; the cell director returns them unchanged.

After rendering, the six frames are cut out as the storyboard cells, and `frames/storyboard.pdf` is rebuilt.
Show the boards in chat and get approval before video.

The local CLI now executes the full director pack for every cell, including the renderer-prompt amendment.
Its validated FrameDirection and authored renderer prompt control that cell in the composite request.
Write board feedback under `frames` in `story/director_notes.json` before asking for a redo.
Every applicable wardrobe and prop state is an ingredient; missing or over-budget sets stop before spending.
`story/coverage.json` verifies that all agreed cut moments and dialogue are covered in order.
See `docs/DIRECTOR_RUNTIME.md` for the explicit composite-board binding and recovery contract.
