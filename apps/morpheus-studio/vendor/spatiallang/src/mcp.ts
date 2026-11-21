import { Server } from '@modelcontextprotocol/sdk/server/index.js';
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js';
import {
  CallToolRequestSchema,
  ListToolsRequestSchema,
  ListResourcesRequestSchema,
  ReadResourceRequestSchema,
  ListPromptsRequestSchema,
  GetPromptRequestSchema,
} from '@modelcontextprotocol/sdk/types.js';
import { SpatialRuntime, formatTerminalBundle, type PerceptionBundle } from './core/runtime.js';
import { createWorld, listWorlds, resolveWorldDir, useWorld } from './core/worlds.js';
import {
  STICKER_REGISTRY,
  MATERIAL_REGISTRY,
  ZONE_REGISTRY,
  BIOME_REGISTRY,
  PREFAB_REGISTRY,
  type LayerId,
} from './core/registry.js';
import { getAgentMasterGuide, GUIDE_TOPICS } from './core/guide.js';
import { serializeScopeToJSX } from './core/parser.js';
import fs from 'node:fs';
import { renderHeadless, type HeadlessRenderResult } from './core/headless_render.js';
import { loadRigs, saveRigs } from './core/camera_rigs_store.js';
import { applyRigAction, formatRigs, RIG_TYPES } from './core/camera_rigs.js';
import { buildStoryboard, sceneBeatMoments } from './core/storyboard.js';
import { checkShots } from './core/shot_check.js';
import { formatAnimationIndex, generateClips, loadAnimationIndex, searchLibrary, type ClipRequest } from './core/animation_library.js';
import {
  exportWorldBundle,
  importWorldBundle,
  globalJobManager,
  type WorldBundle,
} from './core/job_manager.js';

// Storyboard snapshots are 1K by default: about a storyboard cell, so nothing is lost when they fill one
const SNAPSHOT_WIDTH = 1024;
const SNAPSHOT_HEIGHT = 576;

/** Rendered folders as MCP content: each contact sheet (or first frame) as an image, then the paths */
function formatRenderResult(res: HeadlessRenderResult) {
  const content: Array<{ type: 'image'; data: string; mimeType: string } | { type: 'text'; text: string }> = [];
  for (const f of res.folders) {
    const preview = f.contactSheet ?? f.files.find((x) => x.endsWith('.png'));
    if (preview) content.push({ type: 'image', mimeType: 'image/png', data: fs.readFileSync(preview).toString('base64') });
  }
  content.push({
    type: 'text',
    text:
      `[SPX RENDER] ${res.folders.length} folder(s) rendered from the studio viewport (world ${res.world}) -> ${res.outputDir}\n` +
      res.folders
        .map((f) => `• ${f.folder}: ${f.files.filter((x) => /\.(png|jpg)$/.test(x)).length} frames\n  Contact sheet: ${f.contactSheet ?? 'none'}\n  Manifest: ${f.manifest}`)
        .join('\n'),
  });
  return { content };
}

export function formatMcpToolResponse(bundle: PerceptionBundle, extraText?: string) {
  const content: Array<
    | { type: 'image'; data: string; mimeType: string }
    | { type: 'text'; text: string }
  > = [];

  if (bundle.png_base64 && bundle.verbosity === 'full') {
    content.push({
      type: 'image',
      mimeType: 'image/png',
      data: bundle.png_base64,
    });
  }

  const lines: string[] = [];
  if (extraText) lines.push(extraText, '');
  lines.push(
    `[SPX OK] Scope: ${bundle.active_scope} | Stack: [${bundle.scope_stack.join(' -> ')}] | Verbosity: ${bundle.verbosity}`
  );
  if (bundle.snapshot_path && bundle.verbosity === 'full') {
    lines.push(`[SNAPSHOT] Saved Clean-Pixel 2D PNG -> ${bundle.snapshot_path}`);
  }
  if (bundle.verbosity === 'full') {
    lines.push(`\n=== 1. PIXEL-TEXTUAL SHORTHAND GRID ===`);
    lines.push(bundle.ascii_grid);
  }
  lines.push(`\n=== 2. SCOPED JSX STATE ===`);
  lines.push(bundle.scoped_jsx);
  lines.push(`\n=== 3. SPATIAL LINTER & COMPLETION LEDGER ===`);
  lines.push(
    `• Lint Status: ${bundle.manifest.lint.errors} Errors, ${bundle.manifest.lint.warnings} Warnings | Can Close: ${
      bundle.manifest.lint.can_close ? 'YES ✅' : 'NO ❌'
    }`
  );
  for (const iss of bundle.manifest.lint.issues) {
    lines.push(`  [${iss.severity}:${iss.code}] ${iss.target} — ${iss.msg}`);
  }
  lines.push(
    `• Telemetry: Area ${bundle.manifest.telemetry.area_sq_m} m² (${bundle.manifest.telemetry.occupied_by_stickers_pct}% occupied) | Open Sockets: ${bundle.manifest.telemetry.open_sockets.length}`
  );
  lines.push(
    `• Ledger: ${JSON.stringify({
      active_scope: bundle.manifest.completion_ledger.active_scope,
      can_close: bundle.manifest.completion_ledger.can_close,
      lint_errors: bundle.manifest.completion_ledger.lint_errors,
      completed_scopes: bundle.manifest.completion_ledger.completed_scopes,
      pending_empty_scopes: bundle.manifest.completion_ledger.pending_empty_scopes,
      pending_scope_prompts: bundle.manifest.completion_ledger.pending_scope_prompts.length,
      ready_for_final_hydrate: bundle.manifest.completion_ledger.ready_for_final_hydrate,
    })}`
  );

  content.push({
    type: 'text',
    text: lines.join('\n'),
  });

  return { content };
}

export const MCP_TOOLS_CATALOG = [
  {
    name: 'spatial_camera_shots',
    description:
      'Render ten real views of selected actors or props (Front, Front right, Right, Back right, Chase, Back left, Left, Front left, Overhead, Close-up) from the studio\'s own Three.js viewport, so the PNGs match the studio exactly. One folder per target (.spatial/shots/<targetId>/) with every view, contact_sheet.png and shot_manifest.json. Needs the studio dev server running (npm run dev) and Chrome or Edge installed (renders headless).',
    inputSchema: {
      type: 'object',
      properties: {
        scope: { type: 'string', description: 'Place to render in (defaults to the active scope)' },
        targets: {
          type: 'array',
          items: { type: 'string' },
          description: 'Actor or prop ids to render (e.g. ["librarian", "patron_seeker"]).',
        },
        views: {
          type: 'array',
          items: { type: 'string' },
          description: 'Optional subset of views by name (e.g. ["Front", "Right", "Chase"]). Defaults to all ten.',
        },
        scene: { type: 'string', description: 'Scene whose cast and poses to use (defaults to the first scene in the place)' },
        t: { type: 'number', description: 'Scene time in seconds to pose the cast at' },
        width: { type: 'number', description: 'Frame width (default 1280)' },
        height: { type: 'number', description: 'Frame height (default 720)' },
      },
      required: ['targets'],
    },
  },
  {
    name: 'spatial_shots',
    description: 'Alias for spatial_camera_shots: real multi-angle renders of selected actors or props.',
    inputSchema: {
      type: 'object',
      properties: {
        scope: { type: 'string' },
        targets: { type: 'array', items: { type: 'string' } },
        views: { type: 'array', items: { type: 'string' } },
        scene: { type: 'string' },
        t: { type: 'number' },
        width: { type: 'number' },
        height: { type: 'number' },
      },
      required: ['targets'],
    },
  },
  {
    name: 'spatial_camera_rig',
    description:
      'Rig your own cameras for a shot. Types: tripod (fixed spot; key pan/tilt/lens over time), dolly (straight track between keys, eases in/out at each mark), fly (smooth curve through all keys), tracking (pans/tilts in place to aim at target), follow (chases behind/beside target with damping), orbital (revolves around target at radius/speed/elevation). A key is a full pose at a scene time: t (s), x/y plan metres in the scope, z height above floor, yaw (0 looks north/-y, +90 looks west), pitch (<0 looks down), fov (vertical degrees; 24mm=53.1, 35mm=37.8, 50mm=27, 85mm=16.1). Actions: list, add, key, type, rm, rm-key. Saved to .spatial/cameras.json and shown live in the studio as camera markers.',
    inputSchema: {
      type: 'object',
      properties: {
        action: { type: 'string', enum: ['list', 'add', 'key', 'type', 'rm', 'rm-key'] },
        id: { type: 'string', description: 'Rig id (add picks cam_N when omitted)' },
        type: { type: 'string', enum: [...RIG_TYPES] },
        scope: { type: 'string', description: 'Scope the pose coordinates are in (default: active scope)' },
        scene: { type: 'string', description: 'Scene whose clock drives the keys (omit for all scenes in the scope)' },
        label: { type: 'string' },
        aim: { type: 'string', description: 'Target subject or bone (e.g. "mei.head", "car_1") for tracking/follow/orbital rigs' },
        followDistance: { type: 'number' },
        followHeight: { type: 'number' },
        followSide: { type: 'number' },
        damping: { type: 'number' },
        orbitRadius: { type: 'number' },
        orbitSpeed: { type: 'number' },
        orbitElevation: { type: 'number' },
        key: {
          type: 'object',
          properties: {
            t: { type: 'number' },
            x: { type: 'number' },
            y: { type: 'number' },
            z: { type: 'number' },
            yaw: { type: 'number' },
            pitch: { type: 'number' },
            fov: { type: 'number' },
          },
          required: ['t', 'x', 'y', 'z', 'yaw', 'pitch'],
        },
        at: { type: 'number', description: 'Key time to remove (rm-key)' },
      },
      required: ['action'],
    },
  },
  {
    name: 'spatial_render',
    description:
      'Render camera rigs from the studio\'s real 3D viewport: every key plus in-between frames, a contact sheet, trajectory.json (per-frame 24 fps camera poses) and shot_manifest.json with a camera-motion videoPrompt ("slow dolly in, pan left 12°, 35mm lens") for image-to-video models. target: "rigs" (all in the scope/scene), "rig:<id>", or "subject:<id>". Needs the studio dev server and Chrome or Edge.',
    inputSchema: {
      type: 'object',
      properties: {
        target: { type: 'string', description: 'rigs | rig:<id>[,<id>] | subject:<id>[,<id>]' },
        scope: { type: 'string' },
        scene: { type: 'string' },
        between: { type: 'number', description: 'In-between frames per key pair (default 1)' },
        width: { type: 'number' },
        height: { type: 'number' },
      },
    },
  },
  {
    name: 'spatial_preview',
    description:
      'Fast check of a scene before a full render: a quick low-res tagged pass, then a report per cut of whether the people and things that cut is about are on screen (warns under 60 %). Returns the contact sheet image. Run after every scene edit; fix warnings, then render with spatial_scene_video.',
    inputSchema: { type: 'object', properties: { scene: { type: 'string' } }, required: ['scene'] },
  },
  {
    name: 'spatial_storyboard',
    description:
      'Storyboard from a rendered scene (render it with spatial_scene_video first): one tagged 2K panel per authored beat (the key moments), each with its camera-aware points and on-screen key, a board image (storyboard.png), and a prompt per panel naming the beat, the camera move and lens, and what every number in frame is (storyboard.md, storyboard.json).',
    inputSchema: { type: 'object', properties: { scene: { type: 'string' } }, required: ['scene'] },
  },
  {
    name: 'spatial_scene_snapshots',
    description:
      'Storyboard snapshots with no video: renders one tagged frame at each authored beat from the real placement, then builds the storyboard from them (panels, storyboard.json with a prompt per panel). Far lighter than spatial_scene_video. Use this unless a moving driving video is needed.',
    inputSchema: {
      type: 'object',
      properties: { scene: { type: 'string' }, width: { type: 'number' }, height: { type: 'number' } },
      required: ['scene'],
    },
  },
  {
    name: 'spatial_animation',
    description:
      'Animation library for the cast (Meshy). Clips are stored for good in public/animations/<ID>.glb with index.json, and a scene plays one by pose name: <Pose actor="mei" base="BOW" />. action "list": clips in the library. "search": Meshy preset actions (free; query and/or category WalkAndRun | BodyMovements | DailyActions | Fighting | Dancing). "add": generate one clip, id UPPER_SNAKE_CASE with actionId (preset, 3 credits) or prompt + duration 2-10 s (Text to Motion, ~13 credits), loop for idles and dances. "batch": clips array of the same objects. Needs MESHY_API_KEY in the server environment.',
    inputSchema: {
      type: 'object',
      properties: {
        action: { type: 'string', enum: ['list', 'search', 'add', 'batch'] },
        query: { type: 'string' },
        category: { type: 'string' },
        id: { type: 'string', description: 'Pose name, e.g. DANCE_SLEEVE' },
        actionId: { type: 'number' },
        prompt: { type: 'string' },
        duration: { type: 'number' },
        loop: { type: 'boolean' },
        label: { type: 'string' },
        clips: { type: 'array', items: { type: 'object' } },
      },
      required: ['action'],
    },
  },
  {
    name: 'spatial_scene_video',
    description:
      "Render a recorded scene's director's cut (its <Shot> cuts, cast walks, poses and gazes) from the studio's real 3D viewport as an MP4 driving video for image-to-video models. Frame-stepped at the scene clock, so motion is exact. Writes .spatial/shots/video_<scene>/ with frame_%05d.jpg, <scene>.mp4, contact_sheet.png and shot_manifest.json. Needs the studio dev server, Chrome or Edge, and ffmpeg.",
    inputSchema: {
      type: 'object',
      properties: {
        scene: { type: 'string', description: 'Scene id (see spx scene list)' },
        scope: { type: 'string', description: "Place to play it in (default: the scene's at= scope)" },
        fps: { type: 'number', description: 'Frame rate (default 24)' },
        width: { type: 'number' },
        height: { type: 'number' },
      },
      required: ['scene'],
    },
  },
  {
    name: 'spatial_open',
    description:
      'Push or switch to a target Scope path (e.g. "/world", "/world/plaza_hotel", "/world/plaza_hotel/f1", "/world/plaza_hotel/f1/office") and return the 4-Part Perception Bundle (Clean-Pixel 2D PNG + ASCII Shorthand Grid + Scoped JSX + Linter/Completion Ledger). Alias: spatial_scope.',
    inputSchema: {
      type: 'object',
      properties: {
        scope: {
          type: 'string',
          description: 'Target scope URL path (e.g. "/world/plaza_hotel/f1"). Omit to inspect current active scope.',
        },
        activeLayer: {
          type: 'string',
          enum: ['L0', 'L1', 'L2', 'L3', 'L4', 'L5', 'L6'],
          description: 'Optional solo layer filter (L0 Terrain, L1 Zones, L2 Routes, L3 Frames/Walls, L4 Stickers, L5 Actors/IK/Timeline, L6 Cameras/Lights).',
        },
        contextLayers: {
          type: 'array',
          items: { type: 'string', enum: ['L0', 'L1', 'L2', 'L3', 'L4', 'L5', 'L6'] },
          description: 'Optional ghosted background context layers (e.g. ["L2", "L3"]).',
        },
      },
    },
  },
  {
    name: 'spatial_scope',
    description:
      'Alias for spatial_open: zoom into or switch to a target Scope path and return the 4-Part Perception Bundle.',
    inputSchema: {
      type: 'object',
      properties: {
        scope: { type: 'string', description: 'Target scope path' },
        activeLayer: { type: 'string', enum: ['L0', 'L1', 'L2', 'L3', 'L4', 'L5', 'L6'] },
        contextLayers: { type: 'array', items: { type: 'string' } },
      },
    },
  },
  {
    name: 'spatial_next',
    description:
      'Pop and open the next pending user Scope Prompt or unfinished empty scope from the global work queue.',
    inputSchema: {
      type: 'object',
      properties: {},
    },
  },
  {
    name: 'spatial_apply',
    description:
      'Write/mutate Spatial JSX inside a scope (merges by id by default, or replaces if mode="replace"). Supports <World>, <Environment>, <Region>, <WorldEdge>, <Zone>, <BrushRegion>, <Route>, <Frame>, <Portal>, <VerticalConnector>, <Sticker>, <UsePrefab>, <Repeat>/<LinearArray>/<GridArray>, <Actor>, <Pose>, <Timeline>, <Track>, <Pathing>, <CameraTrack>, <Pin>, and <LayerVariant>. Automatically runs the 5-Pass Spatial Linter and returns the updated 4-Part Perception Bundle (Implicit GET).',
    inputSchema: {
      type: 'object',
      properties: {
        scope: { type: 'string', description: 'Target scope path (defaults to active scope)' },
        jsx: {
          type: 'string',
          description:
            'Declarative Spatial JSX snippet to apply. Example: <Frame id="room_a" x={0} y={0} w={8} d={6} fill="hardwood_oak" stroke="wall_drywall"><Portal id="door_1" edge="S" offset={4} width={1.2} /></Frame><Sticker id="desk_1" type="FURN_DESK" x={4} y={2} facing="S" />',
        },
        mode: {
          type: 'string',
          enum: ['merge', 'replace'],
          description: 'merge (default: updates matching IDs and appends new ones) or replace (clears scope first)',
        },
        activeLayer: { type: 'string', enum: ['L0', 'L1', 'L2', 'L3', 'L4', 'L5', 'L6'] },
        contextLayers: { type: 'array', items: { type: 'string' } },
      },
      required: ['jsx'],
    },
  },
  {
    name: 'spatial_batch',
    description:
      'Execute multi-scope JSX mutations in a single atomic tool call using a <Batch><Scope id="/world/...">...</Scope></Batch> wrapper.',
    inputSchema: {
      type: 'object',
      properties: {
        jsx: {
          type: 'string',
          description: 'JSX containing one or more <Scope id="...">...</Scope> blocks inside <Batch>...</Batch>',
        },
      },
      required: ['jsx'],
    },
  },
  {
    name: 'spatial_stamp',
    description:
      'Quickly stamp or update a single Sticker or Actor at (x, y) on the 0.25m grid with optional affordance socket docking (e.g. dockedTo="chair_exec#seat_0").',
    inputSchema: {
      type: 'object',
      properties: {
        scope: { type: 'string', description: 'Target scope path' },
        id: { type: 'string', description: 'Unique element ID' },
        type: {
          type: 'string',
          description:
            'Sticker or Actor enum (e.g. FURN_DESK, FURN_SOFA_3SEAT, FURN_CHAIR_SWIVEL, FURN_BED_QUEEN, PLUMBING_TOILET, PLUMBING_BATHTUB, KITCHEN_FRIDGE, DECOR_PLANT_POTTED, EXT_TREE_PINE, ACTOR_PERSON)',
        },
        x: { type: 'number', description: 'X coordinate in meters (left-to-right)' },
        y: { type: 'number', description: 'Y coordinate in meters (top-to-bottom depth)' },
        facing: { type: 'string', enum: ['N', 'S', 'E', 'W'], description: 'Cardinal orientation' },
        dockedTo: { type: 'string', description: 'Optional target socket (e.g. "chair_1#seat_0" or "sofa_1#seat_left")' },
        poseBase: { type: 'string', description: 'Optional actor base pose (e.g. "SIT_WORK", "IDLE_STAND")' },
      },
      required: ['type', 'x', 'y'],
    },
  },
  {
    name: 'spatial_rm',
    description: 'Cleanly delete one or more element IDs from a scope and return the refreshed Perception Bundle.',
    inputSchema: {
      type: 'object',
      properties: {
        scope: { type: 'string', description: 'Target scope path' },
        ids: { type: 'array', items: { type: 'string' }, description: 'Array of element IDs to delete' },
      },
      required: ['ids'],
    },
  },
  {
    name: 'spatial_edge',
    description:
      'Declare a <WorldEdge> topological relationship (ACCESSIBLE, INACCESSIBLE, CHOKEPOINT) between two L0 macro regions.',
    inputSchema: {
      type: 'object',
      properties: {
        scope: { type: 'string', description: 'World scope path (default "/world")' },
        from: { type: 'string', description: 'First region ID' },
        to: { type: 'string', description: 'Second region ID' },
        access: { type: 'string', enum: ['ACCESSIBLE', 'INACCESSIBLE', 'CHOKEPOINT'] },
        barrier: {
          type: 'string',
          description: 'Barrier enum (MOUNTAIN_RANGE, DEEP_CANYON, OCEAN_STRAIT, RAGING_RIVER, CLIFF_ESCARPMENT)',
        },
        corridor: {
          type: 'string',
          description: 'Corridor enum (PAVED_HIGHWAY, DIRT_TRAIL, SUSPENSION_BRIDGE, MOUNTAIN_TUNNEL, STONE_BRIDGE)',
        },
      },
      required: ['from', 'to', 'access'],
    },
  },
  {
    name: 'spatial_autofill',
    description:
      'Automatically synthesize natural <WorldEdge> transitions for all undeclared adjacent Voronoi region borders on a macro world map.',
    inputSchema: {
      type: 'object',
      properties: {
        scope: { type: 'string', description: 'World scope path (default "/world")' },
      },
    },
  },
  {
    name: 'spatial_scaffold',
    description:
      'Home & Multiplex Builder: Scaffold a multi-level building shell, floor scopes (/f1, /f2...), subdivided room <Frame> grid, stitched entry portals, and <VerticalConnector> stairs with auto-projected <VerticalLanding> nodes.',
    inputSchema: {
      type: 'object',
      properties: {
        scope: { type: 'string', description: 'New building scope path (e.g. "/world/villa_01")' },
        title: { type: 'string', description: 'Optional human-readable place title (e.g. "Julie\'s House")' },
        type: { type: 'string', enum: ['home', 'multiplex'] },
        floors: { type: 'array', items: { type: 'number' }, description: 'Floor numbers (e.g. [1, 2])' },
        footprint: { type: 'array', items: { type: 'number' }, description: '[widthM, depthM] (e.g. [16, 12])' },
        rooms: {
          type: 'array',
          items: { type: 'string' },
          description: 'Room names to subdivide (e.g. ["lobby", "kitchen", "bath", "office"])',
        },
      },
      required: ['scope'],
    },
  },
  {
    name: 'spatial_prefab',
    description:
      'List built-in prefabs ("standard_hotel_suite", "bathroom_compact", "executive_office", "kitchen_galley"), stamp a <UsePrefab> with optional X/Y mirroring and overrides, or save a scope as a reusable prefab.',
    inputSchema: {
      type: 'object',
      properties: {
        action: { type: 'string', enum: ['list', 'stamp', 'save'] },
        scope: { type: 'string', description: 'Target scope path' },
        src: {
          type: 'string',
          description: 'Prefab template ID (e.g. "standard_hotel_suite", "bathroom_compact", "executive_office", "kitchen_galley")',
        },
        id: { type: 'string', description: 'Instance ID when stamping or new template ID when saving' },
        x: { type: 'number', description: 'X offset in meters' },
        y: { type: 'number', description: 'Y offset in meters' },
        mirror: { type: 'string', enum: ['NONE', 'X', 'Y', 'XY'] },
        overrides: { type: 'object', description: 'Optional per-element prop overrides' },
      },
      required: ['action'],
    },
  },
  {
    name: 'spatial_level',
    description:
      'Manage vertical floor levels inside a <Building> multiplex (list floors, add a new floor, or clone an existing floor while aligning vertical stair/elevator shafts).',
    inputSchema: {
      type: 'object',
      properties: {
        action: { type: 'string', enum: ['list', 'add', 'clone'] },
        buildingScope: { type: 'string', description: 'Building scope path (e.g. "/world/plaza_hotel")' },
        fromLevel: { type: 'number', description: 'Source floor level when cloning (e.g. 1)' },
        toLevel: { type: 'number', description: 'Target floor level to add or clone into (e.g. 3)' },
      },
      required: ['action'],
    },
  },
  {
    name: 'spatial_pathing',
    description:
      'Compute 2D/3D A* pathfinding within a scope or across stitched multi-level scopes/stairs (e.g. from="/world#spawn_main" to="/world/plaza_hotel/f2#bed_201") using PREFER_ROUTES, STRICT_ROUTE, or OFF_ROUTE_DIRECT. Optionally mounts the computed <Pathing> waypoints onto an Actor.',
    inputSchema: {
      type: 'object',
      properties: {
        from: { type: 'string', description: 'Start anchor or scope#elementId (e.g. "/world/plaza_hotel/f1#main_entry" or "chair_exec")' },
        to: { type: 'string', description: 'Destination anchor or scope#elementId (e.g. "/world/plaza_hotel/f2#bed_201" or "fridge_mini")' },
        mode: {
          type: 'string',
          enum: ['PREFER_ROUTES', 'STRICT_ROUTE', 'OFF_ROUTE_DIRECT'],
          description: 'PREFER_ROUTES (0.3x nav cost on sidewalks/hallways), STRICT_ROUTE (locked to Route), or OFF_ROUTE_DIRECT',
        },
        actorId: { type: 'string', description: 'Optional Actor ID to assign the computed waypoints to' },
        scope: { type: 'string', description: 'Default scope context' },
      },
      required: ['from', 'to'],
    },
  },
  {
    name: 'spatial_calc',
    description:
      'Calculate the exact Bill of Materials (BOM) for a scope: square meters of each floor fill material, linear meters of each wall stroke material, counts of each Sticker enum, and auto-generated ceiling light fixture counts.',
    inputSchema: {
      type: 'object',
      properties: {
        scope: { type: 'string', description: 'Target scope path (defaults to active scope)' },
      },
    },
  },
  {
    name: 'spatial_hydrate',
    description:
      'Run the deterministic 2D-to-3D Hydration Compiler on a scope (deduplicating shared walls, resolving stencil micro-elevations, generating ceiling light grids, synthesizing PCG Zone instances with Hero Exclusion Masks, solving IK & handshakes) and export to threejs_json (.hydrate.json), glTF 2.0 (.gltf), OpenUSD (.usda), or svg_blueprint (.svg).',
    inputSchema: {
      type: 'object',
      properties: {
        scope: { type: 'string', description: 'Target scope path' },
        format: {
          type: 'string',
          enum: ['threejs_json', 'gltf', 'usd', 'svg_blueprint'],
          description: 'Export format (default "threejs_json")',
        },
      },
    },
  },
  {
    name: 'spatial_preview_anim',
    description:
      'Render a 2x2 4-Beat Animation Contact Sheet PNG (t=0%, 33%, 66%, 100%) for inspecting <Timeline> and <Pathing> motion arcs visually.',
    inputSchema: {
      type: 'object',
      properties: {
        scope: { type: 'string', description: 'Target scope path' },
      },
    },
  },
  {
    name: 'spatial_variant',
    description:
      'Manage named <LayerVariant> furnishing/story overlays (e.g. "heist_setup", "aftermath", "empty_for_sale") over a scope\'s shared L3 architectural walls.',
    inputSchema: {
      type: 'object',
      properties: {
        action: { type: 'string', enum: ['list', 'save', 'switch'] },
        variantId: { type: 'string', description: 'Variant name to save or switch to' },
        scope: { type: 'string', description: 'Target scope path' },
      },
      required: ['action'],
    },
  },
  {
    name: 'spatial_close',
    description:
      'Validate that the current scope has 0 lint errors, mark it COMMITTED, pop the scope stack back up to the parent scope, and return the parent Perception Bundle.',
    inputSchema: { type: 'object', properties: {} },
  },
  {
    name: 'spatial_status',
    description:
      'Run the 5-Pass Spatial Linter + 4D Temporal Collision Linter and return the current Perception Bundle & Completion Ledger.',
    inputSchema: {
      type: 'object',
      properties: {
        activeLayer: { type: 'string', enum: ['L0', 'L1', 'L2', 'L3', 'L4', 'L5', 'L6'] },
        contextLayers: { type: 'array', items: { type: 'string' } },
      },
    },
  },
  {
    name: 'spatial_snapshot',
    description: 'Create an instant named revision checkpoint in the ring buffer.',
    inputSchema: {
      type: 'object',
      properties: {
        label: { type: 'string', description: 'Checkpoint label' },
      },
    },
  },
  {
    name: 'spatial_rollback',
    description: 'Roll back the workspace state to the latest or specified revision checkpoint.',
    inputSchema: {
      type: 'object',
      properties: {
        revisionId: { type: 'string', description: 'Optional revision ID (e.g. "rev_01"). Omit for latest snapshot.' },
      },
    },
  },
  {
    name: 'spatial_fit',
    description:
      'Bind a nested scope to its slot geometry. A child scope inherits the footprint of the slot Frame (scopeLink) it occupies in its closest parent; to="slot" (default) refits the scope content to that footprint, to="scope" resizes the slot around its center instead.',
    inputSchema: {
      type: 'object',
      properties: {
        scope: { type: 'string', description: 'Scope path to fit (defaults to the active scope)' },
        to: { type: 'string', enum: ['slot', 'scope'], description: 'Which side wins (default "slot")' },
      },
    },
  },
  {
    name: 'spatial_world',
    description:
      'Worlds (projects): "list" the worlds, "create" a new empty world by name (and work in it), or "use" an existing world by id. Every other tool works in the current world. One world per story: to turn a story slice into places, read spatial_guide topic=worlds first.',
    inputSchema: {
      type: 'object',
      properties: {
        action: { type: 'string', enum: ['list', 'create', 'use'] },
        name: { type: 'string', description: 'For create: the new world\'s name' },
        id: { type: 'string', description: 'For use: the world id from list' },
      },
      required: ['action'],
    },
  },
  {
    name: 'spatial_scene',
    description:
      'Scenes: recorded sequences (cast, beats, walks, poses, camera shots, temporary overrides) that play over the frozen world without changing it. action "list" | "apply" (jsx with one or more <Scene> blocks) | "show" | "rm".',
    inputSchema: {
      type: 'object',
      properties: {
        action: { type: 'string', enum: ['list', 'apply', 'show', 'rm'] },
        jsx: { type: 'string', description: 'For apply: <Scene id at duration>...</Scene>' },
        id: { type: 'string', description: 'For show and rm' },
      },
      required: ['action'],
    },
  },
  {
    name: 'spatial_lock',
    description: 'Lock or unlock a scope, Frame, or Sticker (Touch-to-Freeze protection).',
    inputSchema: {
      type: 'object',
      properties: {
        target: { type: 'string', description: 'Scope path or element ID to lock/unlock' },
        locked: { type: 'boolean', description: 'true to lock (default), false to unlock' },
      },
      required: ['target'],
    },
  },
  {
    name: 'spatial_queue',
    description:
      'Manage the Scope Prompts Check-In Queue (.spatial/queue.json) where users highlight 2D/3D regions and leave prompt notes for agents to fulfill.',
    inputSchema: {
      type: 'object',
      properties: {
        action: { type: 'string', enum: ['list', 'add', 'fulfill'] },
        id: { type: 'string', description: 'Prompt ID (e.g. "sp_01") to fulfill. Omit to fulfill all pending prompts.' },
        scope: { type: 'string', description: 'Target scope path when adding a prompt' },
        bounds: {
          type: 'object',
          properties: { x: { type: 'number' }, y: { type: 'number' }, w: { type: 'number' }, d: { type: 'number' } },
        },
        prompt: { type: 'string', description: 'Prompt instructions when adding to queue' },
      },
    },
  },
  {
    name: 'spatial_guide',
    description:
      'SpatialLang guides by topic. Read "start" first if you are new; read "worlds" before turning a story slice into places and "scenes" before making scenes, shots or video. Reference: jsx, stickers, materials, loop, tools; "all" is the full place-building manual.',
    inputSchema: {
      type: 'object',
      properties: {
        topic: {
          type: 'string',
          enum: [...GUIDE_TOPICS],
          description: 'Guide to retrieve (default "all")',
        },
      },
    },
  },
  {
    name: 'spatial_bundle_load',
    description:
      'Upload/import a portable WorldBundle JSON ({ version: 1, activeScopeId, scopeStack, scopes, scopePrompts, scenes, cameraRigs }) into an isolated stateless job workspace (or active runtime) for client-owned storage workflows.',
    inputSchema: {
      type: 'object',
      properties: {
        jobId: { type: 'string', description: 'Optional isolated job ID for concurrent multi-user sessions' },
        bundle: { type: 'object', description: 'Portable WorldBundle JSON uploaded from the client device/app' },
      },
      required: ['bundle'],
    },
  },
  {
    name: 'spatial_bundle_export',
    description:
      'Download/export the complete portable WorldBundle JSON ({ version: 1, activeScopeId, scopeStack, scopes, scopePrompts, scenes, cameraRigs }) so the calling client device or app can store the world state locally.',
    inputSchema: {
      type: 'object',
      properties: {
        jobId: { type: 'string', description: 'Optional isolated job ID to export' },
      },
    },
  },
  {
    name: 'spatial_job',
    description:
      'Manage concurrent isolated stateless job workspaces on the remote server. Actions: create (creates an isolated jobId, optionally seeded from bundle), list (lists active jobs), status (inspect job metadata), export (returns full WorldBundle JSON), rm (deletes job workspace).',
    inputSchema: {
      type: 'object',
      properties: {
        action: { type: 'string', enum: ['create', 'list', 'status', 'export', 'rm'] },
        jobId: { type: 'string', description: 'Job identifier (auto-generated on create if omitted)' },
        bundle: { type: 'object', description: 'Optional initial WorldBundle JSON when creating or updating a job' },
      },
      required: ['action'],
    },
  },
];

function appendBundleToResponse(res: any, bundle: WorldBundle, jobId?: string) {
  if (!res || !Array.isArray(res.content)) return res;
  res.content.push({
    type: 'text',
    text:
      `=== 5. PORTABLE WORLD BUNDLE${jobId ? ` (jobId: ${jobId})` : ''} ===\n` +
      JSON.stringify(bundle),
  });
  return res;
}

export function executeMcpToolCall(
  runtime: SpatialRuntime,
  name: string,
  args: Record<string, any> = {}
): any {
  // Handle multi-job & stateless upload-edit-download routing transparently across all tools
  if (name !== 'spatial_job' && name !== 'spatial_bundle_load' && name !== 'spatial_bundle_export') {
    if (args.jobId) {
      const job = globalJobManager.getOrCreateJob(String(args.jobId), args.bundle as Partial<WorldBundle> | undefined);
      const nextArgs = { ...args };
      delete nextArgs.jobId;
      delete nextArgs.bundle;
      delete nextArgs.returnBundle;
      const out = executeMcpToolCall(job.runtime, name, nextArgs);
      if (args.returnBundle || args.bundle) {
        if (out && typeof out.then === 'function') {
          return out.then((resolved: any) => appendBundleToResponse(resolved, exportWorldBundle(job.runtime), job.jobId));
        }
        return appendBundleToResponse(out, exportWorldBundle(job.runtime), job.jobId);
      }
      return out;
    }
    if (args.bundle && typeof args.bundle === 'object') {
      const tempJob = globalJobManager.createJob({ bundle: args.bundle as Partial<WorldBundle> });
      const nextArgs = { ...args };
      delete nextArgs.bundle;
      delete nextArgs.returnBundle;
      try {
        const out = executeMcpToolCall(tempJob.runtime, name, nextArgs);
        if (out && typeof out.then === 'function') {
          return out
            .then((resolved: any) => appendBundleToResponse(resolved, exportWorldBundle(tempJob.runtime)))
            .finally(() => globalJobManager.deleteJob(tempJob.jobId));
        }
        const finalOut = appendBundleToResponse(out, exportWorldBundle(tempJob.runtime));
        globalJobManager.deleteJob(tempJob.jobId);
        return finalOut;
      } catch (err) {
        globalJobManager.deleteJob(tempJob.jobId);
        throw err;
      }
    }
  }

  const activeLayer = args.activeLayer as LayerId | undefined;
  const contextLayers = args.contextLayers as LayerId[] | undefined;

  switch (name) {
    case 'spatial_scope':
    case 'spatial_open': {
      const bundle = runtime.openScope(args.scope || args.target || runtime.activeScopeId, {
        activeLayer,
        contextLayers,
      });
      return formatMcpToolResponse(bundle);
    }

    case 'spatial_next': {
      return formatMcpToolResponse(runtime.nextScope());
    }

    case 'spatial_apply': {
      const bundle = runtime.applyJSX(String(args.jsx || ''), {
        scopeId: args.scope ? String(args.scope) : undefined,
        mode: args.mode || 'merge',
        activeLayer,
        contextLayers,
      });
      return formatMcpToolResponse(bundle);
    }

    case 'spatial_batch': {
      const res = runtime.batchApplyJSX(String(args.jsx || ''));
      return formatMcpToolResponse(
        res.bundle,
        `[SPX BATCH OK] Updated scopes: ${res.updatedScopes.join(', ')}`
      );
    }

    case 'spatial_stamp': {
      const bundle = runtime.stampSticker({
        scopeId: args.scope,
        id: args.id,
        type: String(args.type || 'FURN_DESK'),
        x: Number(args.x ?? 2),
        y: Number(args.y ?? 2),
        facing: args.facing || 'S',
        dockedTo: args.dockedTo,
        poseBase: args.poseBase,
      });
      return formatMcpToolResponse(bundle);
    }

    case 'spatial_rm': {
      const ids = Array.isArray(args.ids) ? args.ids.map(String) : [String(args.ids)];
      return formatMcpToolResponse(runtime.removeNodes(ids, args.scope));
    }

    case 'spatial_edge': {
      return formatMcpToolResponse(
        runtime.setWorldEdge({
          scopeId: args.scope || '/world',
          from: String(args.from),
          to: String(args.to),
          access: args.access || 'ACCESSIBLE',
          barrier: args.barrier,
          corridor: args.corridor,
        })
      );
    }

    case 'spatial_autofill': {
      const res = runtime.autofillWorldEdges(args.scope || '/world');
      return formatMcpToolResponse(
        res.bundle,
        `[SPX AUTOFILL] Synthesized ${res.synthesizedEdges} WorldEdge border transition(s).`
      );
    }

    case 'spatial_scaffold': {
      return formatMcpToolResponse(
        runtime.scaffoldBuilding({
          scopePath: String(args.scope || '/world/new_building'),
          title: args.title ? String(args.title) : args.name ? String(args.name) : args.label ? String(args.label) : undefined,
          type: args.type || 'multiplex',
          floors: Array.isArray(args.floors) ? args.floors : [1, 2],
          footprint: Array.isArray(args.footprint) ? (args.footprint as [number, number]) : [16, 12],
          rooms: Array.isArray(args.rooms) ? args.rooms : ['lobby', 'kitchen', 'office'],
        })
      );
    }

    case 'spatial_prefab': {
      const res = runtime.managePrefab({
        action: args.action || 'list',
        scopeId: args.scope,
        src: args.src,
        id: args.id,
        x: args.x,
        y: args.y,
        mirror: args.mirror,
        overrides: args.overrides,
      });
      if (args.action === 'list' || !res.bundle) {
        return {
          content: [{ type: 'text', text: JSON.stringify(res.prefabs, null, 2) }],
        };
      }
      return formatMcpToolResponse(res.bundle);
    }

    case 'spatial_level': {
      const res = runtime.manageLevels({
        buildingScopeId: args.buildingScope,
        action: args.action || 'list',
        fromLevel: args.fromLevel,
        toLevel: args.toLevel,
      });
      return formatMcpToolResponse(
        res.bundle,
        `[SPX LEVEL] Building Floors: [${res.levels.join(', ')}]${
          res.createdScopeId ? ` | Created: ${res.createdScopeId}` : ''
        }`
      );
    }

    case 'spatial_pathing': {
      const res = runtime.computePathing({
        from: String(args.from),
        to: String(args.to),
        mode: args.mode || 'PREFER_ROUTES',
        actorId: args.actorId,
        scopeId: args.scope,
      });
      return formatMcpToolResponse(
        res.bundle,
        `=== A* MULTI-SCOPE PATHING RESULT ===\n${JSON.stringify(res.pathResult, null, 2)}`
      );
    }

    case 'spatial_calc': {
      const bom = runtime.calculateBOM(args.scope);
      return {
        content: [
          {
            type: 'text',
            text: `=== BILL OF MATERIALS (BOM) FOR ${bom.scopeId} ===\n${JSON.stringify(bom, null, 2)}`,
          },
        ],
      };
    }

    case 'spatial_hydrate': {
      const res = runtime.hydrateScopeTo3D({
        scopeId: args.scope || runtime.activeScopeId,
        format: args.format || 'threejs_json',
      });
      const bundle = runtime.getPerceptionBundle({
        scopeId: args.scope || runtime.activeScopeId,
        verbosity: 'full',
      });
      return formatMcpToolResponse(
        bundle,
        `=== 3D HYDRATION COMPILER EXPORT (${res.format.toUpperCase()}) ===\nSaved -> ${
          res.exportPath
        }\nDeduplicated Walls: ${res.hydrationPackage.deduplicatedWalls.length} | Floor/Ceiling Slabs: ${
          res.hydrationPackage.floorsAndCeilings.length
        } | 3D Meshes (Stickers + PCG): ${res.hydrationPackage.meshes.length} | Actor IK Rigs: ${
          res.hydrationPackage.actors.length
        }`
      );
    }

    case 'spatial_shots':
    case 'spatial_camera_shots':
    case 'spatial_render': {
      const target =
        name === 'spatial_render'
          ? String(args.target || 'rigs')
          : `subject:${(Array.isArray(args.targets) ? args.targets : [args.targets]).filter(Boolean).join(',')}`;
      if (target === 'subject:') throw new Error('spatial_camera_shots needs targets: the actor or prop ids to render.');
      return renderHeadless({
        worldDir: runtime.projectDir,
        target,
        scope: args.scope,
        scene: args.scene,
        t: args.t,
        views: args.views,
        between: args.between,
        width: args.width,
        height: args.height,
      }).then((res) => formatRenderResult(res));
    }

    case 'spatial_preview': {
      const id = String(args.scene || '');
      const jsx = runtime.scenes[id];
      if (!jsx) throw new Error(`No scene "${id}". Scenes: ${Object.keys(runtime.scenes).join(', ') || 'none'}`);
      return renderHeadless({ worldDir: runtime.projectDir, target: 'video', scope: (jsx.match(/<Scene\b[^>]*\bat="([^"]+)"/) || [])[1], scene: id, fps: 4, width: 960, height: 540 }).then((res) => {
        const dir = res.folders[0].dir;
        const check = checkShots(dir);
        const lines = check.cuts.map((c) => `cut ${c.n} ${c.t.toFixed(1)} s ${c.label}: ${c.subjects.map((s) => `${s.spec} ${Math.round(s.onScreen * 100)} %`).join(', ') || 'no subjects named'}`);
        return {
          content: [
            { type: 'image' as const, mimeType: 'image/png', data: fs.readFileSync(`${dir}/contact_sheet.png`).toString('base64') },
            { type: 'text' as const, text: [`[SPX PREVIEW] ${id}: ${check.warnings.length} shot warnings`, ...lines, ...check.warnings.map((w) => `WARN ${w}`)].join('\n') },
          ],
        };
      });
    }

    case 'spatial_storyboard': {
      const id = String(args.scene || '');
      if (!runtime.scenes[id]) throw new Error(`No scene "${id}". Scenes: ${Object.keys(runtime.scenes).join(', ') || 'none'}`);
      const r = buildStoryboard(runtime.projectDir, id, runtime.scenes[id]);
      return {
        content: [
          { type: 'image' as const, mimeType: 'image/png', data: fs.readFileSync(r.sheet).toString('base64') },
          { type: 'text' as const, text: [`[SPX STORYBOARD] ${id}: ${r.panels.length} panels -> ${r.dir}`, ...r.panels.map((p) => `${p.n}. ${p.prompt}`)].join('\n') },
        ],
      };
    }

    case 'spatial_scene_snapshots': {
      const scene = String(args.scene || '');
      const jsx = runtime.scenes[scene];
      if (!jsx) throw new Error(`No scene "${scene}". Scenes: ${Object.keys(runtime.scenes).join(', ') || 'none'}`);
      return renderHeadless({
        worldDir: runtime.projectDir,
        target: 'video',
        scope: (jsx.match(/<Scene\b[^>]*\bat="([^"]+)"/) || [])[1],
        scene,
        times: sceneBeatMoments(scene, jsx),
        width: args.width ?? SNAPSHOT_WIDTH,
        height: args.height ?? SNAPSHOT_HEIGHT,
      }).then((res) => {
        const check = checkShots(res.folders[0].dir);
        const r = buildStoryboard(runtime.projectDir, scene, jsx);
        return {
          content: [
            { type: 'image' as const, mimeType: 'image/png', data: fs.readFileSync(r.sheet).toString('base64') },
            {
              type: 'text' as const,
              text: [
                `[SPX SNAPSHOTS] ${scene}: ${r.panels.length} panels -> ${r.dir}`,
                `[SPX ${check.warnings.length ? 'FIX' : 'OK'}] ${check.warnings.length} shot warnings`,
                ...check.warnings.map((w) => `WARN ${w}`),
                ...r.panels.map((p) => `${p.n}. ${p.prompt}`),
              ].join('\n'),
            },
          ],
        };
      });
    }

    case 'spatial_animation': {
      const root = process.env.SPX_PROJECT_DIR ?? process.cwd();
      const text = (t: string) => ({ content: [{ type: 'text' as const, text: t }] });
      if (args.action === 'list') return text(`[SPX ANIMATIONS]\n${formatAnimationIndex(loadAnimationIndex(root))}`);
      if (args.action === 'search') {
        return searchLibrary(args.query, args.category).then((hits) =>
          text(hits.map((a) => `${a.action_id}\t${a.name}\t${a.category}${a.sub_category ? ` / ${a.sub_category}` : ''}`).join('\n') || 'No matching actions.')
        );
      }
      const reqs: ClipRequest[] =
        args.action === 'batch'
          ? args.clips ?? []
          : [{ id: args.id, actionId: args.actionId, prompt: args.prompt, duration: args.duration, loop: Boolean(args.loop), label: args.label }];
      return generateClips(root, reqs).then(({ done, failed }) =>
        text([...done.map((c) => `[SPX OK] ${c.id} -> public/${c.file} (${c.loop ? 'loop' : 'once'})`), ...failed.map((f) => `[SPX ERROR] ${f.id}: ${f.error}`)].join('\n'))
      );
    }

    case 'spatial_scene_video': {
      const scene = String(args.scene || '');
      const jsx = runtime.scenes[scene];
      if (!jsx) throw new Error(`No scene "${scene}". Scenes: ${Object.keys(runtime.scenes).join(', ') || 'none'}`);
      return renderHeadless({
        worldDir: runtime.projectDir,
        target: 'video',
        scope: args.scope ?? (jsx.match(/<Scene\b[^>]*\bat="([^"]+)"/) || [])[1],
        scene,
        fps: args.fps,
        width: args.width,
        height: args.height,
      }).then((res) => {
        const out = formatRenderResult(res);
        const videos = res.folders.map((f) => f.video).filter(Boolean).join('\n');
        out.content.push({ type: 'text', text: `[SPX VIDEO] ${videos}` });
        // The finished cut gets the same check as a preview: subjects on screen, no jumps
        const check = checkShots(res.folders[0].dir);
        out.content.push({ type: 'text', text: [`[SPX ${check.warnings.length ? 'FIX' : 'OK'}] ${check.warnings.length} shot warnings`, ...check.warnings.map((w) => `WARN ${w}`)].join('\n') });
        return out;
      });
    }

    case 'spatial_camera_rig': {
      const rigs = applyRigAction(loadRigs(runtime.projectDir), {
        action: String(args.action || 'list'),
        id: args.id,
        type: args.type,
        scope: args.scope || runtime.activeScopeId,
        scene: args.scene,
        label: args.label,
        aim: args.aim,
        followDistance: args.followDistance,
        followHeight: args.followHeight,
        followSide: args.followSide,
        damping: args.damping,
        orbitRadius: args.orbitRadius,
        orbitSpeed: args.orbitSpeed,
        orbitElevation: args.orbitElevation,
        key: args.key ? { fov: 37.8, ...args.key } : undefined,
        at: args.at,
      });
      if (args.action && args.action !== 'list') saveRigs(runtime.projectDir, rigs);
      return { content: [{ type: 'text', text: `[SPX CAMERA RIGS] ${loadRigs(runtime.projectDir).length} rig(s) in .spatial/cameras.json\n${formatRigs(rigs)}` }] };
    }

    case 'spatial_preview_anim': {
      const res = runtime.previewAnimationContactSheet(args.scope);
      return {
        content: [
          {
            type: 'image',
            mimeType: 'image/png',
            data: res.pngBase64,
          },
          {
            type: 'text',
            text: `[SPX ANIM PREVIEW] 2x2 4-Beat Contact Sheet (t=0%, 33%, 66%, 100%) saved -> ${res.contactSheetPath}`,
          },
        ],
      };
    }

    case 'spatial_variant': {
      const res = runtime.manageVariant({
        scopeId: args.scope,
        action: args.action || 'list',
        variantId: args.variantId,
      });
      return formatMcpToolResponse(
        res.bundle,
        `[SPX VARIANT] Active: ${res.activeVariant || 'default'} | Available: [${res.availableVariants.join(', ')}]`
      );
    }

    case 'spatial_close': {
      return formatMcpToolResponse(runtime.closeScope());
    }

    case 'spatial_status': {
      return formatMcpToolResponse(
        runtime.getPerceptionBundle({ activeLayer, contextLayers })
      );
    }

    case 'spatial_snapshot': {
      const snap = runtime.createSnapshot(args.label || 'mcp_checkpoint');
      return {
        content: [{ type: 'text', text: JSON.stringify(snap, null, 2) }],
      };
    }

    case 'spatial_rollback': {
      return formatMcpToolResponse(runtime.rollbackSnapshot(args.revisionId));
    }

    case 'spatial_fit': {
      return formatMcpToolResponse(
        runtime.fitScope(args.scope ? String(args.scope) : undefined, { to: args.to === 'scope' ? 'scope' : 'slot' })
      );
    }

    case 'spatial_scene': {
      const action = String(args.action || 'list');
      let text: string;
      if (action === 'apply') text = `Saved scene(s): ${runtime.saveScenes(String(args.jsx || '')).join(', ')}`;
      else if (action === 'show') text = runtime.scenes[String(args.id)] ?? `No scene "${args.id}".`;
      else if (action === 'rm') text = runtime.removeScene(String(args.id)) ? `Removed scene ${args.id}` : `No scene "${args.id}".`;
      else text = JSON.stringify(Object.keys(runtime.scenes));
      return { content: [{ type: 'text', text }] };
    }

    case 'spatial_lock': {
      return formatMcpToolResponse(
        runtime.setLock(String(args.target), args.locked !== false)
      );
    }

    case 'spatial_queue': {
      const action = args.action || 'list';
      if (action === 'add') {
        runtime.addScopePrompt({
          scopeId: args.scope || runtime.activeScopeId,
          bounds: args.bounds || { x: 2, y: 2, w: 4, d: 3 },
          prompt: String(args.prompt || 'Furnish region'),
        });
      } else if (action === 'fulfill' || action === 'resolve') {
        if (args.id) {
          return formatMcpToolResponse(runtime.fulfillScopePrompt(String(args.id)).bundle);
        }
        return formatMcpToolResponse(runtime.fulfillAllPendingPrompts().bundle);
      }
      return {
        content: [
          {
            type: 'text',
            text: `=== SCOPE PROMPTS CHECK-IN QUEUE (${runtime.scopePrompts.length} items) ===\n${JSON.stringify(
              runtime.scopePrompts,
              null,
              2
            )}`,
          },
        ],
      };
    }

    case 'spatial_guide': {
      return {
        content: [
          {
            type: 'text',
            text: runtime.getGuide(args.topic || 'all'),
          },
        ],
      };
    }

    case 'spatial_bundle_load': {
      const bundleInput = (args.bundle || {}) as Partial<WorldBundle>;
      if (args.jobId) {
        const job = globalJobManager.getOrCreateJob(String(args.jobId), bundleInput);
        return formatMcpToolResponse(
          job.runtime.getPerceptionBundle({ verbosity: 'full' }),
          `[SPX BUNDLE LOADED] Imported world bundle into isolated job "${job.jobId}".`
        );
      }
      importWorldBundle(runtime, bundleInput);
      return formatMcpToolResponse(
        runtime.getPerceptionBundle({ verbosity: 'full' }),
        `[SPX BUNDLE LOADED] Imported world bundle into active workspace (${Object.keys(runtime.scopes).length} scope(s)).`
      );
    }

    case 'spatial_bundle_export': {
      const targetRuntime = args.jobId
        ? globalJobManager.getOrCreateJob(String(args.jobId)).runtime
        : runtime;
      const exported = exportWorldBundle(targetRuntime);
      return {
        content: [
          {
            type: 'text',
            text: JSON.stringify(exported),
          },
        ],
      };
    }

    case 'spatial_job': {
      const action = String(args.action || 'list');
      if (action === 'create') {
        const rec = globalJobManager.createJob({
          jobId: args.jobId ? String(args.jobId) : undefined,
          bundle: args.bundle as Partial<WorldBundle> | undefined,
        });
        return {
          content: [
            {
              type: 'text',
              text: JSON.stringify(
                {
                  ok: true,
                  jobId: rec.jobId,
                  activeScopeId: rec.runtime.activeScopeId,
                  scopeCount: Object.keys(rec.runtime.scopes).length,
                  expiresAt: new Date(rec.expiresAt).toISOString(),
                },
                null,
                2
              ),
            },
          ],
        };
      }
      if (action === 'export') {
        if (!args.jobId) throw new Error('spatial_job action="export" requires jobId.');
        return {
          content: [
            {
              type: 'text',
              text: JSON.stringify(globalJobManager.exportJob(String(args.jobId))),
            },
          ],
        };
      }
      if (action === 'status') {
        if (!args.jobId) throw new Error('spatial_job action="status" requires jobId.');
        const job = globalJobManager.getJob(String(args.jobId));
        if (!job) throw new Error(`Job "${args.jobId}" not found or expired.`);
        return {
          content: [
            {
              type: 'text',
              text: JSON.stringify(
                {
                  ok: true,
                  jobId: job.jobId,
                  activeScopeId: job.runtime.activeScopeId,
                  scopeCount: Object.keys(job.runtime.scopes).length,
                  sceneCount: Object.keys(job.runtime.scenes).length,
                  expiresAt: new Date(job.expiresAt).toISOString(),
                },
                null,
                2
              ),
            },
          ],
        };
      }
      if (action === 'rm') {
        if (!args.jobId) throw new Error('spatial_job action="rm" requires jobId.');
        const deleted = globalJobManager.deleteJob(String(args.jobId));
        return {
          content: [
            {
              type: 'text',
              text: JSON.stringify({ ok: true, jobId: String(args.jobId), deleted }, null, 2),
            },
          ],
        };
      }
      return {
        content: [
          {
            type: 'text',
            text: JSON.stringify({ jobs: globalJobManager.listJobs() }, null, 2),
          },
        ],
      };
    }

    default:
      throw new Error(`Unknown MCP tool: ${name}`);
  }
}

export function buildMcpResourcesList(runtime: SpatialRuntime) {
  const scopeResources = Object.keys(runtime.scopes).map((sid) => ({
    uri: `spatial://scope${sid}`,
    name: `Scope JSX & Manifest: ${sid}`,
    mimeType: 'text/plain',
    description: `Live Spatial JSX state for scope ${sid}`,
  }));

  return {
    resources: [
      {
        uri: 'spatial://guide/master-manual',
        name: 'SpatialLang Declarative Agent Operating Manual',
        mimeType: 'text/markdown',
        description: 'Complete guide to Spatial JSX grammar, L0-L6 layers, sockets, IK poses, and the Call-Stack Work-Queue loop.',
      },
      {
        uri: 'spatial://registry/stickers',
        name: 'Sticker Enum & Affordance Socket Registry',
        mimeType: 'application/json',
        description: 'All built-in Sticker enums with 2D footprints, scale3d, shape3d, physics modes, clearance halos, and sockets.',
      },
      {
        uri: 'spatial://registry/materials-and-zones',
        name: 'Floor/Wall Materials, Biomes & 1px PCG Zones Registry',
        mimeType: 'application/json',
        description: 'All valid fill materials, wall strokes, base biomes, and 1-pixel PCG zoneType enums.',
      },
      {
        uri: 'spatial://registry/prefabs',
        name: 'Reusable <UsePrefab> Templates Registry',
        mimeType: 'application/json',
        description: 'Pre-built room and suite templates ready to stamp with <UsePrefab>.',
      },
      {
        uri: 'spatial://state/ledger',
        name: 'Workspace Completion Ledger & Scope Prompts Queue',
        mimeType: 'application/json',
        description: 'Current active scope, breadcrumb stack, lint status, and pending user Scope Prompts queue.',
      },
      {
        uri: 'spatial://state/bundle',
        name: 'Portable WorldBundle JSON (Upload/Edit/Download)',
        mimeType: 'application/json',
        description: 'Full portable WorldBundle JSON containing scopes, scenes, cameraRigs, and scopePrompts.',
      },
      ...scopeResources,
    ],
  };
}

export function readMcpResource(runtime: SpatialRuntime, uri: string) {
  if (uri === 'spatial://guide/master-manual') {
    return {
      contents: [{ uri, mimeType: 'text/markdown', text: getAgentMasterGuide('all') }],
    };
  }
  if (uri === 'spatial://registry/stickers') {
    return {
      contents: [{ uri, mimeType: 'application/json', text: JSON.stringify(STICKER_REGISTRY, null, 2) }],
    };
  }
  if (uri === 'spatial://registry/materials-and-zones') {
    return {
      contents: [
        {
          uri,
          mimeType: 'application/json',
          text: JSON.stringify({ MATERIAL_REGISTRY, ZONE_REGISTRY, BIOME_REGISTRY }, null, 2),
        },
      ],
    };
  }
  if (uri === 'spatial://registry/prefabs') {
    return {
      contents: [{ uri, mimeType: 'application/json', text: JSON.stringify(PREFAB_REGISTRY, null, 2) }],
    };
  }
  if (uri === 'spatial://state/ledger') {
    const bundle = runtime.getPerceptionBundle({ includePng: false });
    return {
      contents: [
        {
          uri,
          mimeType: 'application/json',
          text: JSON.stringify(bundle.manifest.completion_ledger, null, 2),
        },
      ],
    };
  }
  if (uri === 'spatial://state/bundle') {
    return {
      contents: [
        {
          uri,
          mimeType: 'application/json',
          text: JSON.stringify(exportWorldBundle(runtime), null, 2),
        },
      ],
    };
  }
  if (uri.startsWith('spatial://scope/')) {
    const scopeId = uri.replace('spatial://scope', '');
    const sc = runtime.scopes[scopeId];
    if (!sc) throw new Error(`Scope not found: ${scopeId}`);
    return {
      contents: [{ uri, mimeType: 'text/plain', text: serializeScopeToJSX(sc) }],
    };
  }
  throw new Error(`Unknown resource URI: ${uri}`);
}

export function listMcpPrompts() {
  return {
    prompts: [
      {
        name: 'spatial_agent_quickstart',
        description: 'Onboard an AI agent: what SpatialLang does, the story → world → scenes pipeline, and the rules.',
      },
      {
        name: 'spatial_story_to_scenes',
        description: 'Turn a slice of a story into places in its world, then into checked scenes and video.',
        arguments: [
          { name: 'slice', description: 'The story text to stage', required: true },
          { name: 'story', description: "The story's name (its world); omit to pick or create one", required: false },
        ],
      },
      {
        name: 'spatial_fulfill_queue',
        description: "Check the user's highlighted Scope Prompts queue (.spatial/queue.json) and fulfill all pending requests cleanly.",
      },
      {
        name: 'spatial_build_multiplex',
        description: 'Step-by-step instructions to scaffold and furnish a multi-floor building with connected stairs and portals.',
        arguments: [
          { name: 'buildingPath', description: 'Target building scope path (e.g. /world/grand_hotel)', required: true },
        ],
      },
      {
        name: 'spatial_choreograph_animation',
        description: 'Guide for authoring <Timeline>, <Pathing>, multi-effector <Pose>, and <CameraTrack> animations on Layer L5.',
      },
    ],
  };
}

export function getMcpPrompt(name: string, promptArgs?: Record<string, any>) {
  if (name === 'spatial_agent_quickstart') {
    return {
      description: 'SpatialLang Agent Quickstart Manual',
      messages: [
        {
          role: 'user',
          content: {
            type: 'text',
            text: getAgentMasterGuide('start'),
          },
        },
      ],
    };
  }
  if (name === 'spatial_story_to_scenes') {
    const slice = String(promptArgs?.slice ?? '').trim();
    if (!slice) throw new Error('spatial_story_to_scenes needs the story text as "slice".');
    const story = String(promptArgs?.story ?? '').trim();
    const world = story
      ? `The story is "${story}": use its world (spatial_world action=list, then use), or create it if it does not exist yet.`
      : "Pick the story's world with spatial_world action=list, or create one named after the story.";
    return {
      description: 'Stage a story slice: places, then scenes, then video',
      messages: [
        {
          role: 'user',
          content: {
            type: 'text',
            text: [
              'Stage this story slice in SpatialLang. Follow the two guides below in order: build or reuse the places the slice needs, then write its scenes, preview each until [SPX OK], and render the videos. Report the scene ids, the video folders and any shot warnings left.',
              world,
              `## The slice\n\n${slice}`,
              getAgentMasterGuide('worlds'),
              getAgentMasterGuide('scenes'),
            ].join('\n\n'),
          },
        },
      ],
    };
  }
  if (name === 'spatial_fulfill_queue') {
    return {
      description: 'Fulfill Pending User Scope Prompts',
      messages: [
        {
          role: 'user',
          content: {
            type: 'text',
            text: `Inspect the pending Scope Prompts in the queue and fulfill them:\n1. Call \`spatial_queue\` with \`action="list"\` (or \`spatial_next\`) to see the highlighted regions \`(x, y, w, d)\` and user notes.\n2. Open each target scope with \`spatial_open\`, apply the requested \`<Frame>\`, \`<Zone>\`, \`<Sticker>\`, or \`<Actor>\` inside the highlighted bounds using \`spatial_apply\`, or call \`spatial_queue\` with \`action="fulfill"\`.\n3. Verify 0 lint errors and close the scope with \`spatial_close\`.`,
          },
        },
      ],
    };
  }
  if (name === 'spatial_build_multiplex') {
    const bPath = promptArgs?.buildingPath || '/world/new_multiplex';
    return {
      description: `Build and furnish multiplex at ${bPath}`,
      messages: [
        {
          role: 'user',
          content: {
            type: 'text',
            text: `Build a complete multi-level building at "${bPath}":\n1. Call \`spatial_scaffold\` with \`scope="${bPath}"\`, \`floors=[1, 2]\`, \`footprint=[18, 14]\`, \`rooms=["lobby", "kitchen", "office"]\`.\n2. Furnish Floor 1 (\`${bPath}/f1\`) using \`spatial_apply\` or \`spatial_prefab\`. Notice the \`<VerticalConnector>\` staircase automatically projects a locked \`<VerticalLanding>\` onto Floor 2.\n3. Fix any lint warnings/errors until \`can_close: true\`, then call \`spatial_close\` and furnish Floor 2 (\`${bPath}/f2\`).`,
          },
        },
      ],
    };
  }
  return {
    description: 'Choreograph Animation on Layer L5',
    messages: [
      {
        role: 'user',
        content: {
          type: 'text',
          text: getAgentMasterGuide('jsx'),
        },
      },
    ],
  };
}

function safeResolveWorldDir(projectDir: string, worldId?: string): string {
  try {
    return resolveWorldDir(projectDir, worldId);
  } catch {
    return projectDir;
  }
}

/** Per-session activeScopeId and scopeStack so concurrent agents sharing a world never overwrite each other's active scope pointer */
const sessionScopeMap = new Map<string, { activeScopeId: string; scopeStack: string[] }>();
/** Maps an MCP session/job ID to a shared named world ID when the agent explicitly calls spatial_world(create/use) with a named world */
const sessionWorldMap = new Map<string, string>();

function runWithSessionScope<T>(sessionKey: string | undefined, rt: SpatialRuntime, fn: () => T): T {
  if (sessionKey) {
    const saved = sessionScopeMap.get(sessionKey);
    if (saved && rt.scopes[saved.activeScopeId]) {
      rt.activeScopeId = saved.activeScopeId;
      rt.scopeStack = saved.scopeStack.filter((s) => Boolean(rt.scopes[s]));
      if (rt.scopeStack.length === 0) rt.scopeStack = [rt.activeScopeId];
    }
  }
  const out = fn();
  const remember = () => {
    if (sessionKey) {
      sessionScopeMap.set(sessionKey, {
        activeScopeId: rt.activeScopeId,
        scopeStack: [...rt.scopeStack],
      });
    }
  };
  if (out && typeof (out as any).then === 'function') {
    return (out as any).then((resolved: any) => {
      remember();
      return resolved;
    });
  }
  remember();
  return out;
}

export function createMcpServer(
  projectDir: string = process.env.SPX_PROJECT_DIR || process.cwd(),
  defaultJobId?: string
): Server {
  let runtime = defaultJobId
    ? globalJobManager.getOrCreateJob(defaultJobId).runtime
    : new SpatialRuntime(safeResolveWorldDir(projectDir));

  const server = new Server(
    { name: 'spatiallang-mcp', version: '0.2.0' },
    {
      capabilities: {
        tools: {},
        resources: {},
        prompts: {},
      },
      instructions: getAgentMasterGuide('start'),
    }
  );

  server.setRequestHandler(ListToolsRequestSchema, async () => ({
    tools: MCP_TOOLS_CATALOG,
  }));

  server.setRequestHandler(CallToolRequestSchema, async (req) => {
    const args = { ...((req.params.arguments as Record<string, any>) || {}) };
    if (defaultJobId && !args.jobId) {
      args.jobId = defaultJobId;
    }
    if (req.params.name === 'spatial_world') {
      const activeJobId = args.jobId || defaultJobId;
      if (activeJobId) {
        const job = globalJobManager.getOrCreateJob(String(activeJobId));
        const action = String(args.action || 'list');
        if (action === 'create') {
          job.runtime.resetWorkspace();
          runtime = job.runtime;
          return {
            content: [
              {
                type: 'text',
                text: `Created clean isolated world in job "${job.jobId}" (${job.dir}); now working in it.`,
              },
            ],
          };
        }
        return {
          content: [
            {
              type: 'text',
              text: JSON.stringify(
                [
                  {
                    id: job.jobId,
                    title: `Isolated Job Workspace (${job.jobId})`,
                    places: Object.keys(job.runtime.scopes).length,
                    scenes: Object.keys(job.runtime.scenes).length,
                    current: true,
                  },
                ],
                null,
                2
              ),
            },
          ],
        };
      }
      const action = String(args.action || 'list');
      let text: string;
      if (action === 'create') {
        const w = createWorld(projectDir, String(args.name || ''));
        runtime = new SpatialRuntime(resolveWorldDir(projectDir, w.id));
        text = `Created world ${w.id} (${w.dir}); now working in it.`;
      } else if (action === 'use') {
        const w = useWorld(projectDir, String(args.id || ''));
        runtime = new SpatialRuntime(resolveWorldDir(projectDir, w.id));
        text = `Now working in world ${w.id} (${w.dir}).`;
      } else {
        text = JSON.stringify(
          listWorlds(projectDir).map(({ id, title, places, scenes, current }) => ({ id, title, places, scenes, current })),
          null,
          2
        );
      }
      return { content: [{ type: 'text', text }] };
    }
    return executeMcpToolCall(runtime, req.params.name, args);
  });

  server.setRequestHandler(ListResourcesRequestSchema, async () => buildMcpResourcesList(runtime));
  server.setRequestHandler(ReadResourceRequestSchema, async (req) => readMcpResource(runtime, req.params.uri));
  server.setRequestHandler(ListPromptsRequestSchema, async () => listMcpPrompts());
  server.setRequestHandler(GetPromptRequestSchema, async (req) =>
    getMcpPrompt(req.params.name, req.params.arguments as Record<string, any> | undefined)
  );

  return server;
}

/**
 * Stateless JSON-RPC 2.0 handler for HTTP Streamable-MCP (`POST /mcp`) with no OAuth required.
 * Supports single or batch JSON-RPC messages and optional `?job=<jobId>` or `X-Spatial-Job` isolation.
 */
export async function handleMcpJsonRpc(
  payload: any,
  options: { projectDir?: string; jobId?: string; sessionId?: string } = {}
): Promise<any> {
  if (Array.isArray(payload)) {
    const results = await Promise.all(payload.map((item) => handleMcpJsonRpc(item, options)));
    return results.filter((r) => r !== null);
  }
  const projectDir = options.projectDir || process.env.SPX_PROJECT_DIR || process.cwd();
  const sessionKey = options.sessionId || options.jobId;
  const boundWorldId = sessionKey ? sessionWorldMap.get(sessionKey) : undefined;
  const getRuntime = () => {
    if (boundWorldId) {
      return new SpatialRuntime(safeResolveWorldDir(projectDir, boundWorldId));
    }
    if (options.jobId) {
      return globalJobManager.getOrCreateJob(options.jobId).runtime;
    }
    return new SpatialRuntime(safeResolveWorldDir(projectDir));
  };

  const id = payload?.id ?? null;
  const method = String(payload?.method || '');
  const params = payload?.params || {};

  // JSON-RPC notifications (no id)
  if (payload?.id === undefined && method.startsWith('notifications/')) {
    return null;
  }

  try {
    let result: any;
    switch (method) {
      case 'initialize':
        result = {
          protocolVersion: params.protocolVersion || '2024-11-05',
          capabilities: {
            tools: {},
            resources: {},
            prompts: {},
          },
          serverInfo: {
            name: 'spatiallang-mcp',
            version: '0.2.0',
          },
          instructions: getAgentMasterGuide('start'),
        };
        break;
      case 'ping':
        result = {};
        break;
      case 'tools/list':
        result = { tools: MCP_TOOLS_CATALOG };
        break;
      case 'tools/call': {
        const toolName = String(params.name || '');
        const toolArgs = { ...(params.arguments || {}) };
        if (options.jobId && !boundWorldId && !toolArgs.jobId) {
          toolArgs.jobId = options.jobId;
        }
        if (toolName === 'spatial_world') {
          const activeJobId = toolArgs.jobId || options.jobId;
          const action = String(toolArgs.action || 'list');
          if (action === 'create' && toolArgs.name) {
            const w = createWorld(projectDir, String(toolArgs.name));
            if (sessionKey) {
              sessionWorldMap.set(sessionKey, w.id);
              sessionScopeMap.set(sessionKey, { activeScopeId: '/world', scopeStack: ['/world'] });
            }
            result = {
              content: [{ type: 'text', text: `Created world ${w.id} (${w.dir}); now working in it.` }],
            };
          } else if (action === 'use' && toolArgs.id) {
            const w = useWorld(projectDir, String(toolArgs.id));
            if (sessionKey) {
              sessionWorldMap.set(sessionKey, w.id);
              sessionScopeMap.set(sessionKey, { activeScopeId: '/world', scopeStack: ['/world'] });
            }
            result = {
              content: [{ type: 'text', text: `Now working in world ${w.id} (${w.dir}).` }],
            };
          } else if (activeJobId && !boundWorldId) {
            const job = globalJobManager.getOrCreateJob(String(activeJobId));
            if (action === 'create') {
              job.runtime.resetWorkspace();
              if (sessionKey) {
                sessionScopeMap.set(sessionKey, { activeScopeId: '/world', scopeStack: ['/world'] });
              }
              result = {
                content: [
                  {
                    type: 'text',
                    text: `Created clean isolated world in job "${job.jobId}" (${job.dir}); now working in it.`,
                  },
                ],
              };
            } else {
              const namedWorlds = listWorlds(projectDir).map(({ id: wid, title, places, scenes, current }) => ({
                id: wid,
                title,
                places,
                scenes,
                current,
              }));
              result = {
                content: [
                  {
                    type: 'text',
                    text: JSON.stringify(
                      [
                        {
                          id: job.jobId,
                          title: `Isolated Job Workspace (${job.jobId})`,
                          places: Object.keys(job.runtime.scopes).length,
                          scenes: Object.keys(job.runtime.scenes).length,
                          current: true,
                        },
                        ...namedWorlds,
                      ],
                      null,
                      2
                    ),
                  },
                ],
              };
            }
          } else {
            let text: string;
            if (action === 'create') {
              const w = createWorld(projectDir, String(toolArgs.name || 'world'));
              if (sessionKey) sessionWorldMap.set(sessionKey, w.id);
              text = `Created world ${w.id} (${w.dir}); now working in it.`;
            } else if (action === 'use') {
              const w = useWorld(projectDir, String(toolArgs.id || ''));
              if (sessionKey) sessionWorldMap.set(sessionKey, w.id);
              text = `Now working in world ${w.id} (${w.dir}).`;
            } else {
              text = JSON.stringify(
                listWorlds(projectDir).map(({ id: wid, title, places, scenes, current }) => ({
                  id: wid,
                  title,
                  places,
                  scenes,
                  current,
                })),
                null,
                2
              );
            }
            result = { content: [{ type: 'text', text }] };
          }
        } else {
          const rt = getRuntime();
          const execArgs = { ...toolArgs };
          if (boundWorldId) delete execArgs.jobId;
          result = await runWithSessionScope(sessionKey, rt, () => executeMcpToolCall(rt, toolName, execArgs));
        }
        break;
      }
      case 'resources/list':
        result = buildMcpResourcesList(getRuntime());
        break;
      case 'resources/read':
        result = readMcpResource(getRuntime(), String(params.uri || ''));
        break;
      case 'prompts/list':
        result = listMcpPrompts();
        break;
      case 'prompts/get':
        result = getMcpPrompt(String(params.name || ''), params.arguments);
        break;
      default:
        return {
          jsonrpc: '2.0',
          id,
          error: { code: -32601, message: `Method not found: ${method}` },
        };
    }
    return {
      jsonrpc: '2.0',
      id,
      result,
    };
  } catch (err: any) {
    return {
      jsonrpc: '2.0',
      id,
      error: {
        code: -32000,
        message: err?.message || String(err),
      },
    };
  }
}

export async function startMcpServer(projectDir: string = process.env.SPX_PROJECT_DIR || process.cwd()) {
  const server = createMcpServer(projectDir);
  const transport = new StdioServerTransport();
  await server.connect(transport);
}

const isMain =
  process.argv[1] &&
  (process.argv[1].endsWith('mcp.ts') || process.argv[1].endsWith('mcp.js'));

if (isMain) {
  startMcpServer().catch((err) => {
    console.error('[SPX MCP ERROR]', err);
    process.exit(1);
  });
}
