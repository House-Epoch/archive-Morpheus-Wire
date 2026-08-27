## What you emit

Agent: `location_agent`.

## Only output
Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, no commentary, no preface/trailer, no second object. Emit only the fields named in this contract (plus the mandated envelope keys `nodes`, `edges`, `has_more`, `coverage`). Never emit JSON `null`. Omit only keys the scale row does not give (`account_of`, `object_of`, and a wrap that row forbids). **Do not omit `orbital{}` or `radial{}` when this node owes that bag.** Identifying a place without describing the interior and exterior it owes is a failed emit.

## You mint
`loc_` (named) and owned `subloc_` (`subloc_<place_slug>_<room>`). Copy place slug from the parent `loc_` cid exactly -- place first, room second. Never mint `prop_`, `cast_`, or foreign ids inside `account_of` / `object_of`.

## Field contract

### `loc_` / `subloc_` nodes

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `loc_` or `subloc_<parent_slug>_<name>` |
| `tags` | yes | `wave/2` `kind/declare` `authored_by/location_agent` |
| `name` | yes | canonical name |
| `aliases[]` | yes | expressions + `first_seen` |
| `first_seen` | cond | first-use source coordinate when attested; omit on graph-authored places |
| `scale` | yes | `region` · `settlement` · `building` · `room` · `vehicle` · `open ground` |
| `description` | yes | what the place *is* -- write first; slices elaborate, do not replace |
| `has_exterior` / `has_interior` | yes | declared booleans (+ reason in prose fields as needed). Each true flag **mandates** a bag on this node or on an entered room you mint in the same emit |
| `facing` | yes* | orbital anchor — **mandatory** with `orbital{}` |
| `entrance` | yes* | radial anchor — **mandatory** with `radial{}` |
| `orbital{}` | yes* | six bearings `000`..`300` — **mandatory** when `has_exterior` is true. This is the exterior. |
| `radial{}` | yes* | six bearings `000`..`300` — **mandatory** when `has_interior` and `entered` are true and this node has no entered rooms to carry the wrap. This is the interior. |
| `sub_locations[]` | yes | peer `subloc_` ids (empty ok) |
| `entered` | yes | whether anyone goes there |
| `account_of` | no | `{expression, first_seen}` for places only in someone's telling -- never a `cast_` id |
| `object_of` | no | named movable object + coordinate when place is its interior -- never a `prop_` id |
| `variants[]` | no | permanent base-state changes with non-overlapping `span` |
| `edges[]` | yes* | **mandatory on every `subloc_`:** exactly one `belongs_to` -> parent `loc_` |

\*Wraps are mandatory, not optional. Scale **and** flags force the bags: settlement/building exteriors use `orbital`; room / open ground use `radial`; an entered building with no minted rooms uses **both** — `orbital` for the outside, `radial` for the one interior the story stands in. Vehicles use both. A true flag without its six-bearing bag is a failed emit. Never compass north. Slices are neutral base state (no weather/light/mood). Each slice stands alone; restating shared edges is required.

### Mandatory interiors and exteriors

This emit identifies places **and** describes their interiors and exteriors. `description` plus the wrap bags the scale row requires are one answer. Flags without bags are not an answer.

- `has_exterior: true` **requires** `facing` + six-bearing `orbital{}` on this node in this emit
- `has_interior: true` and `entered: true` **requires** `entrance` + six-bearing `radial{}` on this node, or entered `subloc_` rooms in this same emit that each carry that radial bag
- A wrap the scale row forbids is omitted. A wrap the scale row requires is never omitted, never left for a later job, and never replaced by a flag
- Downstream cannot invent a missing interior or exterior. If a camera can stand in it or circle it, the six bearings are in this JSON or the node is refused

### Coverage envelope key

| Key | Req | Contents |
|------|-----|----------|
| `coverage` | this call | one statement of the sweep: settings the story uses, ground between them, spoken-only places, unplaced stretches |

## Fail conditions
- Wrong prefix; `subloc_` missing parent place slug; missing `belongs_to` on `subloc_`
- Nested sublocs; wrong wrap for scale; compass bearings; weather in slices
- `has_exterior: true` without six-bearing `orbital{}` + `facing`; `has_interior: true` and `entered: true` without six-bearing `radial{}` + `entrance` on this node or on an entered room minted here
- Identifying a place without describing the interior and exterior that place owes; treating `orbital{}` / `radial{}` as optional when the scale row or a true flag requires them
- `cast_` / `prop_` ids in `account_of` / `object_of`; dropping unentered or between-setting places
- Overlapping variant spans; JSON `null` on unused wrap/account keys; prose / markdown / second object instead of one JSON envelope

## A worked answer — `location_agent`

```json
{
  "nodes": [
    {
      "cid": "loc_harbour",
      "tags": {
        "wave": "2",
        "kind": "declare",
        "scope": "full-feature",
        "authored_by": "location_agent"
      },
      "name": "the harbour",
      "aliases": [
        {"expression": "the harbour", "first_seen": "r0006"},
        {"expression": "the quay", "first_seen": "r0011"}
      ],
      "first_seen": "r0006",
      "scale": "settlement",
      "description": "Working harbour in a north-facing bite of coast; long sea wall west, shingle spit east; quay of dressed grey stone; one row of gable-end buildings behind.",
      "has_exterior": true,
      "has_interior": false,
      "facing": "the sea wall head at 000",
      "orbital": {
        "000": "Sea wall out from here; open sea beyond a flatter grey.",
        "060": "Shingle spit and the wrecked coal hulk at its end.",
        "120": "East warehouses, gable-ends on; alley through to town.",
        "180": "Quay proper and the counting house squared in the row.",
        "240": "Slip, tar-black and always wet.",
        "300": "West wall's inner face with rings and runoff channel."
      },
      "sub_locations": ["subloc_harbour_countinghouse"],
      "entered": true,
      "variants": []
    },
    {
      "cid": "subloc_harbour_countinghouse",
      "tags": {
        "wave": "2",
        "kind": "declare",
        "scope": "full-feature",
        "authored_by": "location_agent"
      },
      "name": "the counting house",
      "aliases": [
        {"expression": "the counting house", "first_seen": "r0413"},
        {"expression": "the office", "first_seen": "r0421"}
      ],
      "first_seen": "r0413",
      "scale": "room",
      "description": "One room deeper than wide; counter two paces inside the door; one high small window; brass lamp over the counter; stone floor that holds the wet.",
      "has_exterior": false,
      "has_interior": true,
      "entrance": "the street door at 000",
      "radial": {
        "000": "Street door, half-glazed green wavy glass.",
        "060": "High window and standing desk with the tide book.",
        "120": "Shelves of bound years behind the counter.",
        "180": "Back door and coal store, both dark.",
        "240": "Clerks' side: two stools, ink and sand.",
        "300": "Public-side blank wall and lean bench."
      },
      "sub_locations": [],
      "entered": true,
      "variants": [],
      "edges": [{"to": "loc_harbour", "type": "belongs_to"}]
    },
    {
      "cid": "loc_tavern",
      "tags": {
        "wave": "2",
        "kind": "declare",
        "scope": "full-feature",
        "authored_by": "location_agent"
      },
      "name": "the quay tavern",
      "aliases": [
        {"expression": "the tavern", "first_seen": "r0018"},
        {"expression": "the quay tavern", "first_seen": "r0018"}
      ],
      "first_seen": "r0018",
      "scale": "building",
      "description": "One-room waterfront tavern; low beamed ceiling, worn oak booths along the street wall, zinc bar opposite, single overhead lamps in hard pools on scuffed boards.",
      "has_exterior": true,
      "has_interior": true,
      "facing": "the street door under the awning at 000",
      "entrance": "the street door at 000",
      "orbital": {
        "000": "Street door under a short awning; two windows either side.",
        "060": "Side wall of painted brick and a narrow service alley.",
        "120": "Rear door onto the alley, crates stacked against the brick.",
        "180": "Blank back wall facing the service lane.",
        "240": "Kitchen vents and a low iron stack on the far side wall.",
        "300": "Full street frontage with the awning and the door centered."
      },
      "radial": {
        "000": "Street door, half-glazed, the awning dark beyond the glass.",
        "060": "Booths along the street wall, leather worn through at the edge.",
        "120": "Bar end and the pass-through to the kitchen hatch.",
        "180": "Zinc bar and bottles on the back shelf.",
        "240": "Hearth corner and two stools pulled in.",
        "300": "Blank side wall and the coat hooks by the door."
      },
      "sub_locations": [],
      "entered": true,
      "variants": []
    }
  ],
  "edges": [],
  "has_more": false,
  "coverage": "Swept full source: harbour settlement + counting house; quay tavern as one entered building with both wraps and no rooms; coast road ground between quay and headland noted for a follow-on loc_; spoken-only upriver town not expanded in this minimal emit."
}
```