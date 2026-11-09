import { z } from 'zod';
import { STICKER_REGISTRY, type LayerId } from './registry.js';

export const DirectionSchema = z.enum(['N', 'S', 'E', 'W']);

export const BOARD_SCALE_TIERS = [
  'macro',
  'meso',
  'micro-structure',
  'micro-interior',
  'vehicle-interior',
] as const;
export const BoardScaleSchema = z.enum(BOARD_SCALE_TIERS);
export type BoardScale = z.infer<typeof BoardScaleSchema>;

export const SEMANTIC_BRUSH_KINDS = [
  'foliage_dense',
  'foliage_scrub',
  'canopy_trees',
  'tall_grass',
  'rock_talus',
  'wet_asphalt',
  'mud_track',
  'water_pond',
  'snow_drift',
] as const;
export const SemanticBrushKindSchema = z.enum(SEMANTIC_BRUSH_KINDS);
export type SemanticBrushKind = z.infer<typeof SemanticBrushKindSchema>;

/**
 * Formats a 0-based entity index into a sequential 4-character alphanumeric callout tag:
 * 0 -> "A001", 998 -> "A999", 999 -> "B001", ..., 25973 -> "Z999".
 */
export function formatCalloutCode(index: number): string {
  const safe = Math.max(0, Math.floor(index));
  const letterIdx = Math.min(25, Math.floor(safe / 999));
  const num = (safe % 999) + 1;
  return `${String.fromCharCode(65 + letterIdx)}${String(num).padStart(3, '0')}`;
}

/**
 * Parses a callout tag ("A001".."Z999") back into its 0-based index, or -1 if invalid.
 */
export function parseCalloutCode(code: string): number {
  const m = /^([A-Z])(\d{3})$/.exec(String(code || '').trim().toUpperCase());
  if (!m) return -1;
  const letterIdx = m[1].charCodeAt(0) - 65;
  const num = Number(m[2]);
  if (num < 1 || num > 999) return -1;
  return letterIdx * 999 + (num - 1);
}

export const EnvironmentSchema = z.object({
  sky: z.string().default('SUNSET_CLEAR'),
  horizon: z.string().optional(),
  fogDensity: z.number().default(0.015),
  wind: z
    .union([
      z.string(),
      z.object({
        dir: z.string().default('NW'),
        speed: z.number().default(3.5),
      }),
    ])
    .optional(),
  timeOfDay: z.number().default(16.5),
});

export const RegionSchema = z.object({
  id: z.string(),
  x: z.number(),
  y: z.number(),
  r: z.number().default(15),
  biome: z.string(),
  color: z.string().optional(),
  label: z.string().optional(),
});

export const WorldEdgeSchema = z.object({
  id: z.string().optional(),
  from: z.string(),
  to: z.string(),
  access: z.enum(['ACCESSIBLE', 'INACCESSIBLE', 'CHOKEPOINT', 'UNDECLARED']),
  barrier: z.string().optional(),
  corridor: z.string().optional(),
  peakZ: z.number().optional(),
  depthZ: z.number().optional(),
  width: z.number().optional(),
  chokepointId: z.string().optional(),
  meta: z.record(z.any()).optional(),
});

export const ZoneSchema = z.object({
  id: z.string(),
  shape: z.enum(['box', 'circle', 'polygon']).default('box'),
  x: z.number().default(0),
  y: z.number().default(0),
  w: z.number().optional(),
  d: z.number().optional(),
  r: z.number().optional(),
  polygon: z.array(z.tuple([z.number(), z.number()])).optional(),
  zoneType: z.string(),
  brush: SemanticBrushKindSchema.optional(),
  density: z.number().optional(),
  seed: z.number().optional(),
  calloutId: z.string().optional(),
  descriptor: z.string().optional(),
  color: z.string().optional(),
  pcgDensity: z.number().optional(),
  pcg: z.record(z.any()).optional(),
  relations: z.array(z.record(z.any())).optional(),
  meta: z.record(z.any()).optional(),
});

export const BrushRegionSchema = z.object({
  id: z.string(),
  polygon: z.array(z.tuple([z.number(), z.number()])),
  fill: z.string().default('stone_flagstone'),
  stroke: z.string().default('none'),
  elevationZ: z.number().default(0.02),
  brush: SemanticBrushKindSchema.optional(),
  density: z.number().optional(),
  seed: z.number().optional(),
  calloutId: z.string().optional(),
  descriptor: z.string().optional(),
  label: z.string().optional(),
  meta: z.record(z.any()).optional(),
});

export const RouteRepeatStickersSchema = z.object({
  type: z.string(),
  spacing: z.number().default(10.0),
  side: z.enum(['left', 'right', 'both', 'center']).default('both'),
  offset: z.number().default(0.8),
});

export const RouteSchema = z.object({
  id: z.string(),
  kind: z.string().default('ASPHALT_STREET'),
  points: z.array(z.tuple([z.number(), z.number()])),
  curve: z.enum(['linear', 'catmull_rom', 'bezier']).default('linear').optional(),
  width: z.number().default(3.0),
  fill: z.string().optional(),
  stroke: z.string().optional(),
  color: z.string().optional(),
  sidewalks: z.record(z.any()).optional(),
  repeatStickers: RouteRepeatStickersSchema.optional(),
  meta: z.record(z.any()).optional(),
});

export const PortalSchema = z.object({
  id: z.string(),
  stitchId: z.string().optional(),
  edge: DirectionSchema,
  offset: z.number(),
  width: z.number().default(1.0),
  type: z.string().default('DOOR_HINGED'),
  connectsTo: z.string().optional(),
  stitchTo: z.string().optional(),
  /** Bottom of the opening above the frame's floor (windows default to sill height, doors to 0) */
  elevationZ: z.number().optional(),
  /** Height of the opening (default: up to door-head height) */
  heightZ: z.number().optional(),
  state: z.enum(['CLOSED', 'OPEN', 'LOCKED']).optional(),
  /** What its tag calls it (default: from the id) */
  label: z.string().optional(),
  descriptor: z.string().optional(),
  calloutId: z.string().optional(),
});

export const CeilingConfigSchema = z.object({
  type: z.enum(['flat_drywall', 'vaulted', 'exposed_beams', 'open_sky', 'glass_skylight']).default('flat_drywall'),
  heightZ: z.number().optional(),
  autoLight: z.enum(['recessed_grid', 'central_chandelier', 'fluorescent_office', 'warm_pendants', 'none']).optional(),
  lightTempK: z.number().default(3500),
});

/**
 * Roof over a Frame (on a building slot it covers the whole building, above its top floor).
 * gable = two slopes with end walls; hip = four slopes; hip_gable = hip with short gable ends
 * (the late-Ming xieshan); flat = slab with a low parapet. The ridge runs along the longer side
 * unless set.
 */
export const RoofSchema = z.object({
  type: z.enum(['flat', 'gable', 'hip', 'hip_gable']).default('gable'),
  pitch: z.number().default(30),
  overhang: z.number().default(0.5),
  material: z.string().default('roof_tile_grey'),
  ridge: z.enum(['auto', 'x', 'y']).default('auto'),
  /** Eave height above the frame's floor; defaults to the wall (or building) height */
  baseZ: z.number().optional(),
});

export const FrameSchema = z.object({
  id: z.string(),
  x: z.number(),
  y: z.number(),
  w: z.number(),
  d: z.number(),
  heightZ: z.number().default(3.0),
  fill: z.string().default('hardwood_oak'),
  stroke: z.string().default('wall_drywall'),
  strokeAlign: z.enum(['outer', 'center', 'inner']).default('center').optional(),
  color: z.string().optional(),
  strokeMeta: z.record(z.any()).optional(),
  portals: z.array(PortalSchema).optional(),
  ceiling: CeilingConfigSchema.or(z.record(z.any())).optional(),
  roof: RoofSchema.optional(),
  enclosure: z.enum(['indoor', 'outdoor_deck', 'atrium_void']).default('indoor'),
  foundation: z.enum(['flatten_terrace', 'concrete_plinth', 'stilts', 'auto_level_pad']).default('flatten_terrace'),
  childScope: z.string().optional(),
  // Nesting placement of childScope inside this slot: clockwise turn and base height above the parent floor
  rotation: z.union([z.literal(0), z.literal(90), z.literal(180), z.literal(270)]).optional(),
  elevationZ: z.number().optional(),
  scale: BoardScaleSchema.optional(),
  bindVehicle: z.string().optional(),
  calloutId: z.string().optional(),
  descriptor: z.string().optional(),
  label: z.string().optional(),
  locked: z.boolean().optional(),
  isVerticalConnector: z.boolean().optional(),
  connectorType: z.string().optional(),
  fromLevel: z.number().optional(),
  toLevel: z.number().optional(),
  entryEdge: DirectionSchema.optional(),
  exitEdge: DirectionSchema.optional(),
  arrivalEdge: DirectionSchema.optional(),
  railingEdges: z.array(DirectionSchema).optional(),
  ceilingCutout: z.boolean().optional(),
  isLanding: z.boolean().optional(),
  sourceId: z.string().optional(),
  levels: z.array(z.number()).optional(),
  triggers: z.record(z.any()).optional(),
  audio: z.record(z.any()).optional(),
});

export const RelationItemSchema = z.object({
  type: z.enum([
    'sitting_on',
    'lying_on',
    'lying_in',
    'on_top_of',
    'inside_of',
    'contained_in',
    'tucked_under',
    'underneath',
    'leaning_against',
    'leaning_on',
    'mounted_on',
    'attached_to',
    'snapped_to',
    'holding',
    'carrying',
    'operating',
    'interacting_with',
    'facing',
    'grounded_to',
    'connects_vertical',
    'seam_bound',
  ]),
  target: z.string(),
  socket: z.string().optional(),
  offset: z.number().optional(),
  clearance: z.number().optional(),
  edge: DirectionSchema.optional(),
  elevationZ: z.number().optional(),
  hand: z.enum(['left', 'right', 'both']).optional(),
  handsOn: z.string().optional(),
});

export const ArticulationSchema = z.object({
  part: z.string().default('door_right'),
  angleDeg: z.number().default(0),
  state: z.string().optional(),
});

export const ChildrenRepeatSchema = z.object({
  type: z.string(),
  pattern: z.enum(['perimeter', 'linear', 'grid']).default('perimeter'),
  count: z.number().default(4),
  facing: z.enum(['inward', 'outward', 'N', 'S', 'E', 'W']).default('inward'),
  spacing: z.number().optional(),
});

export const StickerSchema = z.object({
  id: z.string(),
  type: z.string(),
  x: z.number(),
  y: z.number(),
  z: z.number().optional(),
  w: z.number().optional(),
  d: z.number().optional(),
  h: z.number().optional(),
  facing: DirectionSchema.default('S'),
  angleOffsetDeg: z.number().optional(),
  layer: z.string().default('L4'),
  subLayer: z.string().optional(),
  label: z.string().optional(),
  calloutId: z.string().optional(),
  descriptor: z.string().optional(),
  color: z.string().optional(),
  assetId: z.string().optional(),
  assetPrompt: z.string().optional(),
  physics: z.enum(['static', 'kinematic', 'dynamic']).optional(),
  snap: z.record(z.any()).optional(),
  stack: z.string().optional(),
  tuckedUnder: z.string().optional(),
  stackedOn: z.union([z.string(), z.array(z.string())]).optional(),
  supports: z.array(z.string()).optional(),
  attachedWall: DirectionSchema.optional(),
  articulationAngle: z.number().optional(),
  articulation: ArticulationSchema.optional(),
  childrenRepeat: ChildrenRepeatSchema.optional(),
  locked: z.boolean().optional(),
  relations: z.array(RelationItemSchema).optional(),
  meta: z.record(z.any()).optional(),
});

export const UsePrefabSchema = z.object({
  id: z.string(),
  src: z.string(),
  x: z.number().default(0),
  y: z.number().default(0),
  mirror: z.enum(['NONE', 'X', 'Y', 'XY']).default('NONE'),
  overrides: z.record(z.any()).optional(),
});

export const PoseEffectorSchema = z.object({
  op: z.string().optional(),
  relation: z.string().optional(),
  target: z.string().optional(),
  socket: z.string().optional(),
  liftZ: z.number().optional(),
  item: z.string().optional(),
  attachToHandAt: z.number().optional(),
});

export const PoseSchema = z.object({
  base: z.string().default('IDLE_STAND'),
  pelvis: PoseEffectorSchema.optional(),
  leftHand: PoseEffectorSchema.optional(),
  rightHand: PoseEffectorSchema.optional(),
  feet: PoseEffectorSchema.optional(),
  gaze: PoseEffectorSchema.optional(),
  articulation: ArticulationSchema.optional(),
});

export const ActorSchema = z.object({
  id: z.string(),
  name: z.string().optional(),
  type: z.string().default('ACTOR_PERSON'),
  role: z.string().optional(),
  calloutId: z.string().optional(),
  descriptor: z.string().optional(),
  x: z.number().default(0),
  y: z.number().default(0),
  z: z.number().default(0),
  facing: DirectionSchema.default('S'),
  poseBase: z.string().default('IDLE_STAND'),
  pose: PoseSchema.optional(),
  dockedTo: z.string().optional(),
  leftHandTarget: z.string().optional(),
  rightHandTarget: z.string().optional(),
  gazeTarget: z.string().optional(),
  feetTarget: z.string().optional(),
  attachedWall: DirectionSchema.optional(),
  pathingMode: z.enum(['PREFER_ROUTES', 'STRICT_ROUTE', 'OFF_ROUTE_DIRECT']).default('PREFER_ROUTES'),
  waypoints: z.array(z.tuple([z.number(), z.number()])).optional(),
  relations: z.array(RelationItemSchema).optional(),
  locked: z.boolean().optional(),
});

export const PinSchema = z.object({
  id: z.string(),
  type: z
    .enum([
      'CAMERA_VIEW',
      'CAMERA_PIN',
      'NAVMESH_WAYPOINT',
      'SPAWN_POINT',
      'RECESSED_GRID',
      'FLUORESCENT_PANEL',
      'WARM_PENDANT',
      'WARM_CHANDELIER',
      'VANITY_HALO',
      'STREETLIGHT',
      'ENVIRONMENT_SUN',
    ])
    .default('CAMERA_VIEW'),
  x: z.number(),
  y: z.number(),
  z: z.number().default(1.65),
  elevationZ: z.number().optional(),
  facing: DirectionSchema.optional(),
  yaw: z.number().default(180),
  pitch: z.number().default(-10),
  fov: z.number().default(70),
  lookAt: z.string().optional(),
  next: z.string().optional(),
  label: z.string().optional(),
  /** Follow camera: the actor or sticker id it rides with ("visitor" for the walking visitor) */
  follow: z.string().optional(),
  /** Follow offset in the subject's frame: [behind, right, above] in meters */
  followOffset: z.tuple([z.number(), z.number(), z.number()]).optional(),
});

export const PathingTrackSchema = z.object({
  id: z.string(),
  target: z.string(),
  start: z.number().default(0),
  end: z.number().default(5),
  mode: z.enum(['PREFER_ROUTES', 'STRICT_ROUTE', 'OFF_ROUTE_DIRECT']).default('PREFER_ROUTES'),
  from: z.string().optional(),
  via: z.array(z.string()).optional(),
  to: z.string().optional(),
  routeId: z.string().optional(),
  lane: z.string().optional(),
  waypoints: z.array(z.tuple([z.number(), z.number()])).optional(),
  avoid: z.array(z.string()).optional(),
  gazeLockTo: z.string().optional(),
});

export const AnimationTrackSchema = z.object({
  id: z.string().optional(),
  target: z.string(),
  start: z.number().default(0),
  end: z.number().default(5),
  action: z.enum(['WALK_PATH', 'ARTICULATE', 'POSE_TRANSITION', 'WAIT']).default('WALK_PATH'),
  from: z.string().optional(),
  via: z.array(z.string()).optional(),
  to: z.string().optional(),
  waypoints: z.array(z.tuple([z.number(), z.number()])).optional(),
  gazeLockTo: z.string().optional(),
  keyframe: z
    .object({
      part: z.string().default('door_right'),
      fromAngle: z.number().default(0),
      toAngle: z.number().default(75),
      easing: z.string().default('easeOutCubic'),
    })
    .optional(),
  pose: PoseSchema.optional(),
});

export const CameraTrackSchema = z.object({
  id: z.string(),
  start: z.number().default(0),
  end: z.number().default(5),
  mode: z.enum(['DOLLY_SPLINE', 'STATIC_CUT', 'ORBIT_TARGET']).default('DOLLY_SPLINE'),
  splineId: z.string().optional(),
  elevationZ: z.number().default(1.65),
  lookAtTarget: z.string().optional(),
  damping: z.number().default(0.15),
  waypoints: z.array(z.tuple([z.number(), z.number()])).optional(),
});

export const TimelineSchema = z.object({
  id: z.string(),
  duration: z.number().default(10.0),
  fps: z.number().default(30),
  loop: z.boolean().default(false),
  tracks: z.array(AnimationTrackSchema).default([]),
  pathings: z.array(PathingTrackSchema).default([]),
  cameraTracks: z.array(CameraTrackSchema).default([]),
});

export const LayerVariantSchema = z.object({
  id: z.string(),
  label: z.string().optional(),
  stickers: z.array(StickerSchema).default([]),
  actors: z.array(ActorSchema).default([]),
  timelines: z.array(TimelineSchema).default([]),
});

export const ScopePromptSchema = z.object({
  id: z.string(),
  scopeId: z.string(),
  bounds: z.object({
    x: z.number(),
    y: z.number(),
    w: z.number(),
    d: z.number(),
  }),
  shape: z.enum(['box', 'circle', 'freehand']).default('box'),
  prompt: z.string(),
  status: z.enum(['PENDING', 'IN_PROGRESS', 'RESOLVED']).default('PENDING'),
  sourcePanel: z.enum(['2D', '3D']).default('2D'),
  layer: z.string().optional(),
  materialHint: z.string().optional(),
  sketchPoints: z.array(z.tuple([z.number(), z.number()])).optional(),
  cameraBookmark: z
    .object({
      pos: z.tuple([z.number(), z.number(), z.number()]),
      yaw: z.number(),
      pitch: z.number(),
      fov: z.number(),
    })
    .optional(),
  createdAt: z.string(),
  resolvedAt: z.string().optional(),
  resolutionSummary: z.string().optional(),
});

export const ScopeNodeSchema = z.object({
  id: z.string(),
  tag: z.enum(['World', 'Building', 'Floor', 'Scope', 'Frame']).default('Scope'),
  title: z.string().default('Spatial Scope'),
  parent: z.string().nullable().default(null),
  scale: BoardScaleSchema.optional(),
  bindVehicle: z.string().optional(),
  ghostScope: z.string().optional(),
  level: z.number().optional(),
  levels: z.array(z.number()).optional(),
  // Base height of a Floor inside its parent Building (implicit full-footprint placement)
  elevationZ: z.number().optional(),
  // Standalone vignette (e.g. a story view): never composed into the parent world, its scopeLinks are references only
  detached: z.boolean().optional(),
  w: z.number().default(20),
  d: z.number().default(15),
  heightZ: z.number().default(3.0),
  unit: z.string().default('1m'),
  baseBiome: z.string().default('TEMPERATE_GRASSLAND'),
  autoResolveBorders: z.boolean().optional(),
  environment: EnvironmentSchema.optional(),
  fill: z.string().optional(),
  stroke: z.string().optional(),
  status: z.enum(['EMPTY', 'ACTIVE', 'COMMITTED']).default('ACTIVE'),
  locked: z.boolean().optional(),
  activeVariant: z.string().optional(),
  regions: z.array(RegionSchema).default([]),
  worldEdges: z.array(WorldEdgeSchema).default([]),
  zones: z.array(ZoneSchema).default([]),
  brushRegions: z.array(BrushRegionSchema).default([]).optional(),
  routes: z.array(RouteSchema).default([]),
  frames: z.array(FrameSchema).default([]),
  stickers: z.array(StickerSchema).default([]),
  prefabs: z.array(UsePrefabSchema).default([]).optional(),
  actors: z.array(ActorSchema).default([]),
  lights: z.array(PinSchema).default([]),
  timelines: z.array(TimelineSchema).default([]).optional(),
  variants: z.record(LayerVariantSchema).optional(),
});

export type Direction = z.infer<typeof DirectionSchema>;
export type EnvironmentConfig = z.infer<typeof EnvironmentSchema>;
export type Region = z.infer<typeof RegionSchema>;
export type WorldEdge = z.infer<typeof WorldEdgeSchema>;
export type Zone = z.infer<typeof ZoneSchema>;
export type BrushRegion = z.infer<typeof BrushRegionSchema>;
export type Route = z.infer<typeof RouteSchema>;
export type Portal = z.infer<typeof PortalSchema>;
export type CeilingConfig = z.infer<typeof CeilingConfigSchema>;
export type Frame = z.infer<typeof FrameSchema>;
export type Roof = z.infer<typeof RoofSchema>;
export type RelationItem = z.infer<typeof RelationItemSchema>;
export type Articulation = z.infer<typeof ArticulationSchema>;
export type Sticker = z.infer<typeof StickerSchema>;
export type UsePrefab = z.infer<typeof UsePrefabSchema>;
export type PoseEffector = z.infer<typeof PoseEffectorSchema>;
export type Pose = z.infer<typeof PoseSchema>;
export type Actor = z.infer<typeof ActorSchema>;
export type Pin = z.infer<typeof PinSchema>;
export type PathingTrack = z.infer<typeof PathingTrackSchema>;
export type AnimationTrack = z.infer<typeof AnimationTrackSchema>;
export type CameraTrack = z.infer<typeof CameraTrackSchema>;
export type Timeline = z.infer<typeof TimelineSchema>;
export type LayerVariant = z.infer<typeof LayerVariantSchema>;
export type ScopePrompt = z.infer<typeof ScopePromptSchema>;
export type ScopeNode = z.infer<typeof ScopeNodeSchema>;

export function getStickerDimensions(sticker: Sticker): { w: number; d: number; h: number } {
  const def = STICKER_REGISTRY[sticker.type] || STICKER_REGISTRY.CUSTOM;
  const scale3d = sticker.meta?.scale3d as [number, number, number] | undefined;
  return {
    w: sticker.w ?? scale3d?.[0] ?? def.w,
    d: sticker.d ?? scale3d?.[1] ?? def.d,
    h: sticker.h ?? scale3d?.[2] ?? def.h,
  };
}

/**
 * Returns a sticker's 2D plan-space footprint (X = East-West, Y = North-South),
 * rotating w and d when the sticker faces East or West so 2D bounds match the rotated 3D mesh.
 */
export function getStickerPlanFootprint(sticker: Sticker): { w: number; d: number; h: number } {
  const { w, d, h } = getStickerDimensions(sticker);
  if (sticker.facing === 'E' || sticker.facing === 'W') {
    return { w: d, d: w, h };
  }
  return { w, d, h };
}

/**
 * Normalizes all support targets a sticker rests on (from `stackedOn`, `supports`, or `relations` `on_top_of`).
 * Each returned entry is the support sticker ID (without `#socket`).
 */
export function getStickerSupports(
  sticker: Pick<Sticker, 'stackedOn' | 'supports' | 'relations'> & { meta?: Record<string, any> }
): string[] {
  const raw: string[] = [];
  const addRaw = (val: unknown) => {
    if (!val) return;
    if (Array.isArray(val)) {
      for (const item of val) addRaw(item);
      return;
    }
    if (typeof val === 'string') {
      for (const part of val.split(',')) {
        const clean = part.trim().split('#')[0].trim();
        if (clean) raw.push(clean);
      }
    }
  };
  addRaw(sticker.stackedOn);
  addRaw(sticker.supports);
  const rels = sticker.relations || sticker.meta?.relations;
  if (Array.isArray(rels)) {
    for (const r of rels) {
      if (typeof r === 'string' && r.startsWith('on_top_of:')) {
        addRaw(r.slice('on_top_of:'.length));
      } else if (r && typeof r === 'object' && r.type === 'on_top_of' && r.target) {
        addRaw(r.target);
      }
    }
  }
  return Array.from(new Set(raw));
}

export function snapToGrid(val: number, step = 0.25): number {
  return Math.round(val / step) * step;
}

/**
 * Resolves the 5-tier Board Scale (`macro | meso | micro-structure | micro-interior | vehicle-interior`)
 * for a ScopeNode, falling back deterministically when `scale` is not explicitly declared.
 */
export function inferScopeScale(scope: Pick<ScopeNode, 'id' | 'tag' | 'scale' | 'bindVehicle' | 'w' | 'd' | 'parent'>): BoardScale {
  if (scope.scale) return scope.scale;
  if (scope.bindVehicle) return 'vehicle-interior';
  if (scope.tag === 'World' || !scope.parent) return 'macro';
  if (scope.tag === 'Building') return 'micro-structure';
  if (scope.tag === 'Floor') return 'micro-interior';
  const maxSpan = Math.max(scope.w || 0, scope.d || 0);
  if (maxSpan >= 60) return 'meso';
  const depth = String(scope.id || '').split('/').filter(Boolean).length;
  return depth <= 2 && maxSpan >= 25 ? 'micro-structure' : 'micro-interior';
}

export function resolveComponentLayer(tagName: string): LayerId {
  switch (tagName) {
    case 'World':
    case 'Region':
    case 'WorldEdge':
    case 'Environment':
      return 'L0';
    case 'Zone':
    case 'BrushRegion':
      return 'L1';
    case 'Route':
    case 'Spline':
      return 'L2';
    case 'Building':
    case 'Floor':
    case 'Frame':
    case 'Portal':
    case 'VerticalConnector':
    case 'VerticalLanding':
      return 'L3';
    case 'Sticker':
    case 'UsePrefab':
    case 'Repeat':
    case 'LinearArray':
    case 'GridArray':
    case 'Box':
    case 'Circle':
      return 'L4';
    case 'Actor':
    case 'Pose':
    case 'Timeline':
    case 'Track':
    case 'Pathing':
    case 'CameraTrack':
      return 'L5';
    case 'Pin':
    case 'Roof':
    case 'LayerVariant':
    default:
      return 'L6';
  }
}
