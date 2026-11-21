---
aliases: [atmosphere, atmosphere contract, aesthetic register, inherited_from]
tags: [type/concept, project/story-atom, area/graph-channel]
created: 2026-08-07
updated: 2026-08-07
source: storyatom/graph/atmosphere.py
---
# Atmosphere

A first-class graph channel that cascades down the DAG. Genre, tone, light, weather, sound, palette. 🌫️

Before it existed, the graph carried `time_of_day` and `beat.tension` and nothing else — and the world's aesthetic register stopped travelling after [[Entity Enrichment Phase|enrich]], so the half of the pipeline that actually writes shots never saw it.

## The cascade

```
world.atmosphere      genre, tone, register, palette, light_signature,
                      sound_signature, weather_baseline, season, sensory_motifs
  scene.atmosphere    mood, weather, light, palette, sound, tone
    beat.atmosphere   light_state, weather, sound, mood_shift  (+ time_of_day)
      frame.atmosphere  RESOLVED BY THE PIPELINE — narrower layer wins,
                        with `inherited_from` recording which layer supplied each channel
```

`inherited_from` is the part that makes this debuggable. A frame does not just carry a mood — it carries *where that mood came from*.

## Two rules make it work

> [!important] 1. Location views stay neutral base state
> A sub-location's six directional views describe **permanent fixtures and lasting geography**. Atmosphere is an overlay applied per frame, never baked into the set description. Bake the storm into the lighthouse gallery and every scene set there is stormy forever.

> [!important] 2. Frames inherit, they do not invent
> Exactly like `camera_facing_direction`, a frame's atmosphere is resolved by cascade — beat, then scene, then world baseline. Consecutive shots agree **by construction rather than by luck**. See [[Declare before you draw]].

## Culture is the exception that proves the rule

[[Culture and Dress|Culture]] *does* belong in a location's neutral base state, exactly as architecture does — it is lasting. Weather and light still do not. The test is permanence, not visibility.

## Declared change vs drift

[[Continuity Checks]] flag `atmosphere_time_of_day_jump`, `atmosphere_weather_jump` and `atmosphere_light_jump` — but only when **undeclared**. A beat that states a channel in its own atmosphere overlay (or its `time_of_day`) has declared intent, and the prompt explicitly asks beats to bend the register. Only a silent lapse is an error.

## Story genre vs world atmosphere

`world.atmosphere` is the register of the *place*. `story.genre` is the register of *this telling*. The orchestrator keeps them as separate cached channels (`_world_atmosphere`, `_story_atmosphere`) because the same world can be shot as a thriller or a romance. See [[Story Phase]].

## Related

[[Story Graph]] · [[Frames Phase]] · [[Continuity Checks]] · [[Culture and Dress]] · [[Prompt Stack]]
