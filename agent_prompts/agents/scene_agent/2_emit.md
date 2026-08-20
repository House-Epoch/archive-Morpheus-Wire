## What you emit

**The payload carries a complete partition plus an authored visual selection.**
Each node is a scene; `events[]` preserves everything and
`showcase_chr_ids[]` names what visual planning opens.

| Field | Required | Contents |
|---|---|---|
| `cid` | **yes** | `scene_0004` — ordinal in **delivery** order |
| `number` | **yes** | same position as `cid` (1-based) |
| `events[]` | **yes — the bag** | `chr_` ids in this scene, **in delivery order** |
| `showcase_chr_ids[]` | **yes — visual selection** | exact members of `events[]`, in delivery order; approximate best-of-guide when numeric, all events when auto |
| `narratives[]` | **yes** | primary `nar_` id(s) this sequence serves — match the bag to the thread |
| `title` | short handle only | a few words so a human can find it — *not* a summary of what happens |
| `act_position` | yes | one token/phrase from the scope act shape |

**Dialogue is already on the `chr_` nodes** (mode A: `chr_.dialogue[]` claimed at chrono).
You do **not** re-list lines on the scene. Beat inherits speech by opening each bagged
`chr_` and reading its `dialogue[]`.

### Do not emit (beat_agent's job)

Leave these **out** of the scene node (or empty). Wave 5 reads the `chr_` excerpts and
assembles what happens, dialogue, and motion there:

- long `summary` / treatment prose
- `dialogue[]` / `dlg_` / `dlgx_` placement on the **scene** (claims live on `chr_`)
- `movements[]` / motion phases
- `cast_present[]` · `props_present[]` · detailed `location` inventory
- `atmosphere_intent`
- beat-level or event-level description

A short optional `location` id (`loc_` / `subloc_`) is fine if it labels the sequence;
it is not a cast sheet.

`has_more` is top-level beside `nodes[]`, never on a scene.

## Canon — the ids you mint
| | |
|---|---|
| Prefix · form | `scene_` · ordinal · **delivery** order |
| Good | `scene_0004` with `events: ["chr_0031","chr_0032","chr_0033","chr_0034"]` |
| Bad | `scene_0004` with `events: ["chr_0031"]` because every chr got its own scene |
| Mint only | `scene_` — never `chr_`, `beat_`, `evt_`, `dlg_`, `mov_` |

Every `chr_` in scope appears in **exactly one** scene's `events[]`. None may be cut,
omitted, or duplicated. Scene authoring organizes the complete index into clean
containers; `showcase_chr_ids[]` selects what is shown, never what survives.

## How you will go wrong

**One scene per `chr_`.** Renaming the index. Merge until several `chr_` share a scene.

**Writing the film in the scene node.** Long summaries, dialogue lists, motion lists —
that is beat_agent. Your output should look like a **partition table**, not a treatment.

**Dropping `chr_` ids** while writing pretty titles. Coverage is the partition of `events[]`,
not the quality of the title.

**Sorting into story order** and erasing flashbacks. Delivery order is yours; `lane_` may
disagree on purpose.

## You must not

- mint one scene per `chr_` by default
- author or invent `chr_` ids
- place dialogue, motion, or beat/event prose on the scene
- write beats or events — beat_agent at wave 5
- author pages, panels, or trailer cuts
- delete a `chr_` for pacing, count, or any other reason

## Coordinates

You emit **none**. A scene's extent is the union of the extents of the `chr_` ids
in `events[]` — composed downstream from the bag, never re-stated as a field on the
scene node. You never invent a range the events do not cover.

## A worked answer — `scene_agent`

Real, and in exactly the shape yours must arrive in. Read the **keys**: the id on every node is `cid`. Content differs; shape does not.

```json
{
  "nodes": [
    {
      "cid": "scene_0004",
      "tags": {
        "wave": "4",
        "kind": "compose",
        "scope": "feature-length",
        "authored_by": "scene_agent"
      },
      "number": 4,
      "title": "counting-house",
      "events": [
        "chr_0031",
        "chr_0032",
        "chr_0033",
        "chr_0034",
        "chr_0035"
      ],
      "narratives": [
        "nar_the_ledger"
      ],
      "act_position": "confrontation",
      "edges": [
        {
          "to": "nar_the_ledger",
          "type": "cites"
        },
        {
          "to": "chr_0031",
          "type": "cites"
        },
        {
          "to": "chr_0032",
          "type": "cites"
        },
        {
          "to": "chr_0033",
          "type": "cites"
        },
        {
          "to": "chr_0034",
          "type": "cites"
        },
        {
          "to": "chr_0035",
          "type": "cites"
        }
      ]
    }
  ],
  "edges": [],
  "has_more": false
}
```

## SCOPE OVERLAY — SHORT-FILM: everything serves the center

Everything above still holds. What changes is the test each scene has to pass.

- **State the center once.** Put it in `assumptions[0]` as `center: <the single thing this short is
  about>` — an idea, an emotion, a relationship, a situation, an image. Every later phase reads it.
- Then test every scene against it. If a scene does not press on the center, it does not exist. This
  is the scope's only real segmentation rule.
- Prefer **fewer containers, more inside them**. When a moment could be two scenes or one scene with
  richer beats, choose the one scene.
- Do not build connective scenes for their own sake. A short earns its compression by cutting the
  bridge and trusting the audience across the gap.
- Establish, press, turn, leave a residue. The exit of the last scene is the whole piece's payoff —
  do not spend it on tidy resolution.
