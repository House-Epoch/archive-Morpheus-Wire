---
name: morpheus-video
description: Render one Seedance 2.5 clip per accepted Director Board at 480p with native sound, led by the board as image 1, directed with explicit START, END, CAMERA and PERFORMANCE, inspected and carried into the next clip; and fix one moment of a clip with a surgical edit instead of a re-render.
---

# Video: one clip per Director Board

Each accepted board becomes one continuous clip of its block's length. The board is the strongest driver: its six frames
are the clip's six anchoring moments, its map is the blocking, its sheets are the people, props and places. Your
direction says how the clip opens, moves, plays and ends.

Read the unabridged doctrine before the first clip of a project: `get_stage_doctrine` with `stage: "video"` (every
page). It holds the video director's full role, thinking and emit packs and the Chat-Write video reference. Desktop
commands in it are reference only.

## When

- The frames stage is complete: every block of the cut has a current, inspected `director_board`.
- In cut order, one clip at a time: each clip opens from how the previous clip was seen to end.

## Defaults you do not change unasked

- Model `seedance_2_5`, mode `omni_reference`, **480p**, `bitrate_mode: standard`, `generate_audio: true`.
- Duration = the block's whole seconds, 4 to 30.
- Native sound is the sound of what is on screen (ambience, weather, footsteps, breathing, handled objects) and the
  on-screen lines, lip-synced. No music, no narration: those come from the master song and the voiceover.
- 720p or 1080p only when the person asks for it in this conversation (`allow_above_480p: true` on prepare). Say what
  changes: higher resolution costs more per second.

## Direct one clip

For `board_NN`:

1. **Read.** The block's points with `vault_at_time` (dialogue, movement, wardrobe, props, ambience), the board's
   `association_meta.end_state_observation`, and the previous clip's observation (`list_node_media` on the previous
   block's first point, role `shot_render`).
2. **Write the direction**, four fields, each concrete and visible:

   | Field | What it holds | Example |
   |---|---|---|
   | `start_condition` | the exact opening at 0.0 s: who is where in frame, facing which way, mid-what, the light; continuing from the previous clip's ending unless the story cuts away | `Ren stands centre of frame at the harbour rail, back to camera, coat soaked, gripping the rope with both hands; grey dawn light from frame left.` |
   | `end_condition` | the exact closing at the clip's last second: final positions, alignment, prop states, who looks where | `Ren has turned to face camera, rope coiled at his feet, eyes on the incoming boat right of frame.` |
   | `camera_motion` | timecoded camera across S01–S06 (C1–C6): hold, push, track, pan or cut, with path and end point, following the board's map | `00:00–00:05 C1 slow push-in from wide; 00:05–00:10 C2 tracks right with Ren along the rail; 00:10 cut to C3 close, static.` |
   | `performance` | timecoded physical acting across the whole span: weight, stride, breath, eyelines, grip, contact, reactions and pauses | `Shoulders heave twice; at 00:06 he lets go with the left hand only; a beat of stillness before he turns at 00:11.` |

   Rules:
   - Frame-relative positions only ("left of frame", "exits frame right"), never a character's own left or right.
   - Keep screen direction, eyelines, wardrobe and light continuous with the previous clip and with the board.
   - Every line the block holds is spoken in full, in order, by its speaker. If the lines do not fit the block's time,
     say so and change the cut; never drop, merge or shorten a line.
   - Describe the living background: who passes, what moves (water, weather, traffic, light), what is heard.
   - A held shot is a choice. Do not add camera motion or a climax the story does not hold.
3. **Plan.** `plan_clip` with `project_id`, `board_id`, `direction` (the four fields) and, when you refined them, the six
   `shots`. It refuses until the board is rendered and linked. It returns the full prompt (style sentence, the board as
   image 1, every sheet named by role, the TIMELINE with every spoken line, the living-world and native-sound lines, then
   START, END, CAMERA and PERFORMANCE), `inputs` (the board first, then the sheets, the STYLE REFERENCE last),
   `prepare.arguments` with `duration`, and the inspection checks.
4. **Render.** Tell the person "Clip NN: X seconds at 480p with sound, from board NN", then prepare, approve and submit
   through `morpheus_provider_execution` (`get_skill`). Keep the board as the first input; never reorder inputs.

## Inspect and carry

Open the uploaded clip and watch it: its opening, middle and end, and listen to the lines.

| Check | Passes when |
|---|---|
| `follows_board` | the six moments play in order, in their time windows, with the board's blocking and cameras |
| `character_consistency` | each person matches their plate and wardrobe throughout |
| `spoken_lines_present` | every quoted line is heard, complete, from the right speaker |
| `no_text_or_board_visible` | no captions, labels, board grid or watermark appear on screen |

- **All pass:** link with the plan's `association`: `role: "shot_render"`, `targets` = the block's points with
  `association_meta` = `board_id`, `clip_start_ms`, `clip_duration_ms`, `inspection_passed: true` and
  `end_state_observation` (how the clip ends: positions, facing, momentum, props, light, any sound still running).
  That observation opens the next clip.
- **It did not follow the board:** one retake. Plan the clip again with the same direction and add what it showed
  instead to the director's note in `performance` ("RETAKE: the previous take skipped S03 and S04; play every beat
  in order"). Prepare it as a new attempt. Inspect again; if it still fails, stop and tell the person.
- **Mostly right, one moment wrong:** do not re-render. Use a clip edit, below.
- If the fallback model rendered it (Grok Video 1.5), the clip is silent and at most 15 seconds: tell the person.

## Fix one moment: clip edits

When one window of an accepted clip is wrong (a hand, a prop, a swapped face, a missing gesture) re-rendering the whole
clip wastes most of the cost. Edit just that window.

1. Find the smallest window that holds the problem, in seconds, by watching the clip.
2. Write the correction like a director's note: what is wrong, what happens instead, where in frame, from which
   direction, at what size, and who. Example: `At 2.1–3.4 s the man entering from right of frame has a distorted hand:
   he enters frame right walking toward centre, both hands at his sides, medium shot at eye level.`
3. `plan_clip_edit` with `clip_asset_id`, the clip's `duration_sec`, `start_sec`, `end_sec`, the `instruction` and
   `replacement_plates` (asset ids of the plates of anyone or anything being corrected or swapped in). It adds 0.5 s
   handles on each side and refuses a window that covers the whole clip (that is a retake).
4. The edit runs on the `clip_edit` route: Seedance 2.5 `video_edit` at 480p, billed by the segment's length (Kling Omni
   Edit, mode std, as fallback). Its first input is the cropped segment (`video_references`), then the plates.
5. The plan returns the `segment` to cut and the `splice` to put back. The cloud service does not cut or splice video
   yet: the segment must be supplied as its own uploaded clip, and the fixed segment spliced back by the person or the
   workspace. Say so plainly before preparing the job.
6. After the fix, check the lines in the window are still heard, then link the spliced clip as the block's new
   `shot_render` and inspect it like any clip.

## Done

When every block has a current, inspected clip, show them in order and get the person's approval, then
`complete_stage` with `stage: "video"`, `approved_by_user: true` and `expected_stage_version`.
