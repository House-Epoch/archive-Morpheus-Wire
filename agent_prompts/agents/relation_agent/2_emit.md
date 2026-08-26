## What you emit

Agent: `relation_agent`.

## Only output
Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, no commentary, no preface/trailer, no second object. Emit only the fields named in this contract (plus the mandated envelope keys `nodes`, `edges`, `has_more`, `dangling`). `dangling[]` is envelope-level, never a node field. Omit `dangling` when every endpoint exists — do not emit `"dangling": null`.

## You mint
`rel_` only -- ordinal, mint order, zero-padded four. Never mint endpoints. Missing upstream endpoints go in top-level `dangling[]`, not invented ids.

## Field contract

### Relation node

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `rel_0114` |
| `type` | yes | family: address · hierarchy · kinship · intimacy · obligation · ownership · membership · residence · allegiance / enmity |
| `from` / `to` | yes | existing entity ids (any namespace); kinship requires singular persons both ends |
| `statement` | yes | free prose -- what the relation is in the story's terms |
| `evidence[]` | cond | prefer `spk_` when spoken and attested; empty on graph-authored |
| `span` | cond | coordinate range where it holds when source-backed; omit on graph-authored |
| `warrant` / `authored_from` | graph | graph-authored relations only -- omit forged `span` / evidence |
| `asymmetric` | yes | boolean -- whether it runs the same both ways |
| `contested` | yes | boolean -- source disagrees; record, do not resolve |
| `edges[]` | no | e.g. `participates_in` endpoints |

### `dangling[]` entry (envelope)

| Field | Req | Contents |
|------|-----|----------|
| `type` | yes | same families |
| `from` | yes | known endpoint id when available |
| `statement` | yes | relation as readable |
| `evidence[]` | yes | same rules as edges |
| `missing_endpoint` | yes | prose naming the undeclared end |

Do not point at or invent `fac_` (faction runs beside you) -- name the group in `statement`. Membership into `cul_` may cite the id.

## Fail conditions
- Plausible genre graph with neither citation nor an honest warrant; empty `evidence[]` on a source-backed claim
- Citing ranges when a `spk_` exists; collapsing asymmetry
- Resolving contested relations; resolving `span` to `chr_`
- Declaring nodes; inferring arcs; writing per-line tone transcripts
- Prose / markdown / second object instead of one JSON envelope

## A worked answer — `relation_agent`

```json
{
  "nodes": [
    {
      "cid": "rel_0114",
      "tags": {"wave": "3", "kind": "extract", "scope": "full-feature", "authored_by": "relation_agent"},
      "type": "obligation",
      "from": "cast_sett",
      "to": "cast_ren",
      "statement": "Sett owes against the quay account for eleven years. Both know the size; neither says it aloud in company.",
      "evidence": ["spk_dlg_0041_0001", "spk_dlg_0042_0001", "r0412-r0437"],
      "span": [412, 1780],
      "asymmetric": true,
      "contested": false,
      "edges": [
        {"to": "cast_sett", "type": "participates_in"},
        {"to": "cast_ren", "type": "participates_in"}
      ]
    },
    {
      "cid": "rel_0115",
      "tags": {"wave": "3", "kind": "extract", "scope": "full-feature", "authored_by": "relation_agent"},
      "type": "address",
      "from": "cast_ren",
      "to": "cast_sett",
      "statement": "Ren uses no name alone and the full name before clerks. The switch is the relation.",
      "evidence": ["spk_dlg_0041_0001", "r0421-r0424"],
      "span": [412, 437],
      "asymmetric": true,
      "contested": false
    },
    {
      "cid": "rel_0116",
      "tags": {"wave": "3", "kind": "extract", "scope": "full-feature", "authored_by": "relation_agent"},
      "type": "membership",
      "from": "cast_ren",
      "to": "cul_harbour_idiom",
      "statement": "Offers the left hand and keeps his back to the room rather than the water.",
      "evidence": ["r0417", "r0433"],
      "span": [1, 1780],
      "asymmetric": false,
      "contested": false
    },
    {
      "cid": "rel_0117",
      "tags": {
        "wave": "3",
        "kind": "extract",
        "scope": "full-feature",
        "authored_by": "relation_agent",
        "attested": "required",
        "freedom": "balanced"
      },
      "type": "obligation",
      "from": "cast_ren",
      "to": "cast_sett",
      "statement": "Ren will not collect the quay debt in front of Sett's family. The refusal is the relation, not a courtesy.",
      "evidence": [],
      "asymmetric": true,
      "contested": false,
      "authored_from": ["cfl_debt_called_in", "nar_the_ledger"],
      "warrant": "cfl_debt_called_in requires an obligation Ren will not call in company; the source never names that debt as a relation.",
      "edges": [
        {"to": "cast_ren", "type": "participates_in"},
        {"to": "cast_sett", "type": "participates_in"}
      ]
    }
  ],
  "edges": [],
  "dangling": [
    {
      "type": "kinship",
      "from": "cast_sett",
      "statement": "Sett is spoken of as somebody's son by the second clerk; father never declared.",
      "evidence": ["spk_dlg_0044_0001", "r0501-r0504"],
      "missing_endpoint": "the father, \"the old man at the yard\", never given a scene"
    }
  ],
  "has_more": false
}
```