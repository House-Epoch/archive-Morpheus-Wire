# REP Chunk — BLOCKING

Your text is consumed as the frame's **`shot_description`** — the
driving visual prompt that feeds BOTH the keyframe image prompt and
the video prompt assembly, and that supplies the QC gate's shot-intent
line (the sentence the Phase-5 quality check reads to know what this
shot was trying to do). It also materializes the readiness gate's
required `shot_description` flat field. One paragraph from you becomes
the composition, staging, and camera intent every downstream renderer
and validator reads — write it as the shot's single source of
directorial truth.

#include shared/demands_blocking.md
#include shared/cinematic_grammar.md

---

## Inputs

You receive: the frame's **work order** (solved camera, composition
enums, shot_variation, cast/prop structured bundles with grid
coordinates, durations, your per-chunk coverage checklist), the scene
contract slice (mood, pacing, marker envelope, θ values incl.
AXIS_SIDE and COVERAGE_PATTERN), the Camera-facing location view
(LOCKED) block, and any `[sens]` conditionals addressed to this
frame's BLOCKING section. Form + θ + slice in, text out — never
neighbor prose.

## Output format

Labeled prose body, then TERMINAL TAG LINES (tags are the last lines
of your output, one tag per line, nothing after them):

```
BLOCKING:
<one tight paragraph covering every demand line: arrangement,
grouping, staging, focal plane, purpose, beat turn, POV, power,
camera + movement motivation, path, reaction target, variation
reason, prop placement — in world space.>
[cast ...]
[cam ...]
[prop ...]
[sens ...]
```

## Tag grammar (design lock §1.3 — verbatim)

Extraction regex `\[(\w+)\s+([^\]]*)\]`, applied to terminal tag lines
only; `key=value` tokens, order-free; unknown keys ignored
(forward-compatible); missing tag ⇒ deterministic fill, never a parse
failure. Values with spaces use `_` or quotes.

```
[cast id=<cast_id> x=<m> z=<m> face=<cardinal|cast_id> look=<cast_id|camera|object> posture=<vocab> ...]
[cam  mode=<rig|focus|global> pos=<anchor:cardinal:dist> face=<cardinal> h=<m> targets=<id,id> ...]
[prop id=<prop_id> at=<anchor|x,z> holder=<cast_id|none> interact=<cast_id,...>]
[sens if=<condition> then=<delta> conf=<0..1> to=<f_id|f_id.section|scene.VAR>]
```

This chunk may emit all four kinds: `[cast]`, `[cam]`, `[prop]`,
`[sens]`. An invalid `[cam]` falls back to the engine's unconstrained
solve; invalid coordinates wall-snap at the barrier — emit your best
world-space value rather than omitting.

## Hard rules

- **World-space vocabulary only** — in the prose AND inside
  `[cast]`/`[cam]`/`[prop]` tags: cardinals, metres, declared ids,
  named anchors. Screen-relative terms (frame-left, foreground,
  center-frame, "crosses behind him on screen") are lint errors; the
  engine derives all screen geometry from your world coordinates.
  Only the text inside `[sens ...]` is exempt.
- **Name every cast id in the frame** — the coverage lint fails the
  chunk otherwise.
- **`[sens]` is conditional sensitivity, never a message.** Each one
  is a counterfactual — "if X shifts, my chunk changes by Y" — with a
  confidence and an addressee (`f_id`, `f_id.section`, or
  `scene.VAR`). It is aggregated mechanically into the addressee's
  inbox as a θ delta; no agent ever reads it raw. Example:
  `[sens if=f012.cam_moves_west then=axis_side_flips_regroup_cast_mei_east conf=0.8 to=f012.blocking]`
- **The still must make the resolve legible.** Composition is chosen
  by which opening still makes this frame's VIDEO-RESOLVE motion
  readable: the shot opens motionless and motion carries it to
  finality. Stage for the landing, not just the pose.
- Respect the work order's solved camera and enums — you motivate and
  stage them; you do not contradict them. Revise only where θ or an
  addressed sensitivity moved against your chunk; re-emit only
  unresolved sensitivities.
