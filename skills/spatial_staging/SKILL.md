---
name: morpheus_spatial_staging
description: Build 3D location worlds and stage multi-character or product camera blocking in SpatialLang via custom_world and custom_scene to ground storyboards and shots.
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
   - Once a location has a saved 3D world, call `custom_scene` with `{ project_id, workspace_id, time_point: "time_point_NNNN" }` for the first time point of a board in that location.
   - `custom_scene` loads the stored 3D world and the board's sequential `time_points` (cast, props, action, dialogue) and returns a `session` token.
2. **Block Cast, Props, Beats & Shots**:
   - Reply with a JSX `<Scene>` block containing `<Cast>`, `<Beat>`, and `<Shot>` definitions for each time point on the board.
   - Position characters and active props at their exact coordinates for each beat, and frame each `<Shot>` (wide establishing, medium two-shot, over-the-shoulder, close-up) so subjects are unobstructed.
   - Each turn renders one 16:9 camera snapshot per time point along with its visible tag legend (which characters and objects are in frame).
3. **Commit the Scene (`DONE` or Structured `commit: true` + `render_video: true`)**:
   - Reply `DONE` (`{ project_id, workspace_id, session, reply: "DONE" }`) or pass structured parameters (`{ project_id, workspace_id, node: "board_0001", jsx: "<Scene>...</Scene>", commit: true, render_video: true }`) once all beat snapshots frame the action cleanly.
   - Morpheus Wire stores each rendered snapshot as `grounding_frame` media on its corresponding `time_point`, and when `render_video: true` (or SpatialLang renders an MP4 driving video), links the MP4 driving video onto the board node (`slot: "grounding_media"`, `role: "board"`).
   - During the `storyboards` wave (route `board_frame` or `storyboard`), Nano Banana 2.1 paints each storyboard frame directly over its 3D snapshot using the workspace `style_ref` and cast/wardrobe turnaround sheets. Once all `board_frame` items are reviewed (`keep`) and the board is approved (`approve_storyboard`), `compose_director_board` assembles the 2x2 Director Board with all active cast/wardrobe crops, and the `output` wave automatically feeds both the Director Board (Slot 1) and the 3D driving video (Slot 6 `video_references`) into Seedance 2.5.
