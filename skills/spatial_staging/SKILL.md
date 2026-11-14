---
name: morpheus_spatial_staging
description: Build 3D location worlds and stage multi-character or product camera
  blocking in SpatialLang via custom_world and custom_scene to ground storyboards
  and shots.
permalink: luna-portal/repos/morpheus-media/skills/spatial-staging/skill
---

# 3D Spatial World & Scene Staging (`morpheus_spatial_staging`)

Activate this skill whenever a project, location, multi-character dialogue scene, action sequence, or product showcase benefits from deterministic 3D architectural layout and camera blocking in SpatialLang (`custom_world` and `custom_scene`). SpatialLang lets you construct a true 3D room or exterior environment and capture exact camera-blocked snapshots (`grounding_frame`) that anchor Morpheus Wire's location plates, storyboards, and video clips.

## 1. When to Use 3D Spatial Staging
- **Recurring or Complex Locations**: A room, stage, vehicle interior, street corner, or building where multiple scenes or camera angles take place and spatial geography (where doors, windows, furniture, and props sit relative to one another) must remain 100% consistent across shots.
- **Multi-Character Blocking & Eyelines**: Scenes with 2+ characters moving, conversing, or interacting with props where 180-degree rule continuity, over-the-shoulder framing, and depth staging matter.
- **Product Showcases & Turntables**: Hero product staging where camera elevation, focal distance, and key/rim light geometry need deterministic 3D grounding before rendering high-finish plates.

## 2. Building a 3D Location World (`custom_world`)
1. **Start the World Session**:
   - Call `custom_world` with `{ project_id, workspace_id, node: "location_<slug>" }` (pass `edit: true` when modifying an already-saved 3D world).
   - The tool reads the location's description, interior/exterior setting, props, and sub-locations from Story Atom and returns the SpatialLang JSX authoring guide plus a `session` token.
2. **Author & Inspect the 3D World**:
   - Send a JSX `<World>` program via `custom_world` (`{ project_id, workspace_id, session, reply: "\`\`\`jsx ... \`\`\`" }`).
   - Place real architectural geometry (`<Room>`, `<Wall>`, `<Door>`, `<Window>`, `<Stairs>`, furniture, and named story props) first; ensure hanging or elevated items specify their height and that walkways remain clear.
   - Each turn renders a top-down orthographic view and an interior/exterior 16:9 perspective view, returning inline previews plus spatial lint feedback (room dimensions, object counts, and any plain-block warnings).
   - Use `reply: "CAMERA x y"` (or adjust `<Shot>` coordinates) to inspect different sightlines inside the space.
3. **Commit the World (`DONE` or Structured `commit: true`)**:
   - You may either iterate with `session` + `reply` and finish with `reply: "DONE"`, or pass structured authoring parameters in a single call: `custom_world({ project_id, workspace_id, node: "location_<slug>", jsx: "<World>...</World>", camera: "4 1.7 6 | 0 1.4 0 | 55", commit: true })`.
   - Morpheus Wire stores the 3D world bundle and links its top-down and perspective renders onto the location node so `location_icon` and `location_final` reference jobs inherit exact room geometry.

## 3. Staging Beats & Camera Angles (`custom_scene`)
1. **Start the Scene Session**:
   - Once a location has a saved 3D world, call `custom_scene` with `{ project_id, workspace_id, time_point: "time_point_NNNN" }` (or `node: "board_NNNN"`; pass `edit: true` to modify an already-saved scene) for the first time point of a board in that location.
   - `custom_scene` loads the stored 3D world and the board's sequential `time_points` (cast, props, action, dialogue) and returns a `session` token.
2. **Block Cast, Props, Beats, Camera Rigs & SpatialLang Helpers**:
   - Reply with a JSX `<Scene>` block containing `<Cast>`, `<Beat>`, and `<Shot>` definitions for each time point on the board.
   - Position characters and active props at their exact coordinates for each beat, and frame each `<Shot>` (wide establishing, medium two-shot, over-the-shoulder, close-up) so subjects are unobstructed.
   - You can also invoke SpatialLang's built-in helpers directly inside `custom_world` or `custom_scene` via `spatial_tool: { name, args }` (`spatial_scaffold`, `spatial_prefab`, `spatial_stamp`, `spatial_pathing`, `spatial_animation`, `spatial_camera_rig`, `spatial_guide`, `spatial_open`, `spatial_batch`).
   - Each turn renders one 16:9 camera snapshot per time point along with its visible tag legend (which characters and objects are in frame).
3. **Commit the Scene (`DONE` or Structured `commit: true` + Optional `render_video: true`)**:
   - Reply `DONE` (`{ project_id, workspace_id, session, reply: "DONE" }`) or pass structured parameters (`{ project_id, workspace_id, time_point: "time_point_0001", jsx: "<Scene>...</Scene>", commit: true, render_video: true }`) once all beat snapshots frame the action cleanly.
   - Morpheus Wire stores each rendered snapshot as `grounding_frame` media on its corresponding `time_point`, and the render's depth pass of the same snapshot as `grounding_outline` on that time point: the frame's outline reference, derived from the render itself so its composition can never disagree with the staged shot. A frame generation receives the snapshot as image 1 and its outline as image 2. When `render_video: true` is passed (opt-in when dynamic camera rigs or complex multi-actor blocking warrant a 3D motion guide), SpatialLang renders an MP4 driving video and links it onto the board node (`slot: "grounding_media"`, `role: "board"`).
   - During the `storyboards` wave (route `board_frame`), Nano Banana 2.1 paints each storyboard frame directly over its 3D snapshot using the workspace `style_ref` and cast/wardrobe turnaround sheets. Once all `board_frame` items are reviewed (`keep`) and the board is approved (`approve_storyboard`), `compose_director_board` assembles the Director Board of the board's 1 to 6 kept frames with all active cast/wardrobe crops, and the `output` wave automatically feeds the Director Board (Slot 1) and, when present, the 3D driving video (Slot 6 `video_references`) into Seedance 2.5 along with the deterministic performance-decoupling instruction so Seedance uses `[Video1]` only as a spatial/camera guide and replaces the 3D stand-in proxies with real human acting.

## 4. Derived From the Graph — Never a Second Truth
- A location's 3D world is a **derived cache of its graph slice** (the location's words in Story Atom plus its picked reference picture), never a separate truth. The stored world carries a fingerprint of the slice it was built from. Correct the location in the graph and the fingerprint no longer matches: at the next prepare the world is built again from the new graph, the old world is retired as stale, and every scene staged in it is staged again — the same blast radius as any other media. What was painted from the old world is marked stale for a rebuild wave.
- The same holds in the other direction: editing a world or scene directly (`edit: true`) retires what was painted from the old version and tells Story Atom, so a rebuild wave remakes it.
- **Rounds are bounded workflow parameters**, not an open-ended loop: a world build stops after `SPATIAL_WORLD_ROUNDS` writer rounds (default 8) and a scene staging after `SPATIAL_SCENE_ROUNDS` (default 5). A clean result inside the cap is kept and reported as not finished; nothing clean inside the cap fails plainly. Spend the rounds on placement and camera, not on faces, clothes, or small gestures — those are painted later.
- In build-with-me work, show the person the previs — the guide frames, the outlines, and the stand-in video — and get the board approved **before** the final generation for that shot.