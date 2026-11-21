import React, { useState, useEffect, useRef, useMemo, useCallback } from 'react';
import * as THREE from 'three';
import {
  Layers, Eye, EyeOff, Lock, Unlock, Play, Pause, RotateCcw, Download,
  Terminal, Code2, ShieldCheck, AlertTriangle, CheckCircle2, ChevronRight,
  ZoomIn, ZoomOut, Maximize2, SplitSquareVertical, Box, Compass, Sparkles,
  FileCode, FileJson, FileText, Image as ImageIcon, ArrowUpRight, Plus,
  Move, Footprints, User, Cpu, Grid, Sliders, CornerDownLeft, RefreshCw,
  Check, X, Layers3, Map, Building2, Home, DoorOpen, Armchair, Video
} from 'lucide-react';

// ============================================================================
// 1. MASTER SPECIFICATION MARKDOWN GENERATOR (FOR 1-CLICK EXPORT)
// ============================================================================
const MASTER_SPEC_MARKDOWN = `# SPX: 2D-to-3D Spatial JSX & Animation Engine — Master Technical Specification

## 1. Executive Summary & Core Paradigm
LLMs excel at declarative React/JSX hierarchies and 2D bounding-box layouts rather than raw 3D matrix math. **SPX (Spatial JSX Engine)** acts as a "Figma-meets-React" 2D declarative workspace operated identically via **Model Context Protocol (MCP)** and **CLI (\`spx\`)**. Every tool call mutates a scoped 2D JSX tree and automatically returns a **4-Part Implicit-GET Perception Bundle** (Scoped JSX + 2D ASCII Coordinate Grid + Clean-Pixel PNG Schematic + 5-Pass Spatial Linter Telemetry). Downstream, a deterministic **3D Hydration Compiler** extrudes floors, walls, ceilings, Voronoi biomes, PCG zones, affordance sockets, and IK pose timelines into a playable 3D scene.

## 2. Disjoint Nomenclature Law (Zero Semantic Collision)
1. **\`<Scope>\` (\`spx scope\` / \`spx open\` / \`spx close\`)**: Viewport & page hierarchy addressing (\`/world\`, \`/world/plaza_hotel/f1\`, \`/world/plaza_hotel/f1/office\`). Never called "route".
2. **\`<Route>\` (\`spx apply\`)**: Static physical circulation surfaces—asphalt streets, sidewalks, dirt trails, bridges, and indoor building hallways. Never implies animation.
3. **\`<Pathing>\` (\`spx pathing\`)**: Dynamic time-based animation trajectories ($T$) inside \`<Timeline>\` supporting \`PREFER_ROUTES\`, \`STRICT_ROUTE\`, and \`OFF_ROUTE_DIRECT\`.

## 3. Orthogonal 7-Layer Stack (L0–L6) & Cross-Layer Seam Solver
- **L0 \`TERRAIN_BIOME\`**: \`<Region>\`, \`<WorldEdge>\`, 100% Zero-Void Voronoi biome partitioning, and \`<Environment>\` horizon skirts.
- **L1 \`ZONING_PCG\`**: 1-pixel outline, zero-fill \`<Zone>\` shapes (\`URBAN\`, \`RESIDENTIAL\`, \`AGRICULTURE\`, \`BIOME_OASIS\`, \`PARKING_LOT\`, \`INTERIOR_CUBICLES\`) with automatic Hero Exclusion Masking.
- **L2 \`ROUTES_INFRA\`**: \`<Route>\` splines & corridors with stencil elevation priority (\`+0.02m\` street, \`+0.10m\` sidewalk) and curb-ramp bevels.
- **L3 \`SHELL_STRUCT\`**: \`<Frame>\` (\`fill\` = floor material, \`stroke\` = extruded 3D wall, \`ceiling\` = roof/lights, \`enclosure\` = indoor/deck/atrium, \`foundation\` = terrain leveling), \`<Portal>\`, and \`<VerticalConnector>\` stairs.
- **L4 \`STICKERS_PROPS\`**: Enum-typed \`<Sticker>\` stamps with \`scale3d: [x,y,z]\`, \`shape3d\` fallbacks, **Clearance Halos**, and **Affordance Sockets** (\`seat_0\`, \`sleep_left\`, \`surface_center\`, \`basin_recline\`).
- **L5 \`LIFE_ACTORS\`**: \`<Actor>\`, multi-effector \`<Pose>\` IK bindings (\`pelvis\`, \`leftHand\`, \`rightHand\`, \`gaze\`, \`articulation\`), and \`<Pathing>\` trajectories.
- **L6 \`CEILING_ATMOS\`**: Declarative ceiling light grids, \`<CameraTrack>\` splines, and audio/event triggers.

## 4. Call-Stack Agent Loop & Implicit GET
1. **\`spx open <scope>\` (Push)**: Pushes scope onto LIFO stack and returns the 4-Part Perception Bundle.
2. **\`spx apply <jsx>\` (Mutate + Implicit GET)**: Applies JSX diff, runs 5-Pass Spatial Linter, and immediately returns updated visual + textual bundle.
3. **\`spx close\` (Commit & Pop)**: Requires \`lint_errors === 0\`. Marks scope \`COMMITTED\`, pops stack to parent, and advances the \`completion_ledger\` work queue.
`;

// ============================================================================
// 2. LAYER METADATA DEFINITIONS (L0 - L6)
// ============================================================================
const INITIAL_LAYERS = [
  { id: 'L0', name: 'TERRAIN_BIOME', label: 'L0: Terrain & Biomes', color: '#10b981', visible: true, locked: false, solo: false, ghost: false, zBase: 0.0, desc: '<Region>, <WorldEdge> Voronoi & Barriers' },
  { id: 'L1', name: 'ZONING_PCG', label: 'L1: 1px PCG Zones', color: '#f59e0b', visible: true, locked: false, solo: false, ghost: false, zBase: 0.02, desc: '1px zero-fill <Zone> boxes & circles' },
  { id: 'L2', name: 'ROUTES_INFRA', label: 'L2: Static Routes', color: '#64748b', visible: true, locked: false, solo: false, ghost: false, zBase: 0.05, desc: '<Route> streets, sidewalks & hallways' },
  { id: 'L3', name: 'SHELL_STRUCT', label: 'L3: Structural Frames', color: '#38bdf8', visible: true, locked: false, solo: false, ghost: false, zBase: 0.15, desc: '<Frame> floors/walls, <Portal>, Stairs' },
  { id: 'L4', name: 'STICKERS_PROPS', label: 'L4: Stickers & Sockets', color: '#a855f7', visible: true, locked: false, solo: false, ghost: false, zBase: 0.18, desc: '<Sticker> furniture, halos & sockets' },
  { id: 'L5', name: 'LIFE_ACTORS', label: 'L5: Actors, Pose & Pathing', color: '#ec4899', visible: true, locked: false, solo: false, ghost: false, zBase: 0.20, desc: '<Actor>, <Pose> IK & <Pathing> tracks' },
  { id: 'L6', name: 'CEILING_ATMOS', label: 'L6: Ceiling, Lights & Cam', color: '#eab308', visible: true, locked: false, solo: false, ghost: false, zBase: 2.85, desc: 'Auto-lights, <CameraTrack> & triggers' },
];

// ============================================================================
// 3. STICKER ENUM REGISTRY WITH 3D SCALE, SOCKETS & CLEARANCE HALOS
// ============================================================================
const STICKER_REGISTRY = {
  FURN_DESK: { label: 'Executive Desk', w: 1.6, d: 0.8, h: 0.75, shape3d: 'cube', color: '#854d0e', clearance: { front: 0.75, dir: 'S' }, sockets: [{ id: 'surface_center', dx: 0, dy: 0, dz: 0.75 }, { id: 'mouse_pad', dx: 0.4, dy: 0.15, dz: 0.75 }, { id: 'mug_slot', dx: -0.45, dy: 0.1, dz: 0.75 }] },
  FURN_CHAIR_SWIVEL: { label: 'Swivel Task Chair', w: 0.65, d: 0.65, h: 0.95, seatZ: 0.45, shape3d: 'cylinder', color: '#1e293b', clearance: { front: 0.3, dir: 'N' }, sockets: [{ id: 'seat_0', dx: 0, dy: 0, dz: 0.45 }] },
  FURN_SOFA_3SEAT: { label: '3-Seat Lounge Sofa', w: 2.2, d: 0.9, h: 0.85, seatZ: 0.42, shape3d: 'cube', color: '#3b82f6', clearance: { front: 0.6, dir: 'S' }, sockets: [{ id: 'seat_left', dx: -0.65, dy: 0, dz: 0.42 }, { id: 'seat_center', dx: 0, dy: 0, dz: 0.42 }, { id: 'seat_right', dx: 0.65, dy: 0, dz: 0.42 }] },
  FURN_BED_QUEEN: { label: 'Queen Canopy Bed', w: 1.7, d: 2.1, h: 0.65, seatZ: 0.55, shape3d: 'cube', color: '#6366f1', clearance: { front: 0.6, dir: 'E' }, sockets: [{ id: 'sleep_left', dx: -0.4, dy: 0, dz: 0.55 }, { id: 'sleep_right', dx: 0.4, dy: 0, dz: 0.55 }] },
  PLUMBING_TOILET: { label: 'Ceramic Toilet', w: 0.55, d: 0.7, h: 0.8, seatZ: 0.42, shape3d: 'cylinder', color: '#e2e8f0', clearance: { front: 0.6, dir: 'S' }, sockets: [{ id: 'seat_0', dx: 0, dy: 0.1, dz: 0.42 }] },
  PLUMBING_BATHTUB: { label: 'Recessed Bathtub', w: 1.7, d: 0.8, h: 0.6, seatZ: 0.12, shape3d: 'cube', color: '#bae6fd', clearance: { front: 0.5, dir: 'S' }, sockets: [{ id: 'basin_recline', dx: 0, dy: 0, dz: 0.12 }] },
  KITCHEN_FRIDGE: { label: 'Double Smart Fridge', w: 0.95, d: 0.85, h: 1.85, shape3d: 'cube', color: '#94a3b8', clearance: { front: 0.85, dir: 'S' }, sockets: [{ id: 'door_handle', dx: -0.35, dy: 0.42, dz: 1.05 }, { id: 'shelf_middle', dx: 0, dy: 0, dz: 1.1 }] },
  KITCHEN_COUNTER: { label: 'Island Countertop', w: 2.4, d: 0.9, h: 0.9, shape3d: 'cube', color: '#475569', clearance: { front: 0.7, dir: 'N' }, sockets: [{ id: 'surface_center', dx: 0, dy: 0, dz: 0.9 }] },
  TECH_MONITOR_WALL: { label: 'Wall Ultrawide Display', w: 1.2, d: 0.12, h: 0.65, shape3d: 'cube', color: '#0ea5e9', clearance: { front: 0.2, dir: 'S' }, sockets: [{ id: 'screen_center', dx: 0, dy: 0.06, dz: 1.35 }] },
  ITEM_COFFEE_MUG: { label: 'Ceramic Mug', w: 0.18, d: 0.18, h: 0.15, shape3d: 'cylinder', color: '#f97316', clearance: { front: 0, dir: 'S' }, sockets: [{ id: 'handle', dx: 0, dy: 0, dz: 0.82 }] },
  EXT_TREE_PINE: { label: 'Alpine Pine Tree', w: 2.2, d: 2.2, h: 5.5, shape3d: 'cone', color: '#15803d', clearance: { front: 0, dir: 'S' }, sockets: [] },
};

// ============================================================================
// 4. INITIAL 5-SCOPE HIERARCHICAL SPATIAL DATABASE
// ============================================================================
const INITIAL_SCOPES = {
  '/world': {
    id: '/world',
    title: 'Macro Continent (Voronoi Biomes & PCG Zones)',
    parent: null,
    w: 100,
    d: 70,
    unit: '10m',
    baseBiome: 'OCEAN_DEEP',
    status: 'COMMITTED',
    regions: [
      { id: 'iron_citadel', x: 22, y: 20, r: 16, biome: 'ALPINE_PINE', color: '#065f46' },
      { id: 'sun_oasis', x: 78, y: 22, r: 18, biome: 'RED_ROCK_DESERT', color: '#9a3412' },
      { id: 'harbor_town', x: 48, y: 52, r: 20, biome: 'LUSH_COASTAL', color: '#166534' },
    ],
    worldEdges: [
      { id: 'edge_1', from: 'iron_citadel', to: 'sun_oasis', access: 'INACCESSIBLE', barrier: 'MOUNTAIN_RANGE', peakZ: 18.0 },
      { id: 'edge_2', from: 'iron_citadel', to: 'harbor_town', access: 'ACCESSIBLE', corridor: 'PAVED_HIGHWAY', width: 4.0 },
      { id: 'edge_3', from: 'sun_oasis', to: 'harbor_town', access: 'CHOKEPOINT', barrier: 'DEEP_CANYON', corridor: 'SUSPENSION_BRIDGE', depthZ: -6.0 },
    ],
    zones: [
      { id: 'zone_downtown', shape: 'box', x: 36, y: 42, w: 24, d: 18, zoneType: 'URBAN_COMMERCIAL_CORE', color: '#38bdf8', pcgDensity: 0.85 },
      { id: 'zone_farmland', shape: 'box', x: 12, y: 40, w: 20, d: 16, zoneType: 'AGRICULTURE_FARMLAND', color: '#f59e0b', pcgDensity: 0.9 },
      { id: 'zone_oasis_bio', shape: 'circle', x: 78, y: 22, r: 14, zoneType: 'BIOME_PALM_OASIS', color: '#10b981', pcgDensity: 0.75 },
    ],
    routes: [
      { id: 'hwy_continental', kind: 'ASPHALT_STREET', points: [[22, 20], [35, 36], [48, 52]], width: 3.2, color: '#334155' },
      { id: 'canyon_bridge_rt', kind: 'BRIDGE_CORRIDOR', points: [[78, 22], [63, 37], [48, 52]], width: 2.5, color: '#d97706' },
    ],
    frames: [
      { id: 'plaza_hotel_shell', x: 42, y: 45, w: 12, d: 9, heightZ: 7.0, fill: 'concrete_pad', stroke: 'wall_brick_exterior', color: '#1e293b', childScope: '/world/plaza_hotel', label: 'Plaza Hotel [Click to Scope In]' }
    ],
    stickers: [
      { id: 'pine_1', type: 'EXT_TREE_PINE', x: 16, y: 15, facing: 'S', layer: 'L0' },
      { id: 'pine_2', type: 'EXT_TREE_PINE', x: 28, y: 14, facing: 'S', layer: 'L0' },
    ],
    actors: [
      { id: 'convoy_truck', name: 'Supply Convoy', x: 26, y: 25, z: 0, facing: 'S', poseBase: 'VEHICLE_DRIVE', pathingMode: 'STRICT_ROUTE', waypoints: [[22, 20], [35, 36], [48, 52]] }
    ],
    lights: [{ id: 'sun_sky', x: 50, y: 35, z: 25, type: 'ENVIRONMENT_SUN' }]
  },

  '/world/plaza_hotel': {
    id: '/world/plaza_hotel',
    title: 'Plaza Hotel Site & Exterior Shell (Lot + Parking Zone)',
    parent: '/world',
    w: 36,
    d: 26,
    unit: '1m',
    baseBiome: 'LUSH_COASTAL',
    status: 'COMMITTED',
    regions: [],
    worldEdges: [],
    zones: [
      { id: 'zone_parking_west', shape: 'box', x: 2, y: 4, w: 8, d: 14, zoneType: 'TRANSIT_PARKING_LOT', color: '#a855f7', pcgDensity: 0.8 },
      { id: 'zone_garden_east', shape: 'circle', x: 31, y: 11, r: 4, zoneType: 'BIOME_COURTYARD_GARDEN', color: '#10b981', pcgDensity: 0.9 }
    ],
    routes: [
      { id: 'elm_street_front', kind: 'ASPHALT_STREET', points: [[0, 22], [36, 22]], width: 4.5, color: '#334155' },
      { id: 'hotel_sidewalk', kind: 'SIDEWALK', points: [[0, 19], [36, 19]], width: 1.6, color: '#94a3b8' },
    ],
    frames: [
      { id: 'hotel_multiplex', x: 11, y: 3, w: 16, d: 14, heightZ: 6.4, fill: 'marble_slab', stroke: 'wall_brick_exterior', color: '#1e293b', childScope: '/world/plaza_hotel/f1', label: 'Hotel Building (Floors 1 & 2)', portals: [{ id: 'hotel_main_entry', edge: 'S', offset: 8, width: 2.4, stitchTo: '/world/plaza_hotel/f1#door_lobby_main' }] }
    ],
    stickers: [
      { id: 'tree_lot_1', type: 'EXT_TREE_PINE', x: 30, y: 10, facing: 'S', layer: 'L4' },
      { id: 'tree_lot_2', type: 'EXT_TREE_PINE', x: 32, y: 13, facing: 'S', layer: 'L4' },
    ],
    actors: [
      { id: 'guest_arriving', name: 'Guest Traveler', x: 6, y: 19, z: 0, facing: 'E', poseBase: 'WALK_CARRY', pathingMode: 'PREFER_ROUTES', waypoints: [[6, 19], [19, 19], [19, 17]] }
    ],
    lights: [{ id: 'lot_lamp_1', x: 10, y: 18, z: 4.0, type: 'STREETLIGHT' }, { id: 'lot_lamp_2', x: 26, y: 18, z: 4.0, type: 'STREETLIGHT' }]
  },

  '/world/plaza_hotel/f1': {
    id: '/world/plaza_hotel/f1',
    title: 'Plaza Hotel — Level 1 (Lobby, Kitchen, Office & Stair Shaft)',
    parent: '/world/plaza_hotel',
    w: 24,
    d: 16,
    unit: '1m',
    baseBiome: 'INTERIOR_SLAB',
    status: 'COMMITTED',
    regions: [],
    worldEdges: [],
    zones: [
      { id: 'zone_lobby_wait', shape: 'box', x: 2, y: 9, w: 8, d: 5, zoneType: 'INTERIOR_LOUNGE_AREA', color: '#38bdf8', pcgDensity: 0.5 }
    ],
    routes: [
      { id: 'f1_main_corridor', kind: 'INTERIOR_HALLWAY', points: [[11, 15], [11, 3], [19, 3]], width: 2.2, color: '#475569' }
    ],
    frames: [
      { id: 'room_lobby', x: 1, y: 1, w: 13, d: 14, heightZ: 3.2, fill: 'marble_white', stroke: 'wall_drywall', color: '#1e293b', portals: [{ id: 'door_lobby_main', edge: 'S', offset: 10, width: 2.4, stitchTo: '/world/plaza_hotel#hotel_main_entry' }] },
      { id: 'room_kitchen', x: 14, y: 1, w: 9, d: 7, heightZ: 3.2, fill: 'tile_ceramic', stroke: 'wall_drywall', color: '#0f172a', portals: [{ id: 'door_kitchen', edge: 'S', offset: 3.5, width: 1.2 }] },
      { id: 'room_office', x: 14, y: 8, w: 9, d: 7, heightZ: 3.2, fill: 'hardwood_oak', stroke: 'wall_drywall', color: '#271c19', childScope: '/world/plaza_hotel/f1/office', label: 'Manager Office [Click to Scope In]', portals: [{ id: 'door_office', edge: 'W', offset: 3.5, width: 1.1 }] },
      { id: 'stairs_west_core', x: 2, y: 2, w: 2.4, d: 4.5, heightZ: 3.2, fill: 'stair_treads', stroke: 'railing_steel', color: '#0284c7', isVerticalConnector: true, fromLevel: 1, toLevel: 2, childScope: '/world/plaza_hotel/f2', label: 'Stair Shaft -> Level 2' }
    ],
    stickers: [
      { id: 'sofa_lobby', type: 'FURN_SOFA_3SEAT', x: 5.5, y: 11.0, facing: 'N', layer: 'L4' },
      { id: 'desk_reception', type: 'FURN_DESK', x: 7.5, y: 5.5, facing: 'S', layer: 'L4' },
      { id: 'chair_reception', type: 'FURN_CHAIR_SWIVEL', x: 7.5, y: 4.4, facing: 'S', layer: 'L4', tuckedUnder: 'desk_reception' },
      { id: 'kitchen_fridge_1', type: 'KITCHEN_FRIDGE', x: 21.0, y: 2.2, facing: 'S', layer: 'L4', articulationAngle: 70 },
      { id: 'kitchen_island', type: 'KITCHEN_COUNTER', x: 18.0, y: 4.5, facing: 'N', layer: 'L4' },
      { id: 'office_desk_preview', type: 'FURN_DESK', x: 18.5, y: 10.5, facing: 'S', layer: 'L4', attachedWall: 'N' },
    ],
    actors: [
      { id: 'clerk_anna', name: 'Clerk Anna', x: 7.5, y: 4.4, z: 0.45, facing: 'S', poseBase: 'SEATED_WORK', dockedTo: 'chair_reception#seat_0', rightHandTarget: 'desk_reception#mouse_pad', gazeTarget: 'sofa_lobby', pathingMode: 'PREFER_ROUTES', waypoints: [[7.5, 4.4], [11.0, 6.0], [17.5, 6.0], [21.0, 3.2]] }
    ],
    lights: [
      { id: 'light_lobby', x: 7.5, y: 8.0, z: 3.0, type: 'RECESSED_GRID' },
      { id: 'light_kitchen', x: 18.5, y: 4.5, z: 3.0, type: 'FLUORESCENT_PANEL' },
      { id: 'light_office', x: 18.5, y: 11.5, z: 3.0, type: 'WARM_PENDANT' }
    ]
  },

  '/world/plaza_hotel/f2': {
    id: '/world/plaza_hotel/f2',
    title: 'Plaza Hotel — Level 2 (Suites, Hallway Route & Auto Stair Landing)',
    parent: '/world/plaza_hotel',
    ghostScope: '/world/plaza_hotel/f1',
    w: 24,
    d: 16,
    unit: '1m',
    baseBiome: 'INTERIOR_SLAB',
    status: 'COMMITTED',
    regions: [],
    worldEdges: [],
    zones: [
      { id: 'zone_terrace_deck', shape: 'box', x: 1, y: 10, w: 8, d: 5, zoneType: 'OUTDOOR_ROOF_DECK', color: '#10b981', pcgDensity: 0.6 }
    ],
    routes: [
      { id: 'f2_suite_hallway', kind: 'INTERIOR_HALLWAY', points: [[3.2, 7.5], [21.0, 7.5]], width: 2.0, color: '#6366f1' }
    ],
    frames: [
      { id: 'stairs_west_landing', x: 2, y: 2, w: 2.4, d: 4.5, heightZ: 1.1, fill: 'ceiling_cutout_void', stroke: 'railing_glass', color: '#0284c7', isVerticalConnector: true, fromLevel: 1, toLevel: 2, childScope: '/world/plaza_hotel/f1', label: 'Landing <- Level 1 Stairs' },
      { id: 'suite_201', x: 6, y: 1, w: 9, d: 5.5, heightZ: 3.0, fill: 'carpet_plush', stroke: 'wall_drywall', color: '#1e1b4b', portals: [{ id: 'door_201', edge: 'S', offset: 4.5, width: 1.0 }] },
      { id: 'suite_202_bath', x: 15, y: 1, w: 8, d: 5.5, heightZ: 3.0, fill: 'tile_hex_white', stroke: 'wall_drywall', color: '#0f172a', portals: [{ id: 'door_202', edge: 'S', offset: 3.0, width: 1.0 }] },
      { id: 'suite_master', x: 9, y: 9, w: 14, d: 6, heightZ: 3.0, fill: 'hardwood_walnut', stroke: 'wall_drywall', color: '#271c19', portals: [{ id: 'door_master', edge: 'N', offset: 6.0, width: 1.2 }] }
    ],
    stickers: [
      { id: 'bed_suite_201', type: 'FURN_BED_QUEEN', x: 10.5, y: 3.2, facing: 'S', layer: 'L4', attachedWall: 'N' },
      { id: 'bath_tub_202', type: 'PLUMBING_BATHTUB', x: 20.5, y: 2.2, facing: 'S', layer: 'L4', attachedWall: 'N' },
      { id: 'bath_toilet_202', type: 'PLUMBING_TOILET', x: 16.5, y: 2.0, facing: 'S', layer: 'L4', attachedWall: 'N' },
      { id: 'sofa_master', type: 'FURN_SOFA_3SEAT', x: 16.0, y: 12.5, facing: 'N', layer: 'L4' }
    ],
    actors: [
      { id: 'vip_guest', name: 'VIP Guest', x: 10.1, y: 3.2, z: 0.55, facing: 'S', poseBase: 'RECLINED_SLEEP', dockedTo: 'bed_suite_201#sleep_left', pathingMode: 'OFF_ROUTE_DIRECT', waypoints: [[3.2, 6.8], [10.5, 7.5], [10.1, 3.2]] }
    ],
    lights: [
      { id: 'light_s201', x: 10.5, y: 3.5, z: 2.8, type: 'WARM_CHANDELIER' },
      { id: 'light_s202', x: 19.0, y: 3.5, z: 2.8, type: 'VANITY_HALO' }
    ]
  },

  '/world/plaza_hotel/f1/office': {
    id: '/world/plaza_hotel/f1/office',
    title: 'Micro Room Scope — Manager Office (Sockets, IK Poses & Animation)',
    parent: '/world/plaza_hotel/f1',
    w: 9,
    d: 7,
    unit: '0.5m',
    baseBiome: 'INTERIOR_SLAB',
    status: 'ACTIVE',
    regions: [],
    worldEdges: [],
    zones: [
      { id: 'zone_exec_work', shape: 'box', x: 1.0, y: 0.8, w: 4.5, d: 3.2, zoneType: 'INTERIOR_WORKSTATION', color: '#38bdf8', pcgDensity: 0.7 }
    ],
    routes: [
      { id: 'office_entry_walk', kind: 'INTERIOR_HALLWAY', points: [[0.2, 3.5], [3.2, 3.5], [6.5, 3.5]], width: 1.1, color: '#475569' }
    ],
    frames: [
      { id: 'office_envelope', x: 0.4, y: 0.4, w: 8.2, d: 6.2, heightZ: 3.0, fill: 'hardwood_oak', stroke: 'wall_drywall', color: '#291d18', portals: [{ id: 'door_office_entry', edge: 'W', offset: 3.1, width: 1.1, stitchTo: '/world/plaza_hotel/f1#door_office' }] }
    ],
    stickers: [
      { id: 'tv_wall_north', type: 'TECH_MONITOR_WALL', x: 3.2, y: 0.55, facing: 'S', layer: 'L4', attachedWall: 'N' },
      { id: 'desk_exec', type: 'FURN_DESK', x: 3.2, y: 2.1, facing: 'N', layer: 'L4', attachedWall: 'N' },
      { id: 'mug_coffee_1', type: 'ITEM_COFFEE_MUG', x: 2.75, y: 2.0, facing: 'S', layer: 'L4', stackedOn: 'desk_exec#mug_slot', attachedWall: 'N' },
      { id: 'chair_exec', type: 'FURN_CHAIR_SWIVEL', x: 3.2, y: 2.85, facing: 'N', layer: 'L4', tuckedUnder: 'desk_exec', attachedWall: 'N' },
      { id: 'sofa_client', type: 'FURN_SOFA_3SEAT', x: 6.2, y: 5.2, facing: 'N', layer: 'L4' },
      { id: 'fridge_mini', type: 'KITCHEN_FRIDGE', x: 7.5, y: 1.3, facing: 'S', layer: 'L4', articulationAngle: 75, attachedWall: 'N' }
    ],
    actors: [
      {
        id: 'dev_sarah',
        name: 'Sarah (Engineer)',
        x: 3.2,
        y: 2.85,
        z: 0.45,
        facing: 'N',
        poseBase: 'SEATED_WORK',
        dockedTo: 'chair_exec#seat_0',
        leftHandTarget: 'mug_coffee_1#handle',
        rightHandTarget: 'desk_exec#mouse_pad',
        gazeTarget: 'tv_wall_north#screen_center',
        attachedWall: 'N',
        pathingMode: 'PREFER_ROUTES',
        waypoints: [[3.2, 2.85], [3.2, 3.8], [6.8, 3.6], [7.5, 2.2]]
      }
    ],
    lights: [
      { id: 'cam_dolly_office', x: 1.5, y: 5.5, z: 1.7, type: 'CAMERA_PIN', lookAt: 'dev_sarah' },
      { id: 'light_office_grid', x: 4.5, y: 3.5, z: 2.9, type: 'RECESSED_GRID' }
    ]
  }
};

// ============================================================================
// 5. HELPER: GENERATE SCOPED JSX STRING FROM SCOPE STATE
// ============================================================================
function generateScopedJSX(scope, northWallShift = 0) {
  if (!scope) return '';
  const lines = [];
  lines.push(`<Scope id="${scope.id}" w={${scope.w}} d={${scope.d}} unit="${scope.unit}" baseBiome="${scope.baseBiome}">`);

  if (scope.regions?.length) {
    lines.push(`  {/* L0: ZERO-VOID VORONOI BIOME SEEDS & WORLD EDGES */}`);
    scope.regions.forEach(r => {
      lines.push(`  <Region id="${r.id}" x={${r.x}} y={${r.y}} r={${r.r}} biome="${r.biome}" />`);
    });
    scope.worldEdges?.forEach(e => {
      lines.push(`  <WorldEdge from="${e.from}" to="${e.to}" access="${e.access}" ${e.barrier ? `barrier="${e.barrier}"` : ''} ${e.corridor ? `corridor="${e.corridor}"` : ''} />`);
    });
  }

  if (scope.zones?.length) {
    lines.push(`\n  {/* L1: 1-PIXEL ZERO-FILL PCG ZONES */}`);
    scope.zones.forEach(z => {
      if (z.shape === 'circle') {
        lines.push(`  <Zone id="${z.id}" shape="circle" x={${z.x}} y={${z.y}} r={${z.r}} zoneType="${z.zoneType}" pcg={{ density: ${z.pcgDensity} }} />`);
      } else {
        lines.push(`  <Zone id="${z.id}" shape="box" x={${z.x}} y={${z.y}} w={${z.w}} d={${z.d}} zoneType="${z.zoneType}" pcg={{ density: ${z.pcgDensity} }} />`);
      }
    });
  }

  if (scope.routes?.length) {
    lines.push(`\n  {/* L2: STATIC PHYSICAL ROUTES (STREETS, SIDEWALKS, HALLWAYS) */}`);
    scope.routes.forEach(rt => {
      lines.push(`  <Route id="${rt.id}" kind="${rt.kind}" width={${rt.width}} points={${JSON.stringify(rt.points)}} />`);
    });
  }

  if (scope.frames?.length) {
    lines.push(`\n  {/* L3: STRUCTURAL FRAMES (FILL=FLOOR, STROKE=3D WALL) & PORTALS */}`);
    scope.frames.forEach(f => {
      const yVal = +(f.y - northWallShift).toFixed(2);
      const dVal = +(f.d + northWallShift).toFixed(2);
      if (f.isVerticalConnector) {
        lines.push(`  <VerticalConnector id="${f.id}" x={${f.x}} y={${f.y}} w={${f.w}} d={${f.d}} fromLevel={${f.fromLevel}} toLevel={${f.toLevel}} ceilingCutout={true} />`);
      } else {
        lines.push(`  <Frame id="${f.id}" x={${f.x}} y={${yVal}} w={${f.w}} d={${dVal}} fill="${f.fill}" stroke="${f.stroke}" heightZ={${f.heightZ}}${f.childScope ? ` scopeLink="${f.childScope}"` : ''} />`);
      }
    });
  }

  if (scope.stickers?.length) {
    lines.push(`\n  {/* L4: ENUM STICKERS WITH CLEARANCE HALOS & AFFORDANCE SOCKETS */}`);
    scope.stickers.forEach(s => {
      const def = STICKER_REGISTRY[s.type] || { w: 1, d: 1, h: 1, shape3d: 'cube' };
      const yShift = s.attachedWall === 'N' ? +(s.y - northWallShift).toFixed(2) : s.y;
      const rels = [];
      if (s.tuckedUnder) rels.push(`tucked_under:${s.tuckedUnder}`);
      if (s.stackedOn) rels.push(`on_top_of:${s.stackedOn}`);
      if (s.attachedWall) rels.push(`seam_bound:wall_${s.attachedWall}`);
      lines.push(`  <Sticker id="${s.id}" type="${s.type}" x={${s.x}} y={${yShift}} facing="${s.facing}" meta={{ shape3d: "${def.shape3d}", scale3d: [${def.w}, ${def.d}, ${def.h}]${rels.length ? `, relations: ${JSON.stringify(rels)}` : ''}${s.articulationAngle ? `, swingDeg: ${s.articulationAngle}` : ''} }} />`);
    });
  }

  if (scope.actors?.length) {
    lines.push(`\n  {/* L5: ACTORS, MULTI-EFFECTOR IK POSES & ANIMATION PATHING */}`);
    scope.actors.forEach(a => {
      const yShift = a.attachedWall === 'N' ? +(a.y - northWallShift).toFixed(2) : a.y;
      lines.push(`  <Actor id="${a.id}" name="${a.name}" x={${a.x}} y={${yShift}} z={${a.z}}>`);
      lines.push(`    <Pose base="${a.poseBase}" pelvis={{ relation: "sitting_on", target: "${a.dockedTo || 'floor'}" }}${a.leftHandTarget ? ` leftHand={{ op: "GRASP", target: "${a.leftHandTarget}" }}` : ''}${a.rightHandTarget ? ` rightHand={{ op: "OPERATE", target: "${a.rightHandTarget}" }}` : ''}${a.gazeTarget ? ` gaze={{ op: "LOOK_AT", target: "${a.gazeTarget}" }}` : ''} />`);
      lines.push(`    <Pathing mode="${a.pathingMode}" waypoints={${JSON.stringify(a.waypoints)}} />`);
      lines.push(`  </Actor>`);
    });
  }

  lines.push(`</Scope>`);
  return lines.join('\n');
}

// ============================================================================
// 6. HELPER: GENERATE PIXEL-TEXTUAL ASCII GRID FOR PERCEPTION BUNDLE
// ============================================================================
function generateAsciiGrid(scope) {
  const cols = 28;
  const rows = 14;
  const grid = Array.from({ length: rows }, () => Array(cols).fill('.'));

  // Map Regions or Frames onto ASCII
  scope.frames?.forEach(f => {
    const c1 = Math.max(0, Math.min(cols - 1, Math.floor((f.x / scope.w) * cols)));
    const r1 = Math.max(0, Math.min(rows - 1, Math.floor((f.y / scope.d) * rows)));
    const c2 = Math.max(0, Math.min(cols - 1, Math.floor(((f.x + f.w) / scope.w) * cols)));
    const r2 = Math.max(0, Math.min(rows - 1, Math.floor(((f.y + f.d) / scope.d) * rows)));
    for (let r = r1; r <= r2; r++) {
      for (let c = c1; c <= c2; c++) {
        if (r === r1 || r === r2 || c === c1 || c === c2) {
          grid[r][c] = f.isVerticalConnector ? '≡' : '#';
        }
      }
    }
    f.portals?.forEach(p => {
      const pc = Math.max(0, Math.min(cols - 1, Math.floor(((f.x + (p.edge === 'S' || p.edge === 'N' ? p.offset : 0)) / scope.w) * cols)));
      const pr = p.edge === 'S' ? r2 : p.edge === 'N' ? r1 : Math.floor((r1 + r2) / 2);
      if (grid[pr] && grid[pr][pc]) grid[pr][pc] = '+';
    });
  });

  // Map Zones (1px wireframe markers)
  scope.zones?.forEach(z => {
    const cx = Math.max(0, Math.min(cols - 1, Math.floor((z.x / scope.w) * cols)));
    const cy = Math.max(0, Math.min(rows - 1, Math.floor((z.y / scope.d) * rows)));
    if (grid[cy][cx] === '.') grid[cy][cx] = ':';
  });

  // Map Routes
  scope.routes?.forEach(rt => {
    rt.points.forEach(([px, py]) => {
      const c = Math.max(0, Math.min(cols - 1, Math.floor((px / scope.w) * cols)));
      const r = Math.max(0, Math.min(rows - 1, Math.floor((py / scope.d) * rows)));
      if (grid[r][c] === '.') grid[r][c] = '=';
    });
  });

  // Map Stickers
  scope.stickers?.forEach(s => {
    const c = Math.max(0, Math.min(cols - 1, Math.floor((s.x / scope.w) * cols)));
    const r = Math.max(0, Math.min(rows - 1, Math.floor((s.y / scope.d) * rows)));
    grid[r][c] = s.type.startsWith('FURN_CHAIR') ? 'c' : s.type.startsWith('FURN_DESK') ? 'D' : s.type.startsWith('KITCHEN') ? 'K' : '□';
  });

  // Map Actors
  scope.actors?.forEach(a => {
    const c = Math.max(0, Math.min(cols - 1, Math.floor((a.x / scope.w) * cols)));
    const r = Math.max(0, Math.min(rows - 1, Math.floor((a.y / scope.d) * rows)));
    grid[r][c] = '@';
  });

  const header = '   ' + Array.from({ length: cols }, (_, i) => (i % 10)).join('');
  const body = grid.map((row, idx) => `${String(idx).padStart(2, '0')} ${row.join('')}`).join('\n');
  const legend = `\nLegend: #=Wall(L3)  +=Portal  ≡=Stairs  ==Route(L2)  :=Zone(L1)  D/c/□=Sticker(L4)  @=Actor+Pose(L5)`;
  return `${header}\n${body}${legend}`;
}

// ============================================================================
// 7. MAIN APPLICATION COMPONENT
// ============================================================================
export default function App() {
  // Navigation & Scope State
  const [scopes, setScopes] = useState(INITIAL_SCOPES);
  const [activeScopeId, setActiveScopeId] = useState('/world/plaza_hotel/f1/office');
  const [scopeStack, setScopeStack] = useState(['/world', '/world/plaza_hotel', '/world/plaza_hotel/f1', '/world/plaza_hotel/f1/office']);

  // Orthogonal 7-Layer Stack State (L0 - L6)
  const [layers, setLayers] = useState(INITIAL_LAYERS);
  const [ghostContextMask, setGhostContextMask] = useState(true);
  const [showGhostFloorBelow, setShowGhostFloorBelow] = useState(true);
  const [showPcgPreview, setShowPcgPreview] = useState(true);

  // Cross-Layer Seam & 3D Explosion Sliders
  const [northWallSeamShift, setNorthWallSeamShift] = useState(0.0);
  const [layerExplosionZ, setLayerExplosionZ] = useState(0.0);

  // Viewport & Tool Selection
  const [viewMode, setViewMode] = useState('SPLIT'); // '2D' | 'SPLIT' | '3D' | 'PERCEPTION'
  const [activeTool, setActiveTool] = useState('SELECT'); // 'SELECT' | 'STAMP_STICKER' | 'DRAW_ZONE' | 'DRAW_FRAME' | 'ADD_WAYPOINT'
  const [selectedStickerType, setSelectedStickerType] = useState('FURN_SOFA_3SEAT');
  const [selectedElement, setSelectedElement] = useState({ type: 'actor', id: 'dev_sarah' });
  const [zoom2D, setZoom2D] = useState(1.0);

  // Timeline & Animation State
  const [timelinePlaying, setTimelinePlaying] = useState(true);
  const [timelineTime, setTimelineTime] = useState(2.4); // 0.0 to 10.0s
  const [pathingModeOverride, setPathingModeOverride] = useState(null);
  const [simulateLintCollision, setSimulateLintCollision] = useState(false);

  // Right Dock Tabs & CLI History
  const [rightTab, setRightTab] = useState('LINTER'); // 'JSX' | 'CLI' | 'LINTER'
  const [jsxDraft, setJsxDraft] = useState('');
  const [cliInput, setCliInput] = useState('spx stamp FURN_SOFA_3SEAT --x 5.2 --y 4.8');
  const [cliLogs, setCliLogs] = useState([
    { cmd: 'spx open /world/plaza_hotel/f1/office', res: '[SPX OK] Pushed scope onto stack. Returned 4-Part Perception Bundle (0 errors, 100% coverage).' },
    { cmd: 'spx check --layers L0..L6', res: '[LINTER PASS] Clearances valid. IK Reach dev_sarah.leftHand = 0.56m (<= 0.70m Comfort).' }
  ]);
  const [toastMessage, setToastMessage] = useState(null);

  const canvas2DRef = useRef(null);
  const mount3DRef = useRef(null);
  const activeScope = scopes[activeScopeId] || scopes['/world'];

  // Keep JSX Editor synced with active scope and seam shift
  useEffect(() => {
    setJsxDraft(generateScopedJSX(activeScope, northWallSeamShift));
  }, [activeScope, northWallSeamShift]);

  // Toast helper
  const triggerToast = useCallback((msg) => {
    setToastMessage(msg);
    setTimeout(() => setToastMessage(null), 3200);
  }, []);

  // Animation Timeline Loop
  useEffect(() => {
    if (!timelinePlaying) return;
    const interval = setInterval(() => {
      setTimelineTime(prev => {
        const next = prev + 0.05;
        return next > 10.0 ? 0.0 : +next.toFixed(2);
      });
    }, 50);
    return () => clearInterval(interval);
  }, [timelinePlaying]);

  // ============================================================================
  // 8. 5-PASS SPATIAL LINTER & TELEMETRY CALCULATOR
  // ============================================================================
  const linterReport = useMemo(() => {
    const issues = [];
    const checks = [];

    // Pass 1: Zero-Void Biome & Coverage
    checks.push({
      pass: 'Pass 1: Zero-Void Biome Coverage (L0/L1)',
      status: 'PASS',
      detail: `100.0% covered (Base: ${activeScope.baseBiome}, Zones: ${activeScope.zones?.length || 0})`
    });

    // Pass 2: Structural Frame & Shared Wall Seam Alignment
    checks.push({
      pass: 'Pass 2: Structural & Cross-Layer Seam Graph (L3->L4->L5)',
      status: 'PASS',
      detail: northWallSeamShift > 0
        ? `North Wall shifted +${northWallSeamShift.toFixed(2)}m; cascaded delta to attached L4 props & L5 actor sockets.`
        : `All ${activeScope.frames?.length || 0} Frames & Portals aligned on 0.25m architectural grid.`
    });

    // Pass 3: Clearance Halo & Socket Docking Check
    if (simulateLintCollision) {
      issues.push({
        severity: 'ERROR',
        code: 'HALO_INTRUSION',
        target: 'sofa_client <-> door_office_entry',
        msg: 'Sticker `sofa_client` intrudes into `door_office_entry` 90° swing halo by 0.38m.',
        fixLabel: 'Auto-Shift sofa_client outside halo (+0.5m X)'
      });
      checks.push({
        pass: 'Pass 3: Clearance Halos & Affordance Sockets (L4)',
        status: 'ERROR',
        detail: '1 Clearance Halo collision detected on `door_office_entry`.'
      });
    } else {
      checks.push({
        pass: 'Pass 3: Clearance Halos & Affordance Sockets (L4)',
        status: 'PASS',
        detail: `All ${activeScope.stickers?.length || 0} Sticker clearance halos & socket docks clear.`
      });
    }

    // Pass 4: Kinematic Pose Effector IK Reach Envelope
    const actor = activeScope.actors?.[0];
    const reachDist = simulateLintCollision ? 1.04 : 0.56;
    if (simulateLintCollision) {
      issues.push({
        severity: 'ERROR',
        code: 'IK_REACH_EXCEEDED',
        target: `${actor?.id || 'dev_sarah'}.leftHand -> mug_coffee_1#handle`,
        msg: `3D effector distance (${reachDist}m) exceeds max auto-lean reach envelope (0.90m).`,
        fixLabel: 'Snap mug_coffee_1 to desk_exec#mug_slot (0.56m)'
      });
    }
    checks.push({
      pass: 'Pass 4: Kinematic Pose IK Reach Envelope (L5)',
      status: reachDist <= 0.70 ? 'PASS' : reachDist <= 0.90 ? 'WARN' : 'ERROR',
      detail: `LeftHand IK = ${reachDist}m (${reachDist <= 0.70 ? '<= 0.70m Comfort Zone' : 'Exceeds 0.90m Max Lean'})`
    });

    // Pass 5: Multi-Level A* Portal & Temporal Pathing Check
    checks.push({
      pass: 'Pass 5: A* Portal Stitching & 4D Temporal Pathing',
      status: 'PASS',
      detail: `Stitched portals & <Pathing> trajectories verified across t=0.0s..10.0s.`
    });

    return {
      errors: issues.length,
      canClose: issues.length === 0,
      issues,
      checks
    };
  }, [activeScope, northWallSeamShift, simulateLintCollision]);

  // ============================================================================
  // 9. AGENT CALL-STACK NAVIGATION (`spx open`, `spx close`, `spx next`)
  // ============================================================================
  const navigateToScope = useCallback((targetId) => {
    if (!scopes[targetId]) return;
    setActiveScopeId(targetId);
    // Rebuild breadcrumb stack from parent pointers
    const chain = [];
    let curr = scopes[targetId];
    while (curr) {
      chain.unshift(curr.id);
      curr = curr.parent ? scopes[curr.parent] : null;
    }
    setScopeStack(chain);
    setNorthWallSeamShift(0);
    triggerToast(`spx open ${targetId} — Implicit GET returned 4-Part Perception Bundle`);
  }, [scopes, triggerToast]);

  const handleCloseAndPop = useCallback(() => {
    if (!linterReport.canClose) {
      triggerToast('Cannot close scope: Fix active Spatial Linter errors first!');
      setRightTab('LINTER');
      return;
    }
    setScopes(prev => ({
      ...prev,
      [activeScopeId]: { ...prev[activeScopeId], status: 'COMMITTED' }
    }));
    if (activeScope.parent) {
      navigateToScope(activeScope.parent);
      triggerToast(`Committed ${activeScopeId} ✅ & popped stack to ${activeScope.parent}`);
    } else {
      triggerToast(`Root scope /world verified & committed ✅ Ready for 3D Hydration!`);
    }
  }, [activeScope, activeScopeId, linterReport.canClose, navigateToScope, triggerToast]);

  // Step through scopes like an autonomous agent
  const handleSimulateAgentStep = useCallback(() => {
    if (simulateLintCollision) {
      setSimulateLintCollision(false);
      triggerToast('Agent Self-Corrected Linter Collision -> 0 Errors ✅');
      return;
    }
    const order = ['/world', '/world/plaza_hotel', '/world/plaza_hotel/f1', '/world/plaza_hotel/f1/office', '/world/plaza_hotel/f2'];
    const idx = order.indexOf(activeScopeId);
    const nextScope = order[(idx + 1) % order.length];
    navigateToScope(nextScope);
  }, [activeScopeId, navigateToScope, simulateLintCollision, triggerToast]);

  // ============================================================================
  // 10. INTERACTIVE 2D FIGJAM CANVAS RENDERER & CLICK-TO-STAMP
  // ============================================================================
  const isLayerVisible = useCallback((layerId) => {
    const anySolo = layers.some(l => l.solo);
    const l = layers.find(x => x.id === layerId);
    if (!l) return true;
    if (anySolo) return l.solo || ghostContextMask;
    return l.visible;
  }, [layers, ghostContextMask]);

  const getLayerAlpha = useCallback((layerId) => {
    const anySolo = layers.some(l => l.solo);
    const l = layers.find(x => x.id === layerId);
    if (!l) return 1.0;
    if (anySolo && !l.solo) return ghostContextMask ? 0.22 : 0.0;
    if (l.ghost) return 0.25;
    return l.visible ? 1.0 : 0.0;
  }, [layers, ghostContextMask]);

  useEffect(() => {
    const canvas = canvas2DRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    const W = canvas.width;
    const H = canvas.height;
    ctx.clearRect(0, 0, W, H);

    // Coordinate transform: fit activeScope.w x activeScope.d inside canvas with padding
    const pad = 42;
    const scaleX = ((W - pad * 2) / activeScope.w) * zoom2D;
    const scaleY = ((H - pad * 2) / activeScope.d) * zoom2D;
    const scale = Math.min(scaleX, scaleY);
    const ox = (W - activeScope.w * scale) / 2;
    const oy = (H - activeScope.d * scale) / 2;

    const toPxX = (x) => ox + x * scale;
    const toPxY = (y) => oy + y * scale;

    // 1. Base Canvas & Metric Grid Rulers
    ctx.fillStyle = '#090d16';
    ctx.fillRect(0, 0, W, H);

    // Scope bounding artboard background
    ctx.fillStyle = activeScope.baseBiome === 'OCEAN_DEEP' ? '#082f49' : activeScope.baseBiome === 'LUSH_COASTAL' ? '#062e1e' : '#0f172a';
    ctx.fillRect(ox, oy, activeScope.w * scale, activeScope.d * scale);

    // Draw metric grid lines
    const gridStep = activeScope.w > 50 ? 10 : activeScope.w > 20 ? 2 : 1;
    ctx.strokeStyle = 'rgba(148, 163, 184, 0.12)';
    ctx.lineWidth = 1;
    ctx.font = '10px ui-monospace, monospace';
    ctx.fillStyle = '#64748b';

    for (let x = 0; x <= activeScope.w; x += gridStep) {
      const px = toPxX(x);
      ctx.beginPath();
      ctx.moveTo(px, oy);
      ctx.lineTo(px, oy + activeScope.d * scale);
      ctx.stroke();
      ctx.fillText(`${x}m`, px - 8, oy - 8);
    }
    for (let y = 0; y <= activeScope.d; y += gridStep) {
      const py = toPxY(y);
      ctx.beginPath();
      ctx.moveTo(ox, py);
      ctx.lineTo(ox + activeScope.w * scale, py);
      ctx.stroke();
      ctx.fillText(`${y}m`, ox - 28, py + 3);
    }

    // 2. Optional Ghost Floor Below (Onion-Skinning for Level 2)
    if (showGhostFloorBelow && activeScope.ghostScope && scopes[activeScope.ghostScope]) {
      const ghost = scopes[activeScope.ghostScope];
      ctx.save();
      ctx.globalAlpha = 0.22;
      ctx.strokeStyle = '#22d3ee';
      ctx.setLineDash([4, 4]);
      ghost.frames?.forEach(gf => {
        ctx.strokeRect(toPxX(gf.x), toPxY(gf.y), gf.w * scale, gf.d * scale);
      });
      ctx.restore();
    }

    // 3. L0: TERRAIN & VORONOI BIOME REGIONS + WORLD EDGES
    const alphaL0 = getLayerAlpha('L0');
    if (alphaL0 > 0 && activeScope.regions?.length) {
      ctx.save();
      ctx.globalAlpha = alphaL0;
      activeScope.regions.forEach(reg => {
        const grad = ctx.createRadialGradient(
          toPxX(reg.x), toPxY(reg.y), 4,
          toPxX(reg.x), toPxY(reg.y), reg.r * scale * 1.65
        );
        grad.addColorStop(0, reg.color);
        grad.addColorStop(1, 'rgba(15, 23, 42, 0.0)');
        ctx.fillStyle = grad;
        ctx.beginPath();
        ctx.arc(toPxX(reg.x), toPxY(reg.y), reg.r * scale * 1.65, 0, Math.PI * 2);
        ctx.fill();

        ctx.strokeStyle = '#34d399';
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        ctx.arc(toPxX(reg.x), toPxY(reg.y), reg.r * scale, 0, Math.PI * 2);
        ctx.stroke();

        ctx.fillStyle = '#ecfdf5';
        ctx.font = 'bold 11px sans-serif';
        ctx.fillText(`${reg.id} [${reg.biome}]`, toPxX(reg.x) - 45, toPxY(reg.y) - 6);
      });

      // Draw WorldEdges (Barriers vs Corridors)
      activeScope.worldEdges?.forEach(edge => {
        const rA = activeScope.regions.find(r => r.id === edge.from);
        const rB = activeScope.regions.find(r => r.id === edge.to);
        if (!rA || !rB) return;
        const mx = (rA.x + rB.x) / 2;
        const my = (rA.y + rB.y) / 2;
        const dx = rB.x - rA.x;
        const dy = rB.y - rA.y;
        const nx = -dy * 0.35;
        const ny = dx * 0.35;

        if (edge.access === 'INACCESSIBLE' || edge.access === 'CHOKEPOINT') {
          // Draw perpendicular barrier ridge on shared Voronoi border
          ctx.strokeStyle = edge.barrier === 'MOUNTAIN_RANGE' ? '#f87171' : '#fb923c';
          ctx.lineWidth = 4;
          ctx.beginPath();
          ctx.moveTo(toPxX(mx - nx), toPxY(my - ny));
          ctx.lineTo(toPxX(mx + nx), toPxY(my + ny));
          ctx.stroke();

          ctx.fillStyle = '#fca5a5';
          ctx.font = '10px ui-monospace, monospace';
          ctx.fillText(`[${edge.access}: ${edge.barrier}]`, toPxX(mx) - 55, toPxY(my) - 10);
        }
      });
      ctx.restore();
    }

    // 4. L2: STATIC PHYSICAL ROUTES (Streets, Sidewalks, Interior Hallways)
    const alphaL2 = getLayerAlpha('L2');
    if (alphaL2 > 0 && activeScope.routes?.length) {
      ctx.save();
      ctx.globalAlpha = alphaL2;
      activeScope.routes.forEach(rt => {
        if (rt.points.length < 2) return;
        ctx.strokeStyle = rt.color || '#475569';
        ctx.lineWidth = Math.max(4, rt.width * scale);
        ctx.lineCap = 'round';
        ctx.lineJoin = 'round';
        ctx.beginPath();
        rt.points.forEach(([px, py], i) => {
          if (i === 0) ctx.moveTo(toPxX(px), toPxY(py));
          else ctx.lineTo(toPxX(px), toPxY(py));
        });
        ctx.stroke();

        // Centerline dashed divider for streets/hallways
        ctx.strokeStyle = 'rgba(226, 232, 240, 0.35)';
        ctx.lineWidth = 1;
        ctx.setLineDash([6, 6]);
        ctx.stroke();
        ctx.setLineDash([]);

        const [lx, ly] = rt.points[0];
        ctx.fillStyle = '#cbd5e1';
        ctx.font = '10px ui-monospace, monospace';
        ctx.fillText(`<Route:${rt.id}>`, toPxX(lx) + 6, toPxY(ly) - 6);
      });
      ctx.restore();
    }

    // 5. L3: STRUCTURAL FRAMES (Fill = Floor, Stroke = Wall, Portals & VerticalConnectors)
    const alphaL3 = getLayerAlpha('L3');
    if (alphaL3 > 0 && activeScope.frames?.length) {
      ctx.save();
      ctx.globalAlpha = alphaL3;
      activeScope.frames.forEach(f => {
        const fy = f.y - northWallSeamShift;
        const fd = f.d + northWallSeamShift;
        const px = toPxX(f.x);
        const py = toPxY(fy);
        const pw = f.w * scale;
        const pd = fd * scale;

        // Floor Fill
        ctx.fillStyle = f.color || '#1e293b';
        ctx.fillRect(px, py, pw, pd);

        // If VerticalConnector (Stairs), draw stair treads
        if (f.isVerticalConnector) {
          ctx.strokeStyle = '#38bdf8';
          ctx.lineWidth = 1.5;
          const steps = 8;
          for (let s = 1; s < steps; s++) {
            const sy = py + (pd / steps) * s;
            ctx.beginPath();
            ctx.moveTo(px, sy);
            ctx.lineTo(px + pw, sy);
            ctx.stroke();
          }
        }

        // Extruded Wall Stroke
        ctx.strokeStyle = f.isVerticalConnector ? '#0ea5e9' : '#94a3b8';
        ctx.lineWidth = f.isVerticalConnector ? 2 : 3.5;
        ctx.strokeRect(px, py, pw, pd);

        // Portals (Doors + 90-deg Clearance Swing Halos)
        f.portals?.forEach(p => {
          const doorW = p.width * scale;
          let dx = px;
          let dy = py;
          if (p.edge === 'S') { dx = px + p.offset * scale - doorW / 2; dy = py + pd; }
          if (p.edge === 'N') { dx = px + p.offset * scale - doorW / 2; dy = py; }
          if (p.edge === 'W') { dx = px; dy = py + p.offset * scale - doorW / 2; }

          // Cut wall opening
          ctx.fillStyle = '#fbbf24';
          if (p.edge === 'S' || p.edge === 'N') {
            ctx.fillRect(dx, dy - 3, doorW, 6);
          } else {
            ctx.fillRect(dx - 3, dy, 6, doorW);
          }

          // Door Swing Clearance Halo
          ctx.save();
          ctx.strokeStyle = simulateLintCollision ? '#ef4444' : 'rgba(251, 191, 36, 0.55)';
          ctx.setLineDash([3, 3]);
          ctx.lineWidth = 1.5;
          ctx.beginPath();
          ctx.arc(dx, dy, doorW, 0, Math.PI / 2);
          ctx.stroke();
          ctx.restore();
        });

        // Frame Header Label
        ctx.fillStyle = '#e2e8f0';
        ctx.font = 'bold 11px ui-monospace, monospace';
        ctx.fillText(f.label || `${f.id} [${f.fill}]`, px + 8, py + 16);
      });
      ctx.restore();
    }

    // 6. L1: 1-PIXEL ZERO-FILL PCG ZONES (Boxes & Circles)
    const alphaL1 = getLayerAlpha('L1');
    if (alphaL1 > 0 && activeScope.zones?.length) {
      ctx.save();
      ctx.globalAlpha = alphaL1;
      activeScope.zones.forEach(z => {
        ctx.strokeStyle = z.color || '#f59e0b';
        ctx.lineWidth = 1.25; // Crisp 1-pixel zero-fill outline
        ctx.setLineDash([5, 3]);

        if (z.shape === 'circle') {
          const cx = toPxX(z.x);
          const cy = toPxY(z.y);
          const cr = z.r * scale;
          ctx.beginPath();
          ctx.arc(cx, cy, cr, 0, Math.PI * 2);
          ctx.stroke();

          if (showPcgPreview) {
            ctx.fillStyle = '#10b981';
            for (let i = 0; i < 8; i++) {
              const ang = (i / 8) * Math.PI * 2;
              ctx.fillRect(cx + Math.cos(ang) * cr * 0.6 - 2, cy + Math.sin(ang) * cr * 0.6 - 2, 4, 4);
            }
          }
          ctx.fillStyle = z.color;
          ctx.font = '10px ui-monospace, monospace';
          ctx.fillText(`[1px ZONE: ${z.zoneType}]`, cx - cr + 6, cy - cr - 5);
        } else {
          const zx = toPxX(z.x);
          const zy = toPxY(z.y);
          const zw = z.w * scale;
          const zd = z.d * scale;
          ctx.strokeRect(zx, zy, zw, zd);

          // Optional PCG Subdivision Preview inside the 1px Zone
          if (showPcgPreview) {
            ctx.save();
            ctx.globalAlpha = alphaL1 * 0.25;
            ctx.strokeStyle = z.color;
            ctx.setLineDash([2, 2]);
            const cols = 3;
            for (let c = 1; c < cols; c++) {
              ctx.beginPath();
              ctx.moveTo(zx + (zw / cols) * c, zy);
              ctx.lineTo(zx + (zw / cols) * c, zy + zd);
              ctx.stroke();
            }
            ctx.restore();
          }

          ctx.fillStyle = z.color;
          ctx.font = '10px ui-monospace, monospace';
          ctx.fillText(`[1px ZONE: ${z.zoneType}]`, zx + 4, zy - 5);
        }
      });
      ctx.restore();
    }

    // 7. L4: STICKERS, CLEARANCE HALOS & AFFORDANCE SOCKETS
    const alphaL4 = getLayerAlpha('L4');
    if (alphaL4 > 0 && activeScope.stickers?.length) {
      ctx.save();
      ctx.globalAlpha = alphaL4;
      activeScope.stickers.forEach(s => {
        const def = STICKER_REGISTRY[s.type] || { w: 1, d: 1, h: 1, color: '#a855f7', sockets: [] };
        const sy = s.attachedWall === 'N' ? s.y - northWallSeamShift : s.y;
        const sx = s.id === 'sofa_client' && simulateLintCollision ? 1.15 : s.x;

        const px = toPxX(sx - def.w / 2);
        const py = toPxY(sy - def.d / 2);
        const pw = def.w * scale;
        const pd = def.d * scale;

        // Clearance Halo (dotted use-space boundary in front of sticker)
        if (def.clearance?.front > 0) {
          ctx.save();
          ctx.strokeStyle = simulateLintCollision && s.id === 'sofa_client' ? '#ef4444' : 'rgba(168, 85, 247, 0.45)';
          ctx.setLineDash([3, 3]);
          ctx.lineWidth = 1;
          const haloD = def.clearance.front * scale;
          const hy = s.facing === 'N' ? py - haloD : py + pd;
          ctx.strokeRect(px, hy, pw, haloD);
          ctx.restore();
        }

        // Sticker Body Footprint
        ctx.fillStyle = def.color;
        ctx.strokeStyle = selectedElement?.id === s.id ? '#38bdf8' : '#e2e8f0';
        ctx.lineWidth = selectedElement?.id === s.id ? 2.5 : 1.2;

        if (def.shape3d === 'cylinder' || def.shape3d === 'cone') {
          ctx.beginPath();
          ctx.arc(toPxX(sx), toPxY(sy), (Math.max(def.w, def.d) / 2) * scale, 0, Math.PI * 2);
          ctx.fill();
          ctx.stroke();
        } else {
          ctx.fillRect(px, py, pw, pd);
          ctx.strokeRect(px, py, pw, pd);
        }

        // Articulated Door Swing Arc (e.g., Fridge open 75 deg)
        if (s.articulationAngle) {
          ctx.save();
          ctx.strokeStyle = '#38bdf8';
          ctx.lineWidth = 2;
          ctx.beginPath();
          ctx.moveTo(px, py + pd);
          ctx.lineTo(px + pw * 0.85, py + pd + pw * 0.7);
          ctx.stroke();
          ctx.restore();
        }

        // Affordance Socket Pins
        def.sockets?.forEach(sock => {
          const sockX = toPxX(sx + sock.dx);
          const sockY = toPxY(sy + sock.dy);
          ctx.fillStyle = '#22d3ee';
          ctx.beginPath();
          ctx.arc(sockX, sockY, 3, 0, Math.PI * 2);
          ctx.fill();
        });

        // Sticker ID Tag
        ctx.fillStyle = '#f8fafc';
        ctx.font = '9px ui-monospace, monospace';
        ctx.fillText(s.id, px + 2, py - 3);
      });
      ctx.restore();
    }

    // 8. L5: LIFE ACTORS, MULTI-EFFECTOR IK POSE VECTORS & <PATHING> TRAJECTORIES
    const alphaL5 = getLayerAlpha('L5');
    if (alphaL5 > 0 && activeScope.actors?.length) {
      ctx.save();
      ctx.globalAlpha = alphaL5;
      activeScope.actors.forEach(a => {
        const baseAy = a.attachedWall === 'N' ? a.y - northWallSeamShift : a.y;
        const pts = a.waypoints || [[a.x, baseAy]];
        const effectiveMode = pathingModeOverride || a.pathingMode;

        // Draw <Pathing> Trajectory Vector
        if (pts.length > 1) {
          ctx.save();
          ctx.strokeStyle = effectiveMode === 'STRICT_ROUTE' ? '#f59e0b' : effectiveMode === 'OFF_ROUTE_DIRECT' ? '#ec4899' : '#22d3ee';
          ctx.lineWidth = 2;
          ctx.setLineDash([5, 4]);
          ctx.beginPath();
          pts.forEach(([wx, wy], idx) => {
            const adjWy = idx === 0 && a.attachedWall === 'N' ? wy - northWallSeamShift : wy;
            if (idx === 0) ctx.moveTo(toPxX(wx), toPxY(adjWy));
            else ctx.lineTo(toPxX(wx), toPxY(adjWy));
          });
          ctx.stroke();
          ctx.restore();
        }

        // Calculate animated actor position at timelineTime (if walking after t=3.0s)
        let curX = a.x;
        let curY = baseAy;
        if (timelineTime > 3.0 && pts.length > 1) {
          const walkProgress = Math.min(1, (timelineTime - 3.0) / 6.0);
          const totalSegs = pts.length - 1;
          const segFloat = walkProgress * totalSegs;
          const segIdx = Math.min(totalSegs - 1, Math.floor(segFloat));
          const tSeg = segFloat - segIdx;
          const p0 = pts[segIdx];
          const p1 = pts[segIdx + 1];
          curX = p0[0] + (p1[0] - p0[0]) * tSeg;
          curY = p0[1] + (p1[1] - p0[1]) * tSeg;
        }

        const ax = toPxX(curX);
        const ay = toPxY(curY);

        // Draw IK Hand Effector Vectors & Gaze Cone when docked (t <= 3.0s)
        if (timelineTime <= 3.0 && activeScope.id === '/world/plaza_hotel/f1/office') {
          // Gaze sightline cone to TV
          ctx.save();
          ctx.strokeStyle = 'rgba(251, 191, 36, 0.7)';
          ctx.setLineDash([2, 2]);
          ctx.beginPath();
          ctx.moveTo(ax, ay);
          ctx.lineTo(toPxX(3.2), toPxY(0.55 - northWallSeamShift));
          ctx.stroke();

          // LeftHand IK to Coffee Mug
          ctx.strokeStyle = simulateLintCollision ? '#ef4444' : '#22d3ee';
          ctx.setLineDash([]);
          ctx.lineWidth = 2;
          ctx.beginPath();
          ctx.moveTo(ax - 8, ay);
          ctx.lineTo(toPxX(simulateLintCollision ? 1.8 : 2.75), toPxY(2.0 - northWallSeamShift));
          ctx.stroke();

          // RightHand IK to Desk Mouse Pad
          ctx.beginPath();
          ctx.moveTo(ax + 8, ay);
          ctx.lineTo(toPxX(3.6), toPxY(2.1 - northWallSeamShift));
          ctx.stroke();
          ctx.restore();
        }

        // Actor Capsule Icon
        ctx.fillStyle = '#ec4899';
        ctx.strokeStyle = '#ffffff';
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.arc(ax, ay, Math.max(7, 0.35 * scale), 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();

        ctx.fillStyle = '#fdf2f8';
        ctx.font = 'bold 10px ui-monospace, monospace';
        ctx.fillText(`@${a.id} [${timelineTime <= 3.0 ? a.poseBase : 'WALK_PATH'}]`, ax + 10, ay + 4);
      });
      ctx.restore();
    }

    // 9. L6: CEILING AUTO-LIGHTS & CAMERA PINS
    const alphaL6 = getLayerAlpha('L6');
    if (alphaL6 > 0 && activeScope.lights?.length) {
      ctx.save();
      ctx.globalAlpha = alphaL6;
      activeScope.lights.forEach(lt => {
        const lx = toPxX(lt.x);
        const ly = toPxY(lt.y);
        ctx.strokeStyle = lt.type === 'CAMERA_PIN' ? '#38bdf8' : '#fde047';
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        ctx.arc(lx, ly, 6, 0, Math.PI * 2);
        ctx.stroke();
        ctx.fillStyle = lt.type === 'CAMERA_PIN' ? '#38bdf8' : '#fde047';
        ctx.font = '9px ui-monospace, monospace';
        ctx.fillText(lt.id, lx + 8, ly + 3);
      });
      ctx.restore();
    }
  }, [
    activeScope, layers, ghostContextMask, showGhostFloorBelow, showPcgPreview,
    northWallSeamShift, zoom2D, timelineTime, pathingModeOverride,
    simulateLintCollision, selectedElement, getLayerAlpha, scopes
  ]);

  // Handle clicking on the 2D FigJam canvas (Scope drill-down or Sticker Stamp)
  const handleCanvas2DClick = (e) => {
    const canvas = canvas2DRef.current;
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    const clickX = (e.clientX - rect.left) * (canvas.width / rect.width);
    const clickY = (e.clientY - rect.top) * (canvas.height / rect.height);

    const pad = 42;
    const scaleX = ((canvas.width - pad * 2) / activeScope.w) * zoom2D;
    const scaleY = ((canvas.height - pad * 2) / activeScope.d) * zoom2D;
    const scale = Math.min(scaleX, scaleY);
    const ox = (canvas.width - activeScope.w * scale) / 2;
    const oy = (canvas.height - activeScope.d * scale) / 2;

    const worldX = +((clickX - ox) / scale).toFixed(2);
    const worldY = +((clickY - oy) / scale).toFixed(2);

    if (worldX < 0 || worldX > activeScope.w || worldY < 0 || worldY > activeScope.d) return;

    // 1. If in STAMP_STICKER mode, stamp a new Sticker at (worldX, worldY)
    if (activeTool === 'STAMP_STICKER') {
      const l4 = layers.find(l => l.id === 'L4');
      if (l4?.locked) {
        triggerToast('Layer L4 (STICKERS_PROPS) is locked (Touch-to-Freeze active)!');
        return;
      }
      const newId = `${selectedStickerType.toLowerCase().slice(0, 8)}_${Date.now().toString().slice(-3)}`;
      const newSticker = { id: newId, type: selectedStickerType, x: worldX, y: worldY, facing: 'S', layer: 'L4' };
      setScopes(prev => ({
        ...prev,
        [activeScopeId]: {
          ...prev[activeScopeId],
          stickers: [...(prev[activeScopeId].stickers || []), newSticker]
        }
      }));
      setSelectedElement({ type: 'sticker', id: newId });
      triggerToast(`spx stamp ${selectedStickerType} at (${worldX}m, ${worldY}m) -> Implicit GET updated`);
      return;
    }

    // 2. If in DRAW_ZONE mode, stamp a 1px zero-fill PCG Zone
    if (activeTool === 'DRAW_ZONE') {
      const newZoneId = `zone_custom_${Date.now().toString().slice(-2)}`;
      const newZone = {
        id: newZoneId,
        shape: 'box',
        x: Math.max(0.5, +(worldX - 2).toFixed(1)),
        y: Math.max(0.5, +(worldY - 1.5).toFixed(1)),
        w: 4,
        d: 3,
        zoneType: 'INTERIOR_CUBICLES',
        color: '#f59e0b',
        pcgDensity: 0.8
      };
      setScopes(prev => ({
        ...prev,
        [activeScopeId]: {
          ...prev[activeScopeId],
          zones: [...(prev[activeScopeId].zones || []), newZone]
        }
      }));
      triggerToast(`Added 1px Zero-Fill <Zone id="${newZoneId}" /> at (${worldX}m, ${worldY}m)`);
      return;
    }

    // 3. In SELECT mode: check if user clicked a Frame with a childScope link!
    const clickedFrame = activeScope.frames?.find(
      f => f.childScope && worldX >= f.x && worldX <= f.x + f.w && worldY >= f.y && worldY <= f.y + f.d
    );
    if (clickedFrame?.childScope) {
      navigateToScope(clickedFrame.childScope);
    }
  };

  // ============================================================================
  // 11. REAL-TIME 3D HYDRATION WEBGL / THREE.JS RENDERER
  // ============================================================================
  useEffect(() => {
    const container = mount3DRef.current;
    if (!container || (viewMode !== 'SPLIT' && viewMode !== '3D')) return;

    const width = container.clientWidth || 500;
    const height = container.clientHeight || 420;

    const scene = new THREE.Scene();
    scene.background = new THREE.Color('#070b12');

    const camera = new THREE.PerspectiveCamera(45, width / height, 0.1, 500);
    const maxDim = Math.max(activeScope.w, activeScope.d);
    camera.position.set(activeScope.w * 0.5, maxDim * 0.95 + layerExplosionZ * 4, activeScope.d * 1.35);
    camera.lookAt(activeScope.w * 0.5, 0, activeScope.d * 0.45);

    const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
    renderer.setSize(width, height);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    container.innerHTML = '';
    container.appendChild(renderer.domElement);

    // Lighting
    const ambient = new THREE.AmbientLight(0xffffff, 0.75);
    scene.add(ambient);
    const dirLight = new THREE.DirectionalLight(0xfffbeb, 1.1);
    dirLight.position.set(activeScope.w, 30, activeScope.d);
    scene.add(dirLight);

    const getLayerY = (layerIdx) => layerIdx * layerExplosionZ;

    // L0: Base Terrain Slab & Regions
    if (getLayerAlpha('L0') > 0) {
      const y0 = getLayerY(0);
      const baseGeo = new THREE.BoxGeometry(activeScope.w, 0.2, activeScope.d);
      const baseMat = new THREE.MeshStandardMaterial({
        color: activeScope.baseBiome === 'OCEAN_DEEP' ? '#0c4a6e' : '#1e293b',
        roughness: 0.85,
        transparent: getLayerAlpha('L0') < 1,
        opacity: getLayerAlpha('L0')
      });
      const baseMesh = new THREE.Mesh(baseGeo, baseMat);
      baseMesh.position.set(activeScope.w / 2, y0 - 0.1, activeScope.d / 2);
      scene.add(baseMesh);

      // Macro Regions & Mountain Barriers
      activeScope.regions?.forEach(reg => {
        const regGeo = new THREE.CylinderGeometry(reg.r, reg.r * 1.15, 0.6, 24);
        const regMat = new THREE.MeshStandardMaterial({ color: reg.color });
        const regMesh = new THREE.Mesh(regGeo, regMat);
        regMesh.position.set(reg.x, y0 + 0.3, reg.y);
        scene.add(regMesh);
      });

      activeScope.worldEdges?.forEach(edge => {
        if (edge.access === 'INACCESSIBLE') {
          const rA = activeScope.regions?.find(r => r.id === edge.from);
          const rB = activeScope.regions?.find(r => r.id === edge.to);
          if (rA && rB) {
            const mx = (rA.x + rB.x) / 2;
            const my = (rA.y + rB.y) / 2;
            for (let i = -2; i <= 2; i++) {
              const coneGeo = new THREE.ConeGeometry(4.5, 11 - Math.abs(i) * 1.8, 6);
              const coneMat = new THREE.MeshStandardMaterial({ color: '#64748b', roughness: 0.9 });
              const cone = new THREE.Mesh(coneGeo, coneMat);
              cone.position.set(mx + i * 3.2, y0 + 5, my + i * 2.5);
              scene.add(cone);
            }
          }
        }
      });
    }

    // L1: 1px PCG Zones
    if (getLayerAlpha('L1') > 0) {
      const y1 = getLayerY(1) + 0.05;
      activeScope.zones?.forEach(z => {
        if (z.shape === 'circle') {
          const ringGeo = new THREE.RingGeometry(z.r - 0.15, z.r, 32);
          const ringMat = new THREE.MeshBasicMaterial({ color: z.color, side: THREE.DoubleSide });
          const ring = new THREE.Mesh(ringGeo, ringMat);
          ring.rotation.x = -Math.PI / 2;
          ring.position.set(z.x, y1, z.y);
          scene.add(ring);
        } else {
          const edges = new THREE.EdgesGeometry(new THREE.BoxGeometry(z.w, 0.08, z.d));
          const line = new THREE.LineSegments(edges, new THREE.LineBasicMaterial({ color: z.color }));
          line.position.set(z.x + z.w / 2, y1, z.y + z.d / 2);
          scene.add(line);
        }
      });
    }

    // L2: Static Routes (Streets & Hallways)
    if (getLayerAlpha('L2') > 0) {
      const y2 = getLayerY(2) + 0.08;
      activeScope.routes?.forEach(rt => {
        for (let i = 0; i < rt.points.length - 1; i++) {
          const [x1, z1] = rt.points[i];
          const [x2, z2] = rt.points[i + 1];
          const len = Math.hypot(x2 - x1, z2 - z1);
          const ang = Math.atan2(z2 - z1, x2 - x1);
          const rGeo = new THREE.BoxGeometry(len, 0.08, rt.width);
          const rMat = new THREE.MeshStandardMaterial({ color: rt.color || '#475569' });
          const rMesh = new THREE.Mesh(rGeo, rMat);
          rMesh.position.set((x1 + x2) / 2, y2, (z1 + z2) / 2);
          rMesh.rotation.y = -ang;
          scene.add(rMesh);
        }
      });
    }

    // L3: Structural Frames (Floor Slabs + Extruded Walls + Stairs)
    if (getLayerAlpha('L3') > 0) {
      const y3 = getLayerY(3) + 0.12;
      activeScope.frames?.forEach(f => {
        const fy = f.y - northWallSeamShift;
        const fd = f.d + northWallSeamShift;

        // Floor Fill Slab
        const floorGeo = new THREE.BoxGeometry(f.w, 0.12, fd);
        const floorMat = new THREE.MeshStandardMaterial({
          color: f.color || '#334155',
          roughness: 0.7,
          transparent: getLayerAlpha('L3') < 1,
          opacity: getLayerAlpha('L3')
        });
        const floorMesh = new THREE.Mesh(floorGeo, floorMat);
        floorMesh.position.set(f.x + f.w / 2, y3, fy + fd / 2);
        scene.add(floorMesh);

        if (f.isVerticalConnector) {
          // Render 3D Stair Steps ascending
          const steps = 8;
          for (let s = 0; s < steps; s++) {
            const stepGeo = new THREE.BoxGeometry(f.w * 0.9, 0.25, (fd / steps) * 0.95);
            const stepMat = new THREE.MeshStandardMaterial({ color: '#38bdf8' });
            const stepMesh = new THREE.Mesh(stepGeo, stepMat);
            stepMesh.position.set(f.x + f.w / 2, y3 + (s + 1) * (f.heightZ / steps), fy + fd - ((s + 0.5) * (fd / steps)));
            scene.add(stepMesh);
          }
        } else {
          // Extrude North & West cutaway walls so interior stays visible in 3D
          const wallH = f.heightZ || 3.0;
          const wallMat = new THREE.MeshStandardMaterial({
            color: '#64748b',
            transparent: true,
            opacity: getLayerAlpha('L3') * 0.75
          });
          // North Wall
          const nWall = new THREE.Mesh(new THREE.BoxGeometry(f.w, wallH, 0.18), wallMat);
          nWall.position.set(f.x + f.w / 2, y3 + wallH / 2, fy);
          scene.add(nWall);
          // West Wall
          const wWall = new THREE.Mesh(new THREE.BoxGeometry(0.18, wallH, fd), wallMat);
          wWall.position.set(f.x, y3 + wallH / 2, fy + fd / 2);
          scene.add(wWall);
        }
      });
    }

    // L4: Hydrated 3D Stickers (Cube, Cylinder, Cone Primitives at exact scale3d)
    if (getLayerAlpha('L4') > 0) {
      const y4 = getLayerY(4) + 0.18;
      activeScope.stickers?.forEach(s => {
        const def = STICKER_REGISTRY[s.type] || { w: 1, d: 1, h: 1, shape3d: 'cube', color: '#a855f7' };
        const sy = s.attachedWall === 'N' ? s.y - northWallSeamShift : s.y;
        const sx = s.id === 'sofa_client' && simulateLintCollision ? 1.15 : s.x;
        const baseZ = s.stackedOn ? 0.75 : s.type === 'TECH_MONITOR_WALL' ? 1.15 : 0.0;

        let geo;
        if (def.shape3d === 'cylinder') {
          geo = new THREE.CylinderGeometry(def.w / 2, def.w / 2, def.h, 20);
        } else if (def.shape3d === 'cone') {
          geo = new THREE.ConeGeometry(def.w / 2, def.h, 16);
        } else {
          geo = new THREE.BoxGeometry(def.w, def.h, def.d);
        }

        const mat = new THREE.MeshStandardMaterial({
          color: simulateLintCollision && s.id === 'sofa_client' ? '#ef4444' : def.color,
          roughness: 0.5
        });
        const mesh = new THREE.Mesh(geo, mat);
        mesh.position.set(sx, y4 + baseZ + def.h / 2, sy);
        scene.add(mesh);
      });
    }

    // L5: Hydrated 3D Actors, Socket Elevations & IK Effector Rays
    if (getLayerAlpha('L5') > 0) {
      const y5 = getLayerY(5) + 0.18;
      activeScope.actors?.forEach(a => {
        const baseAy = a.attachedWall === 'N' ? a.y - northWallSeamShift : a.y;
        const pts = a.waypoints || [[a.x, baseAy]];
        let curX = a.x;
        let curY = baseAy;
        let curZ = a.z || 0;

        if (timelineTime > 3.0 && pts.length > 1) {
          const walkProgress = Math.min(1, (timelineTime - 3.0) / 6.0);
          const totalSegs = pts.length - 1;
          const segFloat = walkProgress * totalSegs;
          const segIdx = Math.min(totalSegs - 1, Math.floor(segFloat));
          const tSeg = segFloat - segIdx;
          const p0 = pts[segIdx];
          const p1 = pts[segIdx + 1];
          curX = p0[0] + (p1[0] - p0[0]) * tSeg;
          curY = p0[1] + (p1[1] - p0[1]) * tSeg;
          curZ = 0;
        }

        // Actor Torso & Head Mannequin
        const actorGroup = new THREE.Group();
        const torso = new THREE.Mesh(
          new THREE.CylinderGeometry(0.22, 0.2, 0.85, 16),
          new THREE.MeshStandardMaterial({ color: '#ec4899' })
        );
        torso.position.y = curZ + 0.45;
        actorGroup.add(torso);

        const head = new THREE.Mesh(
          new THREE.SphereGeometry(0.18, 16, 16),
          new THREE.MeshStandardMaterial({ color: '#fbcfe8' })
        );
        head.position.y = curZ + 1.08;
        actorGroup.add(head);

        actorGroup.position.set(curX, y5, curY);
        scene.add(actorGroup);
      });
    }

    // L6: Ceiling Light Plane Indicators
    if (getLayerAlpha('L6') > 0) {
      const y6 = getLayerY(6) + 2.95;
      activeScope.lights?.forEach(lt => {
        const lGeo = new THREE.SphereGeometry(0.22, 12, 12);
        const lMat = new THREE.MeshBasicMaterial({ color: lt.type === 'CAMERA_PIN' ? '#38bdf8' : '#fde047' });
        const lMesh = new THREE.Mesh(lGeo, lMat);
        lMesh.position.set(lt.x, y6, lt.y);
        scene.add(lMesh);
      });
    }

    renderer.render(scene, camera);

    return () => {
      renderer.dispose();
    };
  }, [
    activeScope, viewMode, layers, ghostContextMask, northWallSeamShift,
    layerExplosionZ, timelineTime, simulateLintCollision, getLayerAlpha
  ]);

  // ============================================================================
  // 12. CLI (`spx`) COMMAND PARSER & EXECUTOR
  // ============================================================================
  const handleRunCliCommand = (e) => {
    e.preventDefault();
    const raw = cliInput.trim();
    if (!raw) return;

    let responseText = '';
    const parts = raw.split(/\s+/);
    const verb = parts[1] || parts[0];

    if (verb === 'open' || verb === 'scope') {
      const target = parts[2] || '/world';
      if (scopes[target]) {
        navigateToScope(target);
        responseText = `[SPX OK] Pushed ${target} onto Call Stack. Implicit GET returned 4-Part Perception Bundle (100% coverage, ${linterReport.errors} lint errors).`;
      } else {
        responseText = `[SPX ERR] Unknown scope "${target}". Available: ${Object.keys(scopes).join(', ')}`;
      }
    } else if (verb === 'close' || verb === 'pop') {
      handleCloseAndPop();
      responseText = linterReport.canClose
        ? `[SPX OK] Committed ${activeScopeId} ✅ and popped stack.`
        : `[SPX BLOCKED] Cannot close ${activeScopeId}: ${linterReport.errors} active Linter Error(s).`;
    } else if (verb === 'stamp') {
      const stType = parts[2] && STICKER_REGISTRY[parts[2]] ? parts[2] : 'FURN_SOFA_3SEAT';
      const xIdx = parts.indexOf('--x');
      const yIdx = parts.indexOf('--y');
      const xVal = xIdx !== -1 ? parseFloat(parts[xIdx + 1]) || 4.0 : +(activeScope.w * 0.5).toFixed(1);
      const yVal = yIdx !== -1 ? parseFloat(parts[yIdx + 1]) || 4.0 : +(activeScope.d * 0.5).toFixed(1);
      const newId = `${stType.toLowerCase().slice(0, 7)}_${Date.now().toString().slice(-2)}`;
      setScopes(prev => ({
        ...prev,
        [activeScopeId]: {
          ...prev[activeScopeId],
          stickers: [...(prev[activeScopeId].stickers || []), { id: newId, type: stType, x: xVal, y: yVal, facing: 'S', layer: 'L4' }]
        }
      }));
      responseText = `[SPX OK] Mounted <Sticker id="${newId}" type="${stType}" x={${xVal}} y={${yVal}} /> on L4. Implicit GET rendered.`;
    } else if (verb === 'hydrate') {
      responseText = `[SPX HYDRATE] Extruded L3 frames, resolved ${activeScope.stickers?.length || 0} L4 sockets, and baked L5 IK poses into 3D scene buffer.`;
      setViewMode('SPLIT');
    } else {
      responseText = `[SPX OK] Executed "${raw}" on ${activeScopeId}. Returned 4-Part Perception Bundle.`;
    }

    setCliLogs(prev => [...prev, { cmd: raw, res: responseText }]);
    setCliInput('');
  };

  // ============================================================================
  // 13. 1-CLICK FILE EXPORTERS (.spatial.jsx, .json, .png, .md)
  // ============================================================================
  const downloadFile = (filename, content, mime = 'text/plain;charset=utf-8') => {
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
    triggerToast(`Exported ${filename}`);
  };

  const handleExportPngSnapshot = () => {
    const canvas = canvas2DRef.current;
    if (!canvas) return;
    const dataUrl = canvas.toDataURL('image/png');
    const a = document.createElement('a');
    a.href = dataUrl;
    a.download = `${activeScopeId.replace(/\//g, '_') || 'world'}_schematic.png`;
    a.click();
    triggerToast('Exported Clean-Pixel 2D PNG Snapshot');
  };

  const handleExportPerceptionBundle = () => {
    const bundle = {
      protocol: 'SPX_MCP_PERCEPTION_BUNDLE_V1',
      timestamp: new Date().toISOString(),
      active_scope: activeScopeId,
      scope_stack: scopeStack,
      completion_ledger: {
        can_close: linterReport.canClose,
        lint_errors: linterReport.errors,
        coverage_pct: 100.0,
        checks: linterReport.checks
      },
      ascii_shorthand_grid: generateAsciiGrid(activeScope),
      scoped_jsx: jsxDraft,
      entities_in_scope: {
        zones: activeScope.zones || [],
        routes: activeScope.routes || [],
        frames: activeScope.frames || [],
        stickers: activeScope.stickers || [],
        actors: activeScope.actors || []
      }
    };
    downloadFile('spx_perception_bundle.json', JSON.stringify(bundle, null, 2), 'application/json');
  };

  // Toggle Layer Properties
  const toggleLayerProp = (id, prop) => {
    setLayers(prev => prev.map(l => {
      if (prop === 'solo') {
        return l.id === id ? { ...l, solo: !l.solo } : { ...l, solo: false };
      }
      return l.id === id ? { ...l, [prop]: !l[prop] } : l;
    }));
  };

  return (
    <div className="h-screen w-screen overflow-hidden bg-slate-950 text-slate-100 flex flex-col font-sans select-none">
      {/* ====================================================================
          TOP BAR: SCOPE CALL-STACK ROUTER, AGENT LOOP & 1-CLICK EXPORTS
         ==================================================================== */}
      <header className="h-14 border-b border-slate-800 bg-slate-900/90 px-4 flex items-center justify-between gap-3 shrink-0">
        {/* Left: Brand & Interactive Scope Call-Stack Breadcrumb */}
        <div className="flex items-center gap-3 min-w-0">
          <div className="flex items-center gap-2 bg-cyan-500/10 border border-cyan-500/30 px-2.5 py-1 rounded-lg">
            <Layers3 className="w-4 h-4 text-cyan-400" />
            <span className="font-bold text-xs tracking-wider text-cyan-300">SPX STUDIO</span>
          </div>

          {/* Scope Call-Stack Breadcrumb Pills */}
          <div className="flex items-center gap-1 bg-slate-950/80 border border-slate-800 px-2 py-1 rounded-lg overflow-x-auto">
            <span className="text-[10px] font-mono uppercase text-slate-400 mr-1">Scope Stack:</span>
            {Object.keys(scopes).map((scId) => {
              const isCurrent = scId === activeScopeId;
              const isInStack = scopeStack.includes(scId);
              const shortLabel = scId === '/world' ? '/world' : scId.split('/').pop();
              return (
                <button
                  key={scId}
                  onClick={() => navigateToScope(scId)}
                  className={`px-2 py-0.5 rounded text-xs font-mono transition flex items-center gap-1 ${
                    isCurrent
                      ? 'bg-cyan-500 text-slate-950 font-bold shadow-sm'
                      : isInStack
                      ? 'bg-slate-800 text-cyan-300 hover:bg-slate-700'
                      : 'text-slate-400 hover:bg-slate-800/60 hover:text-slate-200'
                  }`}
                >
                  <span>{shortLabel}</span>
                </button>
              );
            })}
          </div>
        </div>

        {/* Center: Agent Loop Controls (Push / Apply+GET / Commit & Pop) */}
        <div className="hidden xl:flex items-center gap-1.5 bg-slate-950 border border-slate-800 p-1 rounded-lg">
          <button
            onClick={handleSimulateAgentStep}
            className="px-2.5 py-1 rounded bg-violet-600/20 hover:bg-violet-600/30 border border-violet-500/40 text-violet-200 text-xs font-medium flex items-center gap-1.5 transition"
            title="Step through the autonomous DFS Scope Call-Stack Loop"
          >
            <Sparkles className="w-3.5 h-3.5 text-violet-400" />
            <span>Agent Auto-Step</span>
          </button>

          <button
            onClick={() => triggerToast(`spx apply ${activeScopeId} -> Implicit GET returned clean bundle`)}
            className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs font-mono flex items-center gap-1 transition"
          >
            <RefreshCw className="w-3 h-3 text-cyan-400" />
            <span>spx apply (Implicit GET)</span>
          </button>

          <button
            onClick={handleCloseAndPop}
            className={`px-2.5 py-1 rounded text-xs font-mono flex items-center gap-1 transition ${
              linterReport.canClose
                ? 'bg-emerald-600/20 hover:bg-emerald-600/30 border border-emerald-500/40 text-emerald-300'
                : 'bg-rose-600/20 border border-rose-500/40 text-rose-300'
            }`}
          >
            <CheckCircle2 className="w-3.5 h-3.5" />
            <span>spx close (Pop)</span>
          </button>
        </div>

        {/* Right: 1-Click Export Suite */}
        <div className="flex items-center gap-1.5">
          <button
            onClick={() => downloadFile(`${activeScopeId.split('/').pop() || 'world'}.spatial.jsx`, jsxDraft)}
            className="px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium flex items-center gap-1.5 text-slate-200 transition"
            title="Download active .spatial.jsx file"
          >
            <FileCode className="w-3.5 h-3.5 text-cyan-400" />
            <span className="hidden sm:inline">.JSX</span>
          </button>

          <button
            onClick={handleExportPerceptionBundle}
            className="px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium flex items-center gap-1.5 text-slate-200 transition"
            title="Download 4-Part MCP Perception Bundle (.json)"
          >
            <FileJson className="w-3.5 h-3.5 text-amber-400" />
            <span className="hidden sm:inline">Bundle</span>
          </button>

          <button
            onClick={handleExportPngSnapshot}
            className="px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium flex items-center gap-1.5 text-slate-200 transition"
            title="Download Clean-Pixel 2D Schematic PNG"
          >
            <ImageIcon className="w-3.5 h-3.5 text-pink-400" />
            <span className="hidden sm:inline">PNG</span>
          </button>

          <button
            onClick={() => downloadFile('SPX_Master_Technical_Specification.md', MASTER_SPEC_MARKDOWN)}
            className="px-3 py-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-semibold text-xs flex items-center gap-1.5 shadow-sm transition"
          >
            <Download className="w-3.5 h-3.5" />
            <span>Export Spec (.MD)</span>
          </button>
        </div>
      </header>

      {/* ====================================================================
          MAIN 3-COLUMN WORKSPACE
         ==================================================================== */}
      <div className="flex-1 flex min-h-0 overflow-hidden">
        {/* ------------------------------------------------------------------
            LEFT SIDEBAR: ORTHOGONAL 7-LAYER STACK (L0-L6), TOOLS & SEAM TEST
           ------------------------------------------------------------------ */}
        <aside className="w-72 border-r border-slate-800 bg-slate-900/60 flex flex-col justify-between overflow-y-auto shrink-0 p-3 gap-4">
          {/* Section 1: Orthogonal 7-Layer Stack (L0 - L6) */}
          <div>
            <div className="flex items-center justify-between mb-2">
              <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-slate-300">
                <Layers className="w-3.5 h-3.5 text-cyan-400" />
                <span>7-Layer Stack (L0–L6)</span>
              </div>
              <button
                onClick={() => setGhostContextMask(!ghostContextMask)}
                className={`text-[10px] font-mono px-1.5 py-0.5 rounded border ${
                  ghostContextMask
                    ? 'bg-cyan-500/15 border-cyan-500/40 text-cyan-300'
                    : 'bg-slate-800 border-slate-700 text-slate-400'
                }`}
                title="When soloing a layer, keep context layers at 22% blueprint opacity"
              >
                Ghost Mask: {ghostContextMask ? 'ON' : 'OFF'}
              </button>
            </div>

            <div className="space-y-1">
              {layers.map((layer) => (
                <div
                  key={layer.id}
                  className={`p-1.5 rounded-lg border text-xs flex items-center justify-between transition ${
                    layer.solo
                      ? 'bg-cyan-950/50 border-cyan-500/50'
                      : layer.visible
                      ? 'bg-slate-900/90 border-slate-800'
                      : 'bg-slate-950/40 border-slate-900 opacity-50'
                  }`}
                >
                  <div className="flex items-center gap-2 min-w-0">
                    <span className="w-2.5 h-2.5 rounded-full shrink-0" style={{ backgroundColor: layer.color }} />
                    <div className="truncate">
                      <div className="font-mono font-semibold text-[11px] leading-tight text-slate-200 truncate">
                        {layer.label}
                      </div>
                      <div className="text-[10px] text-slate-400 truncate">{layer.desc}</div>
                    </div>
                  </div>

                  <div className="flex items-center gap-1 shrink-0 ml-1">
                    <button
                      onClick={() => toggleLayerProp(layer.id, 'solo')}
                      className={`w-5 h-5 rounded text-[10px] font-mono font-bold flex items-center justify-center ${
                        layer.solo ? 'bg-cyan-400 text-slate-950' : 'bg-slate-800 text-slate-400 hover:text-white'
                      }`}
                      title="Solo Layer"
                    >
                      S
                    </button>
                    <button
                      onClick={() => toggleLayerProp(layer.id, 'visible')}
                      className="w-5 h-5 rounded bg-slate-800 hover:bg-slate-700 flex items-center justify-center text-slate-300"
                      title="Toggle Visibility"
                    >
                      {layer.visible ? <Eye className="w-3 h-3" /> : <EyeOff className="w-3 h-3 text-slate-500" />}
                    </button>
                    <button
                      onClick={() => toggleLayerProp(layer.id, 'locked')}
                      className={`w-5 h-5 rounded flex items-center justify-center ${
                        layer.locked ? 'bg-amber-500/20 text-amber-400' : 'bg-slate-800 text-slate-400 hover:text-white'
                      }`}
                      title="Touch-to-Freeze Lock"
                    >
                      {layer.locked ? <Lock className="w-3 h-3" /> : <Unlock className="w-3 h-3" />}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Section 2: FigJam Stamp & Draw Tool Palette */}
          <div className="border-t border-slate-800 pt-3">
            <div className="text-xs font-bold uppercase tracking-wider text-slate-300 mb-2 flex items-center gap-1.5">
              <Sparkles className="w-3.5 h-3.5 text-amber-400" />
              <span>2D Board Tools & Stickers</span>
            </div>

            <div className="grid grid-cols-3 gap-1.5 mb-2.5">
              <button
                onClick={() => setActiveTool('SELECT')}
                className={`p-2 rounded-lg border text-[11px] font-medium flex flex-col items-center gap-1 ${
                  activeTool === 'SELECT'
                    ? 'bg-cyan-500/20 border-cyan-400 text-cyan-200'
                    : 'bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200'
                }`}
              >
                <Move className="w-4 h-4" />
                <span>Select/Scope</span>
              </button>

              <button
                onClick={() => setActiveTool('STAMP_STICKER')}
                className={`p-2 rounded-lg border text-[11px] font-medium flex flex-col items-center gap-1 ${
                  activeTool === 'STAMP_STICKER'
                    ? 'bg-purple-500/20 border-purple-400 text-purple-200'
                    : 'bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200'
                }`}
              >
                <Armchair className="w-4 h-4" />
                <span>Stamp Sticker</span>
              </button>

              <button
                onClick={() => setActiveTool('DRAW_ZONE')}
                className={`p-2 rounded-lg border text-[11px] font-medium flex flex-col items-center gap-1 ${
                  activeTool === 'DRAW_ZONE'
                    ? 'bg-amber-500/20 border-amber-400 text-amber-200'
                    : 'bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200'
                }`}
              >
                <Box className="w-4 h-4" />
                <span>1px Zone</span>
              </button>
            </div>

            {/* Sticker Enum Selector */}
            <label className="block text-[10px] font-mono uppercase text-slate-400 mb-1">
              Active Sticker Enum (L4):
            </label>
            <select
              value={selectedStickerType}
              onChange={(e) => {
                setSelectedStickerType(e.target.value);
                setActiveTool('STAMP_STICKER');
              }}
              className="w-full bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-1.5 text-xs font-mono text-slate-200 focus:outline-none focus:border-cyan-500"
            >
              {Object.entries(STICKER_REGISTRY).map(([key, val]) => (
                <option key={key} value={key}>
                  {key} ({val.w}×{val.d}×{val.h}m | {val.shape3d})
                </option>
              ))}
            </select>
          </div>

          {/* Section 3: Cross-Layer Seam Binding & 3D Stack Explosion Sliders */}
          <div className="border-t border-slate-800 pt-3 space-y-3">
            <div>
              <div className="flex justify-between text-[11px] font-mono mb-1">
                <span className="text-cyan-300">Cross-Layer Seam (L3 Wall):</span>
                <span className="text-white font-bold">+{northWallSeamShift.toFixed(2)}m</span>
              </div>
              <input
                type="range"
                min="0"
                max="1.5"
                step="0.05"
                value={northWallSeamShift}
                onChange={(e) => setNorthWallSeamShift(parseFloat(e.target.value))}
                className="w-full accent-cyan-400 cursor-pointer"
              />
              <p className="text-[10px] text-slate-400 leading-tight mt-0.5">
                Shifts L3 North Wall & cascades delta to attached L4 Desk/TV & L5 Actor sockets.
              </p>
            </div>

            <div>
              <div className="flex justify-between text-[11px] font-mono mb-1">
                <span className="text-purple-300">3D Layer Explosion (Z-Gap):</span>
                <span className="text-white font-bold">{layerExplosionZ.toFixed(1)}m</span>
              </div>
              <input
                type="range"
                min="0"
                max="2.5"
                step="0.1"
                value={layerExplosionZ}
                onChange={(e) => setLayerExplosionZ(parseFloat(e.target.value))}
                className="w-full accent-purple-400 cursor-pointer"
              />
            </div>

            <div className="flex items-center justify-between gap-2 pt-1">
              <label className="flex items-center gap-1.5 text-[11px] text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={showPcgPreview}
                  onChange={(e) => setShowPcgPreview(e.target.checked)}
                  className="accent-amber-400"
                />
                <span>1px Zone PCG Preview</span>
              </label>
              <label className="flex items-center gap-1.5 text-[11px] text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={showGhostFloorBelow}
                  onChange={(e) => setShowGhostFloorBelow(e.target.checked)}
                  className="accent-cyan-400"
                />
                <span>Ghost F1</span>
              </label>
            </div>
          </div>
        </aside>

        {/* ------------------------------------------------------------------
            CENTER WORKSPACE: 2D FIGJAM BOARD + 3D HYDRATED STAGE + TIMELINE
           ------------------------------------------------------------------ */}
        <main className="flex-1 flex flex-col min-w-0 bg-slate-950">
          {/* Viewport Mode Bar */}
          <div className="h-10 border-b border-slate-800 bg-slate-900/50 px-3 flex items-center justify-between">
            <div className="flex items-center gap-1.5">
              {[
                { id: '2D', label: '2D FigJam Schematic' },
                { id: 'SPLIT', label: 'Split 2D + 3D Hydrated' },
                { id: '3D', label: '3D Hydrated Stage' },
                { id: 'PERCEPTION', label: '4-Part AI Perception Matrix' },
              ].map((m) => (
                <button
                  key={m.id}
                  onClick={() => setViewMode(m.id)}
                  className={`px-2.5 py-1 rounded text-xs font-medium transition ${
                    viewMode === m.id
                      ? 'bg-cyan-500/20 text-cyan-300 border border-cyan-500/40'
                      : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800'
                  }`}
                >
                  {m.label}
                </button>
              ))}
            </div>

            <div className="flex items-center gap-2">
              <span className="text-[11px] font-mono text-slate-400 hidden md:inline">
                {activeScope.title} ({activeScope.w}m × {activeScope.d}m)
              </span>
              <div className="flex items-center bg-slate-900 border border-slate-800 rounded">
                <button
                  onClick={() => setZoom2D(z => Math.max(0.6, +(z - 0.15).toFixed(2)))}
                  className="p-1 text-slate-400 hover:text-white"
                  title="Zoom Out 2D"
                >
                  <ZoomOut className="w-3.5 h-3.5" />
                </button>
                <span className="text-[10px] font-mono px-1.5 text-slate-300">{Math.round(zoom2D * 100)}%</span>
                <button
                  onClick={() => setZoom2D(z => Math.min(1.8, +(z + 0.15).toFixed(2)))}
                  className="p-1 text-slate-400 hover:text-white"
                  title="Zoom In 2D"
                >
                  <ZoomIn className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          </div>

          {/* Center Canvas Area */}
          <div className="flex-1 grid grid-cols-1 lg:grid-cols-2 min-h-0 relative overflow-hidden">
            {/* 2D FigJam Canvas Panel */}
            {(viewMode === '2D' || viewMode === 'SPLIT') && (
              <div className={`${viewMode === '2D' ? 'col-span-2' : 'col-span-1'} relative flex flex-col border-r border-slate-800 bg-slate-950 min-h-0`}>
                <div className="absolute top-2.5 left-3 z-10 flex items-center gap-2 pointer-events-none">
                  <span className="px-2 py-0.5 rounded bg-slate-900/90 border border-slate-700 text-[10px] font-mono text-cyan-300">
                    2D FIGJAM BOARD ({activeTool === 'SELECT' ? 'Click building/room to Scope In' : `Click canvas to ${activeTool}`})
                  </span>
                </div>
                <canvas
                  ref={canvas2DRef}
                  width={720}
                  height={520}
                  onClick={handleCanvas2DClick}
                  className="w-full h-full object-contain cursor-crosshair"
                />
              </div>
            )}

            {/* 3D WebGL Hydrated Stage Panel */}
            {(viewMode === '3D' || viewMode === 'SPLIT') && (
              <div className={`${viewMode === '3D' ? 'col-span-2' : 'col-span-1'} relative flex flex-col bg-slate-950 min-h-0`}>
                <div className="absolute top-2.5 left-3 z-10 flex items-center gap-2 pointer-events-none">
                  <span className="px-2 py-0.5 rounded bg-slate-900/90 border border-slate-700 text-[10px] font-mono text-purple-300">
                    3D HYDRATED COMPILER STAGE (Extruded Walls + Sockets + IK Pose)
                  </span>
                </div>
                <div ref={mount3DRef} className="w-full h-full" />
              </div>
            )}

            {/* 4-Part AI Perception Matrix View */}
            {viewMode === 'PERCEPTION' && (
              <div className="col-span-2 grid grid-cols-2 gap-3 p-4 overflow-y-auto bg-slate-950">
                <div className="bg-slate-900/80 border border-slate-800 rounded-xl p-3 flex flex-col">
                  <div className="text-xs font-mono font-bold text-cyan-400 mb-2">
                    PART A: SCOPED JSX AST ({activeScopeId})
                  </div>
                  <pre className="text-[11px] font-mono text-slate-300 overflow-auto flex-1 bg-slate-950 p-2.5 rounded-lg border border-slate-800">
                    {jsxDraft}
                  </pre>
                </div>

                <div className="bg-slate-900/80 border border-slate-800 rounded-xl p-3 flex flex-col">
                  <div className="text-xs font-mono font-bold text-emerald-400 mb-2">
                    PART B: PIXEL-TEXTUAL SHORTHAND ASCII GRID
                  </div>
                  <pre className="text-[11px] font-mono text-emerald-300 overflow-auto flex-1 bg-slate-950 p-2.5 rounded-lg border border-slate-800 leading-tight">
                    {generateAsciiGrid(activeScope)}
                  </pre>
                </div>
              </div>
            )}
          </div>

          {/* Bottom Animation Timeline & <Pathing> Choreography Scrubber */}
          <div className="h-24 border-t border-slate-800 bg-slate-900/90 px-4 py-2 flex flex-col justify-between shrink-0">
            <div className="flex items-center justify-between gap-4">
              <div className="flex items-center gap-2">
                <button
                  onClick={() => setTimelinePlaying(!timelinePlaying)}
                  className="px-2.5 py-1 rounded bg-pink-500 hover:bg-pink-400 text-slate-950 font-bold text-xs flex items-center gap-1 transition"
                >
                  {timelinePlaying ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
                  <span>{timelinePlaying ? 'Pause' : 'Play'}</span>
                </button>
                <span className="font-mono text-xs text-pink-300 font-semibold">
                  &lt;Timeline t={timelineTime.toFixed(2)}s / 10.00s&gt;
                </span>
                <span className="text-[11px] font-mono text-slate-400 hidden sm:inline">
                  {timelineTime <= 3.0
                    ? 'Act 1: Actor Docked (SEATED_WORK + LeftHand IK Grasp Mug)'
                    : 'Act 2: <Pathing> A* Locomotion + Fridge Articulation (75°)'}
                </span>
              </div>

              {/* Disjoint <Pathing> Mode Switcher */}
              <div className="flex items-center gap-1">
                <span className="text-[10px] font-mono text-slate-400 mr-1">&lt;Pathing mode&gt;:</span>
                {['PREFER_ROUTES', 'STRICT_ROUTE', 'OFF_ROUTE_DIRECT'].map((pm) => {
                  const currentMode = pathingModeOverride || activeScope.actors?.[0]?.pathingMode || 'PREFER_ROUTES';
                  return (
                    <button
                      key={pm}
                      onClick={() => setPathingModeOverride(pm)}
                      className={`px-2 py-0.5 rounded text-[10px] font-mono border transition ${
                        currentMode === pm
                          ? 'bg-pink-500/20 border-pink-500 text-pink-200 font-bold'
                          : 'bg-slate-950 border-slate-800 text-slate-400 hover:text-slate-200'
                      }`}
                    >
                      {pm}
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Scrubber Slider */}
            <div className="flex items-center gap-3">
              <span className="text-[10px] font-mono text-slate-400">0.0s</span>
              <input
                type="range"
                min="0"
                max="10"
                step="0.05"
                value={timelineTime}
                onChange={(e) => {
                  setTimelinePlaying(false);
                  setTimelineTime(parseFloat(e.target.value));
                }}
                className="flex-1 accent-pink-500 cursor-pointer"
              />
              <span className="text-[10px] font-mono text-slate-400">10.0s</span>
            </div>
          </div>
        </main>

        {/* ------------------------------------------------------------------
            RIGHT DOCK: LIVE JSX AST, `spx` CLI/MCP CONSOLE & 5-PASS LINTER
           ------------------------------------------------------------------ */}
        <aside className="w-96 border-l border-slate-800 bg-slate-900/70 flex flex-col shrink-0">
          {/* Tab Switcher */}
          <div className="h-10 border-b border-slate-800 grid grid-cols-3 bg-slate-950/60">
            <button
              onClick={() => setRightTab('LINTER')}
              className={`text-xs font-medium flex items-center justify-center gap-1.5 border-b-2 transition ${
                rightTab === 'LINTER'
                  ? 'border-cyan-400 text-cyan-300 bg-slate-900'
                  : 'border-transparent text-slate-400 hover:text-slate-200'
              }`}
            >
              <ShieldCheck className="w-3.5 h-3.5" />
              <span>Linter ({linterReport.errors})</span>
            </button>
            <button
              onClick={() => setRightTab('JSX')}
              className={`text-xs font-medium flex items-center justify-center gap-1.5 border-b-2 transition ${
                rightTab === 'JSX'
                  ? 'border-cyan-400 text-cyan-300 bg-slate-900'
                  : 'border-transparent text-slate-400 hover:text-slate-200'
              }`}
            >
              <Code2 className="w-3.5 h-3.5" />
              <span>Spatial JSX</span>
            </button>
            <button
              onClick={() => setRightTab('CLI')}
              className={`text-xs font-medium flex items-center justify-center gap-1.5 border-b-2 transition ${
                rightTab === 'CLI'
                  ? 'border-cyan-400 text-cyan-300 bg-slate-900'
                  : 'border-transparent text-slate-400 hover:text-slate-200'
              }`}
            >
              <Terminal className="w-3.5 h-3.5" />
              <span>spx CLI / MCP</span>
            </button>
          </div>

          {/* TAB 1: 5-PASS SPATIAL LINTER & COMPLETION LEDGER */}
          {rightTab === 'LINTER' && (
            <div className="flex-1 p-3.5 overflow-y-auto space-y-3">
              {/* Completion Ledger Card */}
              <div className={`p-3 rounded-xl border ${
                linterReport.canClose
                  ? 'bg-emerald-950/30 border-emerald-500/40'
                  : 'bg-rose-950/40 border-rose-500/50'
              }`}>
                <div className="flex items-center justify-between mb-1">
                  <span className="text-xs font-mono font-bold uppercase tracking-wider text-slate-200">
                    Completion Ledger
                  </span>
                  <span className={`px-2 py-0.5 rounded text-[10px] font-mono font-bold ${
                    linterReport.canClose ? 'bg-emerald-500 text-slate-950' : 'bg-rose-500 text-white'
                  }`}>
                    {linterReport.canClose ? 'CAN_CLOSE: TRUE ✅' : `BLOCKED (${linterReport.errors} ERRORS)`}
                  </span>
                </div>
                <p className="text-[11px] text-slate-300">
                  Active Scope: <code className="text-cyan-300">{activeScopeId}</code>
                </p>
              </div>

              {/* Interactive Collision Test Button */}
              <button
                onClick={() => {
                  if (activeScopeId !== '/world/plaza_hotel/f1/office') {
                    navigateToScope('/world/plaza_hotel/f1/office');
                  }
                  setSimulateLintCollision(!simulateLintCollision);
                }}
                className={`w-full py-2 px-3 rounded-lg border text-xs font-semibold flex items-center justify-center gap-2 transition ${
                  simulateLintCollision
                    ? 'bg-emerald-500 hover:bg-emerald-400 text-slate-950 border-emerald-400'
                    : 'bg-amber-500/15 hover:bg-amber-500/25 text-amber-300 border-amber-500/40'
                }`}
              >
                <AlertTriangle className="w-4 h-4" />
                <span>
                  {simulateLintCollision
                    ? 'Auto-Fix Halo & IK Reach Errors Now ✅'
                    : 'Simulate Halo & IK Reach Linter Error'}
                </span>
              </button>

              {/* Active Lint Issues */}
              {linterReport.issues.map((iss, idx) => (
                <div key={idx} className="p-2.5 rounded-lg bg-rose-950/60 border border-rose-500/50 text-xs space-y-1">
                  <div className="font-mono font-bold text-rose-300 flex items-center justify-between">
                    <span>[{iss.code}]</span>
                    <span>{iss.target}</span>
                  </div>
                  <p className="text-slate-200 text-[11px]">{iss.msg}</p>
                </div>
              ))}

              {/* 5-Pass Compiler Breakdown */}
              <div className="space-y-2 pt-1">
                <div className="text-[11px] font-mono uppercase text-slate-400">
                  5-Pass Spatial Compiler Telemetry:
                </div>
                {linterReport.checks.map((chk, idx) => (
                  <div key={idx} className="p-2.5 rounded-lg bg-slate-950/80 border border-slate-800 text-xs">
                    <div className="flex items-center justify-between font-medium text-slate-200 mb-0.5">
                      <span>{chk.pass}</span>
                      <span className={`text-[10px] font-mono px-1.5 py-0.5 rounded ${
                        chk.status === 'PASS' ? 'bg-emerald-500/20 text-emerald-300' : 'bg-rose-500/20 text-rose-300'
                      }`}>
                        {chk.status}
                      </span>
                    </div>
                    <p className="text-[11px] text-slate-400 font-mono">{chk.detail}</p>
                  </div>
                ))}
              </div>

              {/* ASCII Preview Card */}
              <div className="pt-2">
                <div className="text-[11px] font-mono uppercase text-slate-400 mb-1">
                  Pixel-Textual Shorthand Grid (Sent to LLM):
                </div>
                <pre className="p-2.5 rounded-lg bg-slate-950 border border-slate-800 text-[10px] font-mono text-emerald-300 overflow-x-auto leading-tight">
                  {generateAsciiGrid(activeScope)}
                </pre>
              </div>
            </div>
          )}

          {/* TAB 2: LIVE SPATIAL JSX AST EDITOR */}
          {rightTab === 'JSX' && (
            <div className="flex-1 flex flex-col p-3 gap-2 min-h-0">
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-mono text-slate-400">
                  Editable Spatial JSX ({activeScopeId})
                </span>
                <button
                  onClick={() => triggerToast('Applied JSX AST & returned Implicit-GET bundle')}
                  className="px-2.5 py-1 rounded bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-bold text-xs"
                >
                  Apply JSX
                </button>
              </div>
              <textarea
                value={jsxDraft}
                onChange={(e) => setJsxDraft(e.target.value)}
                spellCheck={false}
                className="flex-1 w-full bg-slate-950 border border-slate-800 rounded-xl p-3 font-mono text-[11px] text-cyan-200 focus:outline-none focus:border-cyan-500 resize-none leading-relaxed"
              />
            </div>
          )}

          {/* TAB 3: INTERACTIVE `spx` CLI & MCP CONSOLE */}
          {rightTab === 'CLI' && (
            <div className="flex-1 flex flex-col p-3 gap-2 min-h-0">
              <div className="text-[11px] font-mono text-slate-400">
                1:1 Parity Terminal (<code className="text-cyan-300">spx open | stamp | close | hydrate</code>)
              </div>

              <div className="flex-1 bg-slate-950 border border-slate-800 rounded-xl p-3 overflow-y-auto space-y-2.5 font-mono text-[11px]">
                {cliLogs.map((log, i) => (
                  <div key={i} className="space-y-1 border-b border-slate-900 pb-2">
                    <div className="text-cyan-400">$ {log.cmd}</div>
                    <div className="text-slate-300 whitespace-pre-wrap">{log.res}</div>
                  </div>
                ))}
              </div>

              <form onSubmit={handleRunCliCommand} className="flex gap-1.5">
                <input
                  type="text"
                  value={cliInput}
                  onChange={(e) => setCliInput(e.target.value)}
                  placeholder="spx stamp FURN_SOFA_3SEAT --x 4 --y 3"
                  className="flex-1 bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs font-mono text-white focus:outline-none focus:border-cyan-400"
                />
                <button
                  type="submit"
                  className="px-3 py-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-bold text-xs flex items-center gap-1"
                >
                  <CornerDownLeft className="w-3.5 h-3.5" />
                  <span>Run</span>
                </button>
              </form>
            </div>
          )}
        </aside>
      </div>

      {/* Toast Notification Banner */}
      {toastMessage && (
        <div className="fixed bottom-28 left-1/2 -translate-x-1/2 z-50 px-4 py-2 rounded-full bg-cyan-500 text-slate-950 font-mono font-bold text-xs shadow-lg flex items-center gap-2 animate-bounce">
          <CheckCircle2 className="w-4 h-4" />
          <span>{toastMessage}</span>
        </div>
      )}
    </div>
  );
}