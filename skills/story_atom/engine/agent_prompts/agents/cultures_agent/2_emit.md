# OUTPUT ONLY

Output only correct, syntax-parsable JSON of this demanded output. No other text or response.

## What you emit

Agent: `cultures_agent`.

## Naming and tags
- Mint only the namespaces named below; use the stated id forms.
- Existing registry `cid`s, names, and identity tags are unaltered: copy them byte-for-byte. Do not respell, re-slug, or invent near matches.

## You mint
`cul_` only -- named for the expression (`cul_harbour_idiom`), never a counter or a people-label. Never mint `fac_`, `crd_`, `spc_`, `cast_`.

## Structure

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
