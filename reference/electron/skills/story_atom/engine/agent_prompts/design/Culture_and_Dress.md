---
aliases: [cultures, culture contract, dress idiom, wardrobe culture, culture.py]
tags: [type/concept, project/story-atom, area/graph-channel]
created: 2026-08-07
updated: 2026-08-07
source: storyatom/graph/culture.py
---
# Culture and Dress

Most of what a viewer sees is somebody wearing something, and until `cultures[]` existed the graph had nowhere to say what. 👘

The world phase could write an era, an atmosphere and a faction uniform. Everything else a person had on was decided **per character at enrich time out of era prose** — so three people from one village came back in three unrelated idioms, and a garment named in the source turned into the nearest lookalike from a neighbouring culture.

## The distinction is the useful part

| Channel | Answers | Example |
|---|---|---|
| `culture` | what world you are **from** | waxed canvas, knotwork at cuff and hem, deck boots turned down |
| `faction` | what body you are **in** | navy patrol cap, badge, duty boots — a mandate, issued |
| `atmosphere` | how the piece is **shot** | sodium light, wet slate palette, late autumn |

They **stack**. A guard wears the mandate cut by their own culture's hands: `faction_attire` says the uniform is on today, `wardrobe.culture_id` says whose idiom it is made in.

## Shape

```
world.cultures[]        description, aesthetic{silhouette, palette, materials, motifs,
                        ornament, craft, grooming, architecture},
                        dress{everyday | labor | formal | ceremonial},
                        codes[{marker, meaning}], customs[], taboos[]
  cast.culture_ids[]    which of them this character is of
    wardrobe.culture_id + culture_register   the idiom THIS state is dressed in
```

`dress` uses the same four slots the cast agent fills — `headware` / `top` / `bottoms` / `footware` — so a register reads into a state **without translation**.

## A register is a rule, not an outfit

> "undyed linen, wrapped and pinned at the left shoulder, hem to mid-calf"

[[Entity Enrichment Phase|Phase 3]] cuts the specific garment for a specific moment out of that rule. Writing an outfit instead would put every member of the culture in identical clothes.

## Where people wear little

The visual channel moves to `aesthetic.ornament` and `aesthetic.grooming` — paint, ink, beadwork, how hair is bound — and those **must** be written. `"none"` in a slot with nothing standing in its place renders a blank figure.

Registers must be tellable apart **by silhouette alone**.

## Membership is edged either way round

`cast.culture_ids` or `cultures[].members`. A world declaring a single culture needs no edges at all — everyone inherits it.

## Flags

| Flag | Meaning |
|---|---|
| `culture_without_dress` | values and history, no dress — worldbuilding no frame will show |
| `culture_unworn` | no cast member belongs to it, so the piece never shows it |
| `cast_without_culture` | in a multi-culture world, this character is dressed from era prose alone |
| `wardrobe_culture_unknown` | a state points at a `cul_*` the world never declared |
| `wardrobe_without_culture` | the idiom was supplied to the call and not used |

> [!tip] A foreign culture_id passes
> Wearing **another** culture's dress is a story move, not an error — a disguise, an exile, a marriage, a uniform issued by somebody else's army. The state's `cause` says why. See [[Appearance States]].

## Routing

The culture block reaches the calls that need it: cast enrich (where wardrobe is written), and location/prop enrich in a **variant carrying materials, craft and architecture and none of the dress instruction**. That selectivity is [[Context Engineering]].

## Related

[[World Phase]] — the only phase that declares cultures · [[Appearance States]] · [[Entity Enrichment Phase]] · [[Atmosphere]]
