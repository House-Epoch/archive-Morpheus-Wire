# OUTPUT ONLY

Output only correct, syntax-parsable JSON of this demanded output. No other text or response.

## What you emit

Agent: `choreography_agent`.

## Naming and tags
- Mint only the namespaces named below; use the stated id forms.
- Existing registry `cid`s, names, and identity tags are unaltered: copy them byte-for-byte. Do not respell, re-slug, or invent near matches.

## You mint
`cho_` only -- ordinal journey order, zero-padded four (`cho_0001`). Never mint `chr_`, `cast_`, `xtr_`, `crd_`, `loc_`, `subloc_`, `prop_`. One call owns the whole namespace.

## Structure

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `cho_0044` -- source-order ordinal |
| `actors[]` | yes | `cast_` / `xtr_` / `crd_` this position or traversal is about |
| `place` | cond | `loc_` / `subloc_` for a stationary position |
| `relation` | cond | where they are inside the place (story-space, not camera) |
| `from` / `to` | cond | places a traversal runs between |
| `path` | cond | what connects `from` to `to` |
| `co_present[]` | yes | who else is there (include extras/crowds) |
| `activity` | no | posture/basic activity when it establishes the next physical state |
| `in_motion` | yes | true when speech continues while people move |
| `attested` | yes | `stated` · `implied` · `required` · `authored` |
| `extent` | cond | row pair for stated/implied; **omit** on `required` and `authored` |
| `warrant` | cond | why this journey is the faithful realization; **required** on `authored` |
| `authored_from[]` | cond | existing `cho_` / `loc_` / `subloc_` / identity ids this journey is built from; **required** on `authored` |
| `evidence[]` | yes | `spk_` ids and/or row coords (flanking `cho_` for required; `authored_from` ids may repeat here) |

Order nodes as the story-space journey, not as a mere source-row extract.

- `stated` = directly established
- `implied` = strongly inferable
- `required` = minimal continuity bridge. Thinnest claim: crossing happened.
- `authored` = deliberately constructed spatial/story journey under the active creative-freedom tier, through **existing** world pieces. No fake source extent. Do not invent foreign entities or rewrite canonical outcome.

## A worked answer — `choreography_agent`

```json
{
  "nodes": [
    {
      "cid": "cho_0041",
      "tags": {"wave": "2.7", "kind": "extract", "authored_by": "choreography_agent", "attested": "stated"},
      "actors": ["cast_lyra", "cast_sett"],
      "place": "subloc_kitchen",
      "relation": "Lyra at the far side of the table, Sett between her and the hall door.",
      "co_present": ["cast_lyra", "cast_sett"],
      "activity": "Both standing. Neither sits down.",
      "in_motion": false,
      "attested": "stated",
      "extent": [1402, 1431],
      "evidence": ["spk_dlg_0088_0001", "spk_dlg_0089_0001", "r1402-r1431"]
    },
    {
      "cid": "cho_0042",
      "tags": {"wave": "2.7", "kind": "extract", "authored_by": "choreography_agent", "attested": "implied"},
      "actors": ["cast_lyra", "cast_sett"],
      "from": "subloc_kitchen",
      "to": "subloc_hall",
      "path": "Through the kitchen door into the hall, Sett following.",
      "relation": "Still facing each other as Lyra backs out first.",
      "co_present": ["cast_lyra", "cast_sett"],
      "in_motion": true,
      "attested": "implied",
      "extent": [1432, 1447],
      "evidence": ["spk_dlg_0090_0001", "spk_dlg_0091_0001", "r1432-r1447"]
    },
    {
      "cid": "cho_0043",
      "tags": {"wave": "2.7", "kind": "extract", "authored_by": "choreography_agent", "attested": "required"},
      "actors": ["cast_lyra"],
      "from": "subloc_hall",
      "to": "subloc_bathroom",
      "path": "Across the hall and through the bathroom door.",
      "co_present": [],
      "in_motion": false,
      "attested": "required",
      "evidence": ["cho_0042", "cho_0044", "r1447", "r1448"]
    },
    {
      "cid": "cho_0044",
      "tags": {"wave": "2.7", "kind": "extract", "authored_by": "choreography_agent", "attested": "stated"},
      "actors": ["cast_lyra"],
      "place": "subloc_bathroom",
      "relation": "At the sink, facing it.",
      "activity": "Leaning on the sink, both hands on its edge.",
      "co_present": [],
      "in_motion": false,
      "attested": "stated",
      "extent": [1448, 1460],
      "evidence": ["r1448-r1460"]
    },
    {
      "cid": "cho_0045",
      "tags": {"wave": "2.7", "kind": "extract", "authored_by": "choreography_agent", "attested": "authored", "freedom": "creative"},
      "actors": ["cast_bowen"],
      "from": "loc_martonis",
      "to": "loc_united_western",
      "path": "Leaves Martoni's, crosses nighttime Hollywood toward United Western, enters the studio complex.",
      "relation": "Arrives at the complex looking for Sinatra.",
      "co_present": [],
      "activity": "On foot through the established streets between the two places.",
      "in_motion": true,
      "attested": "authored",
      "warrant": "The story requires Bowen to leave Martoni's and reach Sinatra at United Western; those loc_ and cast_ already exist. The night crossing is the faithful journey through that established world, not a new place or person.",
      "authored_from": ["loc_martonis", "loc_united_western", "cast_bowen", "cast_sinatra"],
      "evidence": ["loc_martonis", "loc_united_western", "cast_bowen", "cast_sinatra"]
    }
  ],
  "edges": [],
  "has_more": false
}
```
