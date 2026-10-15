---
name: video_director
description: The video director. Renders one Seedance 2.5 clip per accepted Director Board, led by the board, with every reference named by file and a timestamped shot timeline that spells out who says each line and how; each clip inspected and its ending carried into the next.
---

# Video director: one clip per Director Board

**When:** next after the frame director: the boards are approved. The full video doctrine (Chat-Write) is in
`chatwrite_reference.md` and is appended to `agent.md`. The clip director's full prompt pack (`1_role.md`,
`2_emit.md`, `3_thinking.md`) is in `prompts/video_director_agent/`; read it before directing or redoing a clip.

## The loop (the video director harness)
For each board, in story order:
1. **Condition:** the accepted board is image 1, then its ingredients.
2. **Direct:** the video director pack authors the clip's start, end, camera motion and performance. It is
   handed `PREVIOUS_OBSERVATION`, how the previous clip was seen to end, and opens from it.
3. **Render:** one Seedance 2.5 clip at the board's duration.
4. **Inspect:** the director looks at the clip's first, middle and last frames (did it follow the board, keep the
   people, speak the lines, show no text) and writes what it sees and how it ends to `clip_NN.inspection.json`.
5. **Carry:** that ending is the next clip's memory. Clips already accepted are kept, and their inspection still
   carries forward.

## Run
`request_approval` with stage `video`; say how many clips and how many seconds. Clips that exist are kept. To remake
one: `"redo": ["board_02"]`. Then a voiceover if the piece needs narration, then `run_stage` `stitch`.

Reuse requires a receipt matching the current accepted board, ingredients, notes and doctrine.
The full local CLI video-director pack executes before submission; its validated VideoDirection controls the clip.
Feedback belongs under `video` in `story/director_notes.json`. Final assembly refuses missing or stale clips;
every board in the agreed cut must be represented. Legacy media is retained until explicitly redone.

## How a clip is made
- **One clip per board**, ideally covering a full **30-second** scene span (whole seconds, 4 s at the least, 30 s target/max).
- **References, in strict input order:**
  - **Input 1 (`Image 1`) is ALWAYS the rendered Director Board (`board_NN.png`)** — the strongest visual driver whose
    6 frames (`S01`–`S06`) define the 6 sequential anchoring moments/cuts, camera blocking (`Cam A`–`Cam F`), and
    floor-plan trajectories for the entire clip.
  - **Inputs 2+ (`Image 2..N`)** are the supporting reference ingredients thrown in alongside the board to reinforce
    identity and quality (character sheet with wardrobe states, prop sheet with modes, location sheet with sublocations
    and 6-view tour, and the style moodboard), up to 14 images total.
- **The structured timestamped prompt (`board_NN.video_prompt.txt`)** leads with the style sentence and the Director
  Board (`Image 1`), names every supporting reference ingredient by file name and role, and then drives Seedance 2.5
  through five coordinated sections:
  1. **`TIMELINE:`** — the six anchoring-moment windows `[mm:ss.s–mm:ss.s] S01..S06` (plus every `chr_` story beat when
     a board spans more than 6 `chr_` moments), detailing shot size, camera angle, movement, action, directed composition,
     focus, performance, motion phase, and every spoken line in full with speaker, on-screen (lip-synced) or off-screen
     (voiceover), and vocal delivery.
  2. **`START:`** — the exact opening composition and physical momentum in `S01` at `0.00s`.
  3. **`END:`** — the exact closing composition, alignment, and prop state in `S06` at the end of the clip.
  4. **`CAMERA:`** — timecoded camera choreography across `S01`–`S06` (`C1`–`C6`), specifying how each viewpoint tracks,
     holds, pans, or cuts across the floor plan.
  5. **`PERFORMANCE:`** — timecoded physical acting and movement choreography across the entire span (weight transfer,
     stride, breathing, eyelines, continuous prop grip, and environmental interaction).
- **Seedance 2.5** (`seedance_2_5`, mode `omni_reference`), 480p standard bitrate unless the creator asks for more, with **native audio on**: the clip carries the sound of what is on screen (ambience, weather, footsteps, breathing, handled objects) and its on-screen lines, lip-synced; no music or narration. Muting is an edit-time choice: `set_clip_audio` lists clips that play silent when music and voiceover are layered; the rest keep their sound under them. (The Grok Video fallback has no audio, so a clip that falls back is silent.)
- Each clip's prompt is saved next to its board as `board_NN.video_prompt.txt`.
