import type { Direction, Frame, ScopeNode } from './schema.js';

/**
 * Scope nesting: a child scope is a slice of space that binds to its closest parent slot.
 *
 * A slot is a non-connector Frame whose `childScope` names the child. The slot's geometry
 * (x, y, w, d, rotation, elevationZ) is the space the child inhabits: the child inherits the
 * slot's footprint as its own w x d. A scope may be referenced by several slots; it binds to
 * the closest one (the deepest non-detached scope holding a slot for it). A Floor with no slot
 * fills its parent Building's footprint at its own elevationZ.
 */

export type Rotation = 0 | 90 | 180 | 270;

/** 2D affine map in plan coordinates: x' = a*x + c*y + e, y' = b*x + d*y + f; z' = z + z0 */
export interface PlanTransform {
  a: number;
  b: number;
  c: number;
  d: number;
  e: number;
  f: number;
  z: number;
}

export interface ScopePlacement {
  scopeId: string;
  parentId: string;
  /** Slot frame in the parent, or undefined for an implicit full-footprint Floor */
  slotId?: string;
  /** Vehicle sticker/prop id when this scope is a moving vehicle-interior board */
  bindVehicle?: string;
  x: number;
  y: number;
  /** Footprint in parent coordinates (already swapped for 90/270 rotations) */
  w: number;
  d: number;
  rotation: Rotation;
  elevationZ: number;
}

export const IDENTITY: PlanTransform = { a: 1, b: 0, c: 0, d: 1, e: 0, f: 0, z: 0 };

const depthOf = (id: string) => id.split('/').filter(Boolean).length;

export function normalizeRotation(r: unknown): Rotation {
  const n = ((Math.round(Number(r || 0) / 90) * 90) % 360 + 360) % 360;
  return n as Rotation;
}

export function isNestingSlot(f: Frame): boolean {
  return Boolean(f.childScope) && !f.isVerticalConnector && !f.isLanding;
}

/** All slots (in non-detached scopes) that reference `childId`, closest first */
export function findSlotsFor(
  scopes: Record<string, ScopeNode>,
  childId: string
): Array<{ parentId: string; frame: Frame }> {
  const out: Array<{ parentId: string; frame: Frame }> = [];
  for (const sc of Object.values(scopes)) {
    if (sc.id === childId || sc.detached) continue;
    for (const f of sc.frames || []) {
      if (isNestingSlot(f) && f.childScope === childId) out.push({ parentId: sc.id, frame: f });
    }
  }
  // Closest parent = most specific scope; declared parent wins ties
  const declared = scopes[childId]?.parent;
  return out.sort(
    (p, q) =>
      depthOf(q.parentId) - depthOf(p.parentId) ||
      Number(q.parentId === declared) - Number(p.parentId === declared)
  );
}

export function resolvePlacement(scopes: Record<string, ScopeNode>, childId: string): ScopePlacement | null {
  const child = scopes[childId];
  if (!child || child.detached) return null;

  const slot = findSlotsFor(scopes, childId)[0];
  if (slot) {
    const f = slot.frame;
    return {
      scopeId: childId,
      parentId: slot.parentId,
      slotId: f.id,
      bindVehicle: child.bindVehicle || f.bindVehicle,
      x: f.x,
      y: f.y,
      w: f.w,
      d: f.d,
      rotation: normalizeRotation(f.rotation),
      elevationZ: f.elevationZ ?? 0,
    };
  }

  if (child.bindVehicle) {
    // Search for the host vehicle sticker across non-detached scopes (preferring declared parent)
    const searchOrder = [
      ...(child.parent && scopes[child.parent] ? [scopes[child.parent]] : []),
      ...Object.values(scopes).filter((s) => s.id !== childId && s.id !== child.parent && !s.detached),
    ];
    for (const hostScope of searchOrder) {
      const veh = (hostScope.stickers || []).find((s) => s.id === child.bindVehicle);
      if (veh) {
        const rot: Rotation = veh.facing === 'W' ? 90 : veh.facing === 'N' ? 180 : veh.facing === 'E' ? 270 : 0;
        const w = rot === 90 || rot === 270 ? child.d : child.w;
        const d = rot === 90 || rot === 270 ? child.w : child.d;
        return {
          scopeId: childId,
          parentId: hostScope.id,
          bindVehicle: child.bindVehicle,
          x: +(veh.x - w / 2).toFixed(3),
          y: +(veh.y - d / 2).toFixed(3),
          w,
          d,
          rotation: rot,
          elevationZ: child.elevationZ ?? veh.z ?? 0.35,
        };
      }
    }
    const fallbackParent = (child.parent && scopes[child.parent]) || Object.values(scopes).find((s) => !s.parent && !s.detached);
    if (fallbackParent && fallbackParent.id !== childId) {
      return {
        scopeId: childId,
        parentId: fallbackParent.id,
        bindVehicle: child.bindVehicle,
        x: 0,
        y: 0,
        w: child.w,
        d: child.d,
        rotation: 0,
        elevationZ: child.elevationZ ?? 0.35,
      };
    }
  }

  const floorMatch = /^(.+)\/f(-?\d+)$/i.exec(childId);
  const parentId = child.parent || (floorMatch ? floorMatch[1] : undefined);
  const parent = parentId ? scopes[parentId] : undefined;
  const isFloorScope = child.tag === 'Floor' || Boolean(floorMatch) || child.level !== undefined;
  if (isFloorScope && parent && !parent.detached) {
    const inferredLevel = child.level ?? (floorMatch ? Number(floorMatch[2]) : 1);
    const floorElev = child.elevationZ ?? (inferredLevel - 1) * (child.heightZ || 3.2);
    const siblingShell = (parent.frames || []).find(
      (f) =>
        isNestingSlot(f) &&
        (f.childScope === `${parent.id}/f1` ||
          (Boolean(f.childScope) &&
            f.childScope!.startsWith(`${parent.id}/`) &&
            /^.+\/f(-?\d+)$/i.test(f.childScope!)))
    );
    if (siblingShell) {
      return {
        scopeId: childId,
        parentId: parent.id,
        x: siblingShell.x,
        y: siblingShell.y,
        w: siblingShell.w,
        d: siblingShell.d,
        rotation: normalizeRotation(siblingShell.rotation),
        elevationZ: floorElev,
      };
    }
    return {
      scopeId: childId,
      parentId: parent.id,
      x: 0,
      y: 0,
      w: parent.w,
      d: parent.d,
      rotation: 0,
      elevationZ: floorElev,
    };
  }
  return null;
}

/** Size the child must have to fill its slot (inherited dimensions, in child-local axes) */
export function inheritedSize(p: ScopePlacement): { w: number; d: number } {
  return p.rotation === 90 || p.rotation === 270 ? { w: p.d, d: p.w } : { w: p.w, d: p.d };
}

/** Child-local -> parent transform for a placement (child is sized to its inherited footprint) */
export function placementTransform(p: ScopePlacement): PlanTransform {
  const { w, d } = inheritedSize(p);
  switch (p.rotation) {
    case 90: // (u,v) -> (x + d - v, y + u)
      return { a: 0, b: 1, c: -1, d: 0, e: p.x + d, f: p.y, z: p.elevationZ };
    case 180: // (u,v) -> (x + w - u, y + d - v)
      return { a: -1, b: 0, c: 0, d: -1, e: p.x + w, f: p.y + d, z: p.elevationZ };
    case 270: // (u,v) -> (x + v, y + w - u)
      return { a: 0, b: -1, c: 1, d: 0, e: p.x, f: p.y + w, z: p.elevationZ };
    default:
      return { a: 1, b: 0, c: 0, d: 1, e: p.x, f: p.y, z: p.elevationZ };
  }
}

/** outer ∘ inner: apply `inner` first, then `outer` */
export function composeTransforms(outer: PlanTransform, inner: PlanTransform): PlanTransform {
  return {
    a: outer.a * inner.a + outer.c * inner.b,
    b: outer.b * inner.a + outer.d * inner.b,
    c: outer.a * inner.c + outer.c * inner.d,
    d: outer.b * inner.c + outer.d * inner.d,
    e: outer.a * inner.e + outer.c * inner.f + outer.e,
    f: outer.b * inner.e + outer.d * inner.f + outer.f,
    z: outer.z + inner.z,
  };
}

export function invertTransform(t: PlanTransform): PlanTransform {
  const det = t.a * t.d - t.b * t.c;
  const a = t.d / det;
  const b = -t.b / det;
  const c = -t.c / det;
  const d = t.a / det;
  return { a, b, c, d, e: -(a * t.e + c * t.f), f: -(b * t.e + d * t.f), z: -t.z };
}

export function applyTransform(t: PlanTransform, x: number, y: number): [number, number] {
  return [t.a * x + t.c * y + t.e, t.b * x + t.d * y + t.f];
}

/** Chain of placements from the scope up to its composition root (cycle-safe) */
export function placementChain(scopes: Record<string, ScopeNode>, scopeId: string): ScopePlacement[] {
  const chain: ScopePlacement[] = [];
  const seen = new Set<string>([scopeId]);
  let cur = resolvePlacement(scopes, scopeId);
  while (cur && !seen.has(cur.parentId)) {
    chain.push(cur);
    seen.add(cur.parentId);
    cur = resolvePlacement(scopes, cur.parentId);
  }
  return chain;
}

export function compositionRoot(scopes: Record<string, ScopeNode>, scopeId: string): string {
  const chain = placementChain(scopes, scopeId);
  return chain.length ? chain[chain.length - 1].parentId : scopeId;
}

/** Scope-local -> composition-root transform */
export function scopeToRootTransform(scopes: Record<string, ScopeNode>, scopeId: string): PlanTransform {
  return placementChain(scopes, scopeId).reduce(
    (acc, p) => composeTransforms(placementTransform(p), acc),
    IDENTITY
  );
}

export interface ComposedScope {
  scope: ScopeNode;
  /** Scope-local -> reference-scope-local transform */
  transform: PlanTransform;
  /** Slot frames in this scope that are replaced by their bound child's own content */
  filledSlots: Set<string>;
  /** Bound vehicle sticker/prop id when this scope rides a moving vehicle */
  bindVehicle?: string;
  depth: number;
}

/**
 * Every scope in the composition tree that contains `referenceId`, with transforms expressed
 * in `referenceId`'s local coordinates (so the reference scope stays at the identity).
 */
export function composeWorld(scopes: Record<string, ScopeNode>, referenceId: string): ComposedScope[] {
  const rootId = compositionRoot(scopes, referenceId);
  const toRef = invertTransform(scopeToRootTransform(scopes, referenceId));

  const children: Record<string, ScopePlacement[]> = {};
  for (const id of Object.keys(scopes)) {
    const p = resolvePlacement(scopes, id);
    if (p) (children[p.parentId] ||= []).push(p);
  }

  const out: ComposedScope[] = [];
  const visit = (id: string, toRoot: PlanTransform, depth: number, seen: Set<string>, bindVehicle?: string) => {
    const scope = scopes[id];
    if (!scope || seen.has(id)) return;
    seen.add(id);
    const kids = children[id] || [];
    out.push({
      scope,
      transform: composeTransforms(toRef, toRoot),
      filledSlots: new Set(kids.map((k) => k.slotId).filter((s): s is string => Boolean(s))),
      bindVehicle: scope.bindVehicle || bindVehicle,
      depth,
    });
    for (const k of kids) visit(k.scopeId, composeTransforms(toRoot, placementTransform(k)), depth + 1, seen, k.bindVehicle);
  };
  visit(rootId, IDENTITY, 0, new Set());
  return out;
}

const EDGE_ORDER: Direction[] = ['N', 'E', 'S', 'W'];

/** Where a child-local wall edge ends up after a clockwise rotation */
export function rotateEdge(edge: Direction, rotation: Rotation): Direction {
  const i = EDGE_ORDER.indexOf(edge);
  return i < 0 ? edge : EDGE_ORDER[(i + rotation / 90) % 4];
}

/**
 * Refit a child scope's content into new dimensions (it inherits its slot's geometry).
 * Positions and spans scale per axis; sticker/actor sizes stay true to scale.
 */
export function refitScopeContent(scope: ScopeNode, w: number, d: number): ScopeNode {
  const sx = w / (scope.w || w);
  const sy = d / (scope.d || d);
  const X = (v: number) => +(v * sx).toFixed(3);
  const Y = (v: number) => +(v * sy).toFixed(3);
  const out: ScopeNode = structuredClone(scope);
  out.w = w;
  out.d = d;
  out.frames = (out.frames || []).map((f) => ({
    ...f,
    x: X(f.x),
    y: Y(f.y),
    w: X(f.w),
    d: Y(f.d),
    portals: f.portals?.map((p) => ({ ...p, offset: +(p.offset * (p.edge === 'N' || p.edge === 'S' ? sx : sy)).toFixed(3) })),
  }));
  out.stickers = (out.stickers || []).map((s) => ({ ...s, x: X(s.x), y: Y(s.y) }));
  out.actors = (out.actors || []).map((a) => ({ ...a, x: X(a.x), y: Y(a.y) }));
  out.lights = (out.lights || []).map((l) => ({ ...l, x: X(l.x), y: Y(l.y) }));
  out.routes = (out.routes || []).map((r) => ({
    ...r,
    points: r.points.map(([px, py]) => [X(px), Y(py)] as [number, number]),
  }));
  out.zones = (out.zones || []).map((z) => ({
    ...z,
    x: X(z.x),
    y: Y(z.y),
    ...(z.w !== undefined ? { w: X(z.w) } : {}),
    ...(z.d !== undefined ? { d: Y(z.d) } : {}),
    ...(z.polygon ? { polygon: z.polygon.map(([px, py]) => [X(px), Y(py)] as [number, number]) } : {}),
  }));
  out.regions = (out.regions || []).map((r) => ({ ...r, x: X(r.x), y: Y(r.y) }));
  return out;
}
