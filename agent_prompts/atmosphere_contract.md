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
