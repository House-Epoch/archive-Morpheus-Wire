# OUTPUT ONLY

Output only correct, syntax-parsable JSON of this demanded output. No other text or response.

## What you emit

Agent: `scene_agent`.

## Naming and tags
- Mint only the namespaces named below; use the stated id forms.
- Existing registry `cid`s, names, and identity tags are unaltered: copy them byte-for-byte. Do not respell, re-slug, or invent near matches.

## You mint
`scene_` only -- ordinal, delivery order, zero-padded four. Never mint `chr_`, `beat_`, `evt_`, `spk_`, `mov_`. Under **auto**, every scoped `chr_` appears in exactly one scene's `events[]`. Under a **numeric frame budget**, disperse only that many `chr_` in total among the scenes; unselected chrono ids stay unwrapped.

## Structure

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `scene_0004` -- delivery ordinal |
| `number` | yes | 1-based position matching `cid` |
| `events[]` | yes | the `chr_` ids this scene wraps for visual planning, delivery order — **auto** = complete natural bag of every id in the sequence; **numeric frame budget** = only the budget-selected story-bearing ids in that sequence |
| `showcase_chr_ids[]` | yes | exact copy of this scene's `events[]` (same order) |
| `carried_chr_ids[]` | numeric budget | the unwrapped `chr_` in this scene's span whose **speech** this scene still carries into its clips, delivery order; empty under `auto` |
| `narratives[]` | yes | primary `nar_` id(s) this sequence serves |
| `title` | no | short human handle -- not a summary |
| `act_position` | yes | one token/phrase from the scope act shape |
| `location` | no | **one** `loc_` or `subloc_` id for the sequence — never two ids joined with `/`, never a prose label |
| `atmosphere` | yes | `{time_of_day, weather, key_light, fill, visibility}` -- the light this whole scene is shot in, from the source and the chronicle (see below) |
| `edges[]` | no | `cites` to wrapped `chr_` and named `nar_` |

### `atmosphere`

| Field | Req | Contents |
|------|-----|----------|
| `time_of_day` | yes | `dawn` / `morning` / `midday` / `afternoon` / `dusk` / `night` / `deep night`, or the source's own word |
| `weather` | yes | what is happening in the sky and air: `clear`, `overcast`, `rain`, `storm`, `fog`, `snow`, `indoors, no weather` |
| `key_light` | yes | the one light that shapes faces: source, direction, colour -- *"a lantern held at chest height, warm, from below"*, *"grey storm daylight through the glass wall, from the left"* |
| `fill` | yes | what lifts the shadows, or `none` |
| `visibility` | yes | how far the eye reaches: `clear to the horizon`, `rain cuts it to a few metres`, `dark beyond the lamp` |

Every frame in the scene is rendered in this light unless the chronicle moves
time inside the scene; then the later frames say so in their own `light`. A
scene that spans a flashback lane still has one atmosphere per scene node,
because a lane change is a new scene.

Do not emit on the scene: long summary, `dialogue[]`, `movements[]`, cast/prop inventories, beat/event prose.

## A worked answer — `scene_agent`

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
      "events": ["chr_0031", "chr_0032", "chr_0033"],
      "showcase_chr_ids": ["chr_0031", "chr_0032", "chr_0033"],
      "carried_chr_ids": [],
      "narratives": ["nar_the_ledger"],
      "act_position": "confrontation",
      "atmosphere": {
        "time_of_day": "late afternoon",
        "weather": "indoors, no weather; grey overcast beyond the windows",
        "key_light": "flat grey daylight through the street windows, from frame right",
        "fill": "warm spill from the counting-house lamps",
        "visibility": "clear across the room; the street outside dissolves into haze"
      },
      "edges": [
        {"to": "nar_the_ledger", "type": "cites"},
        {"to": "chr_0031", "type": "cites"},
        {"to": "chr_0032", "type": "cites"},
        {"to": "chr_0033", "type": "cites"}
      ]
    }
  ],
  "edges": [],
  "has_more": false
}
```
