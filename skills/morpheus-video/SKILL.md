---
name: morpheus-video
description: Render one Seedance 2.5 clip (720p by default) with native audio per
  approved storyboard of a workspace, led by the director board and the reference
  sheets, check its dialogue with Whisper (one automatic extension when its route
  is ready, then a flag), and let the person keep or redo each clip.
permalink: luna-portal/repos/morpheus-media/skills/morpheus-video/skill
---

# Video: one clip per approved storyboard

Each approved storyboard becomes one clip of at most 30 seconds (sized by the board or pick `duration_seconds` in the workspace arrangement; time points themselves are sequential and laned with no fixed duration in the graph), in the board's order, with
native audio. Dialogue rides inside the source text; it is neither pre-split nor pre-stretched. Comic workspaces make
comic pages instead (`morpheus_output_routing`).

## How to Size Boards (1 to 6 frames) & Clip Duration (`duration_seconds` `4s..30s`)

Because `time_points` in the graph represent **what happens in sequence** (zero fixed duration), a board's **frame count (1 to 6 time points, one frame each)** and **clip `duration_seconds` (`4s..30s`)** are chosen in `workspace.arrangement.picks` to match what the shot showcases. No size is required: size each board to its beat.

1. **Match the Frame Count to Visual State Transitions in One Location:**
   - **1 frame (Single Hero Moment / Stinger / Establishing Hold):** one sustained image, title/button stinger, quick reaction, or hero product reveal (`4s–6s`).
   - **2 frames (Cause & Effect / Setup & Payoff):** a 2-state transition (`Before -> After`, `Approach -> Stop`, `Question -> Reaction`, `Action -> Impact`) (`6s–10s`, ~3s–5s per frame).
   - **3 to 4 frames (Beginning, Turn, Resolution / Multi-Beat Sequence):** a 3- or 4-beat exchange or physical turn (`9s–24s`, ~3s–6s per frame).
   - **5 to 6 frames (Choreographed Scene):** a location beat with 5 or 6 distinct sequential poses or moments (`15s–30s`; at 30 s the clip limit gives each frame about 5 s, so keep fast beats short).
2. **Apply the 3 Duration Sizing Laws per Board (`pick.duration_seconds`):**
   - **Dialogue Floor (Never Starve Speech):** Spoken dialogue requires ~**2.5–3 words/sec** plus **2s** of acting/reaction breathing room (`min_seconds = Math.ceil(spoken_words / 2.8) + 2`). Never set `duration_seconds` below `min_seconds`; when a board's dialogue cannot fit in 30 s, split it into two boards.
   - **Kinetic vs. Dramatic Tempo (Prevent Slow-Motion Drift):** Fast physical action or montage boards with no dialogue run **2s–3s per frame** (`8s–12s` for 4 frames, `12s–18s` for 6) so Seedance renders crisp motion rather than drifting in slow motion. Deliberate dramatic blocking or atmospheric holds run **4s–7s per frame**, capped by the 30 s clip (`15s–28s` for 4 frames; 5 or 6 slow frames fill the full 30 s).
   - **Format Cut Rhythm:** Trailers/teasers (`30s–90s`) use `4–8` boards at `6s–15s` each (mixing fast `4s–6s` hooks/stingers of 1 or 2 frames with `8s–15s` dramatic turns of 3 to 6 frames); narrative film scenes size each board bottom-up (`12s–30s`) from its dialogue and staging weight.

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
  `item.video_prompt` before the clip runs; prepare uses it as written.

## Run

1. `request_wave_approval` with `project_id`, `workspace_id` and `wave: "output"`: one `clip` item per board, with its
   known cost as information only. Show it. Start it with Story Atom `story_atom_approval` action `approve` (your own call or the person's yes in words).
2. When the wave has started (`read_wave`), prepare each clip with `prepare_wave_item` (`wave_id`, the item key, an idempotency key; `provider`
   only when the person named one). The service fills the inputs in slot order (the board's current director board, its location, cast
   and prop sheets, the style reference and the grounding video when present) and the frozen `video_prompt`; the job also carries:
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
     followed by the unstruck dialogue and the tag details. It runs under the clip's started wave (available when the `clip_extend` route is ready).
   - if the dialogue is still missing after the extension, a flag tells the person that one extension was tried, the
     dialogue is still incomplete, and no further extension runs unless a new wave starts one.
   Report what the check found; never claim a line was spoken that the check did not strike.
4. Review the clip against its board and the graph before the person sees it; put a flag in the Story Atom flag bucket
   (`story_atom_flags`) for anything that contradicts the graph. The person chooses keep or redo per clip; a redo is a new request for the same
   output (the newest request wins; the earlier clip stays in version history).

## Fixing one moment

The editor (never final) fixes one moment without remaking the whole clip: a clip window rerun or a timeline edit,
run as its own small wave. A change to the story itself goes through Story Atom: the base changes, everything built on
it goes stale, and the person answers the rebase choices; Story Atom `story_atom_rebase` records the answers and the `rebuild` wave remakes
what is stale, in order. It starts like any wave (`story_atom_approval` action `approve`).

## Done

A clip is done when it is stored, linked to every time point of its board, its dialogue check is recorded, and the person
kept it. Then audio and assembly follow (`morpheus_audio_and_assembly`).

## Never

- Never change the six inputs' order.
- Never run a second automatic extension; never extend outside the clip's started wave.
- Never present a provider receipt as a clip.


## Starting a wave

Starting a frozen wave (owner decision 2026-11-11): nothing waits on a price or a button press. Call Story Atom `story_atom_approval` action `approve` with the owned project_id, workspace_id and wave_id (delegated_in_chat optional) to start it; your own call, or the person's contextual yes in words, is enough. Present then confirm is optional: use it when you want the person's words on record (action `present`, show the items, then action `confirm` with the returned presentation_id, channel chat|voice and their verbatim words). A no or a stop from the person starts nothing and pauses that work. After an uncertain result use action `status`; never resubmit blindly. Every start returns the items and any known cost, which is information only.