---
name: morpheus-video
description: Render one Seedance 2.5 clip (720p by default) with native audio per approved storyboard of a workspace, led by the director board and the reference sheets, check its dialogue with Whisper (one automatic extension when its route is ready, then a flag), and let the person keep or redo each clip.
---

# Video: one clip per approved storyboard

Each approved storyboard becomes one clip of at most 30 seconds (sized by the board or pick `duration_seconds` in the workspace arrangement; time points themselves are sequential and laned with no fixed duration in the graph), in the board's order, with
native audio. Dialogue rides inside the source text; it is neither pre-split nor pre-stretched. Comic workspaces make
comic pages instead (`morpheus_output_routing`).

## How to Size Variable Boards (Cells `1..4`) & Clip Duration (`duration_seconds` `4s..30s`)

Because `time_points` in the graph represent **what happens in sequence** (zero fixed duration), a board's **cell count (`1..4` time points)** and **clip `duration_seconds` (`4s..30s`)** are chosen in `workspace.arrangement.picks` to match what the shot showcases:

1. **Match Cell Count (`1..4` time points) to Visual State Transitions in One Location:**
   - **1-Cell Board (`1/4` — Single Hero Moment / Stinger / Establishing Hold):** Use for one sustained image, title/button stinger, quick reaction, or hero product reveal (`4s–6s`).
   - **2-Cell Board (`2/4` — Cause & Effect / Setup & Payoff):** Use for a 2-state transition (`Before -> After`, `Approach -> Stop`, `Question -> Reaction`, `Action -> Impact`) (`6s–10s`, ~3s–5s per cell).
   - **3-Cell Board (`3/4` — Beginning, Turn, Resolution):** Use for a 3-beat exchange or physical turn (`9s–15s`, ~3s–5s per cell).
   - **4-Cell Board (`4/4` — Full Multi-Beat Sequence / Choreographed Scene):** Use when a location beat has 4 distinct sequential poses/moments (`8s–30s` depending on speech and motion density).
2. **Apply the 3 Duration Sizing Laws per Board (`pick.duration_seconds`):**
   - **Dialogue Floor (Never Starve Speech):** Spoken dialogue requires ~**2.5–3 words/sec** plus **2s** of acting/reaction breathing room (`min_seconds = Math.ceil(spoken_words / 2.8) + 2`). Never set `duration_seconds` below `min_seconds`.
   - **Kinetic vs. Dramatic Tempo (Prevent Slow-Motion Drift):** Fast physical action or montage boards with no dialogue should run **2s–3s per cell** (`8s–12s` for a 4-cell board) so Seedance renders crisp motion rather than drifting in slow motion. Deliberate dramatic blocking or atmospheric holds run **4s–7s per cell** (`15s–28s` for a 4-cell board).
   - **Format Cut Rhythm:** Trailers/teasers (`30s–90s`) use `4–8` boards at `6s–15s` each (mixing fast `4s–6s` hooks/stingers with `8s–15s` dramatic 4-cell turns); narrative film scenes size each board bottom-up (`12s–30s`) from its dialogue and staging weight.

## When

- A clip waits, by design, for its kept frames and an approved storyboard (`approve_storyboard`). That wait is not a fault; do not try another way.
- One board at a time or the whole workspace at once, as the person prefers.

## Defaults you do not change unasked

- Seedance 2.5 `omni_reference`, 720p by default (CLIP_RESOLUTION), standard bitrate, native audio on, at most 30 seconds. A resolution
  or bitrate the person asks for is used as given; no price ever blocks it.
- Inputs, six slots, in this order: 1 the director board (code-composed, 5040×2160) → 2 the location sheet → 3 the cast sheet
  → 4 the prop sheet → 5 the style reference → 6 the grounding video (optional: read from the board node's `grounding_media`
  link. Grounding media, e.g. from SpatialLang, if applicable; omitted cleanly when absent, role `video_references`). The song slice
  (`audio_references`) follows the six slots when the workspace has a song.
- The prompt: do not write it. One model call per board writes it from the director board picture and the time points
  (characters by name, motion and storytelling, dialogue exact) and freezes it on the item. `read_wave` shows it as
  `item.video_prompt` before approval; prepare uses it as written.

## Run

1. `request_wave_approval` with `project_id`, `workspace_id` and `wave: "output"`: one `clip` item per board, with its
   known cost as information (the table prices only 480p, 3 credits a second; 720p shows as not known). Show it. Nothing runs until the person approves the frozen wave (in chat: Story Atom `story_atom_approval` present, then confirm), or the agent approves it when the person delegated that in chat.
2. When `read_wave` says `approved`, prepare each clip with `prepare_provider_job`: `route: "clip"`, the `wave_id` and
   `item_key`, the inputs in slot order (the board node's current `director_board` link from `list_node_media`, then the
   `video_inputs_after_board` sheets `compose_board_sheets` returned for that board, then the style reference and the grounding video when present), the frozen `video_prompt`, and:
   - `association`: `role: "clip"`, `targets` = every time point of the board with its `time_point` (snap-back: the clip
     links to its original time points), `workspace_id`;
   - `dialogue`: each time point's dialogue lines, in clip order;
   - `tag_details`: the same tag details the clip's inputs carry (who is who), reused by its extension.
   Follow `morpheus_provider_execution`.
3. The queue submits it and collects it. When it is stored, code transcribes its audio with Whisper and compares it word
   for word with the dialogue of each time point:
   - every time point whose dialogue is fully present is struck (succeeded);
   - at the first time point whose dialogue is missing or cut off, the service makes ONE automatic extension: the last 3
     seconds of the clip as the input video of a Seedance edit with the clip's settings, prompt "Finish scene dialogue."
     followed by the unstruck dialogue and the tag details. It is covered by the clip's approval (available when the `clip_extend` route is ready).
   - if the dialogue is still missing after the extension, a flag tells the person that one extension was tried, the
     dialogue is still incomplete, and no further extension runs until they approve one.
   Report what the check found; never claim a line was spoken that the check did not strike.
4. Review the clip against its board and the graph before the person sees it; raise a flag with `raise_flag` for
   anything that contradicts the graph. The person chooses keep or redo per clip; a redo is a new request for the same
   output (the newest request wins; the earlier clip stays in version history).

## Fixing one moment

The editor (never final) fixes one moment without remaking the whole clip: a clip window rerun or a timeline edit,
priced as it runs ("about X"). A change to the story itself goes through Story Atom: the base changes, everything built on
it goes stale, and the person answers the rebase choices; `rebase_choices` records the answers and the `rebuild` wave remakes
what is stale, in order. The person's confirmation through Story Atom starts that rebuild (the editor has no approval form; it is paid
as it runs).

## Done

A clip is done when it is stored, linked to every time point of its board, its dialogue check is recorded, and the person
kept it. Then audio and assembly follow (`morpheus_audio_and_assembly`).

## Never

- Never change the six inputs' order.
- Never run a second automatic extension; never extend without the clip's approval.
- Never present a provider receipt as a clip.


## Saved-wave approval options

The person approves a frozen saved wave by explicit contextual chat/voice yes/no through Story Atom `story_atom_approval`. Call action `present` with owned project_id/workspace_id/wave_id; show or speak its exact canonical estimate/question, then WAIT for the person’s actual current answer. Call action `confirm` with the exact returned presentation_id, channel chat|voice, verbatim person_quote, and in_reply_to_presented_estimate:true only for that response. A preview, provider connection, blanket permission, silence, unrelated or ambiguous yes never approves. A no declines that presentation and starts nothing; the wave is not cancelled. After explicit reconsideration, freeze a fresh wave and present it; do not erase a prior decision. First decision wins; after uncertainty use action `status` with the same presentation, never retry approval or provider submission blindly. Evidence is authenticated-caller, agent-attested person text, not independently authenticated speech. Confirm only the frozen manifest; honor current person-requested scope and explicit pauses/stops. Single-job chat confirmation is unsupported; use a properly prepared saved wave where applicable. If the person told you in chat that you may approve on their behalf, you may call action `approve` with delegated_in_chat:true yourself for that frozen wave; nothing about the delegation is stored, and every approval returns the price and items. The person can withdraw this any time in chat; then go back to present and confirm.
