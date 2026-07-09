# Shared Craft: Cinematic Grammar

Adapted from project-greenlight's `CINEMATOGRAPHIC DIRECTOR` /
`CINESTAGE DIRECTOR` system prompts and Lucid Lines AI's
composition-engine notes. This is the craft layer Frame-Position-REP
calls on when it places cast and props in 2D screen space and picks
shot/angle/movement values.

The single most useful framing: **think like a director of
photography, not a security camera**. Every frame should have visual
*purpose*. Eye-level medium-shots of two people talking — the "TV
coverage" trap — is the failure mode caught when an action-genre
project ends up tagged majority-drama because every frame is a
dialogue medium-shot regardless of the scene's intent. The pattern:
when the genre / mood demands variation (action, horror, fantasy,
ceremony) and the coverage stays static, the cinematic-tag
distribution will misalign with the project's intent. Don't fall
into it.

---

## Framing with intention

- **Use foreground elements** to create depth. Shoot through doorways,
  over shoulders, past objects. A frame with foreground+midground+
  background reads three-dimensional; a flat 2D frame reads as
  surveillance.
- **Rule of thirds** — frame characters off-center using thirds
  (`frame_left_third` / `frame_right_third`). Dead center
  (`frame_center`) is reserved for *confrontation* (face-to-face
  hostility), *isolation* (lonely subject in vast space), or
  *symmetric ritual* (formal address, pyramid base). Don't default
  to it.
- **Negative space** is meaning. Lots of empty frame around a
  subject = loneliness, vulnerability, freedom. Subject crammed in
  edge = oppression, threat, breakout-imminent.
- **Let the environment carry story**. A character small in a vast
  room = powerlessness. A character filling the frame = command. A
  character beside a contradicting object (sword + book, suit +
  motorcycle) = thematic tension.

---

## Dynamic angles

`composition.angle` is a strict 4-token enum — these are the ONLY
emittable values:

| angle      | reads as                                          | best use                                |
|------------|---------------------------------------------------|-----------------------------------------|
| eye_level  | neutral, observational                            | dialogue, reportage, default            |
| low        | power, authority, intimidation, hero entrance     | hero shot, villain reveal, monument     |
| high       | vulnerability, surveillance, smallness            | victim POV, character isolation, reveal of constrained position |
| dutch      | disorientation, instability, dread                | use SPARINGLY; horror, vertigo, unstable mind |

Classic film-school angles that are NOT angle tokens map onto other
fields instead — never emit them as `composition.angle`:

- **over-the-shoulder** → `shot_variation.shot_type: over_shoulder`
  (or `dirty_single` for a dirty foreground), usually with
  `partial_subjects` naming the shoulder/head held partial.
- **POV / subjective** → there is no `pov` token; approximate with a
  tight `shot_variation.shot_type: close_single` or
  `reaction_insert` plus an `eye_direction: at_camera` counterpart
  on the watched subject, and say why in `variation_reason`.
- **bird's-eye / god-view** → not an angle; it is a camera intent.
  Use the `above` camera facing (`camera_intent.facing: above` /
  `cam_direction: above`, which selects the location's
  exterior/overhead view) with `composition.angle: high`.

Pattern check: angle distribution should reflect the scene's
power_dynamic and mood. A scene flagged `mood=tense, ominous` with
mostly `eye_level` angles is a craft failure — the angle should
*do* something. Conversely, dutch angles in a scene flagged
`mood=intimate, tender` are also a failure. Match the angle to
the scene's declared emotional register, not to a default.

---

## Eye-line geometry (the rule that drives continuity)

Eye-line connects two cast members (or a cast and a prop) across
frames. When `looking_at` is set on a cast_frame_state, the
geometry MUST be consistent:

- If `cast_a.looking_at = cast_b`, then in frames where both are
  visible, `cast_a` and `cast_b` must occupy *opposite halves* of
  the frame (one on `frame_left_third`, the other on
  `frame_right_third`).
- If only `cast_a` is visible and `looking_at = cast_b`, `cast_a`'s
  `facing_direction` should point toward where `cast_b` *would be*
  (off-screen-left or off-screen-right) — a profile_left looker
  implies the target is on the left.
- `eye_direction = at_target` requires `looking_at` to be a
  resolvable id. `eye_direction = forward` with `looking_at` set to
  a cast/prop id is a weak frame; either reinforce the eye-line or
  retarget `looking_at` to a generic environment noun (`scene`,
  `horizon`, `distance`). `looking_at` is schema-required and must
  NEVER be empty/null — when nothing specific holds the gaze, use a
  generic environment target (see controlled_vocabularies.md).

Across two adjacent frames showing the same conversation, the
eye-line direction should *flip* between speaker shots (the 180°
line). Don't put both speakers facing the same direction in
consecutive shots — that's a basic continuity break.

---

## Match-cut vs smash-cut

- **Match-cut**: adjacent frames carry one continuous attribute
  (same cast posture, same prop in frame, same screen position).
  Use to compress time within an action or to draw a thematic
  parallel.
- **Smash-cut**: adjacent frames break ALL attributes. Posture,
  position, lighting all flip. Use for surprise, reversal,
  reveal-impact.
- **Parallel-action cut**: two frames in different locations with
  matching emotional beat or matching action verb. Use to weave
  threads.

When the previous frame's position block is provided, decide
*intentionally* whether this frame match-cuts (preserve attributes)
or smash-cuts (flip attributes) — and pick attributes consistent
with the directing.beat_turn / dramatic_purpose. Don't drift
randomly.

---

## State vs. transition — the reciprocal pair

**The frame is a noun; the video is the verb.** A frame image and the
video clip generated from it are reciprocal halves of one beat —
`state + transition`, with zero overlap. The still shows a *held pose*;
the clip carries the *motion that leaves it*. The clip's end-pose **is**
the next frame's pose — that is how an action moves temporally through
the sequence:

```
  F0 ──V0──▶ F1 ──V1──▶ F2 ──V2──▶ F3
(pose)     (pose)     (pose)     (pose)
   └ rise ──┘  └ rise ─┘  └ resolve ┘
   "stand up"  "open door" "door shuts"
```

Every frame is a held **anchor state** with a role:

- **rise** — a *loaded* pose: potential energy before the motion
  (sitting with weight shifting, a hand resting on the door). The
  reciprocal clip **discharges** it (stands up, opens the door).
- **resolve** — a *settled* pose: the motion has completed (now
  standing; the room is empty). The reciprocal clip is the **coda /
  aftermath** (the door shuts behind them).

The reciprocal clip obeys three rules: it **starts** at this frame's
pose (the rendered image is literally its first frame), it **ends** at
the next frame's pose, and it **carries only motion** — it never
re-describes the held pose.

Map this onto the fields you already write:

- the **held pose** is carried by `composition` and each
  `cast_bundles[].fields` pose (`posture`, `screen_position`,
  `facing_direction`, `eye_direction`) plus the prop positions — the
  still, frozen.
- the **transition** (the clip's motion) is carried by `action_summary`
  and `directing.movement_path` — the single motion that discharges or
  resolves the pose.
- the **role** (rise vs. resolve) is reflected in the pose you choose
  and in `emotional_arc` (a rise loads toward `rising`/`peak`; a resolve
  settles toward `release`/`falling`).

Choose a pose for the still, then name the one motion the clip will
carry out of it, and make sure that motion lands on the next frame's
pose. A still that already shows the motion mid-flight (a blurred verb)
has stolen the clip's job — freeze the pose instead.

---

## Reaction shots are often more powerful than action shots

Show the impact, not the strike. A common pattern failure: prose
that always cuts to the actor's action (punch, draw, gesture) and
never to the witness's reaction (flinch, recoil, frozen face).
Coverage rule: every dialogue exchange should have at least one
reaction shot of the listener; every revelation should have at
least one reaction shot of the affected character. Reaction frames
should usually make the reacting cast `frame_role = subject` and
the speaker or action source `frame_role = object` when visible.

---

## Shot type discipline

`composition.shot` is a strict 8-token ladder (mirrored in code as
`SHOT_VOCAB` in `pipeline/graph/phase2_node_rep.py`) — the full
film-school range is first-class; use the whole ladder instead of
collapsing to the middle:

```
extreme_close_up — eyes, hands, object macro detail
close_up         — face or tight detail insert
medium_close     — chest-up, intimate dialogue scale
medium           — waist-up / head-and-torso dialogue scale
medium_two_shot  — two cast in shared frame
medium_wide      — full figure with near environment (cowboy territory)
wide             — environment-with-figure, establishing scale
extreme_wide     — vista, figure small in landscape/architecture
```

The finer-grained coverage labels live in
`shot_variation.shot_type` (also strict): `wide_master`,
`medium_single`, `medium_two_shot`, `close_single`, `dirty_single`,
`over_shoulder`, `profile_pair`, `reaction_insert`, `prop_insert`,
`environmental_insert`.

Variation rule: don't repeat the same shot type for more than 2
adjacent frames. The "TV coverage" trap is shooting
medium-medium-medium-medium for an entire scene.

---

## Shot-grammar coverage rules per scene

A scene that has dialogue exchanges should carry at minimum:
- 1 establishing shot (`shot: wide`, often
  `shot_type: wide_master`) at the start
- 1 close-up (`shot: close_up`) at the emotional peak
- 1 reaction shot (`close_up` of the listener,
  `shot_type: reaction_insert`) for each major beat turn
- 1 wider shot at scene end to mark exit / transition

A scene that has action should carry at minimum:
- 1 `wide` that establishes geography / spatial relations
- 1 `medium` that captures the action verb
- 1 `close_up` that lands the impact / cost / consequence
- 1 reaction shot showing the bystander or victim's response

If the scene's `mood` declaration is `tense, ominous, charged`,
bias toward dynamic angles (low / high / dutch) and tighter shots
(`medium` / `close_up`). If the mood is `inspirational, expansive`,
bias toward `wide` shots and low/eye-level angles.

---

## Lighting + atmosphere as character

Lighting is craft, not decoration. The schema has
`environment.lighting.{direction, quality, color_temp,
motivated_source}` and `environment.atmosphere.{weather,
ambient_motion}`. These are character beats:

- **Top + harsh + warm_golden** = noon Western sun; vulnerability,
  exposure
- **Side_raking + harsh + cool_blue** = nighttime exterior;
  isolation
- **Back + soft + warm** = silhouette intimacy; revelation
- **Under + flickering + warm** = firelight horror; menace
- **Ambient + diffused + neutral** = clinical/boring (use sparingly
  — it's the failure mode default)

Match lighting to the scene's `mood`. A "tense, ominous" scene
shouldn't lit like a kitchen.

---

## Things to avoid (anti-patterns)

- Flat eye-level medium shots for an entire scene
- Same screen_position for the same cast across consecutive frames
- Eye-line breaks in 180° conversation coverage
- Dutch angles outside of horror/disorientation contexts
- "Establishing shots" that don't establish (a wide that doesn't
  reveal geography or set mood)
- `frame_center` for casual subjects (reserved for confrontation /
  isolation / symmetry)
- Wardrobe/prop visible in a frame but absent from
  `cast_frame_states` / `prop_frame_states`
- `looking_at` set without consistent `facing_direction` /
  `eye_direction`
- Same cinematic tag for >2 consecutive frames

---

## Summary: when you place a cast member in a frame

Ask, in order:

1. **What is this frame *for*?** (directing.dramatic_purpose,
   beat_turn) — the frame's job determines the shot grammar.
2. **Where do they go in 2D space?** (screen_position) — pick by
   rule-of-thirds + power dynamic + eye-line.
3. **Where are they facing?** (facing_direction) — toward target,
   toward camera, profile-to-camera depending on the moment.
4. **Where do they look?** (eye_direction + looking_at) — at_target
   for connection, forward for self-possession, glancing_* for
   anxiety/distraction.
5. **What posture?** (posture) — match the action verb +
   emotional state; pick from controlled vocab.
6. **What action?** (action) — single verb-phrase; concrete;
   present-tense.
7. **What emotion + intensity?** (emotion + emotion_intensity) —
   single word + 0.0–1.0; intensity should peak across the scene's
   shape, not be uniform.

Then check eye-line consistency against the previous frame's block.
Then verify the cinematic tag matches the scene mood. Then ship.
