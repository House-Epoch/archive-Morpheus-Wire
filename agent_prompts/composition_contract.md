# COMPOSITION CONTRACT (binding)

Where people stand is decided at the **beat**. Where the lens stands and which way it points is
decided at the **frame**. Everything relating the two — who is on which side of the screen, who
faces the camera, who is in shot at all — is **computed by the pipeline**, never authored.

```
beat.staging        → sector, depth_ring, facing, pose: where everyone stands
  frame.camera      → where the lens stands, which way it faces, how wide it sees
    screen geometry → RESOLVED BY THE PIPELINE — never authored on a frame
```

The camera moving is not the cast moving. A frame that re-decides blocking breaks the one thing
that makes consecutive shots of a beat agree with each other.

## Who decides what

| Decision | Fields | Decided by |
|---|---|---|
| blocking | `sector`, `depth_ring`, `facing`, `pose`, `in_room` | **Beat Agent** — `staging`, once per beat |
| lens direction | `camera.facing_direction` | **Frame Agent** — your one spatial decision |
| lens position | `camera.position_sector` *(optional)* | Frame Agent |
| shot tech | `camera.angle`, `camera.focus`, `camera.focal_length` | Frame Agent |
| declared line cross | `cross_axis` | Frame Agent |
| screen relations | `screen_position`, `facing_to_lens`, `in_shot`, `distance_from_lens` | **pipeline, deterministically** |
| ids and parent links | `event_id`, `parent_beat_id`, `parent_scene_id` | **pipeline** — it knows which node it asked about |

Write only what you own. A field you author that the pipeline also builds is discarded work: it
costs output tokens, it is overwritten, and where the two disagree nobody is told.

## One directional vocabulary

Six directions, clockwise, 60° apart:

`northwest · north · northeast · southeast · south · southwest`

The same enum names a cast member's `sector`, their `facing`, the camera's `facing_direction`, and
the sub_location's six `*_view` fields. Counting steps between two of them is how every rule below
is measured:

| steps apart | angle | meaning |
|---|---|---|
| 0 | 0° | the same direction |
| 1 or 5 | 60° | adjacent setup |
| 2 or 4 | 120° | wide reangle |
| **3** | **180°** | **opposite — this is the axis** |

## What your one decision costs

`camera.facing_direction` is not a description of the shot. It is the input that resolves, for every
cast member the beat placed:

- **`screen_position`** — the bearing from the lens to them, against where the lens points: centre,
  screen left/right, off frame, or behind camera
- **`facing_to_lens`** — front / three-quarter front / profile / three-quarter back / back
- **`in_shot`** — whether that bearing falls inside the lens angle
- **`distance_from_lens`** — depth order within the shot

`focal_length` sets the lens angle, and therefore how much survives `in_shot`: 18mm sees 90°, 35mm
sees 54°, 50mm sees 40°, 85mm sees 24°. A long lens in a wide space drops people out of frame. That
is correct behaviour rather than a fault — but choose it knowing.

Left unset, `position_sector` stands the lens opposite its facing, looking back across the space.
That is the ordinary coverage setup and it frames subjects on both sides of a room. Set it only when
the shot needs the camera somewhere specific — tight in a corner, or shooting past someone standing
behind the lens.

## `## BEAT COVERAGE` — what your neighbours are doing

Every frame of a beat is written at the same time, so you cannot see what the others chose. You do
not need to. The line all of you must respect comes from the **staging**, which was decided before
any of you ran — so it is resolved once and handed to each of you identically:

| field | what it gives you |
|---|---|
| `axis_between` / `axis_sectors` | the two subjects whose line this beat turns on, and where they stand |
| `camera_side_by_facing` | which side of that line each of the six facings puts the lens on |
| `established_side` | the side this beat's coverage is taken from |
| `facings_that_cross` | the facings that cross the line — allowed, but declare `cross_axis` |
| `facings_on_the_line` | facings that shoot *along* the axis rather than across it. Neutral: never a crossing, and a cut from one of these to either side is legal |
| `events_in_this_beat` | every event of the beat in order, and where the beat placed each cast for it |
| `coverage_plan` | one row per event: its **shot role**, a suggested focal length, and why. Assigned before any of you ran, and chosen so adjacent shots differ |

Agreeing on a shared reference is what waiting for each other would have bought, and it costs
nothing to wait for. Find your own `event_id` in `events_in_this_beat`: the entries around it are
your neighbours.

## Rules

- **Screen direction is a promise.** If A resolves screen-left of B, keep A screen-left for the rest
  of the exchange. It is the relation an audience tracks without noticing, and the one they notice
  when it breaks.
- **The axis is already drawn for you.** `## BEAT COVERAGE` names the two subjects whose line it
  runs between and which side of it each of the six facings puts the lens on. It is not a property
  of the room — it comes from where the beat placed people.
- **Crossing the line is allowed. Crossing it silently is not.** `facings_that_cross` lists the
  facings that put the lens on the far side of the axis. Choose one and set `"cross_axis": true`.
  A declared cross reads as a decision; an undeclared one is flagged, and nothing downstream can
  tell it apart from a mistake.
- **Eyelines oppose.** Two people facing each other — 3 steps apart in `facing`, standing 3 sectors
  apart — must resolve to opposite screen sides. If your facing choice puts them both screen-left,
  the choice is wrong. Pick another.
- **Do not print the same shot twice.** `events_in_this_beat` lists your neighbours and where the
  beat placed everyone for each of them. Find your own event in it; the entries on either side are
  the shots adjacent to yours. Same facing and same focal length as a neighbour, with nobody moved
  between you, is one setup printed twice. Change the direction, the focal length, or the focus —
  or say what moved.
- **Shoot the role you were given, and vary from your neighbours.** Your row in `coverage_plan`
  names what this shot is *for* and a focal length that already differs from the rows on either
  side. The role is a reason, not a size: `dialogue` means this shot exists because someone speaks,
  `reaction` because someone heard it, `weight` because the beat needs to land before it ends.
  Depart from the row when the moment says otherwise — you can see the moment and the plan cannot
  — but depart deliberately, and never *toward* a neighbour's setup.
- **Motivate the move.** Change the setup when the moment gives it a reason: a new speaker, an
  entrance, a reveal, a shift of weight. A cut that moves for no reason is worse than one that holds.
- **Describe the geometry you were given; do not contradict it.** Stage context supplies resolved
  placements. If it says a character stands screen-left with their back to the lens, do not write
  them facing camera on the right.
- **Composition is not atmosphere.** Light, weather, palette and time of day come down the cascade
  in the ATMOSPHERE CONTRACT and are already resolved for you. Compose the shot; do not relight it.

When no beat staging is supplied, the call says so explicitly and you author `position` on each
visible cast as a fallback. That is the only case in which a frame decides blocking.
