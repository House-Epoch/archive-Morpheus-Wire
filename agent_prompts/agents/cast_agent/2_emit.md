# OUTPUT ONLY

Output only correct, syntax-parsable JSON of this demanded output. No other text or response.

## What you emit

Agent: `cast_agent`.

## Naming and tags
- Mint only the namespaces named below; use the stated id forms.
- Existing registry `cid`s, names, and identity tags are unaltered: copy them byte-for-byte. Do not respell, re-slug, or invent near matches.

## You mint
`cast_` (named) and owned `age_` (`age_<cast_slug>_<band>`). Copy owner slug from the parent `cast_` cid exactly. Bands closed: `infant` · `child` · `adolescent` · `adult` · `elder`. Never mint `xtr_`, `crd_`, `state_`, `spc_`, `loc_`, `prop_`, `fac_`, `spk_`.

## Structure

### `cast_` nodes

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `cast_` id |
| `tags` | yes | `wave/2` `kind/declare` `authored_by/cast_agent` |
| `branch` | yes | `person` · `animal` |
| `name` | yes | canonical name or descriptive handle |
| `aliases[]` | yes | every referring expression + `first_seen` |
| `first_seen` | cond | first-use source coordinate when attested; omit on graph-authored identities |
| `genotype` | yes | existing `spc_` id (do not mint/describe species) |
| `gender` | yes | exactly `male` · `female` · `non binary` |
| `color` | yes | `{eyes, hair, skin}` permanent colouring (`hair` = coat colour for animals) |
| `station` | yes | occupation / social position (or animal role: office dog) |
| `role` | no | narrative function only when the story establishes it; else omit |
| `ages[]` | yes | peer `age_` ids; every id has a top-level peer node |
| `primary_age_id` | yes* | required when `ages[]` non-empty -- age the base reference depicts |
| `description` | yes | renderer-facing base identity at `primary_age_id` (body only; no wardrobe) |
| `pitch` `timbre` `tone` `delivery` | yes | voice/sound baseline |
| `disposition` `under_pressure` `wants` `avoids` `moral_line` `humour` `tells` `contradiction` | yes | permanent temperament |
| `edges[]` | no | e.g. `belongs_to` -> `spc_` / culture evidence edges as shown |

\*If `ages[]` is empty, omit `primary_age_id`. Animal principals are cast (`branch: animal`). Do not emit `state_` / wardrobe / condition.

### `age_` nodes (top-level peers)

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `age_<cast_slug>_<band>` |
| `tags` | yes | same declare tags |
| `band` | yes | one of the five closed bands (matches slug) |
| `stage` | no | species' own stage word when it differs from band |
| `build` `height` `face` `hair` `marks` | yes | body at this stage; infer if source silent. Each is a sentence of measurable facts the renderer can draw, never a tag: `hair` names length, texture, how it is worn and how it moves (*"black, straight, cut level at the shoulders, tucked behind the left ear"*, never *"short"*); `face` names shape, brow, eyes, mouth and one wear mark; `marks` names one permanent distinguishing mark or states there is none. Colour stays on cast `color`. |
| `pitch` `timbre` `tone` `delivery` | no | required when this person has more than one `age_` |
| `edges[]` | yes | `belongs_to` -> parent `cast_` |

## A worked answer — `cast_agent`

```json
{
  "nodes": [
    {
      "cid": "cast_ren",
      "tags": {
        "wave": "2",
        "kind": "declare",
        "scope": "full-feature",
        "authored_by": "cast_agent"
      },
      "name": "Ren",
      "aliases": [
        {"expression": "Ren", "first_seen": "r0009"},
        {"expression": "the harbourmaster", "first_seen": "r0014"}
      ],
      "first_seen": "r0009",
      "branch": "person",
      "genotype": "spc_human",
      "gender": "male",
      "color": {
        "eyes": "pale grey, rims often red",
        "hair": "iron grey, white at the temples",
        "skin": "brick-weathered above the collar, white below"
      },
      "station": "harbourmaster",
      "role": "protagonist",
      "ages": ["age_ren_adult"],
      "primary_age_id": "age_ren_adult",
      "description": "Tall heavy-shouldered human adult; long deep-lined brick-weathered face; pale grey eyes; short receding iron-grey hair; white rope scar across the right hand.",
      "pitch": "low, little movement",
      "timbre": "gravelled, breath audible",
      "tone": "flat when nothing presses",
      "delivery": "finishes every sentence; does not raise his voice",
      "disposition": "puts something down before he speaks",
      "under_pressure": "slower and more precise",
      "wants": "the accounts to come out",
      "avoids": "being thanked",
      "moral_line": "will not call a debt in front of a man's family",
      "humour": "dry, rare, at his own expense",
      "tells": "sets both hands flat before the hard thing",
      "contradiction": "exact accounts; never collects on his own",
      "edges": [{"to": "spc_human", "type": "belongs_to"}]
    },
    {
      "cid": "age_ren_adult",
      "tags": {
        "wave": "2",
        "kind": "declare",
        "scope": "full-feature",
        "authored_by": "cast_agent"
      },
      "band": "adult",
      "build": "Heavy through shoulders and forearms; stands square.",
      "height": "A hand taller than most men on the quay.",
      "face": "Long and deep-lined; nose broken once and set badly.",
      "hair": "Cropped close at the sides, a finger longer on top and pushed back off the brow; coarse, straight, receding at the temples; never moves.",
      "marks": "White rope scar across the right hand; two fingers do not straighten.",
      "edges": [{"to": "cast_ren", "type": "belongs_to"}]
    }
  ],
  "edges": [],
  "has_more": false
}
```
