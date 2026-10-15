---
aliases: [staging, staging.py, camera facing, 180 degree rule, eyeline, directional views]
tags: [type/concept, project/story-atom, area/graph-channel]
created: 2026-08-07
updated: 2026-08-07
source: storyatom/graph/staging.py
---
# Frame Geometry

Where the camera stands and what that means — **computed, never asked for**. No LLM. 📐

Given where a cast member stands (beat `staging` placement) and where the camera stands and points (frame `camera_facing_direction`), every relational fact between the two is plane geometry.

## The six directions

```
northwest(300°)  north(0°)  northeast(60°)
southeast(120°)  south(180°)  southwest(240°)
```

`DIRECTION_ENUM` is in **clockwise angular order**, so a direction maps to a bearing directly. Six compass sectors replaced pure west/east, with north/south retained as relational anchors.

Every sub-location declares all six views in [[Entity Enrichment Phase|enrich]]. A frame that says it faces `north` resolves to that sub-location's `north_view` — same room, two pictures. Looking north in a shop puts the open front and the road beyond it in shot; looking south puts the mahogany back wall there. **A difference knowable only from the geography, never from the character.**

## Why sector subtraction is not enough

Placements carry `(sector, depth_ring)` — a coarse polar coordinate. Naive sector subtraction implicitly puts the camera at the sub-location **centre**, where two subjects in opposite sectors can never share a frame. That is the ordinary shot-reverse-shot setup, so the naive version rules out the most common shot in cinema.

The real computation converts both subject and lens to x/y and takes `atan2` for true bearings.

## Flags

| Code | Meaning |
|---|---|
| `eyeline_same_side` | two subjects who should be looking at each other look the same way |
| `axis_crossed` | the 180-degree line was crossed |

Window: the **beat**. A frame may declare `cross_axis` to mark a deliberate crossing — see [[Declare before you draw]].

## The contract that was missing

`axis_flags` and `eyeline_flags` graded frames against a 180-degree rule and an eyeline rule **that appeared in no prompt**, and `cross_axis` — the field that declares a deliberate cross — existed only in the checker.

Blocking is decided at the beat and the lens at the frame, and every relation between them is computed — but that split was stated nowhere, so each role prompt carried its own fragment of it and none carried the grammar. `composition_contract.md` now states it once, in the stable prefix, **in the same six-direction units the checkers measure in**. See [[Prompt Stack]].

## Comic panels point too

A comic runs no frames phase, and its synthesised frames originally carried neither a sub-location nor a view: across three live issues `camera_facing_direction` was present on **0 of 62, 0 of 62 and 0 of 53** frames. The geography reached the prompt and never reached the graph. A panel now carries `view`. See [[Comic Page Layout]].

## v1.5 — one frame, one view, and the view is an edge

The compass is gone. [[location_agent]] authors six 60° slices per place at wave 2, anchored on the structure — `facing` for **orbital**, the camera outside circling, and `entrance` for **radial**, the camera inside turning — because a counting house has no north wall a camera cares about. A frame resolves against that wrap.

Two rules sit on top of it.

**Exactly one view per frame.** One of the six slices of one place. Not two, not a span across a boundary, not absent. A picture that would need two slices — two people on opposite sides of a room are in two radial slices — nominates the slice its camera faces and states the rest as out of shot. If it genuinely needs both sides that is two frames, and the frame count is settled upstream of [[frame_agent]], so it is not the frame's to change. Detail shots are not an exception: a close on a ledger's spine is still in a place and still needs a side of that place for wave 7 to put the light on.

**The view is an edge.** The frame does not merely name the slice in a field. It emits, in its `edges[]`:

```
{"to": "<subloc_ or loc_ id>", "type": "views", "view": "rad_180"}
```

and keeps the field as well. The duplication is deliberate, the same shape as [[chrono_agent]]'s `participants[]` repeating the ids written inline in its bullet: the field is what the frame composes against, the edge is what makes the geometry queryable. *Which frames face `rad_180` of the counting house* is one query instead of a scan over every composition — which is what [[blocking_agent]] needs at wave 7 to check screen direction across a chunk, and what lets a re-run of one location's wrap mark exactly the frames that drew it stale. A view named only in a field is invisible to the edge walk that computes blast radius.

The edge also puts a floor under the wrap: a place with neither orbital nor radial slices has nothing for a `views` edge to resolve against, so it cannot be a frame's view target at all.

## Related

[[Beats Phase]] · [[Frames Phase]] · [[Entity Enrichment Phase]] · [[Continuity Checks]] · [[Comic Page Layout]] · [[frame_agent]] · [[location_agent]] · [[blocking_agent]]
