---
type: doc
status: active
tags:
- spatial-worlds
- board-frame
- location-chain
- custom-world
- custom-scene
- stand-in
relatedTo:
- skills/morpheus-director-boards/SKILL.md
- skills/morpheus-generate-references/SKILL.md
- src/core/execution/spatial-world.js
- src/core/execution/spatial-scene.js
- src/core/tools/custom-spatial.js
permalink: luna-portal/repos/morpheus-media/docs/spatial-pipeline
---

# 3D worlds in media production

A real 3D space comes first. Location pictures and storyboard frames are painted from renders of it, with tags that say what each thing is. This is on for every project. `SPATIAL_PROJECTS` limits it to a comma list of project ids when set; empty means all.

## The flow

1. **World.** One per place, reused by every board there. The service's writer (Luna, `gpt-6-luna`, low effort) builds it the first time a picture needs it, and checks it from above and from inside.
2. **Location pictures, 16:9, 1K.** No draft step.
   - Perspective (`location_icon`): edits the world's inside view. The render is the only input.
   - Top-down (`location_final`): edits the view from above, with the perspective as image 2 for materials and colours only.
3. **Scene.** The writer stages the board's moments in the world, with one snapshot per moment.
4. **Frames, one image per time point, 16:9, 1K** (`board_frame`). Never a grid.
5. **Review, director board, clips** as before.

## What each shot must have

| Must have | Why |
|---|---|
| Textured render: patterned walls and floors, see-through glass, real object forms, a named material on every object | The painter works from these shapes and surfaces |
| Tags on everything in view: numbers on objects, larger names on people | They say which actor stands where |
| The legend as words in the prompt, per frame, never drawn | Nothing drawn on a picture survives into the result |
| Input order: snapshot, cast, style reference, location last | Image 1 sets where everything is |
| The hybrid preset prompt alone | Writing more per image holds geometry worse, not better |

## The stand-in body

`public/models/standin.glb` in SpatialLang, rigged as `public/animations/rig/mannequin_rigged.glb`. It is sculpted and matte, with a dark back, so depth and facing read at a glance. Clips live in `public/animations` and hold motion and bones only.

A new body means a new rig and new clips: clips only fit the rig they were made on. See `spx anim` in SpatialLang. Preset clips cost 3 Meshy credits and prompted ones 13.

## Outside agents

`custom_world` and `custom_scene` put an outside agent in the writer's seat, in the same loop. Regular runs do not need them. The two skills above hold the steps. In short:

- Start with a node or time point, then keep sending the newest session with each reply. A reply is a jsx block, `CAMERA x y` for a world, or DONE.
- `edit: true` opens a finished world or scene. DONE after a change replaces it and marks what was made from it stale; a `rebuild` wave then remakes that, at its usual price.
- There is no lock: the first writer to finish wins.

## Known limits

- People drift in the painted frame, in position and size. Rooms hold better than people.
- The world prompts carry a style line that names a style picture with none sent, since a second image costs the geometry.
- No form suits long lying objects, such as a telescope.
- The engine accepts jobs with no token today.
- If Story Atom is down when an edit finishes, the edit stands and a flag says to rebuild by hand: the stale marks are not retried.
- Clips have not yet been driven by this flow: no paid clip has run from it.