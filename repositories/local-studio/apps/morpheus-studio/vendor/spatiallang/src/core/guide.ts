import fs from 'node:fs';
import { fileURLToPath } from 'node:url';
import {
  LAYER_DEFINITIONS,
  STICKER_REGISTRY,
  MATERIAL_REGISTRY,
  ZONE_REGISTRY,
  BIOME_REGISTRY,
  PREFAB_REGISTRY,
} from './registry.js';

/**
 * Generates the comprehensive Declarative Agent Manual for SpatialLang (`spx` CLI & MCP).
 * Any agent contacting the MCP server or running `spx guide` receives this complete,
 * self-contained specification of how to design, lint, animate, and hydrate 2D-to-3D maps.
 */
export const GUIDE_TOPICS = ['start', 'worlds', 'scenes', 'all', 'jsx', 'stickers', 'materials', 'loop', 'tools'] as const;
export type GuideTopic = (typeof GUIDE_TOPICS)[number];

/**
 * The agent guides are Markdown files in the repo (one source for humans, agents and MCP):
 * start = AGENTS.md (also the MCP server's instructions), worlds = story slice to places, scenes = shots and video.
 */
const DOC_GUIDES: Partial<Record<GuideTopic, string>> = {
  start: '../../AGENTS.md',
  worlds: '../../docs/AGENT_WORLDS.md',
  scenes: '../../docs/AGENT_SCENES.md',
};
function docGuide(topic: GuideTopic, rel: string): string {
  const file = fileURLToPath(new URL(rel, import.meta.url));
  if (!fs.existsSync(file)) return `## ${topic.toUpperCase()}\nMissing ${file}: this guide ships with the repo, restore it from git.`;
  return fs
    .readFileSync(file, 'utf8')
    .replace(/\r\n/g, '\n')
    .replace(/^---[\s\S]*?\n---\n/, '')
    .trim();
}

export function getAgentMasterGuide(topic: GuideTopic = 'all'): string {
  const doc = DOC_GUIDES[topic];
  if (doc) return docGuide(topic, doc);
  const stickerList = Object.values(STICKER_REGISTRY)
    .map(
      (s) =>
        `  - ${s.type} (${s.category}): ${s.w}x${s.d}x${s.h}m | shape3d="${s.shape3d}" | physics="${s.physics}" | sockets=[${s.sockets
          .map((sk) => `${sk.name}(z:${sk.dz}m)`)
          .join(', ')}]`
    )
    .join('\n');

  const floorMaterials = Object.values(MATERIAL_REGISTRY)
    .filter((m) => m.category === 'floor' || m.category === 'outdoor' || m.category === 'route')
    .map((m) => `${m.id} (${m.label})`)
    .join(', ');

  const wallMaterials = Object.values(MATERIAL_REGISTRY)
    .filter((m) => m.category === 'wall')
    .map((m) => `${m.id} (${m.label}, H:${m.defaultHeightM}m, T:${m.defaultThicknessM}m)`)
    .join(', ');

  const zoneTypes = Object.values(ZONE_REGISTRY)
    .map((z) => `  - ${z.zoneType} [${z.scale} / ${z.category}]: ${z.description}`)
    .join('\n');

  const biomes = Object.values(BIOME_REGISTRY)
    .map((b) => `${b.id} (${b.label})`)
    .join(', ');

  const prefabs = Object.values(PREFAB_REGISTRY)
    .map((p) => `  - ${p.id} (${p.w}x${p.d}m): ${p.description}`)
    .join('\n');

  const sections: Record<string, string> = {
    loop: `## 1. THE AGENT INTERACTION LOOP & VOCABULARY LAW
- **Disjoint Vocabulary Law (Never Mix These 3 Nouns)**:
  1. \`<Scope>\` (\`spx scope\` / \`spatial_open\`): Zoom/page hierarchy (\`/world\` -> \`/world/plaza_hotel\` -> \`/world/plaza_hotel/f1\` -> \`/world/plaza_hotel/f1/office\`). Every scope has its own local \`(0, 0)\` top-left origin in meters (\`X\` = right, \`Y\` = down depth, \`Z\` = vertical height only).
  2. \`<Route>\`: Static physical circulation surfaces (streets, sidewalks, dirt trails, bridges, and indoor hallways).
  3. \`<Pathing>\`: Dynamic time-based animation trajectories (\`PREFER_ROUTES\`, \`STRICT_ROUTE\`, \`OFF_ROUTE_DIRECT\`).
  4. **Level vs. Layer**: \`level={1}\` is a vertical building story (Floor 1, Floor 2). \`layer="L0..L6"\` is a functional channel (\`L0\` Terrain/Biomes, \`L1\` 1px PCG Zones, \`L2\` Routes, \`L3\` Frames/Walls/Portals/Stairs, \`L4\` Stickers/Prefabs, \`L5\` Actors/Poses/Timelines, \`L6\` Cameras/Lights/Ceilings).
- **Scope Nesting Law (One Explorable World)**: A child scope is a slice of its parent's space. Mark the Frame it occupies with \`scopeLink="/path/to/child"\` (optional \`rotation={0|90|180|270}\` clockwise and \`elevationZ\` base height). The child binds to its closest parent slot for position and **inherits the slot's footprint as its own w x d**; resizing a slot refits the child, and \`spatial_fit\` / \`spx fit [scope]\` repairs \`NEST_SIZE_MISMATCH\`. A \`<Floor level={n} elevationZ={z}>\` with no slot fills its parent building's footprint at height z. Story vignettes that re-stage other places set \`detached={true}\` so they never double into the world.
- **Cameras**: \`<Pin id="cam_1" type="CAMERA_VIEW" x={..} y={..} elevationZ={..} yaw={..} pitch={..} fov={..} label=".." />\` is a fixed shot (yaw/pitch in degrees, YXZ: yaw 0 looks north, pitch below 0 looks down). Add \`follow="actorId"\` and \`followOffset={[behind, right, above]}\` for a camera that rides with an actor and pulls in when a wall blocks it.
- **Roofs**: Give any Frame a \`roof={{ type: "hip_gable", pitch: 28, overhang: 0.8, material: "roof_tile_grey" }}\` (\`type\`: flat | gable | hip | hip_gable; \`ridge\`: auto | x | y; optional \`baseZ\` eave height). On a building slot the roof covers the whole building above its top floor. Roof materials: roof_tile_grey, roof_tile_clay, roof_glazed_green, roof_thatch.
- **Call-Stack Work-Queue Loop (Push -> Mutate & Perceive -> Commit & Pop)**:
  1. **Implicit GET**: Every write tool (\`spatial_apply\`, \`spatial_stamp\`, \`spatial_scaffold\`, \`spatial_queue\`) automatically executes the mutation, runs the 5-Pass Spatial Linter, and returns the 4-Part Perception Bundle (Clean-Pixel 2D PNG + ASCII Shorthand Grid + Scoped JSX + Telemetry/Completion Ledger).
  2. **Iterate Until 0 Lint Errors**: If a mutation introduces \`PHYSICAL_OVERLAP\`, \`HALO_INTRUSION\`, \`OUT_OF_BOUNDS\`, \`IK_REACH_EXCEEDED\`, or \`UNREACHABLE_FRAME\`, fix it with \`spatial_apply\` before closing.
  3. **Commit & Pop (\`spatial_close\` / \`spx close\`)**: Marks the scope \`COMMITTED\` and pops back to the parent scope. Check \`completion_ledger.pending_scope_prompts\` and \`pending_empty_scopes\` (or call \`spatial_next\` / \`spx next\`) until \`ready_for_final_hydrate == true\`.`,

    jsx: `## 2. DECLARATIVE 2D-TO-3D SPATIAL JSX GRAMMAR (ALL 7 LAYERS)
\`\`\`jsx
{/* L0: MACRO WORLD, ENVIRONMENT HORIZON SKIRT, VORONOI REGIONS & WORLD EDGES */}
<World id="/world" w={100} d={100} unit="1m" baseBiome="TEMPERATE_GRASSLAND">
  <Environment sky="SUNSET_CLEAR" horizon="DISTANT_PEAKS" fogDensity={0.015} wind={{ dir: "NW", speed: 3.5 }} />
  <Region id="iron_citadel" x={25} y={25} r={18} biome="ALPINE_TUNDRA" />
  <Region id="harbor_town" x={75} y={70} r={22} biome="COASTAL_PLAIN" />
  <WorldEdge from="iron_citadel" to="harbor_town" access="CHOKEPOINT" barrier="DEEP_CANYON" corridor="SUSPENSION_BRIDGE" />
</World>

{/* L1: 1-PIXEL ZERO-FILL PCG ZONES & FREEFORM BRUSH REGIONS */}
<Zone id="zone_downtown" shape="box" x={10} y={10} w={40} d={30} zoneType="URBAN_COMMERCIAL_CORE" pcg={{ density: 0.85 }} />
<BrushRegion id="patio_apron" polygon={[[2,8], [8,8], [8,11], [2,11]]} fill="stone_flagstone" stroke="none" elevationZ={0.03} />

{/* L2: STATIC PHYSICAL ROUTES (WITH OPTIONAL SMART REPEATER STICKERS) */}
<Route id="main_st" kind="ASPHALT_STREET_2LANE" points={[[0,20], [50,20]]} width={8.0} repeatStickers={{ type: "EXT_STREETLIGHT", spacing: 12.0, side: "both", offset: 1.0 }} />

{/* L3: STRUCTURAL FRAMES (FILL=FLOOR, STROKE=3D WALL, CEILING=AUTO-LIGHTS), PORTALS & STAIRS */}
<Frame
  id="room_kitchen"
  x={0} y={0} w={6} d={5} heightZ={3.0}
  fill="tile_ceramic"
  stroke="wall_drywall"
  enclosure="indoor"
  foundation="flatten_terrace"
  ceiling={{ type: "flat_drywall", heightZ: 3.0, autoLight: "recessed_grid", lightTempK: 3500 }}
>
  <Portal id="door_k" stitchId="door_k" edge="S" offset={3.0} width={1.1} type="DOOR_HINGED" stitchTo="/world/house/f1#door_k" />
</Frame>
<VerticalConnector id="stairs_main" type="STAIRS_STRAIGHT" x={2} y={2} w={1.8} d={3.8} fromLevel={1} toLevel={2} ceilingCutout={true} />

{/* L4: ENUM STICKERS, AFFORDANCE SOCKETS, SMART REPEATERS, PREFABS & CUSTOM ESCAPE HATCH */}
<Sticker id="conf_table" type="FURN_CONFERENCE_TABLE" x={5} y={4} facing="S" childrenRepeat={{ type: "FURN_CHAIR", pattern: "perimeter", count: 6, facing: "inward" }} />
<UsePrefab id="suite_202" src="standard_hotel_suite" x={12} y={0} mirror="X" />
<Sticker id="cryo_pod" type="CUSTOM" label="CRYO" x={3} y={3} w={1.2} d={2.2} h={1.5} assetPrompt="futuristic glass cryo-stasis pod" meta={{ shape3d: "capsule", scale3d: [1.2, 2.2, 1.5] }} />

{/* L5: ACTORS, MULTI-EFFECTOR IK POSES (<Pose>) & ANIMATION (<Timeline> / <Pathing>) */}
<Actor id="dev_sarah" name="Sarah" type="ACTOR_PERSON" x={3.2} y={2.65} z={0.45} facing="N">
  <Pose
    base="SIT_WORK"
    pelvis={{ relation: "sitting_on", target: "chair_exec#seat_0" }}
    leftHand={{ op: "GRASP", target: "mug_coffee_1#handle", liftZ: 0.08 }}
    rightHand={{ op: "OPERATE", target: "desk_exec#mouse_pad" }}
    gaze={{ op: "LOOK_AT", target: "tv_wall_north#screen_center" }}
  />
  <Pathing mode="PREFER_ROUTES" waypoints={[[3.2, 2.65], [3.2, 3.8], [6.8, 3.6]]} />
</Actor>

<Timeline id="heist_intro" duration={8.0} fps={30} loop={false}>
  <Track target="dev_sarah" start={0.0} end={4.5} action="WALK_PATH">
    <Waypoints from="chair_exec#seat_0" to="fridge_mini#front_halo" waypoints={[[3.2,2.65],[5.0,2.5],[7.4,2.0]]} />
  </Track>
  <Track target="fridge_mini" start={4.5} end={5.5} action="ARTICULATE">
    <Keyframe part="door_right" fromAngle={0} toAngle={75} easing="easeOutCubic" />
  </Track>
  <CameraTrack id="cam_dolly_1" start={0.0} end={5.5} mode="DOLLY_SPLINE" splineId="office_entry_walk" lookAt="dev_sarah" />
</Timeline>

{/* L6: CAMERA VIEWPORT PINS & LIGHTING ANCHORS */}
<Pin id="cam_main" type="CAMERA_VIEW" x={1.5} y={5.6} elevationZ={1.7} yaw={155} pitch={-12} fov={65} lookAt="dev_sarah" />
\`\`\``,

    stickers: `## 3. STICKER ENUM REGISTRY (${Object.keys(STICKER_REGISTRY).length} BUILT-IN ENUMS + SOCKETS)
${stickerList}

### Reusable Prefabs (<UsePrefab src="..." />):
${prefabs}`,

    reasoning: `## 6. AGENT REASONING PROTOCOL, AFFORDANCE COORDINATION & CLOSED-LOOP QUALITY CONTROL
- **Affordance & Seating Invariant (Never Stand on Furniture)**:
  1. When placing people in environments with seating (study desks, reading tables, dining areas, lounges, office cubicles), actors must SIT down naturally. Do not place actors floating on or standing upright on chairs.
  2. **Deterministic Auto-Docking Engine**: The SpatialLang engine automatically binds any actor positioned within 0.45m of a chair/seating prop to that chair, lowering pelvis elevation to seat height (z=0.45m) and setting \`pose="SIT"\`. However, always explicitly design intentional facing (facing towards the desk, book, or conversational partner).
  3. For counters, bars, and reception desks, use \`pose="LEAN"\` or standing with arm effectors resting on the counter surface.
- **Anti-Collision & Natural Circulation Invariant**:
  1. People must never walk through or cut across solid furniture (bookshelves, partitions, tables, walls).
  2. When authoring \`<Walk>\` actions or \`<Pathing>\` tracks, route walkers along open corridors, central aisles, and through door portals.
- **Closed-Loop Visual Inspection & Quality Tuning**:
  1. Never conclude world creation or animation scripting without visual verification.
  2. Call \`spatial_camera_shots\` (\`spx shots [scope] -t [actorId]\`) to render real multi-angle frames from the studio viewport (\`01_front\`, \`02_front_right\`, \`05_chase\`, \`10_close_up\`, \`contact_sheet.png\`); for directed shots, rig cameras with \`spatial_camera_rig\` and render them with \`spatial_render\`.
  3. Inspect the camera shots: ensure foreground walls are cut away cleanly, the actor is sitting comfortably with knees bent on chairs, gaze points toward items of interest, and lighting is clear.
  4. If any clipping or awkward posing is observed, immediately refine with \`spatial_apply\` or \`spatial_scene\`.`,

    materials: `## 4. MATERIALS, BIOMES & 1-PIXEL PCG ZONES
- **Floor & Route Fill Materials (\`fill="..."\`)**: ${floorMaterials}
- **Wall & Barrier Stroke Materials (\`stroke="..."\`)**: ${wallMaterials}
- **Base Biomes (\`baseBiome="..."\` / \`<Region biome="...">\`)**: ${biomes}
- **1-Pixel Zero-Fill PCG Zone Types (\`<Zone zoneType="...">\`)**:
${zoneTypes}`,

    tools: `## 5. COMPLETE 1:1 MCP TOOL & CLI COMMAND MATRIX
1. \`spatial_open\` / \`spx scope [target]\` — Open/push a target scope path and return the 4-Part Perception Bundle.
2. \`spatial_next\` / \`spx next\` — Jump to the next pending user Scope Prompt or unfinished scope in the work queue.
3. \`spatial_apply\` / \`spx apply [target] -c '<jsx>'\` — Parse and merge/replace Spatial JSX into a scope (supports all L0–L6 tags, Repeaters, UsePrefab, Poses, Timelines, and Cross-Layer Seam cascading).
4. \`spatial_batch\` / \`spx batch -c '<Batch>...</Batch>'\` — Apply mutations across multiple scopes in a single atomic turn.
5. \`spatial_stamp\` / \`spx stamp <type> -x <n> -y <n>\` — Quickly stamp a Sticker or Actor onto the active scope.
6. \`spatial_rm\` / \`spx rm <ids...>\` — Delete element IDs from the scope.
7. \`spatial_edge\` / \`spx edge <from> <to> --access <mode>\` — Declare a \`<WorldEdge>\` relationship between two L0 regions.
8. \`spatial_autofill\` / \`spx autofill\` — Automatically synthesize natural \`<WorldEdge>\` transitions for all undeclared adjacent Voronoi region borders.
9. \`spatial_scaffold\` / \`spx scaffold <scopePath>\` — Scaffold a multi-floor \`home\` or \`multiplex\` building with connected floors, rooms, portals, and \`<VerticalConnector>\` stairs.
10. \`spatial_prefab\` / \`spx prefab <action>\` — List built-in prefabs, stamp a \`<UsePrefab>\`, or save a room/scope as a reusable prefab template.
11. \`spatial_level\` / \`spx level <action>\` — Add, clone, or list vertical floor levels inside a building multiplex.
12. \`spatial_pathing\` / \`spx pathing <from> <to>\` — Compute 2D/3D A* navigation paths within a scope or across stitched multi-level scopes (\`PREFER_ROUTES\`, \`STRICT_ROUTE\`, \`OFF_ROUTE_DIRECT\`).
13. \`spatial_calc\` / \`spx calc [target]\` — Calculate the exact Bill of Materials (BOM): floor m², wall linear m, sticker counts, and auto-lighting fixtures.
14. \`spatial_hydrate\` / \`spx hydrate [target] --format <threejs_json|gltf|usd|svg_blueprint>\` — Run the deterministic 2D-to-3D Hydration Compiler and export 3D scene files (\`.gltf\`, \`.usda\`, \`.hydrate.json\`).
15. \`spatial_preview_anim\` / \`spx preview-anim [target]\` — Render a 2x2 4-Beat Animation Contact Sheet PNG (\`t=0%, 33%, 66%, 100%\`).
16. \`spatial_variant\` / \`spx variant <action> [name]\` — Save, switch, or list named \`<LayerVariant>\` furnishing/story overlays over the shared L3 architectural shell.
17. \`spatial_close\` / \`spx close\` — Validate 0 lint errors, mark current scope \`COMMITTED\`, and pop back to parent scope.
18. \`spatial_status\` / \`spx status\` — Run the 5-Pass + 4D Temporal Spatial Linter and return the completion ledger.
19. \`spatial_snapshot\` / \`spx snapshot [label]\` — Create an instant revision checkpoint.
20. \`spatial_rollback\` / \`spx rollback [revisionId]\` — Roll back to a revision checkpoint.
21c. \`spatial_world\` / \`spx world <list|create|use|path>\` (or \`spx --world <id> ...\`) — Worlds are separate projects, each with its own scopes and scenes. Create a new world by name, or switch to an existing one; every other command works in the current world.
21b. \`spatial_scene\` / \`spx scene <list|apply|show|rm>\` — Save or manage Scenes: \`<Scene id at="/world/..." duration={s}>\` with \`<Cast>\`, \`<Set>\` overrides and \`<Beat t label>\` holding \`Walk\`, \`Pose\`, \`Gaze\`, \`Move\` and \`Shot\` (a saved camera pin or \`follow="actor" view="Chase"\`). The world stays frozen; scenes only play over it. **Making scenes: read \`spatial_guide topic=scenes\` (or \`spx guide scenes\`) first** — shots are solved by type (\`<Shot type="ots" over="a" on="b" />\`), and \`spatial_preview\` checks every cut before \`spatial_scene_video\`.
21a. \`spatial_fit\` / \`spx fit [scope] --to <slot|scope>\` — Make a nested scope inherit its parent slot geometry (content refitted), or resize the slot to the scope.
21. \`spatial_lock\` / \`spx lock <targetId>\` — Lock or unlock a scope, frame, or sticker (Touch-to-Freeze).
22. \`spatial_queue\` / \`spx queue <list|fulfill|add>\` — Manage and fulfill the user's highlighted Scope Prompts & 2D/3D sketches queue.
23. \`spatial_guide\` / \`spx guide [topic]\` — Return this declarative onboarding manual and schema catalog.
24. \`spatial_camera_rig\` / \`spx rig <list|add|key|type|rm|rm-key> [id]\` — Rig your own cameras (saved to \`.spatial/cameras.json\`, shown live in the studio's left-docked Camera Inspector). Types: \`tripod\` (fixed spot; key pan, tilt, lens over time), \`dolly\` (straight track between keys, eases in/out at each mark), \`fly\` (smooth curve through every key), \`tracking\` (pans/tilts in place to aim at target), \`follow\` (chases behind/beside target with damping), \`orbital\` (revolves around target at radius/speed/elevation). A key is a full pose at a scene time: \`{ t, x, y, z, yaw, pitch, fov }\` in the scope's metres.
25. \`spatial_render\` / \`spx render [rigs|rig:<id>|subject:<id>]\` — Real 2K (\`2560x1440\`) renders from the studio's own Three.js viewport (headless Chrome/Edge; needs \`npm run dev\`): every key plus in-betweens, \`A001\`–\`Z999\` surface callout pills + \`≤9.9pt\` top-right legend, \`legend.txt\`, \`tags.json\`, \`contact_sheet.png\`, \`trajectory.json\` (24 fps camera poses) and \`shot_manifest.json\`.
26. \`spatial_bundle_load\`, \`spatial_bundle_export\`, \`spatial_job\` — Stateless Railway Remote MCP & Multi-Job world bundle upload-edit-download tools (no OAuth). Upload a portable \`WorldBundle\` JSON into an isolated \`jobId\` workspace (or pass \`bundle\` + \`returnBundle: true\` directly to any tool call), apply edits, and export the updated \`WorldBundle\` back to the client device/app. Rendered files stay in the job until fetched: \`GET /api/jobs/<jobId>/files\` lists them, \`GET /api/jobs/<jobId>/files/<path>\` sends the bytes.`,
  };

  if (topic !== 'all' && sections[topic]) {
    return sections[topic];
  }

  return [
    `# SPATIALLANG (spx) — DECLARATIVE AGENT OPERATING MANUAL`,
    sections.loop,
    sections.jsx,
    sections.tools,
    sections.stickers,
    sections.materials,
    sections.reasoning,
  ].join('\n\n');
}
