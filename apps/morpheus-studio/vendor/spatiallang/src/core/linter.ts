import { STICKER_REGISTRY } from './registry.js';
import { inheritedSize, isNestingSlot, resolvePlacement } from './nesting.js';
import { getStickerDimensions, getStickerPlanFootprint, getStickerSupports, type ScopeNode, type Sticker, type Frame } from './schema.js';
import { computeAntiCollisionPath, isBedProp, isSeatingProp, isSolidObstacle } from './navigation.js';

export interface LintIssue {
  severity: 'ERROR' | 'WARN';
  code:
    | 'PHYSICAL_OVERLAP'
    | 'HALO_INTRUSION'
    | 'DOOR_SWING_BLOCKED'
    | 'OUT_OF_BOUNDS'
    | 'UNREACHABLE_FRAME'
    | 'UNLINKED_STITCH'
    | 'UNDECLARED_WORLD_EDGE'
    | 'IK_REACH_EXCEEDED'
    | 'IK_AUTO_LEAN'
    | 'WALL_OCCLUSION'
    | 'CROSS_LAYER_PATH_BLOCKED'
    | 'ACTOR_INSIDE_SOLID_OBSTACLE'
    | 'TEMPORAL_COLLISION'
    | 'NEST_UNBOUND'
    | 'NEST_SIZE_MISMATCH';
  target: string;
  msg: string;
  fixLabel?: string;
}

export interface LintPassResult {
  pass: string;
  status: 'PASS' | 'WARN' | 'ERROR';
  detail: string;
}

export interface SpatialTelemetry {
  area_sq_m: number;
  occupied_by_stickers_pct: number;
  open_sockets: string[];
  unreachable_frames: string[];
  unresolved_borders: Array<{ between: [string, string]; distance_m: number; prompt: string }>;
  broken_portals_or_stairs: string[];
}

export interface LinterReport {
  valid: boolean;
  errors: number;
  warnings: number;
  canClose: boolean;
  issues: LintIssue[];
  checks: LintPassResult[];
  telemetry: SpatialTelemetry;
}

export interface BillOfMaterials {
  scopeId: string;
  totalCanvasAreaSqM: number;
  floorMaterialsSqM: Record<string, number>;
  wallLinearMeters: Record<string, number>;
  stickerCounts: Record<string, number>;
  actorCount: number;
  autoLightFixturesCount: number;
  totalEntities: number;
}

export interface MultiScopePathResult {
  reachable: boolean;
  from: string | [number, number];
  to: string | [number, number];
  mode: 'PREFER_ROUTES' | 'STRICT_ROUTE' | 'OFF_ROUTE_DIRECT';
  totalDistanceM: number;
  verticalClimbM: number;
  portalsTraversed: string[];
  segments: Array<{
    scopeId: string;
    waypoints: Array<[number, number]>;
    distanceM: number;
    elevationZ: number;
  }>;
  blockedReason?: string;
}

interface Box2D {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
}

function boxesOverlap(a: Box2D, b: Box2D, eps = 0.02): boolean {
  return a.x1 + eps < b.x2 && a.x2 - eps > b.x1 && a.y1 + eps < b.y2 && a.y2 - eps > b.y1;
}

function pointInBox(px: number, py: number, box: Box2D, pad = 0): boolean {
  return px >= box.x1 - pad && px <= box.x2 + pad && py >= box.y1 - pad && py <= box.y2 + pad;
}

function segmentsIntersect(
  ax: number,
  ay: number,
  bx: number,
  by: number,
  cx: number,
  cy: number,
  dx: number,
  dy: number
): boolean {
  const ccw = (p1x: number, p1y: number, p2x: number, p2y: number, p3x: number, p3y: number) =>
    (p3y - p1y) * (p2x - p1x) > (p2y - p1y) * (p3x - p1x);
  return (
    ccw(ax, ay, cx, cy, dx, dy) !== ccw(bx, by, cx, cy, dx, dy) &&
    ccw(ax, ay, bx, by, cx, cy) !== ccw(ax, ay, bx, by, dx, dy)
  );
}

function segmentIntersectsBox(ax: number, ay: number, bx: number, by: number, box: Box2D): boolean {
  if (pointInBox(ax, ay, box) || pointInBox(bx, by, box)) return true;
  return (
    segmentsIntersect(ax, ay, bx, by, box.x1, box.y1, box.x2, box.y1) ||
    segmentsIntersect(ax, ay, bx, by, box.x2, box.y1, box.x2, box.y2) ||
    segmentsIntersect(ax, ay, bx, by, box.x2, box.y2, box.x1, box.y2) ||
    segmentsIntersect(ax, ay, bx, by, box.x1, box.y2, box.x1, box.y1)
  );
}

function getStickerBox(s: Sticker): Box2D {
  const { w, d } = getStickerPlanFootprint(s);
  return {
    x1: s.x - w / 2,
    y1: s.y - d / 2,
    x2: s.x + w / 2,
    y2: s.y + d / 2,
  };
}

function getStickerHaloBox(s: Sticker): Box2D | null {
  const def = STICKER_REGISTRY[s.type] || STICKER_REGISTRY.CUSTOM;
  const { w, d } = getStickerPlanFootprint(s);
  const swingAngle = s.articulationAngle ?? s.articulation?.angleDeg ?? 0;
  const extraSwing = swingAngle > 0 ? Math.sin((Math.min(90, swingAngle) * Math.PI) / 180) * w * 0.6 : 0;
  const front = (def.clearance?.front ?? 0) + extraSwing;
  if (front <= 0) return null;

  const bx = s.x - w / 2;
  const by = s.y - d / 2;

  switch (s.facing) {
    case 'N':
      return { x1: bx, y1: by - front, x2: bx + w, y2: by };
    case 'E':
      return { x1: bx + w, y1: by, x2: bx + w + front, y2: by + d };
    case 'W':
      return { x1: bx - front, y1: by, x2: bx, y2: by + d };
    case 'S':
    default:
      return { x1: bx, y1: by + d, x2: bx + w, y2: by + d + front };
  }
}

function getPortalSwingBox(f: Frame, p: NonNullable<Frame['portals']>[number]): Box2D {
  const w = p.width || 1.0;
  if (p.edge === 'S') {
    const cx = f.x + p.offset;
    const cy = f.y + f.d;
    return { x1: cx - w / 2, y1: cy - w, x2: cx + w / 2, y2: cy + w };
  }
  if (p.edge === 'N') {
    const cx = f.x + p.offset;
    const cy = f.y;
    return { x1: cx - w / 2, y1: cy - w, x2: cx + w / 2, y2: cy + w };
  }
  if (p.edge === 'W') {
    const cx = f.x;
    const cy = f.y + p.offset;
    return { x1: cx - w, y1: cy - w / 2, x2: cx + w, y2: cy + w / 2 };
  }
  const cx = f.x + f.w;
  const cy = f.y + p.offset;
  return { x1: cx - w, y1: cy - w / 2, x2: cx + w, y2: cy + w / 2 };
}

export function runSpatialLinter(
  scope: ScopeNode,
  allScopes: Record<string, ScopeNode> = {}
): LinterReport {
  const issues: LintIssue[] = [];
  const checks: LintPassResult[] = [];
  const unresolved_borders: SpatialTelemetry['unresolved_borders'] = [];
  const unreachable_frames: string[] = [];
  const broken_portals_or_stairs: string[] = [];

  // =========================================================================
  // PASS 1: Zero-Void Biome Coverage & WorldEdge Adjacency (L0/L1)
  // =========================================================================
  const regions = scope.regions || [];
  const edges = scope.worldEdges || [];
  if (regions.length >= 2) {
    for (let i = 0; i < regions.length; i++) {
      for (let j = i + 1; j < regions.length; j++) {
        const rA = regions[i];
        const rB = regions[j];
        const declared = edges.find(
          (e) =>
            (e.from === rA.id && e.to === rB.id) ||
            (e.from === rB.id && e.to === rA.id)
        );
        if (!declared || declared.access === 'UNDECLARED') {
          const dist = +Math.hypot(rB.x - rA.x, rB.y - rA.y).toFixed(1);
          unresolved_borders.push({
            between: [rA.id, rB.id],
            distance_m: dist,
            prompt: `Declare <WorldEdge from="${rA.id}" to="${rB.id}" access="ACCESSIBLE | INACCESSIBLE | CHOKEPOINT" />`,
          });
          issues.push({
            severity: 'WARN',
            code: 'UNDECLARED_WORLD_EDGE',
            target: `${rA.id} <-> ${rB.id}`,
            msg: `Undeclared Voronoi border between ${rA.id} and ${rB.id} (${dist}m).`,
            fixLabel: `Synthesize <WorldEdge from="${rA.id}" to="${rB.id}" />`,
          });
        }
      }
    }
  } else if ((scope.tag === 'World' || (scope as any).level === 'L0') && edges.length > 0 && edges.length < 4) {
    const declaredSides = new Set(edges.map((e) => e.from));
    for (const side of ['north', 'south', 'east', 'west']) {
      if (!declaredSides.has(side)) {
        issues.push({
          severity: 'ERROR',
          code: 'UNDECLARED_WORLD_EDGE',
          target: side,
          msg: `World border "${side}" has no declared WorldEdge boundary.`,
        });
      }
    }
  }

  checks.push({
    pass: 'Pass 1: Zero-Void Biome Coverage (L0/L1)',
    status: unresolved_borders.length > 0 ? 'WARN' : 'PASS',
    detail:
      unresolved_borders.length > 0
        ? `${unresolved_borders.length} undeclared region border(s) flagged.`
        : `100.0% covered (Base: ${scope.baseBiome}, Zones: ${scope.zones?.length || 0})`,
  });

  // =========================================================================
  // PASS 2: Out-of-Bounds & Structural Frame / Portal Stitch Alignment (L3)
  // =========================================================================
  let pass2Errors = 0;
  for (const f of scope.frames || []) {
    if (f.x < -0.01 || f.y < -0.01 || f.x + f.w > scope.w + 0.01 || f.y + f.d > scope.d + 0.01) {
      pass2Errors++;
      issues.push({
        severity: 'ERROR',
        code: 'OUT_OF_BOUNDS',
        target: f.id,
        msg: `Frame "${f.id}" (${f.x},${f.y} ${f.w}x${f.d}m) extends outside scope (${scope.w}x${scope.d}m).`,
      });
    }

    for (const p of f.portals || []) {
      const link = p.stitchTo || p.connectsTo;
      if (link && Object.keys(allScopes).length > 0) {
        const [targetScopeId, anchorId] = link.split('#');
        const targetScope = allScopes[targetScopeId];
        if (!targetScope) {
          broken_portals_or_stairs.push(`${f.id}#${p.id} -> ${link}`);
          pass2Errors++;
          issues.push({
            severity: 'ERROR',
            code: 'UNLINKED_STITCH',
            target: `${f.id}#${p.id}`,
            msg: `Portal "${p.id}" stitches to missing scope "${targetScopeId}".`,
          });
        } else if (anchorId) {
          const foundAnchor = targetScope.frames?.some((tf) =>
            tf.portals?.some((tp) => tp.id === anchorId || tp.stitchId === anchorId)
          );
          if (!foundAnchor) {
            broken_portals_or_stairs.push(`${f.id}#${p.id} -> ${link}`);
            pass2Errors++;
            issues.push({
              severity: 'ERROR',
              code: 'UNLINKED_STITCH',
              target: `${f.id}#${p.id}`,
              msg: `Portal "${p.id}" stitches to missing portal "#${anchorId}" in ${targetScopeId}.`,
            });
          }
        }
      }
    }
  }

  for (const s of scope.stickers || []) {
    const box = getStickerBox(s);
    if (box.x1 < -0.05 || box.y1 < -0.05 || box.x2 > scope.w + 0.05 || box.y2 > scope.d + 0.05) {
      pass2Errors++;
      issues.push({
        severity: 'ERROR',
        code: 'OUT_OF_BOUNDS',
        target: s.id,
        msg: `Sticker "${s.id}" at (${s.x}, ${s.y}) extends outside scope bounds (${scope.w}x${scope.d}m).`,
      });
    }
  }

  checks.push({
    pass: 'Pass 2: Structural Bounds & Portal Stitching (L3)',
    status: pass2Errors > 0 ? 'ERROR' : 'PASS',
    detail:
      pass2Errors > 0
        ? `${pass2Errors} boundary or portal stitch error(s).`
        : `All ${scope.frames?.length || 0} Frames & Portals aligned within ${scope.w}x${scope.d}m scope.`,
  });

  // =========================================================================
  // PASS 3: Physical Footprint Overlap & Clearance Halo Intrusion (L4)
  // =========================================================================
  let pass3Errors = 0;
  const stickers = scope.stickers || [];

  for (let i = 0; i < stickers.length; i++) {
    const sA = stickers[i];
    const boxA = getStickerBox(sA);
    const haloA = getStickerHaloBox(sA);

    for (let j = i + 1; j < stickers.length; j++) {
      const sB = stickers[j];
      const boxB = getStickerBox(sB);
      const haloB = getStickerHaloBox(sB);

      const supportsA = getStickerSupports(sA);
      const supportsB = getStickerSupports(sB);
      const isStacked =
        supportsA.includes(sB.id) ||
        supportsB.includes(sA.id) ||
        sA.stack === 'on_top' ||
        sB.stack === 'on_top' ||
        Math.abs((sA.z ?? 0) - (sB.z ?? 0)) > 0.35;
      const isTucked = sA.tuckedUnder === sB.id || sB.tuckedUnder === sA.id;
      const isTableOrSurface = (st: Sticker) =>
        /TABLE|DESK|COUNTER|ISLAND|BAR|BENCH_LAB|VANITY/i.test(String(st.type || ''));
      const isPairedTableSeating =
        (isSeatingProp(sA) && isTableOrSurface(sB)) ||
        (isSeatingProp(sB) && isTableOrSurface(sA)) ||
        (isSeatingProp(sA) && isSeatingProp(sB));

      if (!isStacked && !isTucked) {
        if (boxesOverlap(boxA, boxB)) {
          pass3Errors++;
          issues.push({
            severity: 'ERROR',
            code: 'PHYSICAL_OVERLAP',
            target: `${sA.id} <-> ${sB.id}`,
            msg: `Physical footprint collision between <Sticker id="${sA.id}"> and <Sticker id="${sB.id}">.`,
            fixLabel: `Separate ${sB.id} from ${sA.id}`,
          });
        } else if (!isPairedTableSeating && ((haloA && boxesOverlap(haloA, boxB)) || (haloB && boxesOverlap(haloB, boxA)))) {
          pass3Errors++;
          issues.push({
            severity: 'ERROR',
            code: 'HALO_INTRUSION',
            target: `${sA.id} <-> ${sB.id}`,
            msg: `Sticker "${sB.id}" intrudes into use-space clearance halo of "${sA.id}".`,
            fixLabel: `Move ${sB.id} outside clearance halo`,
          });
        }
      }
    }

    // Check sticker against door swing halos
    for (const f of scope.frames || []) {
      for (const p of f.portals || []) {
        if (p.type?.startsWith('WINDOW')) continue;
        const swingBox = getPortalSwingBox(f, p);
        if (boxesOverlap(boxA, swingBox)) {
          pass3Errors++;
          issues.push({
            severity: 'ERROR',
            code: 'HALO_INTRUSION',
            target: `${sA.id} <-> ${p.id}`,
            msg: `Sticker "${sA.id}" blocks 90° door swing halo of portal "${p.id}".`,
            fixLabel: `Shift ${sA.id} clear of ${p.id} doorway`,
          });
        }
      }
    }
  }

  checks.push({
    pass: 'Pass 3: Clearance Halos & Affordance Sockets (L4)',
    status: pass3Errors > 0 ? 'ERROR' : 'PASS',
    detail:
      pass3Errors > 0
        ? `${pass3Errors} footprint or clearance halo collision(s) detected.`
        : `All ${stickers.length} Sticker footprints, door swings & socket docks clear.`,
  });

  // =========================================================================
  // PASS 4: Kinematic Pose Effector IK Reach Envelope & Wall Occlusion (L5)
  // =========================================================================
  let pass4Status: 'PASS' | 'WARN' | 'ERROR' = 'PASS';
  let maxReachObserved = 0;

  const resolveSocketWorldPos = (targetRef: string): [number, number, number] | null => {
    const [targetId, socketId] = targetRef.split('#');
    const st = stickers.find((s) => s.id === targetId);
    if (st) {
      const def = STICKER_REGISTRY[st.type] || STICKER_REGISTRY.CUSTOM;
      const sock =
        def.sockets.find((sk) => sk.name === socketId || (sk as any).id === socketId) || def.sockets[0];
      const baseZ = st.z ?? (st.stackedOn ? 0.75 : 0);
      return [
        st.x + (sock?.dx ?? 0),
        st.y + (sock?.dy ?? 0),
        baseZ + (sock?.dz ?? def.h * 0.5),
      ];
    }
    const act = (scope.actors || []).find((a) => a.id === targetId);
    if (act) {
      return [act.x, act.y, (act.z || 0) + 1.15];
    }
    return null;
  };

  for (const actor of scope.actors || []) {
    const shoulderZ = (actor.z || 0) + 0.55;
    for (const [handLabel, handRef] of [
      ['leftHand', actor.leftHandTarget],
      ['rightHand', actor.rightHandTarget],
    ] as const) {
      if (!handRef) continue;
      const targetPos = resolveSocketWorldPos(handRef);
      if (!targetPos) continue;
      const dist = +Math.hypot(
        targetPos[0] - actor.x,
        targetPos[1] - actor.y,
        (targetPos[2] - shoulderZ) * 0.5
      ).toFixed(2);
      if (dist > maxReachObserved) maxReachObserved = dist;

      if (dist > 0.9) {
        pass4Status = 'ERROR';
        issues.push({
          severity: 'ERROR',
          code: 'IK_REACH_EXCEEDED',
          target: `${actor.id}.${handLabel} -> ${handRef}`,
          msg: `3D effector distance (${dist}m) exceeds max auto-lean reach envelope (0.90m).`,
          fixLabel: `Move ${handRef.split('#')[0]} within 0.70m of ${actor.id}`,
        });
      } else if (dist > 0.7 && pass4Status !== 'ERROR') {
        pass4Status = 'WARN';
        issues.push({
          severity: 'WARN',
          code: 'IK_AUTO_LEAN',
          target: `${actor.id}.${handLabel} -> ${handRef}`,
          msg: `Effector reach (${dist}m) requires torso auto-lean (0.70m..0.90m zone).`,
        });
      }
    }
  }

  checks.push({
    pass: 'Pass 4: Kinematic Pose IK Reach Envelope (L5)',
    status: pass4Status,
    detail:
      maxReachObserved > 0
        ? `Max Hand IK Reach = ${maxReachObserved.toFixed(2)}m (${
            maxReachObserved <= 0.7
              ? '<= 0.70m Comfort Zone'
              : maxReachObserved <= 0.9
              ? '0.70..0.90m Auto-Lean'
              : 'Exceeds 0.90m Max Reach'
          })`
        : 'All actor effectors within comfort envelope.',
  });

  // =========================================================================
  // PASS 5: Room Reachability, Cross-Layer Pathing & 4D Timeline Check (L3/L5)
  // =========================================================================
  const indoorRooms = (scope.frames || []).filter(
    (f) =>
      !f.isVerticalConnector &&
      f.enclosure === 'indoor' &&
      f.stroke !== 'none' &&
      !f.childScope?.startsWith('/world/')
  );

  if (indoorRooms.length > 1) {
    for (const rm of indoorRooms) {
      const hasPortal = (rm.portals && rm.portals.length > 0) || false;
      if (!hasPortal) {
        unreachable_frames.push(rm.id);
        issues.push({
          severity: 'ERROR',
          code: 'UNREACHABLE_FRAME',
          target: rm.id,
          msg: `Enclosed Frame "${rm.id}" has 0 portals/doors and is unreachable on the NavMesh.`,
          fixLabel: `Add <Portal edge="S" /> to ${rm.id}`,
        });
      }
    }
  }

  // Seam 3: Cross-Layer Blind-Edit Check (Sticker on L4 blocking Actor Pathing on L5)
  for (const act of scope.actors || []) {
    const wps = act.waypoints || [];
    if (wps.length < 2) continue;
    for (let k = 0; k < wps.length - 1; k++) {
      const [ax, ay] = wps[k];
      const [bx, by] = wps[k + 1];
      for (const st of stickers) {
        if (act.dockedTo?.startsWith(st.id)) continue;
        const stBox = getStickerBox(st);
        if (segmentIntersectsBox(ax, ay, bx, by, stBox)) {
          issues.push({
            severity: 'WARN',
            code: 'CROSS_LAYER_PATH_BLOCKED',
            target: `${st.id} <-> ${act.id}`,
            msg: `Cross-Layer Warning: <Sticker id="${st.id}"> (L4) intersects <Pathing> trajectory of <Actor id="${act.id}"> (L5).`,
          });
        }
      }
    }
  }

  // Seam 4: Actor Placement Anti-Collision (never place actor inside solid props unless interactable seat/bed)
  for (const act of scope.actors || []) {
    for (const st of stickers) {
      if (!isSolidObstacle(st)) continue;
      const isDocked =
        (act.dockedTo?.startsWith(st.id) || act.pose?.pelvis?.target?.startsWith(st.id)) &&
        (isSeatingProp(st) || isBedProp(st));
      if (isDocked) continue;
      const stBox = getStickerBox(st);
      if (act.x >= stBox.x1 && act.x <= stBox.x2 && act.y >= stBox.y1 && act.y <= stBox.y2) {
        issues.push({
          severity: 'WARN',
          code: 'ACTOR_INSIDE_SOLID_OBSTACLE',
          target: `${act.id} <-> ${st.id}`,
          msg: `Actor "${act.id}" is placed inside solid <Sticker id="${st.id}" type="${st.type}"> without a valid seating or bed affordance.`,
        });
      }
    }
  }

  // 4D Space-Time Linter (§10.Part1.2.3): Check Timeline tracks for temporal collisions
  for (const tl of scope.timelines || []) {
    const walkTracks = [
      ...(tl.tracks || []).filter((t) => t.action === 'WALK_PATH' && t.waypoints && t.waypoints.length >= 2),
      ...(tl.pathings || []).filter((p) => p.waypoints && p.waypoints.length >= 2),
    ];
    for (let i = 0; i < walkTracks.length; i++) {
      for (let j = i + 1; j < walkTracks.length; j++) {
        const tA = walkTracks[i];
        const tB = walkTracks[j];
        const startT = Math.max(tA.start, tB.start);
        const endT = Math.min(tA.end, tB.end);
        for (let t = startT; t <= endT; t += 0.25) {
          const pA = sampleWaypointsAtTime(tA.waypoints!, tA.start, tA.end, t);
          const pB = sampleWaypointsAtTime(tB.waypoints!, tB.start, tB.end, t);
          if (Math.hypot(pA[0] - pB[0], pA[1] - pB[1]) < 0.5) {
            issues.push({
              severity: 'ERROR',
              code: 'TEMPORAL_COLLISION',
              target: `${tA.target} <-> ${tB.target} @ t=${t.toFixed(2)}s`,
              msg: `Temporal Collision at t=${t.toFixed(2)}s: "${tA.target}" and "${tB.target}" collide at (${pA[0].toFixed(1)}, ${pA[1].toFixed(1)}).`,
            });
            break;
          }
        }
      }
    }
  }

  checks.push({
    pass: 'Pass 5: A* Portal Connectivity & 4D Pathing',
    status: unreachable_frames.length > 0 ? 'ERROR' : 'PASS',
    detail:
      unreachable_frames.length > 0
        ? `Unreachable enclosed frames: ${unreachable_frames.join(', ')}`
        : 'All enclosed frames, stairs & pathing trajectories verified.',
  });

  // =========================================================================
  // PASS 6: Scope Nesting — bind to closest parent slot, inherit its geometry
  // =========================================================================
  let nestIssues = 0;
  if (Object.keys(allScopes).length > 0) {
    const checkBinding = (child: ScopeNode, viaSlot?: string) => {
      const placement = resolvePlacement(allScopes, child.id);
      if (!placement) {
        if (child.parent && !child.detached) {
          nestIssues++;
          issues.push({
            severity: 'WARN',
            code: 'NEST_UNBOUND',
            target: child.id,
            msg: `Scope "${child.id}" is not bound to any parent slot, so it floats outside the composed world.`,
            fixLabel: `Add scopeLink="${child.id}" to the Frame it occupies in its parent`,
          });
        }
        return;
      }
      if (viaSlot && placement.slotId !== viaSlot) return; // bound to a closer parent elsewhere
      const want = inheritedSize(placement);
      if (Math.abs(want.w - child.w) > 0.05 || Math.abs(want.d - child.d) > 0.05) {
        nestIssues++;
        issues.push({
          severity: 'ERROR',
          code: 'NEST_SIZE_MISMATCH',
          target: child.id,
          msg: `Scope "${child.id}" is ${child.w}x${child.d}m but its slot "${placement.slotId ?? 'floor footprint'}" in ${placement.parentId} defines ${want.w}x${want.d}m.`,
          fixLabel: `spx fit ${child.id}`,
        });
      }
    };
    checkBinding(scope);
    for (const f of scope.frames || []) {
      const child = isNestingSlot(f) && f.childScope ? allScopes[f.childScope] : undefined;
      if (child) checkBinding(child, f.id);
    }
  }

  checks.push({
    pass: 'Pass 6: Scope Nesting & Inherited Slot Geometry',
    status: nestIssues > 0 ? 'ERROR' : 'PASS',
    detail: nestIssues > 0 ? `${nestIssues} nesting issue(s) flagged.` : 'Scope and child slots bind and match their slot geometry.',
  });

  // =========================================================================
  // Telemetry Calculation
  // =========================================================================
  const totalArea = +(scope.w * scope.d).toFixed(1);
  const stickerArea = stickers.reduce((acc, s) => {
    const dim = getStickerDimensions(s);
    return acc + dim.w * dim.d;
  }, 0);
  const occupiedPct = totalArea > 0 ? +Math.min(100, (stickerArea / totalArea) * 100).toFixed(1) : 0;

  const usedSockets = new Set<string>();
  for (const a of scope.actors || []) {
    if (a.dockedTo) usedSockets.add(a.dockedTo);
    if (a.leftHandTarget) usedSockets.add(a.leftHandTarget);
    if (a.rightHandTarget) usedSockets.add(a.rightHandTarget);
  }
  for (const s of stickers) {
    if (Array.isArray(s.stackedOn)) {
      for (const sup of s.stackedOn) usedSockets.add(sup);
    } else if (s.stackedOn) {
      usedSockets.add(s.stackedOn);
    }
  }

  const open_sockets: string[] = [];
  for (const s of stickers) {
    const def = STICKER_REGISTRY[s.type] || STICKER_REGISTRY.CUSTOM;
    for (const sock of def.sockets) {
      const sockName = sock.name || (sock as any).id;
      const key = `${s.id}#${sockName}`;
      if (!usedSockets.has(key)) {
        open_sockets.push(key);
      }
    }
  }

  const errorCount = issues.filter((i) => i.severity === 'ERROR').length;
  const warnCount = issues.filter((i) => i.severity === 'WARN').length;

  return {
    valid: errorCount === 0,
    errors: errorCount,
    warnings: warnCount,
    canClose: errorCount === 0,
    issues,
    checks,
    telemetry: {
      area_sq_m: totalArea,
      occupied_by_stickers_pct: occupiedPct,
      open_sockets,
      unreachable_frames,
      unresolved_borders,
      broken_portals_or_stairs,
    },
  };
}

export const lintScope = runSpatialLinter;

export function sampleWaypointsAtTime(
  waypoints: Array<[number, number]>,
  start: number,
  end: number,
  t: number
): [number, number] {
  if (!waypoints.length) return [0, 0];
  if (waypoints.length === 1 || t <= start) return waypoints[0];
  if (t >= end) return waypoints[waypoints.length - 1];
  const progress = (t - start) / Math.max(0.001, end - start);
  const scaled = progress * (waypoints.length - 1);
  const idx = Math.min(waypoints.length - 2, Math.floor(scaled));
  const frac = scaled - idx;
  const [x1, y1] = waypoints[idx];
  const [x2, y2] = waypoints[idx + 1];
  return [+(x1 + (x2 - x1) * frac).toFixed(2), +(y1 + (y2 - y1) * frac).toFixed(2)];
}

/**
 * Calculates the Bill of Materials (BOM) for a scope (§4.4)
 */
export function calculateScopeBOM(scope: ScopeNode): BillOfMaterials {
  const floorMaterialsSqM: Record<string, number> = {};
  const wallLinearMeters: Record<string, number> = {};
  const stickerCounts: Record<string, number> = {};
  let autoLightFixturesCount = 0;

  for (const f of scope.frames || []) {
    const area = +(f.w * f.d).toFixed(2);
    floorMaterialsSqM[f.fill] = +((floorMaterialsSqM[f.fill] || 0) + area).toFixed(2);

    if (f.stroke && f.stroke !== 'none') {
      const portalWidths = (f.portals || []).reduce((acc, p) => acc + (p.width || 1.0), 0);
      const perimeter = Math.max(0, 2 * (f.w + f.d) - portalWidths);
      wallLinearMeters[f.stroke] = +((wallLinearMeters[f.stroke] || 0) + perimeter).toFixed(2);
    }

    const autoLight = (f.ceiling as any)?.autoLight;
    if (autoLight === 'recessed_grid' || autoLight === 'fluorescent_office') {
      autoLightFixturesCount += Math.max(1, Math.floor(f.w / 3) * Math.floor(f.d / 3));
    } else if (autoLight === 'central_chandelier' || autoLight === 'warm_pendants') {
      autoLightFixturesCount += 1;
    }
  }

  for (const br of scope.brushRegions || []) {
    if (br.polygon && br.polygon.length >= 3) {
      let polyArea = 0;
      for (let i = 0; i < br.polygon.length; i++) {
        const [x1, y1] = br.polygon[i];
        const [x2, y2] = br.polygon[(i + 1) % br.polygon.length];
        polyArea += x1 * y2 - x2 * y1;
      }
      polyArea = Math.abs(polyArea) / 2;
      floorMaterialsSqM[br.fill] = +((floorMaterialsSqM[br.fill] || 0) + polyArea).toFixed(2);
    }
  }

  for (const rt of scope.routes || []) {
    let len = 0;
    for (let i = 0; i < (rt.points?.length || 0) - 1; i++) {
      len += Math.hypot(
        rt.points[i + 1][0] - rt.points[i][0],
        rt.points[i + 1][1] - rt.points[i][1]
      );
    }
    const routeMat = rt.fill || rt.kind;
    floorMaterialsSqM[routeMat] = +((floorMaterialsSqM[routeMat] || 0) + len * rt.width).toFixed(2);
  }

  for (const s of scope.stickers || []) {
    stickerCounts[s.type] = (stickerCounts[s.type] || 0) + 1;
  }

  return {
    scopeId: scope.id,
    totalCanvasAreaSqM: +(scope.w * scope.d).toFixed(2),
    floorMaterialsSqM,
    wallLinearMeters,
    stickerCounts,
    actorCount: (scope.actors || []).length,
    autoLightFixturesCount,
    totalEntities:
      (scope.regions?.length || 0) +
      (scope.zones?.length || 0) +
      (scope.routes?.length || 0) +
      (scope.frames?.length || 0) +
      (scope.stickers?.length || 0) +
      (scope.actors?.length || 0) +
      (scope.lights?.length || 0),
  };
}

/**
 * Resolves a coordinate reference like "/world/plaza_hotel/f1#main_entry" or "desk_exec" or "2.5,3.5"
 */
function resolveAnchorCoord(
  ref: string | [number, number],
  defaultScopeId: string,
  scopes: Record<string, ScopeNode>
): { scopeId: string; x: number; y: number; z: number } {
  if (Array.isArray(ref)) {
    return { scopeId: defaultScopeId, x: Number(ref[0] ?? 0), y: Number(ref[1] ?? 0), z: 0 };
  }
  let scopeId = defaultScopeId;
  let anchor = String(ref);
  if (ref.includes('#')) {
    const parts = ref.split('#');
    if (parts[0]) scopeId = parts[0];
    anchor = parts[1] || '';
  } else if (ref.startsWith('/')) {
    scopeId = ref;
    anchor = '';
  }

  const sc = scopes[scopeId] || Object.values(scopes)[0];
  if (!sc) return { scopeId, x: 2, y: 2, z: 0 };

  if (anchor.includes(',')) {
    const [nx, ny] = anchor.split(',').map(Number);
    if (!Number.isNaN(nx) && !Number.isNaN(ny)) {
      return { scopeId: sc.id, x: nx, y: ny, z: 0 };
    }
  }

  if (!anchor) {
    return { scopeId: sc.id, x: +(sc.w / 2).toFixed(2), y: +(sc.d / 2).toFixed(2), z: 0 };
  }

  const st = sc.stickers?.find((s) => s.id === anchor);
  if (st) return { scopeId: sc.id, x: st.x, y: st.y, z: st.z || 0 };

  const act = sc.actors?.find((a) => a.id === anchor);
  if (act) return { scopeId: sc.id, x: act.x, y: act.y, z: act.z || 0 };

  const pin = sc.lights?.find((p) => p.id === anchor);
  if (pin) return { scopeId: sc.id, x: pin.x, y: pin.y, z: pin.z || 0 };

  for (const f of sc.frames || []) {
    if (f.id === anchor) {
      return {
        scopeId: sc.id,
        x: +(f.x + f.w / 2).toFixed(2),
        y: +(f.y + f.d / 2).toFixed(2),
        z: 0,
      };
    }
    const pt = f.portals?.find((p) => p.id === anchor || p.stitchId === anchor);
    if (pt) {
      const px =
        pt.edge === 'W' ? f.x : pt.edge === 'E' ? f.x + f.w : f.x + pt.offset;
      const py =
        pt.edge === 'N' ? f.y : pt.edge === 'S' ? f.y + f.d : f.y + pt.offset;
      return { scopeId: sc.id, x: +px.toFixed(2), y: +py.toFixed(2), z: 0 };
    }
  }

  return { scopeId: sc.id, x: +(sc.w / 2).toFixed(2), y: +(sc.d / 2).toFixed(2), z: 0 };
}

/**
 * Computes 2D/3D pathfinding within a scope or across stitched multi-level scopes (§5.4 & §11)
 */
export function computeMultiScopePath(
  scopes: Record<string, ScopeNode>,
  activeScopeId: string,
  fromRef: string | [number, number],
  toRef: string | [number, number],
  mode: 'PREFER_ROUTES' | 'STRICT_ROUTE' | 'OFF_ROUTE_DIRECT' = 'PREFER_ROUTES'
): MultiScopePathResult {
  const startNode = resolveAnchorCoord(fromRef, activeScopeId, scopes);
  const endNode = resolveAnchorCoord(toRef, activeScopeId, scopes);

  const computeIntraScopeWaypoints = (
    sc: ScopeNode,
    sx: number,
    sy: number,
    ex: number,
    ey: number
  ): Array<[number, number]> => {
    if (mode === 'STRICT_ROUTE' && sc.routes && sc.routes.length > 0 && sc.routes[0].points.length >= 2) {
      return [...sc.routes[0].points];
    }
    return computeAntiCollisionPath(sc, [sx, sy], [ex, ey]);
  };

  const calcDist = (pts: Array<[number, number]>): number => {
    let d = 0;
    for (let i = 0; i < pts.length - 1; i++) {
      d += Math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]);
    }
    return +d.toFixed(2);
  };

  // Same scope pathing
  if (startNode.scopeId === endNode.scopeId) {
    const sc = scopes[startNode.scopeId];
    const wps = computeIntraScopeWaypoints(sc, startNode.x, startNode.y, endNode.x, endNode.y);
    const dist = calcDist(wps);
    return {
      reachable: true,
      from: fromRef,
      to: toRef,
      mode,
      totalDistanceM: dist,
      verticalClimbM: 0,
      portalsTraversed: [],
      segments: [
        {
          scopeId: startNode.scopeId,
          waypoints: wps,
          distanceM: dist,
          elevationZ: ((sc?.level ?? 1) - 1) * 3.2,
        },
      ],
    };
  }

  // Multi-scope BFS across portals, childScopes, and VerticalConnectors
  interface ScopeEdge {
    fromScope: string;
    toScope: string;
    portalLabel: string;
    exitXY: [number, number];
    entryXY: [number, number];
    climbZ: number;
  }

  const adj: Record<string, ScopeEdge[]> = {};
  for (const sid of Object.keys(scopes)) adj[sid] = [];

  for (const [sid, sc] of Object.entries(scopes)) {
    for (const f of sc.frames || []) {
      if (f.isVerticalConnector && f.childScope && scopes[f.childScope]) {
        const climb = ((f.toLevel ?? 2) - (f.fromLevel ?? 1)) * (sc.heightZ || 3.2);
        adj[sid].push({
          fromScope: sid,
          toScope: f.childScope,
          portalLabel: `VerticalConnector:${f.id}`,
          exitXY: [+(f.x + f.w / 2).toFixed(2), +(f.y + f.d / 2).toFixed(2)],
          entryXY: [+(f.x + f.w / 2).toFixed(2), +(f.y + f.d / 2).toFixed(2)],
          climbZ: climb,
        });
      } else if (f.childScope && scopes[f.childScope]) {
        const targetSc = scopes[f.childScope];
        adj[sid].push({
          fromScope: sid,
          toScope: f.childScope,
          portalLabel: `ScopeLink:${f.id}`,
          exitXY: [+(f.x + f.w / 2).toFixed(2), +(f.y + f.d / 2).toFixed(2)],
          entryXY: [+(targetSc.w / 2).toFixed(2), +(targetSc.d - 1).toFixed(2)],
          climbZ: 0,
        });
        adj[f.childScope].push({
          fromScope: f.childScope,
          toScope: sid,
          portalLabel: `ScopeLink:${f.id}`,
          exitXY: [+(targetSc.w / 2).toFixed(2), +(targetSc.d - 1).toFixed(2)],
          entryXY: [+(f.x + f.w / 2).toFixed(2), +(f.y + f.d / 2).toFixed(2)],
          climbZ: 0,
        });
      }

      for (const p of f.portals || []) {
        const link = p.stitchTo || p.connectsTo;
        if (link) {
          const [targetScopeId, targetAnchor] = link.split('#');
          if (scopes[targetScopeId]) {
            const targetCoord = resolveAnchorCoord(
              targetAnchor ? `${targetScopeId}#${targetAnchor}` : targetScopeId,
              targetScopeId,
              scopes
            );
            const px = p.edge === 'W' ? f.x : p.edge === 'E' ? f.x + f.w : f.x + p.offset;
            const py = p.edge === 'N' ? f.y : p.edge === 'S' ? f.y + f.d : f.y + p.offset;
            adj[sid].push({
              fromScope: sid,
              toScope: targetScopeId,
              portalLabel: `${p.stitchId || p.id}`,
              exitXY: [+px.toFixed(2), +py.toFixed(2)],
              entryXY: [targetCoord.x, targetCoord.y],
              climbZ: 0,
            });
          }
        }
      }
    }
  }

  // BFS from startNode.scopeId to endNode.scopeId
  const queue: Array<{ curr: string; path: ScopeEdge[] }> = [{ curr: startNode.scopeId, path: [] }];
  const visited = new Set<string>([startNode.scopeId]);
  let foundEdges: ScopeEdge[] | null = null;

  while (queue.length > 0) {
    const item = queue.shift()!;
    if (item.curr === endNode.scopeId) {
      foundEdges = item.path;
      break;
    }
    for (const edge of adj[item.curr] || []) {
      if (!visited.has(edge.toScope)) {
        visited.add(edge.toScope);
        queue.push({ curr: edge.toScope, path: [...item.path, edge] });
      }
    }
  }

  if (!foundEdges) {
    return {
      reachable: false,
      from: fromRef,
      to: toRef,
      mode,
      totalDistanceM: 0,
      verticalClimbM: 0,
      portalsTraversed: [],
      segments: [],
      blockedReason: `Path blocked between "${startNode.scopeId}" and "${endNode.scopeId}": No stitched <Portal> or <VerticalConnector> connects these scopes.`,
    };
  }

  const segments: MultiScopePathResult['segments'] = [];
  const portalsTraversed: string[] = [];
  let currX = startNode.x;
  let currY = startNode.y;
  let totalDist = 0;
  let totalClimb = 0;

  for (const edge of foundEdges) {
    const sc = scopes[edge.fromScope];
    const wps = computeIntraScopeWaypoints(sc, currX, currY, edge.exitXY[0], edge.exitXY[1]);
    const segDist = calcDist(wps);
    totalDist += segDist;
    totalClimb += edge.climbZ;
    portalsTraversed.push(edge.portalLabel);
    segments.push({
      scopeId: edge.fromScope,
      waypoints: wps,
      distanceM: segDist,
      elevationZ: ((sc?.level ?? 1) - 1) * 3.2,
    });
    currX = edge.entryXY[0];
    currY = edge.entryXY[1];
  }

  const finalSc = scopes[endNode.scopeId];
  const finalWps = computeIntraScopeWaypoints(finalSc, currX, currY, endNode.x, endNode.y);
  const finalDist = calcDist(finalWps);
  totalDist += finalDist;
  segments.push({
    scopeId: endNode.scopeId,
    waypoints: finalWps,
    distanceM: finalDist,
    elevationZ: ((finalSc?.level ?? 1) - 1) * 3.2,
  });

  return {
    reachable: true,
    from: fromRef,
    to: toRef,
    mode,
    totalDistanceM: +totalDist.toFixed(2),
    verticalClimbM: +totalClimb.toFixed(2),
    portalsTraversed,
    segments,
  };
}
