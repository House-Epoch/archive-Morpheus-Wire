---
name: direct_video_clip
description: Render one Seedance 2.5 clip per Director Board, led by the board, with every reference named by file and a timestamped shot timeline that spells out who says each line and how.
---

# Video from Director Boards

**When:** the boards are approved. The full video doctrine (Chat-Write) is in `chatwrite_reference.md` and is
appended to `agent.md`. The clip director's full prompt pack — `1_role.md`, `2_emit.md`, `3_thinking.md`,
folded in from the retired `agent_prompts/` release library — is in `prompts/video_director_agent/`; read it
before directing or redoing a clip.

## Run
`request_approval` with stage `video`; say how many clips and how many seconds. Clips that exist are kept. To remake
one: `"redo": ["board_02"]`. Then a voiceover if the piece needs narration, then `run_stage` `stitch`.

Reuse requires a receipt matching the current accepted board, ingredients, notes and doctrine.
The full local CLI video-director pack executes before submission; its validated VideoDirection controls the clip.
Feedback belongs under `video` in `story/director_notes.json`. Final assembly refuses missing or stale clips;
every board in the agreed cut must be represented. Legacy media is retained until explicitly redone.

## How a clip is made
- **One clip per board**, as long as the board's contained duration (whole seconds, 4 s at the least, 30 s at most).
- **References, in order:** the Director Board is image 1, then the board's own references (people in their state,
  props, the place, its tour, sublocations, the moodboard), 14 at most.
- **The prompt** leads with the style sentence and the board, then names every reference by file name and what it
  is, then the six shots as a timeline `[00:00.0–00:01.7] S01: wide establishing, eye level, slow push-in. …`.
  Every spoken line is written out in full with the speaker, on screen (lip-synced) or off (voiceover), and their
  vocal quality and delivery, and is spoken in order. The world stays alive behind the action; no on-screen text.
- **Seedance 2.5** (`seedance_2_5`, mode `omni_reference`), 480p standard bitrate unless the creator asks for more.
- Each clip's prompt is saved next to its board as `board_NN.video_prompt.txt`.
