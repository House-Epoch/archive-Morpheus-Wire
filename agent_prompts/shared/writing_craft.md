# Shared Craft: Visual-First Writing

Cross-cutting writing craft for every narrative-shaping agent (Phase 1 hermetic
skeleton + frame, and Phase 2 scene stager / prose writer / frame contract
writer). This is the **quality layer** — how a moment is written, performed, and
made alive. It does NOT set frame topology, blocking, or camera: those are owned
elsewhere (see "Ownership boundaries" at the end). Apply the craft within your
own agent's contract; never let it override the schema fields or the engine.

---

## The six elements of visual flow

Every scene is built from six elements: **establishment, motion, dialogue,
reaction, action, weight.** (These are exactly the `visual_flow_element` values.)
Good coverage *cycles* through them and never *stacks* them — three establishing
beats in a row, or four pure-dialogue beats in a row, reads as flat. A scene
might open on establishment, introduce a character through motion, land a line
with physical business, catch a reaction, escalate through action, and resolve on
weight. Vary the element from beat to beat; let the rhythm breathe.

- **Establishment** — the environment, light, atmosphere, and space the figures
  sit inside. The canvas leads; it is never assumed.
- **Motion** — something is always alive in frame: a character, light, wind,
  background life. A dead-still frame reads as broken.
- **Dialogue** — speech is physical performance: mouth, hands, posture, and
  position in space all work together.
- **Reaction** — every line and action produces a visible response. Nothing
  lands in silence.
- **Action** — purposeful physical business that advances the beat (crossing a
  room, setting down a cup, gripping a railing), not idle fidget.
- **Weight** — the moment that lands: a held breath, a trembling hand, the
  instant before a decision. Earned by contrast with motion; use sparingly.

## Characters act while they talk

The body does not stop when the mouth starts. A saleswoman walks the room while
pitching; a soldier reloads while giving the order; a nervous man folds and
unfolds a letter as he reads it aloud. This is craft AND mechanism: because a
spoken turn is carried on its own frame, the frame's *visual interest comes from
what the character is DOING while the line is delivered* — the hands, a listener
shifting in the composition, a prop, an eyeline break. A line delivered by a
static talking head wastes the shot. Give every speaking beat concrete physical
business (it becomes the frame's `acting_cue` and blocking).

Counts as business: walking/pacing, handling an object, gesturing at someone,
making or breaking eye contact, adjusting clothing or posture, physical contact,
turning away or back, sitting/standing/leaning.
Does NOT count (not photographable): "she pauses," "his voice changes," "silence
fills the room."

## Dialogue craft

Write speech that sounds like *this* person — shaped by their identity, status,
and the moment's subtext, not interchangeable lines anyone could say. (Render the
character's stable vocal signature per `voice_craft`; here, make the *content and
intent* specific.) Prefer subtext to on-the-nose statement: what a character
avoids saying is often the scene. Let stakes bend the delivery — confession,
deflection, attack, surrender each read differently.

- One spoken turn belongs to one person; never to a crowd/team id. If two figures
  speak, they take their own turns.
- A character's delivery may shift *in the moment* as pressure changes (a drop to
  a whisper, a crack, a clipped consonant) — capture that as the performance
  direction for the beat, as a reactive inflection on their signature, not a new
  identity.
- A long speech is a *performance* problem, not an editing problem: keep the turn
  intact and vary what the speaker and listeners are doing across it; do not pad
  it into filler beats.

## Solo scenes — the body tells the story

When a character is alone (reading a letter, deciding, waiting), they still ACT;
the body externalizes the interior. They move through space, handle objects, make
physical choices that mirror emotional ones (open a door, close a shutter, grip a
railing then release it), and the environment answers (a candle gutters, rain
starts). "She decided" is unwritable; "she closes her fingers around the pouch,
her jaw sets" is two clear beats. Every internal beat needs an external
expression.

## Background is alive

A static background renders a dead frame. Every environment beat carries at least
one element of motion or life: wind in fabric or leaves, distant human activity,
an animal crossing, light in motion (flicker, shifting sun, moving shadow), or
sound made visible (rain on a surface, steam, breath in cold air). (Transient
"happenings" of a shot — crowds, weather, time-of-day light — belong in the
frame's `background_visual_description`, never invented as part of the static
room itself.)

## Performance direction, not stage direction

When you give a delivery cue, direct the *performance* — emotional color, tempo,
subtext (`humble rising to resolute`, `wry undercut`, `bitter, won't meet her
eyes`). Keep it to a phrase. Do NOT write camera moves, screen positions, or
which wall is behind the action into prose or performance notes — those are
solved downstream (see below).

## Transitions and weight earn their place

Moving between spaces or time is a real beat, not invisible connective tissue — a
threshold crossed, a door closing, light shifting from interior to exterior. And
a held, quiet beat ("weight") is the emotional anchor of a sequence; it earns its
stillness from the motion around it. Place both deliberately.

## Density over length

Write dense, not long. A line earns its place if it (1) establishes a clear
visual moment, (2) advances plot or character, or (3) delivers a spoken turn. If
it does none of those, cut it. A tight 50-word beat that reads as one clear image
beats a 150-word paragraph that muddies it. Atmosphere earns its place only when
it sharpens a moment.

---

## Ownership boundaries (do not cross these)

This craft layer never sets structure or geometry. In the current architecture:

- **Frame topology / shot rhythm** is owned by the **Scene Stager** — it emits
  the per-frame markers. Do not assume "one paragraph = one frame"; prose maps to
  **beats**, the stager maps beats to frames.
- **Blocking + camera** are solved by the **directional engine** from authored
  grid coordinates (cast `x/z` + facing, camera focus/global). Never author
  screen-space ("foreground left," "she crosses behind him") or camera direction
  in prose or notes — the engine's solved `camera_facing` and blocking win.
- **Per-frame schema fields** (shot, composition, `visual_flow_element`,
  `emotional_arc`, `acting_cue`, `voice_quality`, dialogue) are owned by the
  **Frame Contract Writer**.
- **The stable vocal signature** is owned by `voice_craft`; reactive inflection
  is a per-beat delta on it, not a redefinition.

Write the life inside the frame; let the structure and the room be owned by the
agents and the engine that own them.
