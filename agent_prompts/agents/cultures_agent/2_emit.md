## What you emit

Agent: `cultures_agent`.

## Only output
Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, no commentary, no preface/trailer, no second object. Emit only the fields named in this contract (plus the mandated envelope keys).

## You mint
`cul_` only -- named for the expression (`cul_harbour_idiom`), never a counter or a people-label. Never mint `fac_`, `crd_`, `spc_`, `cast_`.

## Field contract

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `cul_` id |
| `tags` | yes | `wave/1` `kind/interpret` `authored_by/cultures_agent` |
| `name` | yes | expression name (*the harbour idiom*), not a folk-label |
| `definition` | yes | way of life: living, building, eating, marking time, households, manners/taboo; belief named plainly if shown -- not theology-as-lens |
| `registers` | yes | four occasions x four wardrobe slots (closed set) |
| `markers[]` | yes | observable signs a person puts on, does, or withholds (not anatomy) |
| `evidence[]` | yes | evidence ranges, never extent |
| `kind` | yes | `stated` · `implied` |

### `registers` occasions (closed)

`everyday` · `working` · `formal` · `mourning` -- each must be tellable apart by silhouette.

### Per-occasion slots (closed)

| Slot | Contents |
|------|----------|
| `headware` | head covering / meaningful absence |
| `top` | upper garment: cut, material, fastening, wear |
| `bottoms` | lower garment: cut, length, fastening |
| `footware` | feet: make and purpose |

Write norms, not type-words (*a blue tunic*). Bare-dress cultures still fill slots with what stands in (paint, hair, etc.) plus `markers[]`. Do not assign membership to people (relation) or invent cultures to fill gaps.

## Fail conditions
- Wrong prefix; counter ids; minting foreign ids
- Empty registers; fifth occasion/slot; anatomy in `markers[]`
- Thin `definition` that is only wardrobe; theology swallowing living
- Assigning `cast_` membership; encoding species as culture
- Prose / markdown / second object instead of one JSON envelope

## A worked answer — `cultures_agent`

```json
{
  "nodes": [
    {
      "cid": "cul_harbour_idiom",
      "tags": {
        "wave": "1",
        "kind": "interpret",
        "scope": "full-feature",
        "authored_by": "cultures_agent"
      },
      "name": "the harbour idiom",
      "definition": "People who live off the tide and the traffic it brings. Crews work the ebb and flood; ashore lives off rope, salt, carting, ledgers. Build in reused ship timber and tarred board on piles. Two meals keyed to the working tide. Households are crews as often as families. Debt spoken openly, settled privately. Dead go out on the tide; a tide-bell stops every hand for its length.",
      "registers": {
        "everyday": {
          "headware": "knitted cap pushed back; bare-headed indoors always",
          "top": "heavy jersey over collarless shirt, sleeves pushed to the elbow",
          "bottoms": "canvas trousers, wide at the ankle",
          "footware": "low boots, salt-bloomed at the seams"
        },
        "working": {
          "headware": "same cap pulled down; oilskin hood in weather",
          "top": "tarred oilskin over the jersey",
          "bottoms": "same canvas, tarred to the knee",
          "footware": "sea boots to the thigh, turned down ashore"
        },
        "formal": {
          "headware": "hard hat carried, never indoors",
          "top": "good dark coat kept for the purpose",
          "bottoms": "dark trousers pressed once",
          "footware": "everyday boots blacked over the salt"
        },
        "mourning": {
          "headware": "bare in any weather for the length of the tide",
          "top": "good coat worn inside out",
          "bottoms": "unchanged from everyday",
          "footware": "unchanged from everyday"
        }
      },
      "markers": [
        "left hand offered to shake",
        "nobody sits with their back to the water",
        "cap comes off for the tide bell and nothing else"
      ],
      "evidence": ["r0031-r0044", "r0210-r0224", "r0456-r0470"],
      "kind": "implied"
    }
  ],
  "edges": [],
  "has_more": false
}
```