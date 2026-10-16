---
name: morpheus-director-boards
description: Pick the cut, then direct one six-cell 4K Director Board per block of the cut - timed shots, top-down map, character sheets, environment, props and lighting - each inspected against six tests, tuned at most once, and its ending carried into the next.
---

# Director Boards

A Director Board is one 16:9 4K image that is the full production spec of one clip: six timed anchoring frames, a
top-down map with character and camera positions, character turnarounds and expressions, the environment, the props and
the lighting. Together the boards cover every moment of the cut, in order, with no gaps. The video skill renders one
clip per board, led by the board, so a weak board is a weak clip.

Read the unabridged doctrine before planning the first board of a project: `get_stage_doctrine` with
`stage: "frames"` (every page). It holds the Director Board specification, its map notation and the frame director's
full role, thinking and emit packs. Desktop commands in it (`request_approval`, the CLI) are reference only; the cloud
tools below replace them.

## 1. Pick the cut

The cut is which story points become film, and for how long.

1. Agree the running time with the person (`duration_seconds`; for a music video, the song's length).
2. Choose the points: for a trailer or short, the strongest moments; for a full telling, every point in story order.
   Show the list (point id, title) and get a yes.
3. `set_cut` with `moments` (point ids, kept in story order) and `duration_seconds`. Without a duration each moment gets
   5 seconds.
4. Read the returned blocks. Each block is one board and one clip: consecutive moments that share a place and a lane, up
   to 30 seconds, with `board_id` (`board_01`, …), `cids` and `duration_ms`. A clip needs a whole number of seconds from
   4 to 30; if a block is shorter or not whole, change the moments or the duration and set the cut again.
5. `complete_stage` with `stage: "cut"`, `approved_by_user: true` once the person accepts the blocks.

## 2. Direct one board

Boards are made in cut order, one at a time, because each board opens from what the previous board was seen to end on.

For `board_NN`:

1. **Gather.** `vault_at_time` on each of its points: who is there and in which wardrobe, which props in which mode, the
   place and its sublocations, ambience, colour, movement and every dialogue line. Read the previous board's
   inspection (`list_node_media` on its first point, role `director_board`: `association_meta.end_state_observation`).
2. **Direct the six frames.** The board always has six anchoring frames: S01 establishing, S02 approach or movement,
   S03 dialogue or action part 1, S04 escalation or shift, S05 climax or dialogue part 2, S06 reaction or landing. For each,
   write a `shots[]` entry:

   | Field | What to write |
   |---|---|
   | `action` | the present-tense action at this instant, from the point (required) |
   | `size` | `extreme_wide`, `wide`, `full`, `medium`, `close`, `extreme_close` or `detail` |
   | `angle` | eye level, low, high, overhead, three-quarter, over-the-shoulder |
   | `movement` | static, slow push-in, tracking with the action, pan, crane down, dolly out |
   | `positions` | map positions: `A1`, `A2`… per character (letters follow the cast order), `C1`–`C6` cameras |
   | `continuity` | each visible person's wardrobe state and each prop's state at this frame |
   | `shot.lens_intent` | perspective in words (natural, compressed, wide and close); never an invented lens number |
   | `shot.camera_height` | seated eye height, knee height, high on the stair |
   | `shot.camera_axis` | which side of the action the camera holds; keep it across the six frames |
   | `shot.composition` | where each subject sits in frame: left of frame, centre, foreground, background |
   | `shot.focus` | what the eye lands on |
   | `shot.performance` | visible expression and pose at this instant |
   | `shot.motion_phase` | the instant inside the movement: before the reach, mid-stride, at impact |
   | `renderer_prompt` | optional: the exact words for this cell when the generic cell line is not enough |

   Rules for the six frames:
   - Positions are frame-relative ("left of frame", "enters frame right"), never a character's own left or right.
   - One continuous scene: nobody crosses the room between frames without an action that moves them, and props and
     architecture never move on their own.
   - Open S01 from the previous board's observed ending unless the story cuts away (a new place, a time jump).
   - Vary size and angle when the beat calls for it (a two-shot, then a close-up, then an over-the-shoulder answer)
     while keeping eyelines and geography.
   - Every dialogue line in the block appears in the frame where it is spoken, word for word, with its speaker.
   - Never invent canon: no new people, props, wounds or lines the graph does not hold.
3. **Plan.** `plan_board` with `project_id`, `board_id`, `look` (the moodboard look) and the six `shots`. It assembles the
   full prompt (style sentence, the Director Board preset verbatim, the fixed layout, the six frames, map, sheets,
   environment, props, lighting, global constraints and every story moment with its timecode) and the inputs: each
   person in the wardrobe the moment calls for, each prop and its modes, each place with its sublocations and tour,
   and the STYLE REFERENCE last. If it is refused, `details.missing` names the plates to make first.
4. **Render.** One job on the `director_board` route: GPT Image 2.5 Flare, quality high, 4K, 16:9, 4.25 credits (Nano
   Banana 2.1 at 4K, 3 credits, if it fails). **Budget first:** all the boards of the cut belong to the `frames` wave.
   Before the first board, `estimate_wave` with `wave: "frames"`, show the person the boards and credits,
   `request_wave_approval`, and give them the `approval_url`. Once `read_wave` says `approved`, tell the person
   "Board NN: one 4K Director Board covering S01–S06 over X seconds", then prepare and submit through
   `morpheus_provider_execution` (`get_skill`) with `wave_id` and the plan's `prepare.item_key`: it is admitted at once.
   The plan's `prepare.medias` go as `inputs` and its `association` goes with the job. A tune is a new attempt on the
   same item and draws on the same ceiling.
5. **Collect without linking.** `collect_provider_job` with `link: false`. The service polls Higgsfield read-only and,
   once the board is finished, stores its verified bytes as private project media; the result's `assets` holds the
   board's `asset_id`. While it says the job is still rendering, collect again after `poll_after_seconds`. Never upload
   the board by hand or ask the person to: it is linked only after inspection, below.

## 3. Inspect, tune once, accept

Open the stored board (inline workspace, or `get_media_delivery` with its `asset_id`) and look at the image itself. Judge it against the six tests
the plan returns:

| Test | Passes when |
|---|---|
| `story_continuity` | the six frames are one coherent sequence of this block's points, in order |
| `spatial_consistency` | every frame's positions match the top-down map |
| `character_consistency` | each person matches their plate and wears the state the moment calls for |
| `camera_consistency` | camera positions and moves are physically plausible and match the map's cones and arrows |
| `environmental_consistency` | architecture and props are stable across frames |
| `instruction_completeness` | a viewer can reconstruct the intended action, dialogue included |

A convincing-looking board can still have wrong labels, contradictory geometry or reversed arrows. Check, do not assume.

- **All six pass:** accept it with `link_node_media`, the stored `asset_id` and the plan's `association`:
  `role: "director_board"`, `targets` = every point of the block, each with `association_meta` = `board_id`,
  `inspection_passed: true` and `end_state_observation` (who is where at S06, facing which way, in which wardrobe,
  holding what, and the light). That observation is the next board's opening memory. Link this way rather than with
  `collect_provider_job` and `link: true`, which links only the frozen `board_id` and drops the inspection. Then
  `verify_workspace`.
- **A failure one edit can fix** (a wrong wardrobe in one cell, a missing prop, a reversed arrow): one tune. Prepare one
  job on the `director_board` route with the stored board as the only input (`inputs: [{ role: "image_references",
  asset_id: <the board> }]`, the same `association`) and a prompt that names exactly what stays and the one change:
  "Edit image 1. Keep every panel, label, position and the layout identical. Change only: in S04 Ren wears the borrowed
  oilskin, not the wool coat." The service sends the board to Higgsfield as the job that made it. Collect it with
  `link: false` and inspect again.
- **Still failing, or a failure no single edit fixes** (wrong story order, broken geography): stop and tell the person
  what failed and why, and offer a remake with changed `shots`. Never loop renders.

Failed boards stay in history; only the accepted board is linked as current.

## 4. Done

When every block of the cut has a current, inspected board, show the boards in order and get the person's approval.
Then `complete_stage` with `stage: "frames"`, `approved_by_user: true` and `expected_stage_version`.

Feedback after approval goes into that board's `shots` or the graph, then that board alone is remade and inspected; a
remade board makes its clip stale.

## Comics

For a comic, frames become pages: `plan_page` with the rendered frame asset ids in story order, the beat ids, a page
`layout` and the lettered `balloons` (panel, speaker, line), on the `comic_page` route (GPT Image 2.5 Flare, 2:3).

## Timed speech carried into video
Before rendering a board, assign each selected graph dialogue line a speaker CID and visual reference name, exact text, vocal tone/delivery, and proposed start/end within the board duration. Include this timecoded speech schedule in the structured board specification and map each line to the corresponding S01–S06 anchor frame. The board caption should show speaker and text at the shot where speech happens; don't rely on the image model's typography as authoritative timing. Use the same unaltered speech schedule during subsequent `plan_clip` prompting. Flag timings too short for delivery or mismatched with shot choreography. Spoken on-screen dialogue is for native video audio, never separately generated VO.
