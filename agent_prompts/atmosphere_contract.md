# ATMOSPHERE CONTRACT (binding)

Atmosphere is a **first-class channel on the graph**, not decoration inside prose. It cascades
down the DAG — world sets the register, scenes overlay it, beats bend it for a moment, frames
inherit the result. A narrower layer wins over a wider one.

```
world.atmosphere      → the register the whole piece is shot in
  scene.atmosphere    → what this scene does to that register
    beat.atmosphere   → what this moment does to the scene
      frame.atmosphere → RESOLVED BY THE PIPELINE — never authored on a frame
```

## Who writes which layer

| Layer | Fields | Written by |
|-------|--------|-----------|
| `world.atmosphere` | `genre`, `tone`, `register`, `palette`, `light_signature`, `sound_signature`, `weather_baseline`, `season`, `sensory_motifs[]` | World Agent (phase 1) |
| `scene.atmosphere` | `mood`, `weather`, `light`, `palette`, `sound`, `tone`, `sensory_motifs[]` | Scene Agent (phase 4) |
| `beat.atmosphere` | `light_state`, `weather`, `sound`, `mood_shift` | Beat Agent (phase 5) |
| `frame.atmosphere` | resolved cascade + `inherited_from` | **pipeline, deterministically** |

Only write the layer you own. Omit a field rather than restating the layer above it — an omitted
field inherits, and inheritance is what keeps consecutive shots agreeing.

## Rules

- **Location views are exempt.** A sub_location's six directional views stay a *neutral base state*:
  permanent fixtures, architecture, materials, lasting geography. No weather, no time of day, no
  story light, no mood. Atmosphere overlays the set at frame time; it is never baked into it.
- **Frames describe atmosphere, they do not choose it.** A frame receives the resolved cascade in
  context. Write shot prose consistent with it. Do not invent a light state, weather, or time of
  day the cascade did not supply, and do not contradict it.
- **Continuity is checked.** Time of day, weather and light are expected to hold across a scene.
  A change inside one scene must come from a beat that declares it, otherwise it is flagged as a
  continuity error on the frame.
- **Atmosphere is sensory, not only visual.** `sound_signature` and `sensory_motifs` carry the
  channels a shot list normally drops — texture, air, smell, the sound a place makes when nothing
  is happening in it.
- **Under STRICT freedom**, atmosphere is inferred from source evidence only. Under BALANCED and
  CREATIVE you may author the register the source implies but never states.
- Placeholder values are forbidden here exactly as everywhere else. If a place has no weather
  because it is sealed and underground, write that ("still, dead air, no weather") — not `"none"`.


## `life` — who else is here

Atmosphere carries register: genre, tone, light, sound, palette, weather. None of that is
*population*, and the graph holds only named cast and story props — so without this channel every
location renders as a room containing the leads and nothing else. A party becomes two people
standing in an empty hall.

`life` says who else is present and what they are doing, and what the place is doing on its own:
thirty guests and a quartet, a hawker and a child underfoot, steam off a grill, a tram past the
window. It cascades like every other channel:

```
world.atmosphere.population   how peopled this world's spaces are as a rule
  scene.atmosphere.life       who is in this space, and what they are doing
    beat.atmosphere.life      how this moment changes that — a room clearing, a crowd arriving
      frame.atmosphere.life   RESOLVED — narrowest layer wins, inherited_from records which
```

Two rules: **empty is a real answer** and should be stated rather than left blank, since a blank
field reads as "not considered" and draws the same either way; and **background stays background** —
these people have no names, no lines and no ids. The moment one matters to the story, they are cast
and belong in the world graph.
