# The Directional Engine as a Textual 3D Interface

The directional engine is the pipeline's deterministic previs system: LLM
agents author a compact textual scene description; the engine solves exact
geometry from it; the renderer produces the camera-POV storyboard frame that
conditions image generation (always the FIRST spatial reference image).

The implementation is the packaged, in-process `pipeline/spatial/native3d/`
kernel. It does not call a spatial HTTP service, Node/Chromium sidecar,
subprocess, or sibling repository. The authoritative runtime architecture,
schemas, hashes, pipeline order, and failure policy are documented in
`docs/Architecture/NATIVE_3D_ENGINE.md`.

This document is the authoring contract — every field an agent can write and
what the engine/renderer does with it. All distances are METERS.

## 1. Stage (Floorplan → env)

```jsonc
{
  "grid_width": 8.0,          // REAL-WORLD METERS of the playable stage (3..80)
  "grid_depth": 4.0,          //   small room 3-6, shop 5-10, hall 12-25, lane 15-40
  "wall_height": 3.2,         // meters; 0/absent -> 2.4 default
  "walls": [                   // omit a side for open air
    {"side": "north", "desc": "carved peony lattice railing open to lane",
     "openings": [{"type": "window", "offset": 0.3, "desc": "..."}]}
  ],
  "objects": [                 // structures; normalized -1..1 coords
    {"object_id": "obj_counter", "x": 0.0, "z": 0.4, "shape": "box",
     "size": "large", "height": 1.1, "landmark": true,
     "claimed_props": [{"prop_id": "prop_letter", "home": ""}]}
  ],
  "marks": [                   // named blocking points (stable layer)
    {"mark_id": "mark_threshold", "x": 0.0, "z": -0.9, "desc": "doorway spot"}
  ],
  "zones": [                   // ADJACENT visible areas beyond the wall shell
    {"zone_id": "lane", "x_m": 0.0, "z_m": -6.5, "width_m": 10, "depth_m": 6,
     "elevation_m": -7.0, "desc": "pressed dirt lane below the balcony"}
  ]
}
```

- **Zones** are authored in METERS (center offsets from stage center) because
  they sit outside the normalized in-room space. Author one whenever a scene
  LOOKS at something outside/below/above the stage — they render as labeled
  floor slabs so cross-level shots have real geometry.
- Conventions: +x = east, +z = north (authoring); the bridge flips z into the
  engine's screen convention automatically. (0,0) = stage center.

## 2. Cast & props (EntityPlacement)

```jsonc
{
  "entity_id": "cast_mei",
  "x": -0.3, "z": -0.75,       // normalized -1..1 on the stage
  "facing": "cast_lin",        // entity id | cardinal | "camera"
  "looking_at": "cast_lin",
  "posture": "kneeling",       // standing|walking|running|leaning|hunched|
                                //   striking|sitting|crouching|kneeling|lying|falling
  "surface": "floor",          // floor | <structure id> (sit ON it) | a wall (cling)
  "elevation_m": 0.0,          // SIGNED story elevation (street below ≈ -7)
  // ── mannequin pose detail (optional) ──
  "left_arm": "bent_holding",
  "right_arm": "pointing",
  "torso_lean_deg": 18,        // -20..60 forward lean
  "head_yaw_deg": -25,         // -90..90, + = the figure's right
  "head_pitch_deg": -25        // -60..60, + = looking UP (balcony watcher ≈ -25)
}
```

Arm vocabulary (per arm): `down`, `raised`, `extended_forward`,
`bent_holding`, `on_hip`, `crossed`, `swing_back`, `pointing`, `reaching_up`,
`reaching_down`, `out_to_side`, `behind_back`, `hand_on_chest`,
`hand_to_face`, `covering_face`, `waving`, `carrying_low`, `offering`,
`clasped_front`, `saluting`, `shielding`.

Leg vocabulary (per leg, `left_leg`/`right_leg`): `straight`, `forward_step`,
`back_step`, `wide`, `raised_knee`, `kick_forward`, `kneel_down`, `crossed`,
`heel_raised`, `bent_relaxed`.

Weight (`weight_on`: `left` | `right` | `both`): a single-side weight runs the
contrapposto solve — hips shift over the supporting leg, pelvis tilts up on
the support side, shoulders and head counter-tilt, the support leg angles in
under the center of mass and the free leg relaxes — so the blocking suggests
body weight, not a floating figure. Posture presets carry sensible defaults
(walking/running/leaning/striking/lunging are single-side by default).

The renderer draws an ARTICULATED BLOCK MANNEQUIN — pelvis, torso, oval head
with a bright face disc + nose on the facing side, biceps, forearms, triangle
hands, thighs, calves, feet — posed by the posture preset and refined by the
optional fields. Props render as their logical solid (shape/size/height).

## 3. Camera (CameraIntent)

```jsonc
// Global (placed) camera
{"mode": "global", "x": 0.1, "z": -0.65, "facing": "north",
 "look_at": "cast_lin",       // TARGET LOCK: exact aim vector + vertical tilt
 "height_m": 2.2,             // lens height above the camera's floor (default 1.6)
 "elevation_m": 0.0}          // the floor level the camera stands on

// Focus (orbit) camera
{"mode": "focus", "on": "cast_mei", "also": ["cast_lin"],
 "facing": "west",            // background contract: this wall reads BEHIND subject
 "orbit_deg": 135,            // free orbit 0..360 (0 = front/south, 90 = east);
                               //   overrides facing/angle when set
 "dist": 2.6,                 // meters from subject (framing-tier minimum enforced)
 "ots": "cast_lin",           // over-the-shoulder foreground subject
 "height_m": 1.6}
```

Engine guarantees:
- **Framing-tier minimum distance** (`min_dist` from the frame's tier/shot
  head): close_up ≥ 1.2, medium ≥ 2.4, wide ≥ 4.5 — no macro-camera solves.
- **Authoring diagnostics may propose corrections.** Phase 2 preview helpers can
  identify off-screen targets, wall collisions, or inadequate framing so the
  authored contract can be revised before persistence.
- **The final native handoff is exact and fail-closed.** For a global camera or
  rig with an explicit position, the solve must preserve the authored x/z and
  facing. All required focus/rig/look-at cast targets must be on screen. The
  provider raises `SpatialContractError` instead of silently moving, re-aiming,
  or flattening that authored camera. Auto-placement remains valid only when a
  rig intentionally omits `position`.

## 4. Solve outputs the prompts consume

- `camera_facing` (cardinal/vertical), `camera.eye_y`, `camera.aim`/`aim_y`
- per entity: `screen_position`, `depth`, `body_facing`/`head_facing`,
  `distance_m`, `apparent_height_frac`, `vertical_screen`, `base_y`,
  `off_screen`, `world_facing`, pose passthrough
- `spatial_pairs`: true 3D separation per cast pair with vertical component
  (drives the SPATIAL GROUNDING prompt section)

## 5. Where it lands in generation

`frames/grounding/{frame_id}_cam.png` is the clean, unlabeled native POV and is
attached as the FIRST image input with the CLEAN NATIVE 3D PREVIS instruction.
It binds camera position, angle, subject placement, scale, and set geometry.
`{frame_id}_review.png` is the labeled reviewer plate and
`{frame_id}_plan.png` is the true top-down plan with exact placements and camera
cone; both are persisted observability artifacts and are never model inputs.
The ActFrame, grounding pack, and prompt all carry the clean POV lineage.

## 6. RIG mode — the unified camera (preferred)

```jsonc
{"mode": "rig",
 "targets": ["cast_lin", "prop_orchid_pot"],  // 1-4: auto-aim at 3D chest centroid
 "position": "cast_lin:behind:0.9",  // mark/structure/entity id | <base>:n|s|e|w |
                                      // <entity>:behind|front|left|right[:gap_m] |
                                      // literal x,z | OMIT -> AUTO-POSITION
 "camera_zone": "lane",               // stand in an adjacent zone (elevation inherited)
 "height_m": 1.6}
```

Guarantees: the engine auto-aims (including vertical tilt across levels) and
NEVER moves a selected position; entity-anchored rigs inherit the anchor's
elevation; an omitted position auto-places at the nearest all-targets-fit
distance; an impossible group from a selected position degrades to a clean
primary-target (targets[0]) shot with `fit_fallback` recorded; `targets_fit`
reports normalized FOV occupancy either way. A rig can never produce a
broken shot.
