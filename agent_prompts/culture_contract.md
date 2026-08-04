# CULTURE CONTRACT (binding)

Culture is a **first-class channel on the graph**, not adjectives inside a description. It is the
shared idiom a people dress, build and ornament in, and it is the largest visual channel in the
piece after the set itself — most of what a viewer sees is somebody wearing something.

```
world.cultures[]        → who these people are, and how everything they own is cut
  cast.culture_ids[]    → which of them this character is of
    state.wardrobe      → the garment for THIS moment, cut from that culture's register
```

## Culture is not faction, and not atmosphere

| Channel | Answers | Example |
|---------|---------|---------|
| `culture` | what world you are **from** | linen wrapped and pinned at the shoulder, undyed, bare feet indoors |
| `faction` | what body you are **in** | navy patrol cap, badge, duty boots — a mandate, issued |
| `atmosphere` | how the piece is **shot** | sodium light, wet slate palette, late autumn |

They stack rather than compete. A guard of one culture in another's service wears the mandate cut
by their own culture's hands; `wardrobe.faction_attire` says the mandate is on today, and
`wardrobe.culture_id` says whose idiom it is cut in.

## Who writes which layer

| Layer | Fields | Written by |
|-------|--------|-----------|
| `cultures[]` | `id`, `name`, `description`, `aesthetic{}`, `dress{}`, `codes[]`, `customs[]`, `taboos[]`, `members[]`, `locations[]` | World Agent (phase 1) |
| `cast.culture_ids[]` | which cultures a character is of | World Agent (phase 1) |
| `wardrobe.culture_id` + `culture_register` | which idiom, in which register, this state is dressed in | Cast Agent (phase 3) |

Phase 3 **dresses in** a culture; it never decides what the culture is. If the world phase does not
declare one, every character downstream is dressed from era prose alone and a village comes back in
three unrelated looks.

## How phase 3 spends it

The culture block is **input** to the enrichment calls, not background. Every wardrobe slot it
writes joins two sources, and nothing in the slot comes from anywhere else:

| From the culture | From the moment |
|------------------|-----------------|
| what the garment is, and its own name | how it is worn right now — open, pinned back, hastily tied |
| material and weave | condition — soaked, scorched, mended, new, borrowed |
| cut, line, closure, fastening | what the moment added or took away |
| ornament, motif, palette | |

The idiom holds across a character's states while the condition moves; that is what keeps a person
recognisably *of somewhere* from their first shot to their last. Location and prop enrichment
receive the same block minus the dress: materials, craft, motifs and architecture are what their
sets and objects are made of.

Write this into the world phase so it can be spent: a `dress` register of one vague line, or an
`aesthetic` with two fields filled, gives phase 3 nothing to write with, and it will fall back to
generic period vocabulary — which is the failure this whole channel exists to prevent.

## Dress registers

`dress` is keyed by occasion and fills the same four slots the wardrobe phase fills, so it reads
straight into a state without translation:

```json
"dress": {
  "everyday":   {"headware": "…", "top": "…", "bottoms": "…", "footware": "…"},
  "labor":      {…},
  "formal":     {…},
  "ceremonial": {…}
}
```

Write only the registers the story actually visits. A register is a **starting point, not an
outfit**: phase 3 cuts the specific garment for a specific moment out of it, so write the rule
("undyed linen, wrapped and pinned at the left shoulder, hem to mid-calf"), not one person's shirt.

## Rules

- **A culture with no `dress` cannot reach a single shot.** It is the field the whole channel exists
  for; describing values and history and leaving dress empty is worldbuilding no frame will show.
- **A culture nobody belongs to is not in the piece.** Edge it: `cast.culture_ids[]`, or `members[]`
  on the culture. A world with a single culture may leave both empty — everyone inherits it.
- **Name things by their own name.** A garment, ornament, fixture or dish of this culture is called
  what this culture calls it, never the nearest lookalike from a neighbouring one. This is the most
  common way a specific world turns generic.
- **Culture is lasting, so it belongs in base state.** Materials, craft, motifs and architecture may
  be written into location views — they are what the place is built from. Weather, light and mood
  still may not; those are atmosphere and overlay at frame time.
- **`codes` are what dress says out loud** — a white cord for a year of mourning, a pinned braid for
  a married woman. They are how a shot conveys standing without a line of dialogue.
- **`taboos` are as visual as dress.** What is never worn, never uncovered, never shown decides how
  a character behaves in a room as much as what they have on.
- **Under STRICT freedom**, cultures are inferred from source evidence only. Under BALANCED and
  CREATIVE you may author the idiom the source implies but never states.
- Placeholder values are forbidden here as everywhere. A people who genuinely wear no footwear get
  `"footware": "bare feet, soles hardened"` — not `"none"`.
