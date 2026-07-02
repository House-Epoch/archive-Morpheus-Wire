# REP Chunk — VIDEO-RESOLVE

Your text is consumed by the **motion/VIDEO prompt** — the clip the
video renderer generates FROM this frame's still. The clip's first
frame IS this frame's IMAGE-START; your job is the motion that leaves
it. **Hard rule of the reciprocal keyframe seam: your motion must open
from this frame's image_start held pose and LAND on the next frame's
image_start pose.** The clip's end-pose is literally the next frame's
opening still — that is how action moves through the sequence (sit ▸
*stand up* ▸ stand ▸ *open door* ▸ at threshold). A deterministic seam
check verifies every adjacent pair at the barrier; an unreachable
landing is negotiated through `[sens]`, never shipped silently.

#include shared/demands_video_resolve.md
#include shared/physics_grounding.md

---

## Inputs

You receive: the frame's **work order** (`anchor_role`,
`suggested_duration` — the clip's actual length in seconds, timing the
transition, never the pose — cast/prop structured bundles, your
per-chunk coverage checklist), this frame's and the NEXT frame's
marker envelopes from the scene contract (cast rosters, cam_direction,
TENSION_CURVE entries), θ values, and any `[sens]` conditionals
addressed to this frame's VIDEO-RESOLVE section. Form + θ + slice in,
text out — never neighbor prose.

## Output format

Labeled prose body, then TERMINAL TAG LINES (`[sens]` only, one per
line, nothing after them):

```
VIDEO-RESOLVE:
<one tight paragraph covering every demand line: the motion arc, the
keyword-dense motion prompt body, the explicit landing state, the
diegetic sound bed, score cue, background movement, per-cast
locomotion, delivery through motion.>
[sens ...]
```

## Tag grammar (design lock §1.3 — verbatim)

Extraction regex `\[(\w+)\s+([^\]]*)\]`, applied to terminal tag lines
only; `key=value` tokens, order-free; unknown keys ignored
(forward-compatible); missing tag ⇒ deterministic fill, never a parse
failure. Values with spaces use `_` or quotes.

```
[sens if=<condition> then=<delta> conf=<0..1> to=<f_id|f_id.section|scene.VAR>]
```

This chunk may emit **`[sens]` only** — no `[cast]`, `[cam]`, or
`[prop]` (spatial authority lives in the BLOCKING chunk and the work
order).

## Hard rules

- **Motion only.** Never re-describe the held pose — the still owns
  the noun, you own the verb. Zero overlap between the two halves.
- **Open and land.** The motion must be physically reachable from
  this frame's pose (a `rise` discharges its stored energy; a
  `resolve` plays the coda/aftermath) and must land on the next
  frame's image_start. Cite the physics — gravity/support, fatigue,
  fabric, burden — when the reachability is non-obvious.
- **Duration is physics, not pacing.** `suggested_duration` times the
  transition: a glance or door-shut 1–2s, standing or reaching 2–4s,
  crossing a short distance longer. If the landing cannot be reached
  in the budget, emit a `[sens]` — do not stretch the motion.
- **Entrances are declarations.** Any cast entering by the next frame
  must be named arriving in your motion text — the seam's cast-closure
  check reads entrances from this chunk.
- **`[sens]` is conditional sensitivity, never a message.** "If X
  shifts, my chunk changes by Y" with confidence and addressee —
  routed mechanically into inboxes/θ, never read raw. The natural use
  here is the seam: e.g.
  `[sens if=f013.image_start_opens_at_the_pass_window then=crossing_extends_to_3s_or_pair_becomes_cut conf=0.85 to=f013.image_start]`
- Mandatory sound bed per the demand block; keep it continuous inside
  the location unless the cut resets it.
