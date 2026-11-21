export type LayerId = 'L0' | 'L1' | 'L2' | 'L3' | 'L4' | 'L5' | 'L6';

export interface LayerDefinition {
  id: LayerId;
  name: string;
  shortLabel: string;
  description: string;
  color: string;
  elevationOffsetM: number; // Stencil micro-elevation hierarchy (Seam 2 fix)
  primitives: string[];
}

export const LAYER_DEFINITIONS: Record<LayerId, LayerDefinition> = {
  L0: {
    id: 'L0',
    name: 'TERRAIN_BIOME',
    shortLabel: 'Terrain & Biomes',
    description: 'Macro Voronoi regions, WorldEdge barriers/corridors, base heightmap, Environment horizon skirt & biome scatter',
    color: '#10b981',
    elevationOffsetM: 0.0,
    primitives: ['<World>', '<Environment>', '<Region>', '<WorldEdge>'],
  },
  L1: {
    id: 'L1',
    name: 'ZONING_PCG',
    shortLabel: '1px PCG Zones',
    description: '1-pixel zero-fill bounding volumes triggering deterministic 3D PCG with Hero Exclusion Masks',
    color: '#38bdf8',
    elevationOffsetM: 0.005,
    primitives: ['<Zone>', '<BrushRegion>'],
  },
  L2: {
    id: 'L2',
    name: 'ROUTES_INFRA',
    shortLabel: 'Routes & Transit',
    description: 'Static physical circulation surfaces: streets, sidewalks, dirt trails, bridges, and indoor hallways',
    color: '#94a3b8',
    elevationOffsetM: 0.02,
    primitives: ['<Route>', '<Spline>'],
  },
  L3: {
    id: 'L3',
    name: 'SHELL_STRUCT',
    shortLabel: 'Frames & Walls',
    description: 'Structural frames (fill = floor, stroke = extruded 3D wall), portals (doors/windows), and vertical connectors (stairs/elevators)',
    color: '#f59e0b',
    elevationOffsetM: 0.15,
    primitives: ['<Building>', '<Floor>', '<Frame>', '<Portal>', '<VerticalConnector>', '<VerticalLanding>'],
  },
  L4: {
    id: 'L4',
    name: 'STICKERS_PROPS',
    shortLabel: 'Stickers & Props',
    description: 'Enum-typed 2D stamps with scale3d, shape3d, clearance halos, affordance sockets, Repeat arrays, and UsePrefab instances',
    color: '#a855f7',
    elevationOffsetM: 0.15,
    primitives: ['<Sticker>', '<UsePrefab>', '<Repeat>', '<LinearArray>', '<GridArray>', '<Box>', '<Circle>'],
  },
  L5: {
    id: 'L5',
    name: 'LIFE_ACTORS',
    shortLabel: 'Actors, IK & Pathing',
    description: 'Characters, multi-effector IK Poses, Timeline animation tracks, Pathing locomotion, and CameraTrack rails',
    color: '#ec4899',
    elevationOffsetM: 0.15,
    primitives: ['<Actor>', '<Pose>', '<Timeline>', '<Track>', '<Pathing>', '<CameraTrack>'],
  },
  L6: {
    id: 'L6',
    name: 'CEILING_ATMOS',
    shortLabel: 'Cameras, Lights & Ceilings',
    description: 'Camera viewport pins, ceiling auto-light grids, roofs, audio/event triggers, and atmospheric volumes',
    color: '#facc15',
    elevationOffsetM: 2.8,
    primitives: ['<Pin>', 'ceiling', '<Roof>', '<LayerVariant>'],
  },
};

export interface SocketDefinition {
  name: string;
  dx: number;
  dy: number;
  dz: number;
  facing?: 'N' | 'S' | 'E' | 'W' | 'parent';
  allowedRelations?: string[];
}

export interface StickerDefinition {
  type: string;
  category:
    | 'PLUMBING'
    | 'KITCHEN'
    | 'FURN'
    | 'STRUCT'
    | 'ACTOR'
    | 'EXT'
    | 'TECH'
    | 'DECOR'
    | 'ITEM'
    | 'CUSTOM';
  label: string;
  asciiChar: string;
  w: number;
  d: number;
  h: number;
  shape3d: 'cube' | 'cylinder' | 'sphere' | 'cone' | 'capsule' | 'prism' | 'wedge' | 'compound' | 'mesh';
  physics: 'static' | 'kinematic' | 'dynamic';
  massKg?: number;
  color: string;
  clearance?: {
    front?: number;
    back?: number;
    left?: number;
    right?: number;
  };
  sockets: SocketDefinition[];
  defaultRoomContexts?: string[];
}

export const STICKER_REGISTRY: Record<string, StickerDefinition> = {
  // =========================================================================
  // 1. PLUMBING_* (Bathroom & Restroom Fixtures)
  // =========================================================================
  PLUMBING_TOILET: {
    type: 'PLUMBING_TOILET',
    category: 'PLUMBING',
    label: 'Toilet',
    asciiChar: 't',
    w: 0.5,
    d: 0.7,
    h: 0.8,
    shape3d: 'compound',
    physics: 'static',
    color: '#e2e8f0',
    clearance: { front: 0.6 },
    sockets: [
      { name: 'seat_0', dx: 0, dy: 0.1, dz: 0.42, facing: 'parent', allowedRelations: ['sitting_on'] },
      { name: 'tank_top', dx: 0, dy: -0.22, dz: 0.8, facing: 'parent', allowedRelations: ['on_top_of'] },
    ],
    defaultRoomContexts: ['bath', 'restroom', 'wc', 'powder'],
  },
  PLUMBING_BATHTUB: {
    type: 'PLUMBING_BATHTUB',
    category: 'PLUMBING',
    label: 'Bathtub',
    asciiChar: 'U',
    w: 1.7,
    d: 0.8,
    h: 0.6,
    shape3d: 'prism',
    physics: 'static',
    color: '#bae6fd',
    clearance: { front: 0.55 },
    sockets: [
      { name: 'basin_recline', dx: 0, dy: 0, dz: 0.12, facing: 'parent', allowedRelations: ['lying_on', 'inside_of', 'sitting_on'] },
      { name: 'rim_sit', dx: 0, dy: 0.35, dz: 0.58, facing: 'parent', allowedRelations: ['sitting_on'] },
    ],
    defaultRoomContexts: ['bath', 'spa', 'suite'],
  },
  PLUMBING_SHOWER_STALL: {
    type: 'PLUMBING_SHOWER_STALL',
    category: 'PLUMBING',
    label: 'Shower Stall',
    asciiChar: 'S',
    w: 1.0,
    d: 1.0,
    h: 2.1,
    shape3d: 'cube',
    physics: 'static',
    color: '#7dd3fc',
    clearance: { front: 0.6 },
    sockets: [
      { name: 'stand_center', dx: 0, dy: 0, dz: 0.05, facing: 'parent', allowedRelations: ['inside_of', 'operating'] },
    ],
    defaultRoomContexts: ['bath', 'locker'],
  },
  PLUMBING_SINK_PEDESTAL: {
    type: 'PLUMBING_SINK_PEDESTAL',
    category: 'PLUMBING',
    label: 'Pedestal Sink',
    asciiChar: 's',
    w: 0.6,
    d: 0.5,
    h: 0.85,
    shape3d: 'cylinder',
    physics: 'static',
    color: '#cbd5e1',
    clearance: { front: 0.6 },
    sockets: [
      { name: 'faucet_handle', dx: 0, dy: -0.15, dz: 0.9, facing: 'parent', allowedRelations: ['operating'] },
      { name: 'front_halo', dx: 0, dy: 0.5, dz: 0, facing: 'parent', allowedRelations: ['operating'] },
    ],
    defaultRoomContexts: ['bath', 'restroom', 'kitchen'],
  },
  COUNTER_VANITY_SINGLE: {
    type: 'COUNTER_VANITY_SINGLE',
    category: 'PLUMBING',
    label: 'Bath Vanity',
    asciiChar: 'V',
    w: 1.0,
    d: 0.55,
    h: 0.85,
    shape3d: 'cube',
    physics: 'static',
    color: '#94a3b8',
    clearance: { front: 0.65 },
    sockets: [
      { name: 'basin_center', dx: 0, dy: 0, dz: 0.85, facing: 'parent', allowedRelations: ['operating', 'on_top_of'] },
      { name: 'counter_left', dx: -0.32, dy: 0, dz: 0.85, facing: 'parent', allowedRelations: ['on_top_of'] },
      { name: 'counter_right', dx: 0.32, dy: 0, dz: 0.85, facing: 'parent', allowedRelations: ['on_top_of'] },
    ],
    defaultRoomContexts: ['bath', 'suite'],
  },
  COUNTER_VANITY_DOUBLE: {
    type: 'COUNTER_VANITY_DOUBLE',
    category: 'PLUMBING',
    label: 'Double Vanity',
    asciiChar: 'V',
    w: 1.8,
    d: 0.6,
    h: 0.85,
    shape3d: 'cube',
    physics: 'static',
    color: '#94a3b8',
    clearance: { front: 0.7 },
    sockets: [
      { name: 'basin_left', dx: -0.45, dy: 0, dz: 0.85, facing: 'parent', allowedRelations: ['operating'] },
      { name: 'basin_right', dx: 0.45, dy: 0, dz: 0.85, facing: 'parent', allowedRelations: ['operating'] },
      { name: 'surface_center', dx: 0, dy: 0, dz: 0.85, facing: 'parent', allowedRelations: ['on_top_of'] },
    ],
    defaultRoomContexts: ['bath', 'master_bath'],
  },

  // =========================================================================
  // 2. KITCHEN_* (Appliances, Counters & Islands)
  // =========================================================================
  KITCHEN_COUNTER_RUN: {
    type: 'KITCHEN_COUNTER_RUN',
    category: 'KITCHEN',
    label: 'Kitchen Counter',
    asciiChar: 'C',
    w: 2.4,
    d: 0.6,
    h: 0.9,
    shape3d: 'cube',
    physics: 'static',
    color: '#64748b',
    clearance: { front: 0.8 },
    sockets: [
      { name: 'surface_left', dx: -0.8, dy: 0, dz: 0.9, facing: 'parent', allowedRelations: ['on_top_of', 'operating'] },
      { name: 'surface_center', dx: 0, dy: 0, dz: 0.9, facing: 'parent', allowedRelations: ['on_top_of', 'operating'] },
      { name: 'surface_right', dx: 0.8, dy: 0, dz: 0.9, facing: 'parent', allowedRelations: ['on_top_of', 'operating'] },
    ],
    defaultRoomContexts: ['kitchen', 'breakroom', 'bar'],
  },
  KITCHEN_ISLAND: {
    type: 'KITCHEN_ISLAND',
    category: 'KITCHEN',
    label: 'Kitchen Island',
    asciiChar: 'I',
    w: 2.2,
    d: 1.1,
    h: 0.9,
    shape3d: 'cube',
    physics: 'static',
    color: '#475569',
    clearance: { front: 0.9, back: 0.9 },
    sockets: [
      { name: 'surface_center', dx: 0, dy: 0, dz: 0.9, facing: 'parent', allowedRelations: ['on_top_of', 'operating'] },
      { name: 'surface_left', dx: -0.65, dy: 0, dz: 0.9, facing: 'parent', allowedRelations: ['on_top_of'] },
      { name: 'surface_right', dx: 0.65, dy: 0, dz: 0.9, facing: 'parent', allowedRelations: ['on_top_of'] },
      { name: 'under_knee_well', dx: 0, dy: 0.4, dz: 0, facing: 'parent', allowedRelations: ['tucked_under'] },
    ],
    defaultRoomContexts: ['kitchen'],
  },
  KITCHEN_FRIDGE: {
    type: 'KITCHEN_FRIDGE',
    category: 'KITCHEN',
    label: 'Refrigerator',
    asciiChar: 'K',
    w: 0.9,
    d: 0.8,
    h: 1.8,
    shape3d: 'cube',
    physics: 'static',
    color: '#94a3b8',
    clearance: { front: 0.85 },
    sockets: [
      { name: 'door_handle', dx: -0.35, dy: 0.4, dz: 1.05, facing: 'parent', allowedRelations: ['operating', 'holding'] },
      { name: 'shelf_middle', dx: 0, dy: 0, dz: 1.1, facing: 'parent', allowedRelations: ['inside_of'] },
      { name: 'front_halo', dx: 0, dy: 0.75, dz: 0, facing: 'parent', allowedRelations: ['operating'] },
    ],
    defaultRoomContexts: ['kitchen', 'office', 'breakroom'],
  },
  KITCHEN_STOVE: {
    type: 'KITCHEN_STOVE',
    category: 'KITCHEN',
    label: 'Range Stove',
    asciiChar: 'X',
    w: 0.8,
    d: 0.65,
    h: 0.9,
    shape3d: 'cube',
    physics: 'static',
    color: '#334155',
    clearance: { front: 0.85 },
    sockets: [
      { name: 'burner_front_left', dx: -0.2, dy: 0.15, dz: 0.9, facing: 'parent', allowedRelations: ['on_top_of', 'operating'] },
      { name: 'burner_front_right', dx: 0.2, dy: 0.15, dz: 0.9, facing: 'parent', allowedRelations: ['on_top_of', 'operating'] },
      { name: 'oven_handle', dx: 0, dy: 0.35, dz: 0.75, facing: 'parent', allowedRelations: ['operating'] },
    ],
    defaultRoomContexts: ['kitchen'],
  },
  KITCHEN_SINK: {
    type: 'KITCHEN_SINK',
    category: 'KITCHEN',
    label: 'Kitchen Sink',
    asciiChar: 'w',
    w: 0.9,
    d: 0.6,
    h: 0.9,
    shape3d: 'cube',
    physics: 'static',
    color: '#cbd5e1',
    clearance: { front: 0.75 },
    sockets: [
      { name: 'faucet', dx: 0, dy: -0.2, dz: 1.05, facing: 'parent', allowedRelations: ['operating'] },
      { name: 'basin', dx: 0, dy: 0, dz: 0.72, facing: 'parent', allowedRelations: ['inside_of'] },
    ],
    defaultRoomContexts: ['kitchen', 'breakroom'],
  },
  KITCHEN_ESPRESSO_BAR: {
    type: 'KITCHEN_ESPRESSO_BAR',
    category: 'KITCHEN',
    label: 'Espresso Machine',
    asciiChar: 'e',
    w: 0.55,
    d: 0.45,
    h: 0.5,
    shape3d: 'cube',
    physics: 'static',
    color: '#b45309',
    clearance: { front: 0.6 },
    sockets: [
      { name: 'steam_wand', dx: 0.18, dy: 0.2, dz: 0.3, facing: 'parent', allowedRelations: ['operating'] },
      { name: 'drip_tray', dx: 0, dy: 0.18, dz: 0.1, facing: 'parent', allowedRelations: ['on_top_of'] },
    ],
    defaultRoomContexts: ['kitchen', 'cafe', 'lobby', 'office'],
  },

  // =========================================================================
  // 3. FURN_* (Living, Bedroom, Office & Hospitality Furniture)
  // =========================================================================
  FURN_DESK: {
    type: 'FURN_DESK',
    category: 'FURN',
    label: 'Workstation Desk',
    asciiChar: 'D',
    w: 1.6,
    d: 0.8,
    h: 0.75,
    shape3d: 'cube',
    physics: 'static',
    color: '#a16207',
    clearance: { front: 0.75 },
    sockets: [
      { name: 'surface_center', dx: 0, dy: 0, dz: 0.75, facing: 'parent', allowedRelations: ['on_top_of', 'operating'] },
      { name: 'surface_left', dx: -0.5, dy: 0, dz: 0.75, facing: 'parent', allowedRelations: ['on_top_of'] },
      { name: 'surface_right', dx: 0.5, dy: 0, dz: 0.75, facing: 'parent', allowedRelations: ['on_top_of'] },
      { name: 'mouse_pad', dx: 0.3, dy: 0.15, dz: 0.75, facing: 'parent', allowedRelations: ['operating', 'on_top_of'] },
      { name: 'mug_slot', dx: -0.45, dy: -0.1, dz: 0.75, facing: 'parent', allowedRelations: ['on_top_of'] },
      { name: 'under_knee_well', dx: 0, dy: 0.25, dz: 0, facing: 'parent', allowedRelations: ['tucked_under'] },
      { name: 'under_footrest', dx: 0, dy: 0.1, dz: 0.08, facing: 'parent', allowedRelations: ['on_top_of'] },
    ],
    defaultRoomContexts: ['office', 'study', 'bedroom', 'suite'],
  },
  FURN_DESK_EXEC: {
    type: 'FURN_DESK_EXEC',
    category: 'FURN',
    label: 'Executive Desk',
    asciiChar: 'D',
    w: 2.0,
    d: 0.95,
    h: 0.76,
    shape3d: 'cube',
    physics: 'static',
    color: '#854d0e',
    clearance: { front: 0.85 },
    sockets: [
      { name: 'surface_center', dx: 0, dy: 0, dz: 0.76, facing: 'parent', allowedRelations: ['on_top_of', 'operating'] },
      { name: 'surface_left', dx: -0.65, dy: 0, dz: 0.76, facing: 'parent', allowedRelations: ['on_top_of'] },
      { name: 'surface_right', dx: 0.65, dy: 0, dz: 0.76, facing: 'parent', allowedRelations: ['on_top_of'] },
      { name: 'mouse_pad', dx: 0.35, dy: 0.2, dz: 0.76, facing: 'parent', allowedRelations: ['operating'] },
      { name: 'mug_slot', dx: -0.5, dy: 0.15, dz: 0.76, facing: 'parent', allowedRelations: ['on_top_of'] },
      { name: 'under_knee_well', dx: 0, dy: 0.3, dz: 0, facing: 'parent', allowedRelations: ['tucked_under'] },
    ],
    defaultRoomContexts: ['office', 'boardroom'],
  },
  FURN_RECEPTION_DESK: {
    type: 'FURN_RECEPTION_DESK',
    category: 'FURN',
    label: 'Reception Counter',
    asciiChar: 'R',
    w: 3.2,
    d: 1.1,
    h: 1.1,
    shape3d: 'cube',
    physics: 'static',
    color: '#ca8a04',
    clearance: { front: 1.0, back: 0.8 },
    sockets: [
      { name: 'bell_top', dx: 0, dy: 0.35, dz: 1.1, facing: 'parent', allowedRelations: ['on_top_of', 'operating'] },
      { name: 'terminal_0', dx: -0.6, dy: -0.1, dz: 0.78, facing: 'parent', allowedRelations: ['operating', 'on_top_of'] },
      { name: 'terminal_1', dx: 0.6, dy: -0.1, dz: 0.78, facing: 'parent', allowedRelations: ['operating', 'on_top_of'] },
      { name: 'clerk_station_0', dx: -0.6, dy: -0.65, dz: 0, facing: 'parent', allowedRelations: ['operating'] },
    ],
    defaultRoomContexts: ['lobby', 'reception'],
  },
  FURN_CHAIR: {
    type: 'FURN_CHAIR',
    category: 'FURN',
    label: 'Dining Chair',
    asciiChar: 'c',
    w: 0.55,
    d: 0.55,
    h: 0.9,
    shape3d: 'cylinder',
    physics: 'static',
    color: '#6366f1',
    clearance: { front: 0.35 },
    sockets: [
      { name: 'seat_0', dx: 0, dy: 0, dz: 0.45, facing: 'parent', allowedRelations: ['sitting_on', 'on_top_of'] },
      { name: 'backrest', dx: 0, dy: -0.22, dz: 0.85, facing: 'parent', allowedRelations: ['mounted_on'] },
    ],
    defaultRoomContexts: ['dining', 'kitchen', 'office', 'bedroom'],
  },
  FURN_CHAIR_SWIVEL: {
    type: 'FURN_CHAIR_SWIVEL',
    category: 'FURN',
    label: 'Swivel Task Chair',
    asciiChar: 'c',
    w: 0.65,
    d: 0.65,
    h: 0.95,
    shape3d: 'cylinder',
    physics: 'static',
    color: '#4f46e5',
    clearance: { front: 0.35 },
    sockets: [
      { name: 'seat_0', dx: 0, dy: 0, dz: 0.45, facing: 'parent', allowedRelations: ['sitting_on'] },
      { name: 'backrest', dx: 0, dy: -0.25, dz: 0.9, facing: 'parent', allowedRelations: ['mounted_on'] },
    ],
    defaultRoomContexts: ['office', 'study'],
  },
  FURN_CHAIR_ROLLING: {
    type: 'FURN_CHAIR_ROLLING',
    category: 'FURN',
    label: 'Rolling Office Chair',
    asciiChar: 'c',
    w: 0.65,
    d: 0.65,
    h: 0.95,
    shape3d: 'cylinder',
    physics: 'static',
    color: '#4f46e5',
    clearance: { front: 0.35 },
    sockets: [
      { name: 'seat_0', dx: 0, dy: 0, dz: 0.45, facing: 'parent', allowedRelations: ['sitting_on'] },
    ],
    defaultRoomContexts: ['office'],
  },
  FURN_CHAIR_LOUNGE: {
    type: 'FURN_CHAIR_LOUNGE',
    category: 'FURN',
    label: 'Lounge Armchair',
    asciiChar: 'L',
    w: 0.85,
    d: 0.85,
    h: 0.82,
    shape3d: 'cube',
    physics: 'static',
    color: '#7c3aed',
    clearance: { front: 0.45 },
    sockets: [
      { name: 'seat_0', dx: 0, dy: 0.05, dz: 0.42, facing: 'parent', allowedRelations: ['sitting_on'] },
      { name: 'arm_left', dx: -0.35, dy: 0, dz: 0.62, facing: 'parent', allowedRelations: ['on_top_of'] },
      { name: 'arm_right', dx: 0.35, dy: 0, dz: 0.62, facing: 'parent', allowedRelations: ['on_top_of'] },
    ],
    defaultRoomContexts: ['lobby', 'living', 'suite', 'office'],
  },
  FURN_STOOL: {
    type: 'FURN_STOOL',
    category: 'FURN',
    label: 'Bar Stool',
    asciiChar: 'o',
    w: 0.45,
    d: 0.45,
    h: 0.75,
    shape3d: 'cylinder',
    physics: 'static',
    color: '#8b5cf6',
    clearance: { front: 0.25 },
    sockets: [
      { name: 'seat_0', dx: 0, dy: 0, dz: 0.72, facing: 'parent', allowedRelations: ['sitting_on'] },
    ],
    defaultRoomContexts: ['kitchen', 'bar', 'cafe'],
  },
  FURN_SOFA_3SEAT: {
    type: 'FURN_SOFA_3SEAT',
    category: 'FURN',
    label: '3-Seat Sofa',
    asciiChar: 'S',
    w: 2.2,
    d: 0.9,
    h: 0.85,
    shape3d: 'cube',
    physics: 'static',
    color: '#6d28d9',
    clearance: { front: 0.6 },
    sockets: [
      { name: 'seat_left', dx: -0.65, dy: 0.05, dz: 0.45, facing: 'parent', allowedRelations: ['sitting_on', 'lying_on', 'on_top_of'] },
      { name: 'seat_center', dx: 0, dy: 0.05, dz: 0.45, facing: 'parent', allowedRelations: ['sitting_on', 'lying_on', 'on_top_of'] },
      { name: 'seat_right', dx: 0.65, dy: 0.05, dz: 0.45, facing: 'parent', allowedRelations: ['sitting_on', 'lying_on', 'on_top_of'] },
      { name: 'arm_left', dx: -1.0, dy: 0, dz: 0.65, facing: 'parent', allowedRelations: ['sitting_on', 'on_top_of'] },
      { name: 'arm_right', dx: 1.0, dy: 0, dz: 0.65, facing: 'parent', allowedRelations: ['sitting_on', 'on_top_of'] },
    ],
    defaultRoomContexts: ['living', 'lobby', 'office', 'suite'],
  },
  FURN_COFFEE_TABLE: {
    type: 'FURN_COFFEE_TABLE',
    category: 'FURN',
    label: 'Coffee Table',
    asciiChar: 'T',
    w: 1.2,
    d: 0.65,
    h: 0.45,
    shape3d: 'cube',
    physics: 'static',
    color: '#b45309',
    clearance: { front: 0.35, back: 0.35 },
    sockets: [
      { name: 'surface_center', dx: 0, dy: 0, dz: 0.45, facing: 'parent', allowedRelations: ['on_top_of'] },
      { name: 'surface_left', dx: -0.35, dy: 0, dz: 0.45, facing: 'parent', allowedRelations: ['on_top_of'] },
      { name: 'surface_right', dx: 0.35, dy: 0, dz: 0.45, facing: 'parent', allowedRelations: ['on_top_of'] },
    ],
    defaultRoomContexts: ['living', 'lobby', 'office', 'suite'],
  },
  FURN_DINING_TABLE: {
    type: 'FURN_DINING_TABLE',
    category: 'FURN',
    label: 'Dining Table',
    asciiChar: 'T',
    w: 2.0,
    d: 1.0,
    h: 0.76,
    shape3d: 'cube',
    physics: 'static',
    color: '#92400e',
    clearance: { front: 0.75, back: 0.75, left: 0.75, right: 0.75 },
    sockets: [
      { name: 'surface_center', dx: 0, dy: 0, dz: 0.76, facing: 'parent', allowedRelations: ['on_top_of'] },
      { name: 'surface_west', dx: -0.65, dy: 0, dz: 0.76, facing: 'parent', allowedRelations: ['on_top_of'] },
      { name: 'surface_east', dx: 0.65, dy: 0, dz: 0.76, facing: 'parent', allowedRelations: ['on_top_of'] },
      { name: 'under_knee_well', dx: 0, dy: 0, dz: 0, facing: 'parent', allowedRelations: ['tucked_under'] },
    ],
    defaultRoomContexts: ['dining', 'conference', 'restaurant'],
  },
  FURN_CONFERENCE_TABLE: {
    type: 'FURN_CONFERENCE_TABLE',
    category: 'FURN',
    label: 'Conference Table',
    asciiChar: 'T',
    w: 3.6,
    d: 1.3,
    h: 0.76,
    shape3d: 'cube',
    physics: 'static',
    color: '#78350f',
    clearance: { front: 0.85, back: 0.85, left: 0.85, right: 0.85 },
    sockets: [
      { name: 'surface_center', dx: 0, dy: 0, dz: 0.76, facing: 'parent', allowedRelations: ['on_top_of'] },
      { name: 'head_west', dx: -1.4, dy: 0, dz: 0.76, facing: 'parent', allowedRelations: ['on_top_of', 'operating'] },
      { name: 'head_east', dx: 1.4, dy: 0, dz: 0.76, facing: 'parent', allowedRelations: ['on_top_of', 'operating'] },
    ],
    defaultRoomContexts: ['conference', 'boardroom'],
  },
  FURN_BED_QUEEN: {
    type: 'FURN_BED_QUEEN',
    category: 'FURN',
    label: 'Queen Bed',
    asciiChar: 'B',
    w: 1.6,
    d: 2.0,
    h: 0.65,
    shape3d: 'cube',
    physics: 'static',
    color: '#3b82f6',
    clearance: { left: 0.6, right: 0.6, front: 0.6 },
    sockets: [
      { name: 'sleep_left', dx: -0.4, dy: 0.2, dz: 0.55, facing: 'parent', allowedRelations: ['lying_on', 'sitting_on'] },
      { name: 'sleep_right', dx: 0.4, dy: 0.2, dz: 0.55, facing: 'parent', allowedRelations: ['lying_on', 'sitting_on'] },
      { name: 'edge_sit_left', dx: -0.65, dy: 0.3, dz: 0.52, facing: 'W', allowedRelations: ['sitting_on'] },
      { name: 'edge_sit_right', dx: 0.65, dy: 0.3, dz: 0.52, facing: 'E', allowedRelations: ['sitting_on'] },
      { name: 'under_bed', dx: 0, dy: 0.2, dz: 0, facing: 'parent', allowedRelations: ['tucked_under', 'inside_of'] },
    ],
    defaultRoomContexts: ['bedroom', 'suite', 'master_bed'],
  },
  FURN_BED_KING: {
    type: 'FURN_BED_KING',
    category: 'FURN',
    label: 'King Bed',
    asciiChar: 'B',
    w: 1.95,
    d: 2.05,
    h: 0.68,
    shape3d: 'cube',
    physics: 'static',
    color: '#2563eb',
    clearance: { left: 0.65, right: 0.65, front: 0.65 },
    sockets: [
      { name: 'sleep_left', dx: -0.48, dy: 0.2, dz: 0.58, facing: 'parent', allowedRelations: ['lying_on', 'sitting_on'] },
      { name: 'sleep_right', dx: 0.48, dy: 0.2, dz: 0.58, facing: 'parent', allowedRelations: ['lying_on', 'sitting_on'] },
      { name: 'under_bed', dx: 0, dy: 0, dz: 0, facing: 'parent', allowedRelations: ['tucked_under'] },
    ],
    defaultRoomContexts: ['bedroom', 'suite', 'master_bed'],
  },
  FURN_NIGHTSTAND: {
    type: 'FURN_NIGHTSTAND',
    category: 'FURN',
    label: 'Nightstand',
    asciiChar: 'n',
    w: 0.5,
    d: 0.45,
    h: 0.6,
    shape3d: 'cube',
    physics: 'static',
    color: '#92400e',
    clearance: { front: 0.4 },
    sockets: [
      { name: 'surface_center', dx: 0, dy: 0, dz: 0.6, facing: 'parent', allowedRelations: ['on_top_of'] },
    ],
    defaultRoomContexts: ['bedroom', 'suite'],
  },
  FURN_BOOKSHELF: {
    type: 'FURN_BOOKSHELF',
    category: 'FURN',
    label: 'Bookshelf',
    asciiChar: 'H',
    w: 1.2,
    d: 0.38,
    h: 2.0,
    shape3d: 'cube',
    physics: 'static',
    color: '#78350f',
    clearance: { front: 0.5 },
    sockets: [
      { name: 'shelf_eye', dx: 0, dy: 0, dz: 1.45, facing: 'parent', allowedRelations: ['inside_of', 'on_top_of'] },
      { name: 'shelf_mid', dx: 0, dy: 0, dz: 1.0, facing: 'parent', allowedRelations: ['inside_of', 'on_top_of'] },
    ],
    defaultRoomContexts: ['office', 'study', 'living'],
  },
  FURN_WARDROBE: {
    type: 'FURN_WARDROBE',
    category: 'FURN',
    label: 'Wardrobe Closet',
    asciiChar: 'W',
    w: 1.4,
    d: 0.6,
    h: 2.1,
    shape3d: 'cube',
    physics: 'static',
    color: '#713f12',
    clearance: { front: 0.7 },
    sockets: [
      { name: 'interior_rack', dx: 0, dy: 0, dz: 0.1, facing: 'parent', allowedRelations: ['inside_of'] },
    ],
    defaultRoomContexts: ['bedroom', 'suite'],
  },

  // =========================================================================
  // 4. STRUCT_* (Columns, Stairs, Elevators & Architectural Elements)
  // =========================================================================
  STRUCT_PILLAR_ROUND: {
    type: 'STRUCT_PILLAR_ROUND',
    category: 'STRUCT',
    label: 'Structural Pillar',
    asciiChar: 'O',
    w: 0.6,
    d: 0.6,
    h: 3.0,
    shape3d: 'cylinder',
    physics: 'static',
    color: '#94a3b8',
    sockets: [],
  },
  STRUCT_STAIRS_STRAIGHT: {
    type: 'STRUCT_STAIRS_STRAIGHT',
    category: 'STRUCT',
    label: 'Straight Staircase',
    asciiChar: '≡',
    w: 1.5,
    d: 3.5,
    h: 3.0,
    shape3d: 'wedge',
    physics: 'static',
    color: '#f59e0b',
    clearance: { front: 1.0, back: 1.0 },
    sockets: [
      { name: 'entry_bottom', dx: 0, dy: 1.75, dz: 0, facing: 'N' },
      { name: 'exit_top', dx: 0, dy: -1.75, dz: 3.0, facing: 'N' },
    ],
  },
  STRUCT_STAIR_STRAIGHT: {
    type: 'STRUCT_STAIR_STRAIGHT',
    category: 'STRUCT',
    label: 'Straight Staircase',
    asciiChar: '≡',
    w: 1.5,
    d: 3.5,
    h: 3.0,
    shape3d: 'wedge',
    physics: 'static',
    color: '#f59e0b',
    clearance: { front: 1.0, back: 1.0 },
    sockets: [
      { name: 'entry_bottom', dx: 0, dy: 1.75, dz: 0, facing: 'N' },
      { name: 'exit_top', dx: 0, dy: -1.75, dz: 3.0, facing: 'N' },
    ],
  },
  STRUCT_STAIRS_L: {
    type: 'STRUCT_STAIRS_L',
    category: 'STRUCT',
    label: 'L-Shaped Staircase',
    asciiChar: '≡',
    w: 2.8,
    d: 2.8,
    h: 3.0,
    shape3d: 'wedge',
    physics: 'static',
    color: '#f59e0b',
    clearance: { front: 1.0 },
    sockets: [
      { name: 'mid_landing', dx: 0.7, dy: -0.7, dz: 1.5, facing: 'E' },
    ],
  },
  STRUCT_ELEVATOR: {
    type: 'STRUCT_ELEVATOR',
    category: 'STRUCT',
    label: 'Elevator Cab',
    asciiChar: 'E',
    w: 2.2,
    d: 2.2,
    h: 3.0,
    shape3d: 'cube',
    physics: 'static',
    color: '#0284c7',
    clearance: { front: 1.2 },
    sockets: [
      { name: 'cab_center', dx: 0, dy: 0, dz: 0.05, facing: 'parent', allowedRelations: ['inside_of'] },
      { name: 'call_button', dx: 0.9, dy: 1.1, dz: 1.15, facing: 'parent', allowedRelations: ['operating'] },
    ],
  },

  // =========================================================================
  // 5. TECH_* (Displays, Servers, Terminals & Audio/Visual)
  // =========================================================================
  TECH_MONITOR_WALL: {
    type: 'TECH_MONITOR_WALL',
    category: 'TECH',
    label: 'Wall TV / Display',
    asciiChar: 'M',
    w: 1.4,
    d: 0.12,
    h: 0.8,
    shape3d: 'cube',
    physics: 'static',
    color: '#0ea5e9',
    sockets: [
      { name: 'screen_center', dx: 0, dy: 0.06, dz: 1.45, facing: 'parent' },
    ],
  },
  TECH_MONITOR_DESK: {
    type: 'TECH_MONITOR_DESK',
    category: 'TECH',
    label: 'Ultrawide Monitor',
    asciiChar: 'm',
    w: 0.75,
    d: 0.2,
    h: 0.42,
    shape3d: 'cube',
    physics: 'dynamic',
    massKg: 6.5,
    color: '#38bdf8',
    sockets: [
      { name: 'screen_center', dx: 0, dy: 0.08, dz: 0.25, facing: 'parent' },
    ],
  },
  TECH_SERVER_RACK: {
    type: 'TECH_SERVER_RACK',
    category: 'TECH',
    label: 'Server Rack',
    asciiChar: 'R',
    w: 0.8,
    d: 1.0,
    h: 2.1,
    shape3d: 'cube',
    physics: 'static',
    color: '#1e293b',
    clearance: { front: 0.9, back: 0.7 },
    sockets: [
      { name: 'console_tray', dx: 0, dy: 0.5, dz: 1.1, facing: 'parent', allowedRelations: ['operating'] },
    ],
  },
  TECH_SECURITY_CAMERA: {
    type: 'TECH_SECURITY_CAMERA',
    category: 'TECH',
    label: 'Security Camera',
    asciiChar: 'v',
    w: 0.25,
    d: 0.25,
    h: 0.2,
    shape3d: 'cone',
    physics: 'static',
    color: '#ef4444',
    sockets: [
      { name: 'lens', dx: 0, dy: 0.12, dz: 2.6, facing: 'parent' },
    ],
  },

  // =========================================================================
  // 6. DECOR_* & ITEM_* (Plants, Lamps, Rugs, Interactive Props)
  // =========================================================================
  DECOR_PLANT_POTTED: {
    type: 'DECOR_PLANT_POTTED',
    category: 'DECOR',
    label: 'Potted Plant',
    asciiChar: 'p',
    w: 0.55,
    d: 0.55,
    h: 1.2,
    shape3d: 'cone',
    physics: 'static',
    color: '#22c55e',
    sockets: [],
  },
  DECOR_POTTED_PLANT: {
    type: 'DECOR_POTTED_PLANT',
    category: 'DECOR',
    label: 'Potted Plant',
    asciiChar: 'p',
    w: 0.55,
    d: 0.55,
    h: 1.2,
    shape3d: 'cone',
    physics: 'static',
    color: '#22c55e',
    sockets: [],
  },
  DECOR_WALL_MIRROR: {
    type: 'DECOR_WALL_MIRROR',
    category: 'DECOR',
    label: 'Wall Mirror',
    asciiChar: 'm',
    w: 0.8,
    d: 0.06,
    h: 1.0,
    shape3d: 'cube',
    physics: 'static',
    color: '#e0f2fe',
    sockets: [
      { name: 'reflection_center', dx: 0, dy: 0.04, dz: 1.5, facing: 'parent' },
    ],
  },
  DECOR_FLOOR_LAMP: {
    type: 'DECOR_FLOOR_LAMP',
    category: 'DECOR',
    label: 'Floor Lamp',
    asciiChar: 'l',
    w: 0.4,
    d: 0.4,
    h: 1.65,
    shape3d: 'cylinder',
    physics: 'static',
    color: '#fde047',
    sockets: [],
  },
  DECOR_PILLOW: {
    type: 'DECOR_PILLOW',
    category: 'DECOR',
    label: 'Throw Pillow',
    asciiChar: 'o',
    w: 0.4,
    d: 0.25,
    h: 0.35,
    shape3d: 'cube',
    physics: 'dynamic',
    massKg: 0.6,
    color: '#f472b6',
    sockets: [],
  },
  ITEM_COFFEE_MUG: {
    type: 'ITEM_COFFEE_MUG',
    category: 'ITEM',
    label: 'Coffee Mug',
    asciiChar: 'u',
    w: 0.14,
    d: 0.14,
    h: 0.12,
    shape3d: 'cylinder',
    physics: 'dynamic',
    massKg: 0.35,
    color: '#f97316',
    sockets: [
      { name: 'handle', dx: 0.06, dy: 0, dz: 0.06, facing: 'parent', allowedRelations: ['holding', 'operating'] },
    ],
  },
  ITEM_LAPTOP: {
    type: 'ITEM_LAPTOP',
    category: 'ITEM',
    label: 'Laptop',
    asciiChar: 'l',
    w: 0.36,
    d: 0.25,
    h: 0.22,
    shape3d: 'cube',
    physics: 'dynamic',
    massKg: 1.6,
    color: '#94a3b8',
    sockets: [
      { name: 'keyboard', dx: 0, dy: 0.05, dz: 0.02, facing: 'parent', allowedRelations: ['operating'] },
      { name: 'screen', dx: 0, dy: -0.1, dz: 0.15, facing: 'parent' },
    ],
  },
  ITEM_BRIEFCASE: {
    type: 'ITEM_BRIEFCASE',
    category: 'ITEM',
    label: 'Briefcase',
    asciiChar: 'b',
    w: 0.45,
    d: 0.18,
    h: 0.35,
    shape3d: 'cube',
    physics: 'dynamic',
    massKg: 2.5,
    color: '#78350f',
    sockets: [
      { name: 'handle', dx: 0, dy: 0, dz: 0.35, facing: 'parent', allowedRelations: ['holding'] },
    ],
  },

  // =========================================================================
  // 7. EXT_* (Trees, Boulders, Streetlights, Vehicles & Urban Streetscape)
  // =========================================================================
  EXT_TREE_PINE: {
    type: 'EXT_TREE_PINE',
    category: 'EXT',
    label: 'Pine Tree',
    asciiChar: '♣',
    w: 3.0,
    d: 3.0,
    h: 6.0,
    shape3d: 'cone',
    physics: 'static',
    color: '#15803d',
    sockets: [],
  },
  EXT_TREE_OAK: {
    type: 'EXT_TREE_OAK',
    category: 'EXT',
    label: 'Oak Tree',
    asciiChar: '♣',
    w: 4.0,
    d: 4.0,
    h: 5.5,
    shape3d: 'sphere',
    physics: 'static',
    color: '#16a34a',
    sockets: [],
  },
  EXT_PALM_TREE: {
    type: 'EXT_PALM_TREE',
    category: 'EXT',
    label: 'Palm Tree',
    asciiChar: '♣',
    w: 3.2,
    d: 3.2,
    h: 6.5,
    shape3d: 'cone',
    physics: 'static',
    color: '#22c55e',
    sockets: [],
  },
  EXT_BUSH: {
    type: 'EXT_BUSH',
    category: 'EXT',
    label: 'Hedge Bush',
    asciiChar: '*',
    w: 1.2,
    d: 1.2,
    h: 1.1,
    shape3d: 'sphere',
    physics: 'static',
    color: '#4ade80',
    sockets: [],
  },
  EXT_BOULDER_GRANITE: {
    type: 'EXT_BOULDER_GRANITE',
    category: 'EXT',
    label: 'Granite Boulder',
    asciiChar: '▲',
    w: 2.2,
    d: 1.8,
    h: 1.6,
    shape3d: 'sphere',
    physics: 'static',
    color: '#64748b',
    sockets: [],
  },
  EXT_FOUNTAIN: {
    type: 'EXT_FOUNTAIN',
    category: 'EXT',
    label: 'Plaza Fountain',
    asciiChar: '◎',
    w: 4.0,
    d: 4.0,
    h: 1.8,
    shape3d: 'cylinder',
    physics: 'static',
    color: '#0ea5e9',
    sockets: [
      { name: 'rim_north', dx: 0, dy: -1.9, dz: 0.5, facing: 'N', allowedRelations: ['sitting_on'] },
      { name: 'rim_south', dx: 0, dy: 1.9, dz: 0.5, facing: 'S', allowedRelations: ['sitting_on'] },
    ],
  },
  EXT_STREETLIGHT: {
    type: 'EXT_STREETLIGHT',
    category: 'EXT',
    label: 'Streetlight Pole',
    asciiChar: '¡',
    w: 0.4,
    d: 0.4,
    h: 4.5,
    shape3d: 'cylinder',
    physics: 'static',
    color: '#facc15',
    sockets: [],
  },
  EXT_BENCH_PARK: {
    type: 'EXT_BENCH_PARK',
    category: 'EXT',
    label: 'Park Bench',
    asciiChar: 'b',
    w: 1.6,
    d: 0.65,
    h: 0.85,
    shape3d: 'cube',
    physics: 'static',
    color: '#a16207',
    clearance: { front: 0.5 },
    sockets: [
      { name: 'seat_left', dx: -0.45, dy: 0, dz: 0.45, facing: 'parent', allowedRelations: ['sitting_on'] },
      { name: 'seat_right', dx: 0.45, dy: 0, dz: 0.45, facing: 'parent', allowedRelations: ['sitting_on'] },
    ],
  },
  EXT_VEHICLE_SEDAN: {
    type: 'EXT_VEHICLE_SEDAN',
    category: 'EXT',
    label: 'Sedan Vehicle',
    asciiChar: 'A',
    w: 2.0,
    d: 4.5,
    h: 1.45,
    shape3d: 'prism',
    physics: 'kinematic',
    color: '#3b82f6',
    clearance: { left: 0.6, right: 0.6 },
    sockets: [
      { name: 'driver_seat', dx: -0.45, dy: 0.2, dz: 0.55, facing: 'parent', allowedRelations: ['sitting_on', 'inside_of'] },
      { name: 'passenger_seat', dx: 0.45, dy: 0.2, dz: 0.55, facing: 'parent', allowedRelations: ['sitting_on', 'inside_of'] },
    ],
  },

  // =========================================================================
  // 8. ACTOR_* (Characters, NPCs & Pets)
  // =========================================================================
  ACTOR_PERSON: {
    type: 'ACTOR_PERSON',
    category: 'ACTOR',
    label: 'Human Actor',
    asciiChar: '@',
    w: 0.6,
    d: 0.6,
    h: 1.75,
    shape3d: 'capsule',
    physics: 'kinematic',
    color: '#ec4899',
    sockets: [
      { name: 'head', dx: 0, dy: 0, dz: 1.62, facing: 'parent' },
      { name: 'leftHand', dx: -0.28, dy: 0.2, dz: 1.05, facing: 'parent' },
      { name: 'rightHand', dx: 0.28, dy: 0.2, dz: 1.05, facing: 'parent' },
      { name: 'pelvis', dx: 0, dy: 0, dz: 0.92, facing: 'parent' },
    ],
  },
  ACTOR_PERSON_SEATED: {
    type: 'ACTOR_PERSON_SEATED',
    category: 'ACTOR',
    label: 'Seated Actor',
    asciiChar: '©',
    w: 0.6,
    d: 0.6,
    h: 1.35,
    shape3d: 'capsule',
    physics: 'kinematic',
    color: '#ec4899',
    sockets: [
      { name: 'head', dx: 0, dy: 0, dz: 1.25, facing: 'parent' },
      { name: 'leftHand', dx: -0.28, dy: 0.25, dz: 0.78, facing: 'parent' },
      { name: 'rightHand', dx: 0.28, dy: 0.25, dz: 0.78, facing: 'parent' },
    ],
  },
  ACTOR_GUARD: {
    type: 'ACTOR_GUARD',
    category: 'ACTOR',
    label: 'Security Guard',
    asciiChar: '@',
    w: 0.65,
    d: 0.65,
    h: 1.82,
    shape3d: 'capsule',
    physics: 'kinematic',
    color: '#38bdf8',
    sockets: [
      { name: 'head', dx: 0, dy: 0, dz: 1.68, facing: 'parent' },
      { name: 'leftHand', dx: -0.3, dy: 0.2, dz: 1.1, facing: 'parent' },
      { name: 'rightHand', dx: 0.3, dy: 0.2, dz: 1.1, facing: 'parent' },
    ],
  },
  ACTOR_EXECUTIVE: {
    type: 'ACTOR_EXECUTIVE',
    category: 'ACTOR',
    label: 'Executive NPC',
    asciiChar: '@',
    w: 0.6,
    d: 0.6,
    h: 1.76,
    shape3d: 'capsule',
    physics: 'kinematic',
    color: '#f43f5e',
    sockets: [
      { name: 'head', dx: 0, dy: 0, dz: 1.62, facing: 'parent' },
      { name: 'leftHand', dx: -0.28, dy: 0.2, dz: 1.05, facing: 'parent' },
      { name: 'rightHand', dx: 0.28, dy: 0.2, dz: 1.05, facing: 'parent' },
    ],
  },
  ACTOR_DOG: {
    type: 'ACTOR_DOG',
    category: 'ACTOR',
    label: 'Companion Dog',
    asciiChar: 'd',
    w: 0.45,
    d: 0.75,
    h: 0.6,
    shape3d: 'capsule',
    physics: 'kinematic',
    color: '#fbbf24',
    sockets: [
      { name: 'head', dx: 0, dy: 0.3, dz: 0.55, facing: 'parent' },
    ],
  },
  ACTOR_CAT: {
    type: 'ACTOR_CAT',
    category: 'ACTOR',
    label: 'Cat',
    asciiChar: 'k',
    w: 0.35,
    d: 0.45,
    h: 0.32,
    shape3d: 'sphere',
    physics: 'kinematic',
    color: '#fb923c',
    sockets: [],
  },

  // =========================================================================
  // 9. CUSTOM ESCAPE HATCH (§4.6)
  // =========================================================================
  CUSTOM: {
    type: 'CUSTOM',
    category: 'CUSTOM',
    label: 'Custom Ad-Hoc Sticker',
    asciiChar: '□',
    w: 1.0,
    d: 1.0,
    h: 1.0,
    shape3d: 'cube',
    physics: 'static',
    color: '#8d8a80',
    sockets: [
      { name: 'surface_center', dx: 0, dy: 0, dz: 1.0, facing: 'parent', allowedRelations: ['on_top_of', 'operating'] },
      { name: 'seat_0', dx: 0, dy: 0, dz: 0.45, facing: 'parent', allowedRelations: ['sitting_on'] },
    ],
  },
};

export interface MaterialDefinition {
  id: string;
  label: string;
  category: 'floor' | 'wall' | 'outdoor' | 'route' | 'roof';
  kind: 'fill' | 'stroke';
  colorHex: string;
  color: string;
  accentColor: string;
  pattern: string;
  roughness: number;
  metalness: number;
  defaultThicknessM?: number;
  defaultHeightM?: number;
  defaultThickness?: number;
  defaultHeightZ?: number;
}

const RAW_MATERIAL_REGISTRY: Record<string, Omit<MaterialDefinition, 'kind' | 'color' | 'accentColor' | 'pattern' | 'defaultThickness' | 'defaultHeightZ'>> = {
  // Floor Fills
  hardwood_oak: { id: 'hardwood_oak', label: 'Oak Hardwood', category: 'floor', colorHex: '#8c6239', roughness: 0.45, metalness: 0.05 },
  marble_white: { id: 'marble_white', label: 'Carrara Marble', category: 'floor', colorHex: '#e2e8f0', roughness: 0.18, metalness: 0.1 },
  tile_hex_white: { id: 'tile_hex_white', label: 'Hex Ceramic Tile', category: 'floor', colorHex: '#cbd5e1', roughness: 0.25, metalness: 0.05 },
  tile_ceramic: { id: 'tile_ceramic', label: 'Warm Ceramic Tile', category: 'floor', colorHex: '#d6d3d1', roughness: 0.3, metalness: 0.05 },
  carpet_plush: { id: 'carpet_plush', label: 'Plush Carpet', category: 'floor', colorHex: '#334155', roughness: 0.92, metalness: 0.0 },
  carpet_hotel: { id: 'carpet_hotel', label: 'Velvet Corridor Carpet', category: 'floor', colorHex: '#4c1d95', roughness: 0.88, metalness: 0.0 },
  concrete_pad: { id: 'concrete_pad', label: 'Polished Concrete', category: 'floor', colorHex: '#64748b', roughness: 0.6, metalness: 0.05 },
  subfloor_concrete: { id: 'subfloor_concrete', label: 'Subfloor Slab', category: 'floor', colorHex: '#475569', roughness: 0.75, metalness: 0.02 },
  stair_treads: { id: 'stair_treads', label: 'Timber Stair Treads', category: 'floor', colorHex: '#a16207', roughness: 0.5, metalness: 0.08 },
  ceiling_cutout_void: { id: 'ceiling_cutout_void', label: 'Vertical Shaft Cutout', category: 'floor', colorHex: '#0f172a', roughness: 0.9, metalness: 0.0 },

  // Outdoor & Route Fills
  grass_lawn: { id: 'grass_lawn', label: 'Manicured Lawn', category: 'outdoor', colorHex: '#15803d', roughness: 0.9, metalness: 0.0 },
  stone_flagstone: { id: 'stone_flagstone', label: 'Flagstone Patio', category: 'outdoor', colorHex: '#78716c', roughness: 0.75, metalness: 0.05 },
  asphalt_street_2lane: { id: 'asphalt_street_2lane', label: '2-Lane Asphalt Street', category: 'route', colorHex: '#1e293b', roughness: 0.85, metalness: 0.02 },
  concrete_paver: { id: 'concrete_paver', label: 'Sidewalk Paver', category: 'route', colorHex: '#94a3b8', roughness: 0.7, metalness: 0.02 },
  roof_tile_grey: { id: 'roof_tile_grey', label: 'Grey Clay Roof Tile', category: 'roof', colorHex: '#5b6066', roughness: 0.85, metalness: 0.02 },
  roof_tile_clay: { id: 'roof_tile_clay', label: 'Red Clay Roof Tile', category: 'roof', colorHex: '#8a5442', roughness: 0.85, metalness: 0.02 },
  roof_glazed_green: { id: 'roof_glazed_green', label: 'Green Glazed Tile', category: 'roof', colorHex: '#4f7a5c', roughness: 0.45, metalness: 0.05 },
  roof_thatch: { id: 'roof_thatch', label: 'Thatch', category: 'roof', colorHex: '#9c8657', roughness: 1, metalness: 0 },
  water_canal: { id: 'water_canal', label: 'Canal Water', category: 'outdoor', colorHex: '#1d6fa5', roughness: 0.12, metalness: 0.1 },
  dirt_road_rutted: { id: 'dirt_road_rutted', label: 'Rutted Dirt Trail', category: 'route', colorHex: '#78350f', roughness: 0.95, metalness: 0.0 },

  // Wall & Barrier Strokes
  wall_drywall: { id: 'wall_drywall', label: 'Interior Drywall', category: 'wall', colorHex: '#cbd5e1', roughness: 0.65, metalness: 0.02, defaultThicknessM: 0.14, defaultHeightM: 3.0 },
  wall_brick_exterior: { id: 'wall_brick_exterior', label: 'Exterior Brick Wall', category: 'wall', colorHex: '#9a3412', roughness: 0.8, metalness: 0.04, defaultThicknessM: 0.25, defaultHeightM: 3.4 },
  wall_glass_curtain: { id: 'wall_glass_curtain', label: 'Glass Curtain Wall', category: 'wall', colorHex: '#38bdf8', roughness: 0.1, metalness: 0.2, defaultThicknessM: 0.08, defaultHeightM: 3.2 },
  railing_glass: { id: 'railing_glass', label: 'Glass Safety Railing', category: 'wall', colorHex: '#7dd3fc', roughness: 0.15, metalness: 0.3, defaultThicknessM: 0.06, defaultHeightM: 1.1 },
  railing_wood: { id: 'railing_wood', label: 'Carved Wood Railing', category: 'wall', colorHex: '#6b3a2a', roughness: 0.7, metalness: 0, defaultThicknessM: 0.08, defaultHeightM: 1.1 },
  railing_steel: { id: 'railing_steel', label: 'Steel Balustrade', category: 'wall', colorHex: '#94a3b8', roughness: 0.35, metalness: 0.75, defaultThicknessM: 0.08, defaultHeightM: 1.1 },
  fence_picket: { id: 'fence_picket', label: 'Perimeter Fence', category: 'wall', colorHex: '#d6d3d1', roughness: 0.6, metalness: 0.05, defaultThicknessM: 0.1, defaultHeightM: 1.2 },
  curb_concrete: { id: 'curb_concrete', label: 'Concrete Street Curb', category: 'wall', colorHex: '#94a3b8', roughness: 0.75, metalness: 0.02, defaultThicknessM: 0.15, defaultHeightM: 0.15 },
  none: { id: 'none', label: 'No Wall / Open Edge', category: 'wall', colorHex: 'transparent', roughness: 1, metalness: 0, defaultThicknessM: 0, defaultHeightM: 0 },
};

export const MATERIAL_REGISTRY: Record<string, MaterialDefinition> = Object.fromEntries(
  Object.entries(RAW_MATERIAL_REGISTRY).map(([k, v]) => [
    k,
    {
      ...v,
      kind: v.category === 'wall' ? 'stroke' : 'fill',
      color: v.colorHex,
      accentColor: k.includes('water') ? '#7cc4ea' : '#1e293b',
      pattern: k.includes('wood') || k.includes('stair') ? 'wood' : k.includes('tile') ? 'tile' : k.includes('marble') ? 'marble' : k.includes('brick') ? 'brick' : k.includes('carpet') ? 'carpet' : k.includes('grass') ? 'grass' : k.includes('water') ? 'water' : 'solid',
      defaultThickness: v.defaultThicknessM,
      defaultHeightZ: v.defaultHeightM,
    },
  ])
);

export interface ZoneTypeDefinition {
  zoneType: string;
  scale: 'Macro' | 'Mid-Scale' | 'Micro' | 'Sensory';
  category: string;
  color: string;
  description: string;
  defaultPcg: Record<string, any>;
}

export const ZONE_REGISTRY: Record<string, ZoneTypeDefinition> = {
  // 1. Ecological / Biome Zones
  BIOME_DESERT_DUNES: {
    zoneType: 'BIOME_DESERT_DUNES',
    scale: 'Macro',
    category: 'Ecological / Biome',
    color: '#f59e0b',
    description: 'Sand dunes heightmap + arid rock spires and palm oasis falloff',
    defaultPcg: { falloffBlend: 25.0, scatter: ['EXT_BOULDER_GRANITE', 'EXT_PALM_TREE'], density: 0.15 },
  },
  BIOME_PINE_FOREST: {
    zoneType: 'BIOME_PINE_FOREST',
    scale: 'Macro',
    category: 'Ecological / Biome',
    color: '#10b981',
    description: 'Dense pine timber scatter with granite boulders and undergrowth clearings',
    defaultPcg: { falloffBlend: 20.0, scatter: ['EXT_TREE_PINE', 'EXT_BOULDER_GRANITE', 'EXT_BUSH'], density: 0.45 },
  },
  BIOME_PALM_OASIS: {
    zoneType: 'BIOME_PALM_OASIS',
    scale: 'Macro',
    category: 'Ecological / Biome',
    color: '#14b8a6',
    description: 'Lush palm oasis pocket with water table and reed clumps',
    defaultPcg: { falloffBlend: 25.0, moisture: 0.9, scatter: ['EXT_PALM_TREE', 'EXT_BUSH'], density: 0.4 },
  },
  BIOME_ALPINE_SNOW: {
    zoneType: 'BIOME_ALPINE_SNOW',
    scale: 'Macro',
    category: 'Ecological / Biome',
    color: '#e0f2fe',
    description: 'High-altitude snowpack with jagged granite outcrops and sparse pines',
    defaultPcg: { falloffBlend: 30.0, scatter: ['EXT_BOULDER_GRANITE', 'EXT_TREE_PINE'], density: 0.2 },
  },

  // 2. Urban & Civic Districts
  URBAN_COMMERCIAL_CORE: {
    zoneType: 'URBAN_COMMERCIAL_CORE',
    scale: 'Macro',
    category: 'Urban & Civic',
    color: '#38bdf8',
    description: 'Subdivides into city blocks, grid streets, sidewalks, streetlights, and multi-story shells',
    defaultPcg: { lotSize: [24, 18], heightRangeZ: [12.0, 36.0], autoSubdivideRoutes: 'GRID_ASPHALT_2LANE', density: 0.85 },
  },
  URBAN_DOWNTOWN_HIGHRISE: {
    zoneType: 'URBAN_DOWNTOWN_HIGHRISE',
    scale: 'Macro',
    category: 'Urban & Civic',
    color: '#0284c7',
    description: 'High-density commercial towers with glass curtain facades and boulevard trees',
    defaultPcg: { lotSize: [28, 22], heightRangeZ: [24.0, 60.0], density: 0.9 },
  },
  RESIDENTIAL_SUBURB: {
    zoneType: 'RESIDENTIAL_SUBURB',
    scale: 'Macro',
    category: 'Urban & Civic',
    color: '#a855f7',
    description: 'Suburban residential lots with driveways, picket fences, and oak trees',
    defaultPcg: { lotSize: [16, 14], heightRangeZ: [4.0, 8.0], density: 0.65 },
  },

  // 3. Resource & Agriculture
  AGRICULTURE_FARMLAND: {
    zoneType: 'AGRICULTURE_FARMLAND',
    scale: 'Macro',
    category: 'Resource & Agriculture',
    color: '#84cc16',
    description: 'Crop furrow rows, rural wood fencing, irrigation ditches, and farm structures',
    defaultPcg: { cropPattern: 'FURROW_ROWS_NS', subPlots: 6, density: 0.75 },
  },
  AGRICULTURE_ORCHARD: {
    zoneType: 'AGRICULTURE_ORCHARD',
    scale: 'Macro',
    category: 'Resource & Agriculture',
    color: '#22c55e',
    description: 'Grid-aligned fruit tree rows with dirt access lanes',
    defaultPcg: { spacingM: 5.0, scatter: ['EXT_TREE_OAK'], density: 0.7 },
  },

  // 4. Transit, Security & Logistics
  TRANSIT_PARKING_LOT: {
    zoneType: 'TRANSIT_PARKING_LOT',
    scale: 'Mid-Scale',
    category: 'Transit & Logistics',
    color: '#facc15',
    description: 'Paints parking stall lines, driving lanes, wheel stops, streetlights, and parked sedans',
    defaultPcg: { stallSize: [2.6, 5.2], occupancy: 0.6, scatter: ['EXT_VEHICLE_SEDAN', 'EXT_STREETLIGHT'] },
  },
  SECURITY_RESTRICTED_PERIMETER: {
    zoneType: 'SECURITY_RESTRICTED_PERIMETER',
    scale: 'Mid-Scale',
    category: 'Transit & Logistics',
    color: '#ef4444',
    description: 'Wraps perimeter in security fencing with floodlights and a checkpoint gate',
    defaultPcg: { perimeterFence: true, securityCameras: true },
  },

  // 5. Interior Functional Zones (Micro Floorplan PCG)
  INTERIOR_CUBICLES: {
    zoneType: 'INTERIOR_CUBICLES',
    scale: 'Micro',
    category: 'Interior Functional',
    color: '#818cf8',
    description: 'Populates aligned desk + swivel chair + monitor clusters with walking aisles',
    defaultPcg: { clusterSpacing: [2.4, 2.2], density: 0.75 },
  },
  INTERIOR_CUBICLE_FARM: {
    zoneType: 'INTERIOR_CUBICLE_FARM',
    scale: 'Micro',
    category: 'Interior Functional',
    color: '#818cf8',
    description: 'Populates aligned desk + swivel chair + monitor clusters with walking aisles',
    defaultPcg: { clusterSpacing: [2.4, 2.2], density: 0.75 },
  },
  INTERIOR_RESTAURANT_DINING: {
    zoneType: 'INTERIOR_RESTAURANT_DINING',
    scale: 'Micro',
    category: 'Interior Functional',
    color: '#fb923c',
    description: 'Places dining tables with perimeter chairs and warm pendant light anchors',
    defaultPcg: { tableSpacing: [3.0, 3.0], chairsPerTable: 4, density: 0.7 },
  },
  INTERIOR_WAREHOUSE_RACKS: {
    zoneType: 'INTERIOR_WAREHOUSE_RACKS',
    scale: 'Micro',
    category: 'Interior Functional',
    color: '#fbbf24',
    description: 'Generates parallel heavy storage shelving aisles',
    defaultPcg: { aisleWidthM: 2.4, density: 0.8 },
  },

  // 6. Sensory, Weather & Event Triggers
  EVENT_TRIGGER: {
    zoneType: 'EVENT_TRIGGER',
    scale: 'Sensory',
    category: 'Sensory & Triggers',
    color: '#ec4899',
    description: 'Non-physical trigger volume for ambient audio, timeline playback, or portal unlocking',
    defaultPcg: { density: 0 },
  },
  LIGHTING_NEON_DISTRICT: {
    zoneType: 'LIGHTING_NEON_DISTRICT',
    scale: 'Sensory',
    category: 'Sensory & Triggers',
    color: '#f472b6',
    description: 'Atmospheric neon lighting and wet-pavement reflection override',
    defaultPcg: { density: 0.5 },
  },
};

export interface BiomeDefinition {
  id: string;
  label: string;
  groundColor: string;
  elevationBaseM: number;
  scatterProfile: Array<{ stickerType: string; densityPerSqM: number }>;
}

export const BIOME_REGISTRY: Record<string, BiomeDefinition> = {
  TEMPERATE_GRASSLAND: {
    id: 'TEMPERATE_GRASSLAND',
    label: 'Temperate Grassland',
    groundColor: '#14532d',
    elevationBaseM: 0,
    scatterProfile: [
      { stickerType: 'EXT_TREE_OAK', densityPerSqM: 0.015 },
      { stickerType: 'EXT_BUSH', densityPerSqM: 0.04 },
    ],
  },
  PINE_HIGHLANDS: {
    id: 'PINE_HIGHLANDS',
    label: 'Pine Highlands',
    groundColor: '#064e3b',
    elevationBaseM: 6,
    scatterProfile: [
      { stickerType: 'EXT_TREE_PINE', densityPerSqM: 0.06 },
      { stickerType: 'EXT_BOULDER_GRANITE', densityPerSqM: 0.02 },
      { stickerType: 'EXT_BUSH', densityPerSqM: 0.08 },
    ],
  },
  ALPINE_TUNDRA: {
    id: 'ALPINE_TUNDRA',
    label: 'Alpine Tundra',
    groundColor: '#334155',
    elevationBaseM: 14,
    scatterProfile: [
      { stickerType: 'EXT_BOULDER_GRANITE', densityPerSqM: 0.04 },
      { stickerType: 'EXT_TREE_PINE', densityPerSqM: 0.02 },
    ],
  },
  ALPINE_RIDGE: {
    id: 'ALPINE_RIDGE',
    label: 'Alpine Ridge',
    groundColor: '#334155',
    elevationBaseM: 16,
    scatterProfile: [
      { stickerType: 'EXT_BOULDER_GRANITE', densityPerSqM: 0.05 },
      { stickerType: 'EXT_TREE_PINE', densityPerSqM: 0.025 },
    ],
  },
  RED_ROCK_DESERT: {
    id: 'RED_ROCK_DESERT',
    label: 'Red Rock Desert',
    groundColor: '#7c2d12',
    elevationBaseM: 2,
    scatterProfile: [
      { stickerType: 'EXT_BOULDER_GRANITE', densityPerSqM: 0.03 },
    ],
  },
  LUSH_VALLEY: {
    id: 'LUSH_VALLEY',
    label: 'Lush Valley',
    groundColor: '#166534',
    elevationBaseM: 1,
    scatterProfile: [
      { stickerType: 'EXT_TREE_OAK', densityPerSqM: 0.04 },
      { stickerType: 'EXT_BUSH', densityPerSqM: 0.06 },
    ],
  },
  COASTAL_PLAIN: {
    id: 'COASTAL_PLAIN',
    label: 'Coastal Plain',
    groundColor: '#0f766e',
    elevationBaseM: 0.5,
    scatterProfile: [
      { stickerType: 'EXT_PALM_TREE', densityPerSqM: 0.03 },
      { stickerType: 'EXT_BUSH', densityPerSqM: 0.04 },
    ],
  },
  URBAN_CORE: {
    id: 'URBAN_CORE',
    label: 'Urban Core',
    groundColor: '#1e293b',
    elevationBaseM: 0.2,
    scatterProfile: [
      { stickerType: 'EXT_STREETLIGHT', densityPerSqM: 0.01 },
    ],
  },
  OCEAN_DEEP: {
    id: 'OCEAN_DEEP',
    label: 'Deep Ocean',
    groundColor: '#0c4a6e',
    elevationBaseM: -4,
    scatterProfile: [],
  },
  INTERIOR_SLAB: {
    id: 'INTERIOR_SLAB',
    label: 'Interior Structural Slab',
    groundColor: '#1e293b',
    elevationBaseM: 0,
    scatterProfile: [],
  },
};

export interface PrefabTemplate {
  id: string;
  label: string;
  description: string;
  w: number;
  d: number;
  jsx: string;
}

export const PREFAB_REGISTRY: Record<string, PrefabTemplate> = {
  standard_hotel_suite: {
    id: 'standard_hotel_suite',
    label: 'Standard Hotel Suite (Queen Bed + Lounge + Desk)',
    description: 'Furnished 6m x 5m hotel suite with Queen bed, nightstand, work desk, swivel chair, and wall TV',
    w: 6,
    d: 5,
    jsx: `
      <Frame id="suite_frame" x={0} y={0} w={6} d={5} fill="carpet_plush" stroke="wall_drywall" heightZ={3.0}>
        <Portal id="suite_door" edge="S" offset={1.5} width={1.0} type="DOOR_HINGED" />
      </Frame>
      <Sticker id="bed_main" type="FURN_BED_QUEEN" x={3.0} y={1.3} facing="S" />
      <Sticker id="nightstand_left" type="FURN_NIGHTSTAND" x={1.7} y={0.6} facing="S" />
      <Sticker id="desk_work" type="FURN_DESK" x={4.8} y={3.8} facing="N" />
      <Sticker id="chair_work" type="FURN_CHAIR_SWIVEL" x={4.8} y={4.3} facing="N" relations={[{ type: "tucked_under", target: "desk_work" }]} />
      <Sticker id="tv_wall" type="TECH_MONITOR_WALL" x={3.0} y={4.85} facing="N" />
    `,
  },
  bathroom_compact: {
    id: 'bathroom_compact',
    label: 'Compact Full Bathroom (4m x 3m)',
    description: 'Bathroom frame with hex tile floor, toilet, bathtub, and single vanity with wall mirror',
    w: 4,
    d: 3,
    jsx: `
      <Frame id="bath_frame" x={0} y={0} w={4} d={3} fill="tile_hex_white" stroke="wall_drywall" heightZ={2.8}>
        <Portal id="bath_door" edge="S" offset={1.5} width={0.9} type="DOOR_HINGED" />
      </Frame>
      <Sticker id="bath_toilet" type="PLUMBING_TOILET" x={0.8} y={0.5} facing="S" />
      <Sticker id="bath_tub" type="PLUMBING_BATHTUB" x={2.8} y={0.6} facing="S" />
      <Sticker id="bath_vanity" type="COUNTER_VANITY_SINGLE" x={0.6} y={1.8} facing="E" />
    `,
  },
  executive_office: {
    id: 'executive_office',
    label: 'Executive Office Pod (6m x 5m)',
    description: 'Executive desk, swivel chair, client sofa, coffee table, and seated engineer',
    w: 6,
    d: 5,
    jsx: `
      <Frame id="exec_frame" x={0} y={0} w={6} d={5} fill="hardwood_oak" stroke="wall_drywall" heightZ={3.0}>
        <Portal id="exec_door" edge="S" offset={3.0} width={1.1} type="DOOR_HINGED" />
      </Frame>
      <Sticker id="exec_desk" type="FURN_DESK_EXEC" x={2.2} y={1.6} facing="S" />
      <Sticker id="exec_chair" type="FURN_CHAIR_SWIVEL" x={2.2} y={1.0} facing="S" relations={[{ type: "tucked_under", target: "exec_desk" }]} />
      <Sticker id="exec_sofa" type="FURN_SOFA_3SEAT" x={4.4} y={3.8} facing="N" />
      <Sticker id="exec_plant" type="DECOR_PLANT_POTTED" x={0.7} y={0.7} facing="S" />
    `,
  },
  kitchen_galley: {
    id: 'kitchen_galley',
    label: 'Modern Kitchen & Island (5m x 4m)',
    description: 'Counter run, refrigerator, range stove, kitchen island, and 3 bar stools',
    w: 5,
    d: 4,
    jsx: `
      <Frame id="kitchen_frame" x={0} y={0} w={5} d={4} fill="tile_ceramic" stroke="wall_drywall" heightZ={2.9}>
        <Portal id="kitchen_arch" edge="S" offset={2.5} width={1.6} type="DOOR_ARCHWAY" />
      </Frame>
      <Sticker id="k_fridge" type="KITCHEN_FRIDGE" x={0.7} y={0.55} facing="S" />
      <Sticker id="k_counter" type="KITCHEN_COUNTER_RUN" x={2.5} y={0.45} facing="S" />
      <Sticker id="k_stove" type="KITCHEN_STOVE" x={4.2} y={0.5} facing="S" />
      <Sticker id="k_island" type="KITCHEN_ISLAND" x={2.5} y={2.3} facing="N" />
      <Sticker id="k_stool_1" type="FURN_STOOL" x={1.8} y={3.0} facing="N" />
      <Sticker id="k_stool_2" type="FURN_STOOL" x={2.5} y={3.0} facing="N" />
      <Sticker id="k_stool_3" type="FURN_STOOL" x={3.2} y={3.0} facing="N" />
    `,
  },
};
