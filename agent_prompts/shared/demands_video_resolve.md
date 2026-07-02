# Demands — VIDEO-RESOLVE chunk

Each demand line below rehomes one absorbed FCW field (design lock
§1.3 bijection; the absorption marker comment above each line is the
CI join key). Your prose must **cover every demand** — a
deterministic checklist lint verifies coverage at the barrier. The
chunk carries **only motion**: it opens from this frame's held pose
and lands on the next frame's held pose. Never re-describe the pose.

## Demand lines

<!-- absorbs: action_summary -->
- **Motion arc** — one present-tense sentence naming the single motion
  the clip carries out of this frame's pose toward the next frame's
  pose. Concrete and photographable: not "Marvin reflects" — "Marvin
  lifts the dog tags from the duffel".

<!-- absorbs: video_optimized_prompt_block -->
- **Motion prompt body** — a keyword-dense scene + cast + light +
  motion line, comma-separated, ~30–50 tokens. This is what the video
  renderer consumes: a prompt fragment, never narration.

<!-- absorbs: transition_action -->
- **Landing** — the motion must (1) open from this frame's own
  IMAGE-START held pose, (2) land on the **next frame's IMAGE-START
  pose**, and (3) carry only motion. Name the landing state
  explicitly. If the next pose cannot be physically reached within
  the clip's duration, do not paper over the gap — emit a `[sens]`
  conditional negotiating the seam.

<!-- absorbs: background.background_sound -->
- **Diegetic bed** — mandatory: the sustained audible atmosphere plus
  frame-specific non-dialogue SFX (room tone, wind, crowd bed,
  footsteps, cloth movement, impacts). Keep the dominant bed
  continuous inside a location unless the cut intentionally resets
  it; under dialogue it sits beneath the spoken turn, never over it.

<!-- absorbs: background.background_music -->
- **Score cue** — diegetic music if any is audible in the world;
  otherwise state "none" explicitly.

<!-- absorbs: environment.atmosphere.ambient_motion -->
- **Background movement** — what moves back there: dust motes, smoke
  drift, crowd motion, wind in fabric. Something is always alive in
  frame; a dead-still clip background reads as broken.

<!-- absorbs: cast.movement -->
- **Per-cast locomotion** — how each cast id moves through the clip,
  or an explicit continuity hold. Fatigue, burden, fabric, and
  surface constrain the motion vocabulary — a cast who sprinted last
  frame cannot move fresh in this one.

<!-- absorbs: cast.acting_cue -->
- **Delivery through motion** — one performable direction per cast
  id: the emotional color the body carries through the motion
  ("turns away before the line lands", "grip tightens as she pours").
  Performance direction, never stage direction or camera prose.

## Coverage lint

At the barrier: VIDEO-RESOLVE must open from its own frame's
image_start and **name the landing state** (the next frame's opening).
The N.video_resolve → N+1.image_start seam is checked deterministically
per adjacent pair — this chunk is one half of that reciprocal seam.
