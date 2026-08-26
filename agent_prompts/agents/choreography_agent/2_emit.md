## What you emit

Agent: `choreography_agent`.

## Only output
Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, no commentary, no preface/trailer, no second object. Emit only the fields named in this contract (plus the mandated envelope keys).

## You mint
`cho_` only -- ordinal, source order, zero-padded four (`cho_0001`). Never mint `chr_`, `cast_`, `xtr_`, `crd_`, `loc_`, `subloc_`, `prop_`. One call owns the whole namespace.

## Field contract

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
| `attested` | yes | `stated` · `implied` · `required` |
| `extent` | cond | row pair for stated/implied; **omit** on `required` bridges |
| `evidence[]` | yes | `spk_` ids and/or row coords (and flanking `cho_` for required bridges) |

Order nodes in source order. A `required` bridge is the thinnest claim: crossing happened, nothing else invented.

## Fail conditions
- Minting or citing `chr_`; inventing cast/loc/prop ids
- Recording what happens / means / settles (chrono/thematic territory)
- Fabricating extent on a `required` bridge
- Camera, shot size, screen direction, or centimetre body coords
- Dropping `xtr_` / `crd_` from the walk; attesting implied/required as `stated`
- Prose / markdown / second object instead of one JSON envelope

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
    }
  ],
  "edges": [],
  "has_more": false
}
```