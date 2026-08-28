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
| `narratives[]` | yes | primary `nar_` id(s) this sequence serves |
| `title` | no | short human handle -- not a summary |
| `act_position` | yes | one token/phrase from the scope act shape |
| `location` | no | **one** `loc_` or `subloc_` id for the sequence — never two ids joined with `/`, never a prose label |
| `edges[]` | no | `cites` to wrapped `chr_` and named `nar_` |

Do not emit on the scene: long summary, `dialogue[]`, `movements[]`, cast/prop inventories, atmosphere, beat/event prose.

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
