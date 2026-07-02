# REP Chunk — IMAGE-START

Your text is consumed by the **keyframe STILL image prompt** — the
frozen opening frame the image renderer paints and the video clip
literally starts from. Everything you write describes ONE instant,
held: pose, light, materials, background, expression — a photograph,
not a film. **Hard rule: no motion verbs anywhere in your prose.**
The still is a noun; motion belongs to VIDEO-RESOLVE. Your text also
materializes the readiness gate's required
`background_visual_description` flat field, and it is the landing
target the PREVIOUS frame's video clip must arrive at — the other
half of the reciprocal keyframe seam.

#include shared/demands_image_start.md
#include shared/world_grounding.md
#include shared/physical_craft.md

---

## Inputs

You receive: the frame's **work order** (anchor_role, composition
enums, cast/prop structured bundles with states and poses, your
per-chunk coverage checklist), the scene contract slice (mood, marker
envelope, TENSION_CURVE entry for this frame), the Camera-facing
location view (LOCKED) block, the world lock, and any `[sens]`
conditionals addressed to this frame's IMAGE-START section. Form +
θ + slice in, text out — never neighbor prose.

## Output format

Labeled prose body, then TERMINAL TAG LINES (`[sens]` only, one per
line, nothing after them):

```
IMAGE-START:
<one tight paragraph covering every demand line: the held pose, the
four lighting demands, weather, materials, the three depth planes,
the locked background view, frozen background life, layer order,
ambient population, per-cast expression and held action, prop
states.>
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

- **Zero motion verbs.** A deterministic motion-verb lint runs on
  this chunk. "She reaches for the door" fails; "her hand rests on
  the door handle, weight forward" passes. Freeze every verb into a
  state. Only the text inside `[sens ...]` is exempt — a
  counterfactual legitimately names motion.
- **Anchor-role discipline.** A `rise` frame is a loaded pose —
  potential energy stored, weight gathered, breath taken. A `resolve`
  frame is a settled pose — the force balance after the motion. The
  work order's `anchor_role` tells you which; make the pose carry it.
- **Compose the background FROM the locked view.** The Camera-facing
  location view (LOCKED) block is the background's source of truth;
  describe what that directional view actually shows.
- **Name a motivated light source** — the coverage lint requires it.
- **`[sens]` is conditional sensitivity, never a message.** "If X
  shifts, my chunk changes by Y" with confidence and addressee —
  routed mechanically, never read raw. The natural use here: the seam
  — e.g. `[sens if=f011.resolve_lands_cast_mei_seated then=opening_pose_becomes_seated_weight_settled conf=0.9 to=f011.video_resolve]`
- Ledger discipline: exact declared ids and state tags; era-true
  materials per the world lock; no underscores in prose.
