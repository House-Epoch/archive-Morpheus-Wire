---
name: generate_storyboard
description: Render one Director Board per clip, a single 16:9 production spec image with six timed shots, a top-down map, character sheets, environment, props, lighting and constraints, and cut its six frames out as the storyboard.
---

# Director Boards

**When:** the references are approved and the cut is chosen (`set_cut`). Check the plan first; it is free:
`python -m cli.morpheus_cli boards <project>`.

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
- One board is one clip. Consecutive moments of the cut share a board while they stay **contained**: the same
  place, the same story lane, no arc turn, at most six moments, and at most a **30-second ceiling**. The first
  natural seam ends the board. Clips are never padded toward 30 seconds.
- Each moment's time is its share of the agreed running time (`duration_sec` in the brief).
- Six shots S01–S06 across the board's moments, every moment at least one, with timestamps, coverage (size,
  angle, movement), camera IDs C1–C6, character positions A1…, dialogue (speaker, line, delivery), and continuity
  tags (each person's wardrobe state for that moment).

## How a board is rendered
One generation: ChatGPT Image 2.5 **Sunburst** (`gpt_image_2_5`, variant `sunburst`, quality high, 4k, 16:9; Nano
Banana 2.1 if it fails). Its prompt is the Director Board template plus the board's data, in a fixed layout: header
band, six frames in two rows of three, then the map, character sheets, environment, props, lighting and global
constraints. It carries every reference its clip uses (at most 13): each person in the state the moment calls for,
prop modes, the place, its tour and sublocations, and the moodboard.

After rendering, the six frames are cut out as the storyboard cells, and `frames/storyboard.pdf` is rebuilt.
Show the boards in chat and get approval before video.

The local CLI now executes the full director pack for every cell, including the renderer-prompt amendment.
Its validated FrameDirection and authored renderer prompt control that cell in the composite request.
Write board feedback under `frames` in `story/director_notes.json` before asking for a redo.
Every applicable wardrobe and prop state is an ingredient; missing or over-budget sets stop before spending.
`story/coverage.json` verifies that all agreed cut moments and dialogue are covered in order.
See `docs/DIRECTOR_RUNTIME.md` for the explicit composite-board binding and recovery contract.
