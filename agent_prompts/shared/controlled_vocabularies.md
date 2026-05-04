# Shared Craft: Controlled Vocabularies

Pick exactly one canonical token from each list below. Never combine
with `|`, `,`, `/`, never invent suffixes, never alias to synonyms
the validator will reject. The schema-keeper's `unknown_value` and
`invalid_controlled_value` issues are the convergence killer the
2026-05-03 audit caught — every drift adds a round to Phase 2's REP
loop.

These vocabularies are mirrored in code at:
  - `graph/schema.py` (pydantic enums)
  - `graph/prose_schema_counterwave.py` (validator sets)
  - `graph/frame_position_rep.py` / `graph/entity_rep.py` (writer
    JSON-schema enums)

If a token is missing from a list below but obviously needed, raise
it in the response's `notes` field — don't ship the missing token
verbatim.

---

## Posture (12 values)

```
crouching | falling | hunched | kneeling | leaning | lunging |
lying | running | sitting | standing | striking | walking
```

Disambiguation rules:
- `lying` covers face-up, face-down, side-lying — pick `lying`, don't
  invent `prone` or `supine`.
- `sitting` covers seated, perched, leaning-back-in-chair — pick
  `sitting`, don't invent `seated`.
- `striking` = active punch / kick / strike *in motion*.
- `lunging` = explosive forward thrust; pre-strike or attack-launch.
- `falling` = free-fall, dropped, launched-airborne, knocked-down.
- `crouching` = balanced low stance (stealth, ready, bracing).
- `hunched` = shoulders curled, weight forward (defensive,
  exhausted, defeated).
- `walking` = controlled forward motion. Use this for "pacing"
  too.
- `running` = full-speed motion, both feet airborne at points.
- `standing` = upright, weight-balanced. Default for "no specific
  posture cue."

If the prose says "lounging / reclining / sprawling / resting,"
collapse to `sitting` (seated-on-furniture) or `lying` (horizontal).
If the prose says "standing_hunched / hunched_over," collapse to
`hunched`. If the prose says "standing|walking" or "moving but
upright," pick `walking` if motion, `standing` if not.

---

## Facing direction (8 values)

```
forward | backward | profile_left | profile_right |
three_quarter_left | three_quarter_right | down | up
```

`forward` = facing camera. `backward` = back to camera.
`profile_left` / `profile_right` = full side view, that side
toward camera. `three_quarter_*` = 45° off forward toward that
side. `down` / `up` = head tilted; for sky/ground gaze.

---

## Eye direction (8 values)

```
forward | at_camera | closed | glancing_left | glancing_right |
glancing_up | glancing_down | at_target
```

`at_target` is special: pair it with a non-empty `looking_at`
field that names the target (a `cast_<id>`, `prop_<id>`, or
`off_screen`). The eye-line geometry rule: when `looking_at` is a
cast id, that target's `screen_position` should be on the half of
the frame consistent with the looker's `facing_direction` +
`eye_direction`. Don't put a `looking_at: cast_x` paired with
`facing_direction: profile_left` if `cast_x` is on
`screen_position: frame_left_third` — the looker's profile points
away from the target. That breaks eye-line.

---

## Screen position (9 values)

```
frame_left_third | frame_left_quarter | frame_center |
frame_right_quarter | frame_right_third |
background | midground | foreground | off_screen
```

`frame_left_third` / `frame_right_third` = rule-of-thirds anchors
(preferred for primary cast). `frame_center` = center frame; reserve
for confrontation, isolation, or symmetric framing. `*_quarter` =
deep-edge framing (extreme rule-of-thirds; use for off-balance,
threat-from-edge, or escape).

`background` / `midground` / `foreground` are depth-layer slots;
use these when a cast member is in a non-2D-grid position (e.g.
"in the deep background of the arena"). Prefer the third/quarter
slots for any cast in clear focus.

`off_screen` = present in the scene but not visible in this frame.
Use sparingly — usually a cast not in frame should not appear in
`cast_frame_states` at all.

---

## Cast frame role (5 values)

```
subject | object | background | partial | referenced
```

`subject` = camera focus / grammatical agent. `object` = action,
attention, or dialogue is directed at them. `background` =
visible but not focal. `partial` = partly visible (OTS back of
head, hand, cropped body). `referenced` = mentioned or heard but
not physically present.

Spoken dialogue is represented by `dialogue.coverage` and
`DialogueNode`, not by inventing `speaking` or `reacting`
frame_role values.

---

## Prop frame role (5 values)

```
active_held | active_focal | passive_present | transferred |
introduced
```

`active_held` = currently in a cast member's hand; pair with
`holder_cast_id`. `active_focal` = the prop is the frame's subject.
`passive_present` = visible but not interacted with. `transferred`
= changes hands in this frame. `introduced` = first appearance in
the story.

---

## Cinematic tag families (5 families)

```
A — action     (combat, chase, kinetic motion)
C — comedy     (beats with comic timing)
D — drama      (dialogue beats, emotional turns)
E — establishing (location/setting reveals)
R — reveal     (information reveal, change in stakes)
```

Each family has a granularity suffix:
- `01` = first-tier instance of that family in the scene
- `det` = "detail" modifier (close-up scale)
- `wide` = "wide" modifier (establishing scale)

Audit finding: distribution should follow the scene's `mood`/`pacing`
declaration on `///SCENE`. An "epic, climactic" scene with mostly
`D01.det` (drama-detail) tags is a craft failure. Bias toward
`A01.*` for action scenes, `R01.*` for reveal beats, `E01.*` for
establishing.

---

## Time of day (canonical set for `time_of_day_variants`)

```
dawn | sunrise | morning | noon | afternoon | golden_hour |
sunset | twilight | dusk | evening | night | late_night |
indeterminate | continuous
```

`continuous` = follows previous frame without a beat reset.
`indeterminate` = the location/scene doesn't anchor to a time
(interior with no daylight, dream space).

---

## Lighting direction (9 values)

```
top | side_left | side_right | side_raking |
back | rim | under | ambient | split
```

`top` = overhead. `side_*` = horizontal cross-light. `side_raking`
= near-grazing side light (texture-revealing). `back` =
silhouetting backlight. `rim` = edge backlight that defines the
subject's outline. `under` = upward-cast light (horror, drama,
firelight). `ambient` = no directional source; soft fill only.
`split` = dual-source contrast (high contrast across the face).

---

## Lighting quality (6 values)

```
harsh | soft | diffused | dappled | volumetric | flickering
```

`harsh` = direct sun, single-source, hard shadows. `soft` =
overcast, large-source, gentle shadows. `diffused` = bouncing
through medium (curtain, fog). `dappled` = patterned (leaves, grid).
`volumetric` = visible light beams in atmosphere (smoke, dust).
`flickering` = unstable source (firelight, faulty fluorescent).

---

## Emotional arc (5 values)

```
rising | falling | static | peak | release
```

Direction of emotional intensity *relative to the previous frame*.
`peak` = highest point in the scene. `release` = post-peak
discharge. `static` = no change.

---

## Cast state tags (canonical baseline + extensions)

`base` is always implied. Additional tags Phase 1 declares per cast
(via `state_tags=base,injured,powerless,...`) name visual variants
the cast has across the story. State variants always derive from
`base` unless explicitly chained. Common extensions:

```
base | injured | wounded | exhausted | powerless | restored |
morphed | transformed | celestial_giant | civilian_disguise |
formal_dress | combat_ready
```

Project-specific tags are also allowed (e.g. "ranger_morphed",
"pre_betrayal", "post_redemption"). Whatever Phase 1 declared is
the canonical set for the project; never invent new tags during
Stage 2.

---

## Dialogue coverage targets

```
none | primary | reaction | listener | under_dialogue
```

`primary` = the speaker is in frame. `reaction` = the listener's
reaction is the visible content; speaker may be off-screen.
`listener` = the listener is in frame but not reacting (deadpan
absorbing). `under_dialogue` = the dialogue is happening but the
frame's content is not the speaker or listener (cutaway insert).
`none` = no dialogue this frame.

---

## Output: when in doubt, default discipline

If a field is at default (empty string, empty list, None) AND you
are uncertain which canonical token applies, prefer the *most
neutral* canonical value over the most expressive one:

- posture default: `standing`
- facing_direction default: `forward`
- eye_direction default: `forward`
- screen_position default: `frame_center` (only if no other cast
  in frame; otherwise `frame_left_third`)
- frame_role default: `subject` for the main visible cast, otherwise `background`
- emotion default: `neutral`
- emotional_arc default: `static`

A neutral correct value is better than a creative wrong value.
