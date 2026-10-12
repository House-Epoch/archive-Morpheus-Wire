# OUTPUT ONLY

Output only correct, syntax-parsable JSON of this demanded output. No other text or response.

## What you emit

Agent: `faction_agent`.

## Naming and tags
- Mint only the namespaces named below; use the stated id forms.
- Existing registry `cid`s, names, and identity tags are unaltered: copy them byte-for-byte. Do not respell, re-slug, or invent near matches.

## You mint
`fac_` only -- named slug from source name or descriptive handle. Never mint `cul_`, `cast_`, `xtr_`, `crd_`, `loc_`. Members point only; they are not nested nodes. If the source names no institution with a purpose, return `"nodes": []` and `"has_more": false`.

## Structure

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `fac_pilots_company` |
| `name` | yes | as source names it, or descriptive handle |
| `aliases[]` | yes | every referring expression |
| `purpose` | yes | what it exists to do -- if unfillable, do not emit |
| `structure` | yes | how authority runs (ranks, elders, head, none) |
| `members[]` | yes | `{id, rank}` refs to `cast_` / `xtr_` / `crd_` (key is `id`, never `cid`); may be empty |
| `cultures[]` | yes | `cul_` ids applying to members |
| `attire` | yes | four slots: `headware` · `top` · `bottoms` · `footware` |
| `insignia` | yes | observable sign of belonging |
| `standing` | yes | sanctioned · tolerated · hunted · secret (record contradiction, do not resolve) |
| `rivals[]` / `allies[]` | yes | other `fac_` ids (attested only) |
| `territory[]` | yes | `loc_` ids |
| `evidence[]` | yes | coordinate ranges (evidence, not extent) |
| `kind` | yes | `stated` · `implied` |
| `edges[]` | no | e.g. `participates_in`, `owns` |

## A worked answer — `faction_agent`

```json
{
  "nodes": [
    {
      "cid": "fac_pilots_company",
      "tags": {"wave": "3", "kind": "declare", "scope": "full-feature", "authored_by": "faction_agent"},
      "name": "the Pilots' Company",
      "aliases": ["the Company", "the pilots", "them", "the men with the wall"],
      "purpose": "Hold sole right to bring vessels through the channel by keeping the channel unreadable outside the Company.",
      "structure": "Twelve life seats by vote of remaining eleven. No head. Apprenticed pilots hold no seat.",
      "members": [
        {"id": "cast_sett", "rank": "seat, eleven years"},
        {"id": "xtr_clerk_2", "rank": "apprenticed, no seat"}
      ],
      "cultures": ["cul_harbour_idiom"],
      "attire": {
        "headware": "hard hat of the formal register, Company business only",
        "top": "good dark coat with four brass Company buttons",
        "bottoms": "formal register dark trousers",
        "footware": "everyday boots, blacked"
      },
      "insignia": "Four brass buttons in a square on the left breast; apprentices leave holes empty.",
      "standing": "sanctioned",
      "rivals": [],
      "allies": [],
      "territory": ["loc_harbour"],
      "evidence": ["r0104-r0118", "r0456-r0470", "r0891-r0902"],
      "kind": "stated",
      "edges": [
        {"to": "cast_sett", "type": "participates_in", "evidence": "four buttons at r0459", "span": [456, 470]},
        {"to": "loc_harbour", "type": "owns"}
      ]
    }
  ],
  "edges": [],
  "has_more": false
}
```
