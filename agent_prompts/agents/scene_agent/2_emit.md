## What you emit

Agent: `scene_agent`.

## Only output
Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, no commentary, no preface/trailer, no second object. Emit only the fields named in this contract (plus the mandated envelope keys).

## You mint
`scene_` only -- ordinal, delivery order, zero-padded four. Never mint `chr_`, `beat_`, `evt_`, `spk_`, `mov_`.

Under **auto**, every scoped `chr_` appears in exactly one scene's `events[]`.
Under a **numeric frame budget**, disperse only that many `chr_` in total among
the scenes; unselected chrono ids stay unwrapped.

## Field contract

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `scene_0004` -- delivery ordinal |
| `number` | yes | 1-based position matching `cid` |
| `events[]` | yes | the `chr_` ids this scene wraps for visual planning, delivery order — **auto** = complete natural bag of every id in the sequence; **numeric frame budget** = only the budget-selected story-bearing ids in that sequence |
| `showcase_chr_ids[]` | yes | exact copy of this scene's `events[]` (same order) — the handoff beat reads |
| `narratives[]` | yes | primary `nar_` id(s) this sequence serves |
| `title` | no | short human handle -- not a summary |
| `act_position` | yes | one token/phrase from the scope act shape |
| `location` | no | **one** `loc_` or `subloc_` id for the sequence — never two ids joined with `/`, never a prose label |
| `edges[]` | no | `cites` to wrapped `chr_` and named `nar_` |

Do not emit on the scene: long summary, `dialogue[]`, `movements[]`, cast/prop inventories, atmosphere, beat/event prose. Dialogue stays on `chr_.dialogue[]`.

## Fail conditions
- Missing `showcase_chr_ids[]`, or not an exact ordered copy of that scene's `events[]`
- Auto budget but some authored `chr_` is missing from every `events[]`
- Numeric + STRICT/BALANCED budget but nearly every `chr_` is wrapped with no intentional skim
- Numeric budget but the scenes together hold more `chr_` than the number, or invent `chr_` to pad it
- Numeric + CREATIVE budget but a four-bullet extract is photographed from several angles instead of selecting from the larger authored story
- One scene per `chr_` by default; duplicated or invented `chr_` in `events[]`
- Dialogue, motion, or beat prose on the scene node
- Story-order sort that erases flashbacks; delivery order is required
- Prose / markdown / second object instead of one JSON envelope
- `location` with two places (`loc_a / loc_b`) or a name instead of one registry id
- Any coordinate field on the scene (extent is union of wrapped `chr_`)

## A worked answer — `scene_agent`

Numeric budget example: chrono had more connective `chr_` around this beat; only
the story-bearing moments are wrapped.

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
      "narratives": ["nar_the_ledger"],
      "act_position": "confrontation",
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
