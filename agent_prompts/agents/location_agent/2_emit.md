# OUTPUT ONLY

Output only correct, syntax-parsable JSON of this demanded output. No other text or response.

## What you emit

Agent: `location_agent`.

## Naming and tags
- Mint only the namespaces named below; use the stated id forms.
- Existing registry `cid`s, names, and identity tags are unaltered: copy them byte-for-byte. Do not respell, re-slug, or invent near matches.

## You mint
`loc_` (named) and owned `subloc_` (`subloc_<place_slug>_<room>`). Copy place slug from the parent `loc_` cid exactly -- place first, room second. Never mint `prop_`, `cast_`, or foreign ids inside `account_of` / `object_of`.

## Structure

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
| `has_exterior` / `has_interior` | yes | declared booleans. Each true flag **mandates** a bag on this node or on an entered room minted in the same emit |
| `facing` | yes* | orbital anchor — **mandatory** with `orbital{}` |
| `entrance` | yes* | radial anchor — **mandatory** with `radial{}` |
| `orbital{}` | yes* | exterior wrap, six bearings `000`..`300`. Lives on the node you can stand **around**: settlement, building exterior, vehicle exterior, or open-ground / path between settings. **Never** on an entered room. Mandatory when `has_exterior` is true |
| `radial{}` | yes* | interior wrap, six bearings `000`..`300`. Lives on the entered interior people occupy: a room, or an entered building that minted **no** rooms. **Never** on a parent that already has entered rooms carrying the wrap. Mandatory when `has_interior` and `entered` are true and this node has no entered rooms |
| `sub_locations[]` | yes | peer `subloc_` ids (empty ok) |
| `entered` | yes | whether anyone goes there |
| `account_of` | no | `{expression, first_seen}` for places only in someone's telling -- never a `cast_` id |
| `object_of` | no | named movable object + coordinate when place is its interior -- never a `prop_` id |
| `variants[]` | no | permanent base-state changes with non-overlapping `span` |
| `edges[]` | yes* | **mandatory on every `subloc_`:** exactly one `belongs_to` -> parent `loc_` |

\*Wraps are mandatory when scale/flags require them: settlement/building exteriors use `orbital`; room / open ground use `radial`; entered building with no minted rooms uses both; vehicles use both. Never compass north. Never emit JSON `null`.

### Coverage envelope key

| Key | Req | Contents |
|------|-----|----------|
| `coverage` | this call | one statement of the sweep. Every story-used setting and every traversed between-setting named here **must** be a minted `loc_` / `subloc_` in this same emit (`has_more: false`). Spoken-only never-traveled places may be named as spoken-only without minting. No deferred "follow-on" place. |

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
      "cid": "loc_harbour_coast_road",
      "tags": {
        "wave": "2",
        "kind": "declare",
        "scope": "full-feature",
        "authored_by": "location_agent"
      },
      "name": "the coast road",
      "aliases": [
        {"expression": "the coast road", "first_seen": "r0024"},
        {"expression": "the road to the headland", "first_seen": "r0024"}
      ],
      "first_seen": "r0024",
      "scale": "open ground",
      "description": "Unpaved road along the sea wall between the quay buildings and the headland; packed dirt, two cart-ruts, spray on the seaward verge.",
      "has_exterior": true,
      "has_interior": false,
      "facing": "the quay end of the road at 000",
      "orbital": {
        "000": "Quay and counting-house row behind the walker.",
        "060": "Sea wall and open water to the right of travel.",
        "120": "Headland rising, grass over rock.",
        "180": "The road continuing toward the headland.",
        "240": "Inland scrub and the town roofs above the cut.",
        "300": "West wall runoff and the last warehouse gable."
      },
      "sub_locations": [],
      "entered": true,
      "variants": []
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
  "coverage": "Swept full source and minted: loc_harbour + subloc_harbour_countinghouse; loc_harbour_coast_road as the traversed ground between quay and headland; loc_tavern as one entered building with both wraps and no rooms. Spoken-only upriver town never traveled, not minted."
}
```
