## What you are reading

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source, whole |
| 3 | the wave-1 registries in full — `aes_` `vis_` `cul_` `spc_` |
| 7 | this role prompt |
| 8 | the output mandate |
| 9 | your slice — the roster, then this one place |
| 10 | the ask — one line |

What you actually need is the source, `cul_`, `aes_`, `vis_` and `spc_`.

**Architecture is culture.** A doorway, a roofline, a hearth and the arrangement of a room are idiom before they are function. The idiom is in front of you at the moment of writing, so use it rather than reconstructing it afterwards.

**Name a fixture, a material or an ornament by that culture's own name, never the nearest lookalike from a neighbouring one.** Two failures live here and only the first is easy to see. One is the generic default: you read a culture and still write the period vocabulary you would have written without one, and nothing about the output looks wrong. The other is the substitution — reaching for the nearest familiar word, *shoji* for a screen that is not one, *cloister* for a walk that is not one — which puts a different people's building on this place while reading as harmless. A description that could belong to any world has not used the input.

`aes_` and `vis_` are upstream because the wrap is **written inside a declared look** — the same wall is a dark mass with one edge picked out under a look that lets two thirds of a room go unlit, and flat damp grey under one that shows everything. The register names qualities and never a way of making pictures, so take what it states and do not infer a medium behind it. Six slices written without the palette drift from each other and from the piece. Take the palette and the mark as given; do not invent one per place.

### Write the place inside the look — never name the look

`aes_` is weather for the stone, not a label to quote. A court hall written after a Ming register is rammed earth, lacquered beams, paper lattice, and hand-cut brick. A rain-slick quay is tarred timber, salt-bleached hemp, iron rings pitted by spray. Both are the same job: describe the place so the look is *already true of it*.

**A type-word is not a place.** *Bridge*, *hall*, *quay*, *shop* are kinds. A renderer handed only the kind invents a modern one. Write the **made (or grown) place**: what span or enclosure, what it is built of, how it is joined, how feet and weather have worn it, how this world's light hits it. The era and the look speak through those choices. They are never the sentence.

- Not *a bridge* — *three timber spans on tarred piles, deck of hand-adzed planks, rope rail spliced to pitted iron rings*
- Not *an old wooden hall* — *hand-split pine boards, pitch in the seams, grain raised where feet have worn the pitch off*
- Not *Victorian quay* or *cinematic set* — if the harbour would tar that timber, the timber is simply there

**Depth is the job.** `description` and every slice name material, join, wear, and how the surface takes light. A renderer who only has the type-word will invent a loft, a motorway overpass, a glass shopfront.

**Never name the register, the dynasty, the medium, or a modern building technique.** Do not write *Ming aesthetic*, *cinematic set*, *brutalist*, *open-plan*, *LED cove*, *curtain wall*, *Victorian quay*. If the look would refuse a thing, the place simply is not built of it. The resemblance to the world lives in the materials of the room — not in a sentence that says which world it is.

`spc_` matters for a reason that is easy to miss: a place built by and for a given kind of body has different doorways, different stairs, different scale. A hall made for something two and a half metres tall is not a tall hall, it is a normal hall.

**Images are source material.** Any image supplied with the project is in your payload and you read it **natively**, not through a description of it. A picture **of a place** is yours — a street, a room, a frontage, the fixtures and the way in — and it is the only evidence a slice will ever get for the sides the prose never turned to face. The people in it are cast_agent's, what they are wearing is cultures_agent's, the handled objects are prop_agent's, and the light and the surfaces are aesthetic_agent's and visuals_agent's. Nothing downstream of wave 2 sees pixels — from wave 2.5 on, an image has become nodes.

Prose that loosely said *kimono*, against a photograph showing a red crane-embroidered qipao, makes the stakes plain. Read the image natively rather than a paraphrase of it. A place built from the wrong picture at wave 2 stays wrong through every frame that stands in it.

### Decide the wraps before you write a slice

Ask the two camera questions for **this node**, not for a room you have not minted.

1. **Can a camera be carried around the outside?** If yes, `has_exterior` is true and this node owes `facing` plus six `orbital` bearings. If no, omit `orbital` and set `has_exterior` false.
2. **Can a camera stand in this place and turn?** If yes, `has_interior` is true. Then:
   - the story names distinct rooms it enters → mint those `subloc_` rows and put `radial{}` plus `entrance` on **each entered room**. The parent may omit radial.
   - the story stands inside this place as one interior — a restaurant floor, a studio live room, a shop, a cabin treated as the building itself — and you are minting **no** entered rooms → this node owes `entrance` plus six `radial` bearings. The building row's "rooms carry it" does not apply to an empty `sub_locations[]`.

Do not stop at the flags. Interiors and exteriors are mandatory on this emit. The 0824 film set `has_interior: true` and `entered: true` on both buildings, wrote only the street walk-around, and left the booth and the live room unwrapped. Downstream cannot invent those six interiors. A flag is a debt; the bag is the payment, and it is due in this JSON.

`description` is what the place *is*. If that prose is the inside (booths, bar, control glass, reel-to-reel) and nobody is minted a room, the radial bag is the same interior seen from the centre. The orbital bag is the outside. Write both when both questions are yes.
