## What you emit

Agent: `species_agent`.

## Only output
Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, no commentary, no preface/trailer, no second object. Emit only the fields named in this contract (plus the mandated envelope keys).

## You mint
`spc_` only -- named from the source's own term (`spc_human`, `spc_reef_folk`). Never mint `age_`, `cast_`, `cul_`, `state_`, or a life-stage-as-kind (`spc_*_juvenile`).

## Field contract

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `spc_` id |
| `tags` | yes | `wave/1` `kind/declare` `authored_by/species_agent` |
| `name` | yes | source's own term for the kind |
| `aliases[]` | yes | every source referring expression + `first_seen` coordinate |
| `general` | yes | shared adult body (scale, proportion, limbs, covering, colouring range) -- no sexed traits |
| `male` | yes | male-specific body when source shows dimorphism; empty string if one body |
| `female` | yes | female-specific body when source shows dimorphism; empty string if one body |
| `lifespan` | yes | how long one lasts, where source establishes it |
| `life_stages[]` | yes | stages a body of this kind passes through |
| `capabilities` | yes | what this body can do beyond ordinary human (or say ordinary) |
| `limits` | yes | what it cannot do -- required pressure for downstream |
| `sensory` | yes | how it perceives, esp. where unlike human |
| `reproduction_and_kinship` | yes | only where source establishes it *and* it bears on how members stand |
| `evidence[]` | yes | first-use / claim evidence (not extents) |
| `kind` | yes | `stated` · `implied` |

### `aliases[]`

| Field | Req | Contents |
|------|-----|----------|
| `expression` | yes | source phrase |
| `first_seen` | yes | first-use coordinate |

### `life_stages[]`

| Field | Req | Contents |
|------|-----|----------|
| `stage` | yes | source's name for the stage |
| `marks` | yes | visible distinctions |
| `boundary` | yes | what ends it, where source says |

Declare at least one species (including `spc_human` when everyone is human). Do not assign a `spc_` to anyone -- cast writes genotype.

## Fail conditions
- Wrong prefix; minting stages as kinds; minting foreign ids
- Culture / dress / temperament filed as biology; individuals filed as kinds
- Blank `limits`; inventing biology the source never showed
- Both sexes collapsed into one paragraph in `general`
- Prose / markdown / second object instead of one JSON envelope

## A worked answer — `species_agent`

```json
{
  "nodes": [
    {
      "cid": "spc_human",
      "tags": {
        "wave": "1",
        "kind": "declare",
        "scope": "full-feature",
        "authored_by": "species_agent"
      },
      "name": "human",
      "aliases": [
        {"expression": "the harbour folk", "first_seen": "r0009"},
        {"expression": "men of the quay", "first_seen": "r0041"}
      ],
      "general": "Adults five-and-a-half to six feet; heavy through shoulder and forearm, light through the leg. Skin weathered dark on hands/face/neck, pale elsewhere. Hands broad, thickened at the palm, marked with old rope burn.",
      "male": "Beards common over forty and rare under. Shoulder/forearm heavier than female counterpart.",
      "female": "No beard. Same weathering and work-thickened hands; narrower through the shoulder.",
      "lifespan": "Sixty is old here.",
      "life_stages": [
        {"stage": "child", "marks": "unweathered, hands unmarked, hair loose", "boundary": "first season on the water, eleven or twelve"},
        {"stage": "grown", "marks": "collar and wrist lines set, hands thickened", "boundary": "runs until the body stops working"},
        {"stage": "elder", "marks": "weathering evens as work stops; shoulders drop; hands stay", "boundary": "the year a person last goes out"}
      ],
      "capabilities": "Nothing beyond an ordinary human body.",
      "limits": "Ordinary human: message at walking pace; night crossing is real risk; cold water fatal in under an hour.",
      "sensory": "Ordinary. People hear weather before they see it -- habit, not acuity.",
      "reproduction_and_kinship": "Not established beyond ordinary kinship.",
      "evidence": ["r0006-r0031", "r0104-r0118"],
      "kind": "implied"
    }
  ],
  "edges": [],
  "has_more": false
}
```