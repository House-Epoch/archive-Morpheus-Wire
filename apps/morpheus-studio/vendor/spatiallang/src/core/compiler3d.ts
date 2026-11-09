import {
  STICKER_REGISTRY,
  MATERIAL_REGISTRY,
  ZONE_REGISTRY,
  BIOME_REGISTRY,
  LAYER_DEFINITIONS,
} from './registry.js';
import { getStickerDimensions, type ScopeNode, type Frame, type Sticker } from './schema.js';
import { sampleWaypointsAtTime } from './linter.js';

export interface HydratedWallSegment {
  id: string;
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  baseZ: number;
  heightZ: number;
  thicknessM: number;
  materialSideA: string;
  materialSideB: string;
  sharedBetweenFrames: string[];
  portals: Array<{
    id: string;
    offset: number;
    width: number;
    heightZ: number;
    elevationZ: number;
    type: string;
  }>;
}

export interface HydratedFloorSlab {
  id: string;
  frameId: string;
  x: number;
  y: number;
  w: number;
  d: number;
  elevationZ: number;
  thicknessM: number;
  material: string;
  enclosure: 'indoor' | 'outdoor_deck' | 'atrium_void';
  foundation: {
    type: string;
    padMarginM: number;
    skirtDepthM: number;
  };
  ceiling?: {
    type: string;
    elevationZ: number;
    hasCutout: boolean;
    autoLights: Array<{
      id: string;
      type: string;
      pos: [number, number, number];
      tempK: number;
      intensity: number;
    }>;
  };
  thresholds: Array<{
    portalId: string;
    pos: [number, number, number];
    w: number;
    d: number;
    slopeDeg: number;
  }>;
}

export interface HydratedMeshNode {
  id: string;
  sourceType: 'Sticker' | 'PCG_Instance' | 'WorldEdge_Feature' | 'Biome_Scatter';
  stickerType: string;
  shape3d: string;
  pos: [number, number, number];
  scale3d: [number, number, number];
  rotationEulerDeg: [number, number, number];
  quaternion: [number, number, number, number];
  color: string;
  physics: {
    mode: 'static' | 'kinematic' | 'dynamic';
    massKg: number;
    collider: 'box' | 'cylinder' | 'sphere' | 'capsule' | 'trimesh';
  };
  articulation?: {
    part: string;
    angleDeg: number;
    hingePivotLocal: [number, number, number];
  };
  assetId?: string;
  assetPrompt?: string;
  instancingGroup?: string;
}

export interface HydratedActorRig {
  id: string;
  name: string;
  actorType: string;
  pos: [number, number, number];
  yawDeg: number;
  quaternion: [number, number, number, number];
  poseBase: string;
  physicsMode: 'kinematic';
  dockedSocket?: string;
  spineLeanDeg: number;
  ikTargets: {
    pelvis: [number, number, number];
    leftHand?: { pos: [number, number, number]; op: string; targetRef: string };
    rightHand?: { pos: [number, number, number]; op: string; targetRef: string };
    gaze?: { pos: [number, number, number]; targetRef: string };
    handshakeMidpoint?: [number, number, number];
  };
  sampledAnimation?: Array<{
    t: number;
    pos: [number, number, number];
    yawDeg: number;
    poseBase: string;
  }>;
}

export interface HydratedScenePackage {
  protocol: 'SPX_3D_HYDRATION_PACKAGE_V1';
  scopeId: string;
  title: string;
  dimensions: { w: number; d: number; heightZ: number; unit: string };
  environment: {
    baseBiome: string;
    groundColor: string;
    sky: string;
    horizon: string;
    fogDensity: number;
    wind: { dir: string; speed: number };
    horizonSkirtRadiusM: number;
  };
  stencilHierarchyM: Record<string, number>;
  voronoiRegions: Array<{
    id: string;
    seedXY: [number, number];
    radiusM: number;
    biome: string;
    elevationBaseM: number;
  }>;
  worldEdgeFeatures: Array<{
    id: string;
    from: string;
    to: string;
    access: string;
    featureType: string;
    centerline: [ [number, number], [number, number] ];
    displacementZ: number;
    widthM: number;
    chokepointBridgePos?: [number, number, number];
  }>;
  routes3d: Array<{
    id: string;
    kind: string;
    points3d: Array<[number, number, number]>;
    widthM: number;
    elevationZ: number;
    material: string;
  }>;
  floorsAndCeilings: HydratedFloorSlab[];
  deduplicatedWalls: HydratedWallSegment[];
  meshes: HydratedMeshNode[];
  instancedMeshGroups: Record<
    string,
    {
      stickerType: string;
      shape3d: string;
      scale3d: [number, number, number];
      instanceCount: number;
      transforms: Array<{ id: string; pos: [number, number, number]; yawDeg: number }>;
    }
  >;
  actors: HydratedActorRig[];
  cameras: Array<{
    id: string;
    label: string;
    pos: [number, number, number];
    yawDeg: number;
    pitchDeg: number;
    fovDeg: number;
    lookAt?: [number, number, number];
  }>;
}

function facingToYawDeg(facing: 'N' | 'S' | 'E' | 'W' = 'S', offsetDeg = 0): number {
  const base = facing === 'N' ? 180 : facing === 'E' ? 90 : facing === 'W' ? 270 : 0;
  return (base + offsetDeg + 360) % 360;
}

function yawPitchToQuaternion(yawDeg: number, pitchDeg = 0): [number, number, number, number] {
  const yaw = (yawDeg * Math.PI) / 180;
  const pitch = (pitchDeg * Math.PI) / 180;
  const cy = Math.cos(yaw * 0.5);
  const sy = Math.sin(yaw * 0.5);
  const cp = Math.cos(pitch * 0.5);
  const sp = Math.sin(pitch * 0.5);
  return [
    +(sp * cy).toFixed(4),
    +(cp * sy).toFixed(4),
    +(-sp * sy).toFixed(4),
    +(cp * cy).toFixed(4),
  ];
}

function deterministicHash(str: string): number {
  let h = 2166136261;
  for (let i = 0; i < str.length; i++) {
    h ^= str.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return (h >>> 0) / 4294967295;
}

/**
 * Compiles a 2D ScopeNode into a deterministic 3D Hydration Package
 */
export function compileScopeTo3D(scope: ScopeNode): HydratedScenePackage {
  const levelBaseZ = ((scope.level ?? 1) - 1) * (scope.heightZ || 3.2);
  const biomeDef = BIOME_REGISTRY[scope.baseBiome] || BIOME_REGISTRY.TEMPERATE_GRASSLAND;

  // 1. Hero Exclusion Masks (Explicit Frames, Routes, and Stickers block PCG & Biome Scatter)
  const heroExclusions: Array<{ x1: number; y1: number; x2: number; y2: number }> = [];
  for (const f of scope.frames || []) {
    heroExclusions.push({ x1: f.x - 0.5, y1: f.y - 0.5, x2: f.x + f.w + 0.5, y2: f.y + f.d + 0.5 });
  }
  for (const s of scope.stickers || []) {
    const dim = getStickerDimensions(s);
    heroExclusions.push({
      x1: s.x - dim.w / 2 - 0.4,
      y1: s.y - dim.d / 2 - 0.4,
      x2: s.x + dim.w / 2 + 0.4,
      y2: s.y + dim.d / 2 + 0.4,
    });
  }
  const isExcludedByHero = (px: number, py: number): boolean =>
    heroExclusions.some((b) => px >= b.x1 && px <= b.x2 && py >= b.y1 && py <= b.y2);

  // 2. Floors, Ceilings, Auto-Light Grids, Foundations & Threshold Bevels
  const floorsAndCeilings: HydratedFloorSlab[] = [];
  const rawEdges: Array<{
    frame: Frame;
    edge: 'N' | 'S' | 'E' | 'W';
    x1: number;
    y1: number;
    x2: number;
    y2: number;
  }> = [];

  for (const f of scope.frames || []) {
    const floorZ = +(levelBaseZ + LAYER_DEFINITIONS.L3.elevationOffsetM).toFixed(3);
    const ceilType =
      f.enclosure === 'outdoor_deck' || f.enclosure === 'atrium_void'
        ? 'open_sky'
        : (f.ceiling as any)?.type || 'flat_drywall';
    const autoLightMode =
      (f.ceiling as any)?.autoLight || (f.enclosure === 'indoor' ? 'recessed_grid' : 'none');
    const lightTempK = Number((f.ceiling as any)?.lightTempK ?? 3500);
    const autoLights: NonNullable<HydratedFloorSlab['ceiling']>['autoLights'] = [];

    if (ceilType !== 'open_sky' && autoLightMode !== 'none' && !f.isVerticalConnector) {
      if (autoLightMode === 'central_chandelier') {
        autoLights.push({
          id: `${f.id}_chandelier`,
          type: 'WARM_CHANDELIER',
          pos: [+(f.x + f.w / 2).toFixed(2), +(f.y + f.d / 2).toFixed(2), +(floorZ + f.heightZ - 0.35).toFixed(2)],
          tempK: lightTempK,
          intensity: 1.4,
        });
      } else {
        const cols = Math.max(1, Math.floor(f.w / 3.5));
        const rows = Math.max(1, Math.floor(f.d / 3.5));
        for (let r = 0; r < rows; r++) {
          for (let c = 0; c < cols; c++) {
            autoLights.push({
              id: `${f.id}_light_${r + 1}_${c + 1}`,
              type: autoLightMode === 'fluorescent_office' ? 'FLUORESCENT_PANEL' : 'RECESSED_GRID',
              pos: [
                +(f.x + ((c + 0.5) * f.w) / cols).toFixed(2),
                +(f.y + ((r + 0.5) * f.d) / rows).toFixed(2),
                +(floorZ + f.heightZ - 0.08).toFixed(2),
              ],
              tempK: lightTempK,
              intensity: 1.0,
            });
          }
        }
      }
    }

    const thresholds: HydratedFloorSlab['thresholds'] = (f.portals || []).map((p) => {
      const tx = p.edge === 'W' ? f.x : p.edge === 'E' ? f.x + f.w : f.x + p.offset;
      const ty = p.edge === 'N' ? f.y : p.edge === 'S' ? f.y + f.d : f.y + p.offset;
      return {
        portalId: p.id,
        pos: [+tx.toFixed(2), +ty.toFixed(2), +(floorZ - 0.05).toFixed(2)],
        w: p.width || 1.0,
        d: 0.35,
        slopeDeg: 8,
      };
    });

    floorsAndCeilings.push({
      id: `slab_${f.id}`,
      frameId: f.id,
      x: f.x,
      y: f.y,
      w: f.w,
      d: f.d,
      elevationZ: floorZ,
      thicknessM: 0.15,
      material: f.fill,
      enclosure: f.enclosure || 'indoor',
      foundation: {
        type: f.foundation || 'flatten_terrace',
        padMarginM: 2.0,
        skirtDepthM: f.foundation === 'concrete_plinth' || f.foundation === 'stilts' ? 1.8 : 0.3,
      },
      ceiling: {
        type: ceilType,
        elevationZ: +(floorZ + f.heightZ).toFixed(2),
        hasCutout: Boolean(f.ceilingCutout || f.isVerticalConnector || f.enclosure === 'atrium_void'),
        autoLights,
      },
      thresholds,
    });

    if (f.stroke && f.stroke !== 'none' && !f.isVerticalConnector) {
      const skipEdges: string[] = Array.isArray(f.strokeMeta?.skipEdges) ? f.strokeMeta.skipEdges : [];
      if (!skipEdges.includes('N')) rawEdges.push({ frame: f, edge: 'N', x1: f.x, y1: f.y, x2: f.x + f.w, y2: f.y });
      if (!skipEdges.includes('S')) rawEdges.push({ frame: f, edge: 'S', x1: f.x, y1: f.y + f.d, x2: f.x + f.w, y2: f.y + f.d });
      if (!skipEdges.includes('W')) rawEdges.push({ frame: f, edge: 'W', x1: f.x, y1: f.y, x2: f.x, y2: f.y + f.d });
      if (!skipEdges.includes('E')) rawEdges.push({ frame: f, edge: 'E', x1: f.x + f.w, y1: f.y, x2: f.x + f.w, y2: f.y + f.d });
    }
  }

  // 3. Co-linear Wall Deduplication (§4.3 Rule 2)
  const deduplicatedWalls: HydratedWallSegment[] = [];
  const consumed = new Set<number>();

  for (let i = 0; i < rawEdges.length; i++) {
    if (consumed.has(i)) continue;
    const eA = rawEdges[i];
    let sharedFrameId: string | null = null;
    let matB = eA.frame.stroke;
    const mergedPortals = [...(eA.frame.portals || []).filter((p) => p.edge === eA.edge)];

    for (let j = i + 1; j < rawEdges.length; j++) {
      if (consumed.has(j)) continue;
      const eB = rawEdges[j];
      const sameSegment =
        Math.abs(eA.x1 - eB.x1) < 0.08 &&
        Math.abs(eA.y1 - eB.y1) < 0.08 &&
        Math.abs(eA.x2 - eB.x2) < 0.08 &&
        Math.abs(eA.y2 - eB.y2) < 0.08;
      if (sameSegment) {
        consumed.add(j);
        sharedFrameId = eB.frame.id;
        matB = eB.frame.stroke;
        for (const pb of (eB.frame.portals || []).filter((p) => p.edge === eB.edge)) {
          if (!mergedPortals.some((mp) => Math.abs(mp.offset - pb.offset) < 0.25)) {
            mergedPortals.push(pb);
          }
        }
      }
    }

    const matDef = MATERIAL_REGISTRY[eA.frame.stroke] || MATERIAL_REGISTRY.wall_drywall;
    const wallHeight =
      eA.frame.enclosure === 'outdoor_deck'
        ? 1.1
        : Number(eA.frame.strokeMeta?.heightZ ?? eA.frame.heightZ ?? matDef.defaultHeightM ?? 3.0);
    const wallThickness = Number(eA.frame.strokeMeta?.thickness ?? matDef.defaultThicknessM ?? 0.14);

    deduplicatedWalls.push({
      id: sharedFrameId ? `wall_shared_${eA.frame.id}_${sharedFrameId}_${eA.edge}` : `wall_${eA.frame.id}_${eA.edge}`,
      x1: eA.x1,
      y1: eA.y1,
      x2: eA.x2,
      y2: eA.y2,
      baseZ: +(levelBaseZ + LAYER_DEFINITIONS.L3.elevationOffsetM).toFixed(3),
      heightZ: wallHeight,
      thicknessM: wallThickness,
      materialSideA: eA.frame.stroke,
      materialSideB: matB,
      sharedBetweenFrames: sharedFrameId ? [eA.frame.id, sharedFrameId] : [eA.frame.id],
      portals: mergedPortals.map((pt) => ({
        id: pt.id,
        offset: pt.offset,
        width: pt.width || 1.0,
        heightZ: pt.type?.startsWith('WINDOW') ? 1.2 : 2.1,
        elevationZ: pt.elevationZ ?? (pt.type?.startsWith('WINDOW') ? 0.95 : 0.0),
        type: pt.type || 'DOOR_HINGED',
      })),
    });
  }

  // 4. Stickers + PCG Zone Instances + Biome Scatter
  const meshes: HydratedMeshNode[] = [];
  const instancedMeshGroups: HydratedScenePackage['instancedMeshGroups'] = {};

  const resolveStickerZ = (s: Sticker): number => {
    if (s.z !== undefined && s.z > 0) return +(levelBaseZ + s.z).toFixed(2);
    if (s.stackedOn) {
      const firstSup = Array.isArray(s.stackedOn) ? s.stackedOn[0] : s.stackedOn;
      const [parentId, sockName] = String(firstSup || '').split('#');
      const parent = (scope.stickers || []).find((p) => p.id === parentId);
      if (parent) {
        const pDef = STICKER_REGISTRY[parent.type] || STICKER_REGISTRY.CUSTOM;
        const pSock = pDef.sockets.find((sk) => sk.name === sockName);
        return +(levelBaseZ + (pSock?.dz ?? parent.h ?? pDef.h)).toFixed(2);
      }
    }
    return +(levelBaseZ + LAYER_DEFINITIONS.L4.elevationOffsetM).toFixed(2);
  };

  for (const s of scope.stickers || []) {
    const def = STICKER_REGISTRY[s.type] || STICKER_REGISTRY.CUSTOM;
    const dim = getStickerDimensions(s);
    const sz = resolveStickerZ(s);
    const yawDeg = facingToYawDeg(s.facing, s.angleOffsetDeg ?? 0);
    const quat = yawPitchToQuaternion(yawDeg, 0);
    const swingAngle = s.articulationAngle ?? s.articulation?.angleDeg ?? 0;

    const meshNode: HydratedMeshNode = {
      id: s.id,
      sourceType: 'Sticker',
      stickerType: s.type,
      shape3d: (s.meta?.shape3d as string) || def.shape3d,
      pos: [s.x, s.y, sz],
      scale3d: [dim.w, dim.d, dim.h],
      rotationEulerDeg: [0, yawDeg, 0],
      quaternion: quat,
      color: s.color || def.color,
      physics: {
        mode: s.physics || def.physics,
        massKg: def.massKg ?? (def.physics === 'dynamic' ? 1.0 : 0),
        collider: def.shape3d === 'cylinder' ? 'cylinder' : def.shape3d === 'sphere' ? 'sphere' : 'box',
      },
      articulation:
        swingAngle > 0
          ? {
              part: s.articulation?.part || 'door_right',
              angleDeg: swingAngle,
              hingePivotLocal: [dim.w / 2, dim.d / 2, 0],
            }
          : undefined,
      assetId: s.assetId,
      assetPrompt: s.assetPrompt,
      instancingGroup: `inst_${s.type}`,
    };
    meshes.push(meshNode);

    if (!instancedMeshGroups[s.type]) {
      instancedMeshGroups[s.type] = {
        stickerType: s.type,
        shape3d: meshNode.shape3d,
        scale3d: meshNode.scale3d,
        instanceCount: 0,
        transforms: [],
      };
    }
    instancedMeshGroups[s.type].instanceCount++;
    instancedMeshGroups[s.type].transforms.push({
      id: s.id,
      pos: meshNode.pos,
      yawDeg,
    });
  }

  // 5. PCG Zone Synthesizer with Hero Exclusion Masks (§12.2)
  for (const z of scope.zones || []) {
    const zDef = ZONE_REGISTRY[z.zoneType];
    const zw = z.w ?? (z.r ? z.r * 2 : 12);
    const zd = z.d ?? (z.r ? z.r * 2 : 12);
    const zx1 = z.shape === 'circle' ? z.x - (z.r ?? 6) : z.x;
    const zy1 = z.shape === 'circle' ? z.y - (z.r ?? 6) : z.y;

    const scatterTypes: string[] =
      z.pcg?.scatter ||
      zDef?.defaultPcg?.scatter ||
      (z.zoneType.includes('CUBICLE')
        ? ['FURN_DESK']
        : z.zoneType.includes('PARKING')
        ? ['EXT_VEHICLE_SEDAN']
        : z.zoneType.includes('FARM')
        ? ['EXT_BUSH']
        : ['EXT_TREE_PINE']);

    const stepX = z.zoneType.includes('CUBICLE') ? 2.6 : z.zoneType.includes('PARKING') ? 3.2 : 6.0;
    const stepY = z.zoneType.includes('CUBICLE') ? 2.4 : z.zoneType.includes('PARKING') ? 5.5 : 6.0;

    let pcgIdx = 1;
    for (let px = zx1 + stepX / 2; px < zx1 + zw - stepX / 2; px += stepX) {
      for (let py = zy1 + stepY / 2; py < zy1 + zd - stepY / 2; py += stepY) {
        if (z.shape === 'circle' && Math.hypot(px - z.x, py - z.y) > (z.r ?? 6)) continue;
        // Hero Exclusion Mask Check!
        if (isExcludedByHero(px, py)) continue;
        const hVal = deterministicHash(`${z.id}_${px}_${py}`);
        if (hVal > (z.pcgDensity ?? 0.75)) continue;

        const chosenType = scatterTypes[pcgIdx % scatterTypes.length];
        const def = STICKER_REGISTRY[chosenType] || STICKER_REGISTRY.CUSTOM;
        meshes.push({
          id: `pcg_${z.id}_${pcgIdx++}`,
          sourceType: 'PCG_Instance',
          stickerType: chosenType,
          shape3d: def.shape3d,
          pos: [+px.toFixed(2), +py.toFixed(2), +(levelBaseZ + 0.15).toFixed(2)],
          scale3d: [def.w, def.d, def.h],
          rotationEulerDeg: [0, 0, 0],
          quaternion: [0, 0, 0, 1],
          color: def.color,
          physics: { mode: 'static', massKg: 0, collider: 'box' },
          instancingGroup: `inst_pcg_${chosenType}`,
        });
      }
    }
  }

  // 6. Actors, Multi-Effector IK, Auto-Lean & Two-Person Handshake Solver (§8)
  const actors: HydratedActorRig[] = [];
  const resolveTarget3D = (ref?: string): [number, number, number] | undefined => {
    if (!ref) return undefined;
    const [targetId, sockName] = ref.split('#');
    const st = (scope.stickers || []).find((s) => s.id === targetId);
    if (st) {
      const def = STICKER_REGISTRY[st.type] || STICKER_REGISTRY.CUSTOM;
      const sock = def.sockets.find((sk) => sk.name === sockName) || def.sockets[0];
      return [
        +(st.x + (sock?.dx ?? 0)).toFixed(2),
        +(st.y + (sock?.dy ?? 0)).toFixed(2),
        +(resolveStickerZ(st) + (sock?.dz ?? def.h * 0.5)).toFixed(2),
      ];
    }
    const otherAct = (scope.actors || []).find((a) => a.id === targetId);
    if (otherAct) {
      return [otherAct.x, otherAct.y, +(levelBaseZ + (otherAct.z || 0) + 1.15).toFixed(2)];
    }
    return undefined;
  };

  for (const a of scope.actors || []) {
    const yawDeg = facingToYawDeg(a.facing);
    const pelvisZ = +(levelBaseZ + (a.z || 0) + (a.dockedTo ? 0.45 : 0.92)).toFixed(2);
    const leftPos = resolveTarget3D(a.leftHandTarget);
    const rightPos = resolveTarget3D(a.rightHandTarget);
    const gazePos = resolveTarget3D(a.gazeTarget);

    let maxReach = 0;
    for (const hp of [leftPos, rightPos]) {
      if (hp) {
        const d = Math.hypot(hp[0] - a.x, hp[1] - a.y);
        if (d > maxReach) maxReach = d;
      }
    }
    const spineLeanDeg = maxReach > 0.7 && maxReach <= 0.9 ? +(((maxReach - 0.7) / 0.2) * 22).toFixed(1) : 0;

    // Two-person Handshake / Handoff Midpoint Solver (§8.2.B)
    let handshakeMidpoint: [number, number, number] | undefined;
    const handRef = a.rightHandTarget || a.leftHandTarget;
    if (handRef) {
      const partnerId = handRef.split('#')[0];
      const partner = (scope.actors || []).find((p) => p.id === partnerId && p.id !== a.id);
      if (partner) {
        handshakeMidpoint = [
          +((a.x + partner.x) / 2).toFixed(2),
          +((a.y + partner.y) / 2).toFixed(2),
          +(levelBaseZ + 1.15).toFixed(2),
        ];
      }
    }

    // Sample animation keyframes if actor has waypoints or Timeline track
    let sampledAnimation: HydratedActorRig['sampledAnimation'];
    if (a.waypoints && a.waypoints.length >= 2) {
      sampledAnimation = [0, 0.33, 0.66, 1.0].map((normT) => {
        const [wx, wy] = sampleWaypointsAtTime(a.waypoints!, 0, 1, normT);
        return {
          t: +(normT * 5.0).toFixed(2),
          pos: [wx, wy, +(levelBaseZ + (a.z || 0)).toFixed(2)],
          yawDeg,
          poseBase: normT === 0 ? a.poseBase : 'WALK',
        };
      });
    }

    actors.push({
      id: a.id,
      name: a.name || a.id,
      actorType: a.type || 'ACTOR_PERSON',
      pos: [a.x, a.y, +(levelBaseZ + (a.z || 0)).toFixed(2)],
      yawDeg,
      quaternion: yawPitchToQuaternion(yawDeg, 0),
      poseBase: a.poseBase,
      physicsMode: 'kinematic',
      dockedSocket: a.dockedTo,
      spineLeanDeg,
      ikTargets: {
        pelvis: [a.x, a.y, pelvisZ],
        leftHand: leftPos && a.leftHandTarget ? { pos: leftPos, op: 'GRASP', targetRef: a.leftHandTarget } : undefined,
        rightHand: rightPos && a.rightHandTarget ? { pos: rightPos, op: 'OPERATE', targetRef: a.rightHandTarget } : undefined,
        gaze: gazePos && a.gazeTarget ? { pos: gazePos, targetRef: a.gazeTarget } : undefined,
        handshakeMidpoint,
      },
      sampledAnimation,
    });
  }

  // 7. WorldEdge Features (L0 Mountains, Canyons, Highways, Chokepoint Bridges)
  const worldEdgeFeatures: HydratedScenePackage['worldEdgeFeatures'] = (scope.worldEdges || []).map((e, idx) => {
    const rFrom = (scope.regions || []).find((r) => r.id === e.from);
    const rTo = (scope.regions || []).find((r) => r.id === e.to);
    const p1: [number, number] = rFrom ? [rFrom.x, rFrom.y] : [10, 10];
    const p2: [number, number] = rTo ? [rTo.x, rTo.y] : [scope.w - 10, scope.d - 10];
    const midX = +((p1[0] + p2[0]) / 2).toFixed(2);
    const midY = +((p1[1] + p2[1]) / 2).toFixed(2);

    return {
      id: e.id || `world_edge_${idx + 1}`,
      from: e.from,
      to: e.to,
      access: e.access,
      featureType: e.barrier || e.corridor || 'TERRAIN_TRANSITION',
      centerline: [p1, p2],
      displacementZ: e.access === 'INACCESSIBLE' ? (e.peakZ ?? 120) : e.access === 'CHOKEPOINT' ? (e.depthZ ?? -45) : 0,
      widthM: e.width ?? 16,
      chokepointBridgePos: e.access === 'CHOKEPOINT' ? [midX, midY, 0.5] : undefined,
    };
  });

  return {
    protocol: 'SPX_3D_HYDRATION_PACKAGE_V1',
    scopeId: scope.id,
    title: scope.title || scope.id,
    dimensions: { w: scope.w, d: scope.d, heightZ: scope.heightZ || 3.0, unit: scope.unit || '1m' },
    environment: {
      baseBiome: scope.baseBiome,
      groundColor: biomeDef.groundColor,
      sky: scope.environment?.sky || 'SUNSET_CLEAR',
      horizon: scope.environment?.horizon || 'DISTANT_PEAKS',
      fogDensity: scope.environment?.fogDensity ?? 0.015,
      wind:
        typeof scope.environment?.wind === 'string'
          ? { dir: scope.environment.wind, speed: 3.5 }
          : scope.environment?.wind || { dir: 'NW', speed: 3.5 },
      horizonSkirtRadiusM: Math.max(scope.w, scope.d) * 3,
    },
    stencilHierarchyM: {
      L0_TERRAIN_BIOME: LAYER_DEFINITIONS.L0.elevationOffsetM,
      L1_ZONING_PCG: LAYER_DEFINITIONS.L1.elevationOffsetM,
      L2_ROUTES_INFRA: LAYER_DEFINITIONS.L2.elevationOffsetM,
      L3_SHELL_STRUCT: LAYER_DEFINITIONS.L3.elevationOffsetM,
    },
    voronoiRegions: (scope.regions || []).map((r) => ({
      id: r.id,
      seedXY: [r.x, r.y],
      radiusM: r.r,
      biome: r.biome,
      elevationBaseM: BIOME_REGISTRY[r.biome]?.elevationBaseM ?? 0,
    })),
    worldEdgeFeatures,
    routes3d: (scope.routes || []).map((rt) => ({
      id: rt.id,
      kind: rt.kind,
      points3d: (rt.points || []).map(([px, py]) => [
        px,
        py,
        +(levelBaseZ + LAYER_DEFINITIONS.L2.elevationOffsetM).toFixed(3),
      ]),
      widthM: rt.width,
      elevationZ: +(levelBaseZ + LAYER_DEFINITIONS.L2.elevationOffsetM).toFixed(3),
      material: rt.fill || rt.kind,
    })),
    floorsAndCeilings,
    deduplicatedWalls,
    meshes,
    instancedMeshGroups,
    actors,
    cameras: (scope.lights || [])
      .filter((p) => p.type === 'CAMERA_VIEW' || p.type === 'CAMERA_PIN')
      .map((c) => ({
        id: c.id,
        label: c.label || c.id,
        pos: [c.x, c.y, c.elevationZ ?? c.z ?? 1.65],
        yawDeg: c.yaw ?? 180,
        pitchDeg: c.pitch ?? -10,
        fovDeg: c.fov ?? 70,
        lookAt: resolveTarget3D(c.lookAt),
      })),
  };
}

/**
 * Exports a HydratedScenePackage into a standard glTF 2.0 (.gltf) JSON string with embedded unit-cube geometry buffer
 */
export function exportSceneToGLTF(pkg: HydratedScenePackage): string {
  // Embedded unit cube (-0.5..0.5) positions (8 vertices * 3 floats = 96 bytes) + indices (36 uint16 = 72 bytes)
  const positions = new Float32Array([
    -0.5, -0.5, -0.5,  0.5, -0.5, -0.5,  0.5,  0.5, -0.5, -0.5,  0.5, -0.5,
    -0.5, -0.5,  0.5,  0.5, -0.5,  0.5,  0.5,  0.5,  0.5, -0.5,  0.5,  0.5,
  ]);
  const indices = new Uint16Array([
    0, 1, 2, 2, 3, 0,  4, 5, 6, 6, 7, 4,
    0, 4, 7, 7, 3, 0,  1, 5, 6, 6, 2, 1,
    3, 2, 6, 6, 7, 3,  0, 1, 5, 5, 4, 0,
  ]);
  const combined = Buffer.concat([Buffer.from(positions.buffer), Buffer.from(indices.buffer)]);
  const uri = `data:application/octet-stream;base64,${combined.toString('base64')}`;

  const nodes: any[] = [];

  // Floor slabs
  for (const fl of pkg.floorsAndCeilings) {
    nodes.push({
      name: fl.id,
      mesh: 0,
      translation: [+(fl.x + fl.w / 2).toFixed(2), fl.elevationZ, +(fl.y + fl.d / 2).toFixed(2)],
      scale: [fl.w, fl.thicknessM, fl.d],
      extras: { material: fl.material, enclosure: fl.enclosure },
    });
  }

  // Deduplicated walls
  for (const w of pkg.deduplicatedWalls) {
    const len = Math.hypot(w.x2 - w.x1, w.y2 - w.y1);
    const isHoriz = Math.abs(w.y2 - w.y1) < 0.05;
    nodes.push({
      name: w.id,
      mesh: 0,
      translation: [
        +((w.x1 + w.x2) / 2).toFixed(2),
        +(w.baseZ + w.heightZ / 2).toFixed(2),
        +((w.y1 + w.y2) / 2).toFixed(2),
      ],
      scale: isHoriz ? [len, w.heightZ, w.thicknessM] : [w.thicknessM, w.heightZ, len],
      extras: { materialSideA: w.materialSideA, materialSideB: w.materialSideB, portals: w.portals },
    });
  }

  // Sticker & PCG Meshes
  for (const m of pkg.meshes) {
    nodes.push({
      name: m.id,
      mesh: 0,
      translation: [m.pos[0], +(m.pos[2] + m.scale3d[2] / 2).toFixed(2), m.pos[1]],
      rotation: m.quaternion,
      scale: [m.scale3d[0], m.scale3d[2], m.scale3d[1]],
      extras: { stickerType: m.stickerType, shape3d: m.shape3d, physics: m.physics, assetPrompt: m.assetPrompt },
    });
  }

  // Actors
  for (const a of pkg.actors) {
    nodes.push({
      name: a.id,
      mesh: 0,
      translation: [a.pos[0], +(a.pos[2] + 0.88).toFixed(2), a.pos[1]],
      rotation: a.quaternion,
      scale: [0.6, 1.75, 0.6],
      extras: { actorType: a.actorType, poseBase: a.poseBase, ikTargets: a.ikTargets },
    });
  }

  const gltf = {
    asset: {
      version: '2.0',
      generator: 'SpatialLang (spx) 2D-to-3D Hydration Compiler',
      extras: { scopeId: pkg.scopeId, protocol: pkg.protocol },
    },
    scene: 0,
    scenes: [
      {
        name: pkg.scopeId,
        nodes: nodes.map((_, idx) => idx),
      },
    ],
    nodes,
    meshes: [
      {
        name: 'UnitBoxPrimitive',
        primitives: [{ attributes: { POSITION: 0 }, indices: 1, material: 0 }],
      },
    ],
    materials: [
      {
        name: 'SpatialDefaultPBR',
        pbrMetallicRoughness: {
          baseColorFactor: [0.85, 0.87, 0.9, 1.0],
          metallicFactor: 0.1,
          roughnessFactor: 0.65,
        },
      },
    ],
    buffers: [{ byteLength: combined.byteLength, uri }],
    bufferViews: [
      { buffer: 0, byteOffset: 0, byteLength: 96, target: 34962 },
      { buffer: 0, byteOffset: 96, byteLength: 72, target: 34963 },
    ],
    accessors: [
      {
        bufferView: 0,
        byteOffset: 0,
        componentType: 5126,
        count: 8,
        type: 'VEC3',
        min: [-0.5, -0.5, -0.5],
        max: [0.5, 0.5, 0.5],
      },
      {
        bufferView: 1,
        byteOffset: 0,
        componentType: 5123,
        count: 36,
        type: 'SCALAR',
      },
    ],
  };

  return JSON.stringify(gltf, null, 2);
}

/**
 * Exports a HydratedScenePackage into an OpenUSD ASCII (.usda) scene description
 */
export function exportSceneToUSDA(pkg: HydratedScenePackage): string {
  const sanitize = (id: string) => id.replace(/[^a-zA-Z0-9_]/g, '_').replace(/^([0-9])/, '_$1');
  const lines: string[] = [
    `#usda 1.0`,
    `(`,
    `    defaultPrim = "SpatialScope_${sanitize(pkg.scopeId)}"`,
    `    metersPerUnit = 1.0`,
    `    upAxis = "Z"`,
    `    doc = "Generated by SpatialLang (spx) 2D-to-3D Hydration Compiler for ${pkg.scopeId}"`,
    `)`,
    ``,
    `def Xform "SpatialScope_${sanitize(pkg.scopeId)}"`,
    `{`,
  ];

  for (const fl of pkg.floorsAndCeilings) {
    const primName = sanitize(fl.id);
    lines.push(
      `    def Cube "${primName}"`,
      `    {`,
      `        double size = 1.0`,
      `        double3 xformOp:translate = (${+(fl.x + fl.w / 2).toFixed(2)}, ${+(fl.y + fl.d / 2).toFixed(2)}, ${fl.elevationZ})`,
      `        float3 xformOp:scale = (${fl.w}, ${fl.d}, ${fl.thicknessM})`,
      `        uniform token[] xformOpOrder = ["xformOp:translate", "xformOp:scale"]`,
      `        custom string spx:material = "${fl.material}"`,
      `    }`
    );
  }

  for (const w of pkg.deduplicatedWalls) {
    const primName = sanitize(w.id);
    const len = +Math.hypot(w.x2 - w.x1, w.y2 - w.y1).toFixed(2);
    const isHoriz = Math.abs(w.y2 - w.y1) < 0.05;
    const sx = isHoriz ? len : w.thicknessM;
    const sy = isHoriz ? w.thicknessM : len;
    lines.push(
      `    def Cube "${primName}"`,
      `    {`,
      `        double size = 1.0`,
      `        double3 xformOp:translate = (${+((w.x1 + w.x2) / 2).toFixed(2)}, ${+((w.y1 + w.y2) / 2).toFixed(2)}, ${+(w.baseZ + w.heightZ / 2).toFixed(2)})`,
      `        float3 xformOp:scale = (${sx}, ${sy}, ${w.heightZ})`,
      `        uniform token[] xformOpOrder = ["xformOp:translate", "xformOp:scale"]`,
      `        custom string spx:materialSideA = "${w.materialSideA}"`,
      `        custom string spx:materialSideB = "${w.materialSideB}"`,
      `    }`
    );
  }

  for (const m of pkg.meshes) {
    const primName = sanitize(m.id);
    const usdType =
      m.shape3d === 'cylinder' || m.shape3d === 'capsule'
        ? 'Cylinder'
        : m.shape3d === 'sphere'
        ? 'Sphere'
        : m.shape3d === 'cone'
        ? 'Cone'
        : 'Cube';
    lines.push(
      `    def ${usdType} "${primName}"`,
      `    {`,
      `        double3 xformOp:translate = (${m.pos[0]}, ${m.pos[1]}, ${+(m.pos[2] + m.scale3d[2] / 2).toFixed(2)})`,
      `        float3 xformOp:rotateXYZ = (0, 0, ${m.rotationEulerDeg[1]})`,
      `        float3 xformOp:scale = (${m.scale3d[0]}, ${m.scale3d[1]}, ${m.scale3d[2]})`,
      `        uniform token[] xformOpOrder = ["xformOp:translate", "xformOp:rotateXYZ", "xformOp:scale"]`,
      `        custom string spx:stickerType = "${m.stickerType}"`,
      `        custom string spx:physicsMode = "${m.physics.mode}"`,
      `    }`
    );
  }

  for (const a of pkg.actors) {
    const primName = sanitize(`actor_${a.id}`);
    lines.push(
      `    def Capsule "${primName}"`,
      `    {`,
      `        double3 xformOp:translate = (${a.pos[0]}, ${a.pos[1]}, ${+(a.pos[2] + 0.88).toFixed(2)})`,
      `        float3 xformOp:rotateXYZ = (${a.spineLeanDeg}, 0, ${a.yawDeg})`,
      `        uniform token[] xformOpOrder = ["xformOp:translate", "xformOp:rotateXYZ"]`,
      `        custom string spx:poseBase = "${a.poseBase}"`,
      `    }`
    );
  }

  lines.push(`}`);
  return lines.join('\n') + '\n';
}
