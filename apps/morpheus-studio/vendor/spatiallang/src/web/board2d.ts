import { applyTransform, IDENTITY, resolvePlacement, type ComposedScope, type PlanTransform } from '../core/nesting.js';
import { MATERIAL_REGISTRY } from '../core/registry.js';
import { getStickerDimensions, type Frame, type ScopeNode } from '../core/schema.js';
import { floorOpenings, footprint, type Scopes, placeName, type ViewState } from './world.js';
import { biomeAt, biomeColor, borderPoint, fillColor, routeStyle, zoneStyle } from './surfaces.js';

/** Board palette, kept in step with the CSS tokens in styles.css */
const INK = {
  table: '#c3c7cb',
  paper: '#eceeef',
  grid: '#dde0e2',
  wall: '#33373b',
  glazing: '#7d8891',
  paving: '#d2ccc2',
  furniture: '#aeb3b8',
  furnitureEdge: '#666c72',
  label: '#2e3134',
  slab: '#dfe1e3',
  opening: '#9aa0a6',
  rail: '#6d767e',
  focus: '#2f6e9e',
};

/** Material colors read calmer on the board when mixed toward the paper grey */
function soften(hex: string, amount: number): string {
  const n = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
  const [r, g, b] = n(hex.length === 7 ? hex : '#c9c3b8');
  const [R, G, B] = n('#dcdee0');
  const mix = (x: number, y: number) => Math.round(x + (y - x) * amount);
  return `rgb(${mix(r, R)}, ${mix(g, G)}, ${mix(b, B)})`;
}

export interface BoardScene {
  scopes: Scopes;
  active: ScopeNode;
  /** Slots of the active scope whose bound child draws itself instead */
  activeFilled: Set<string>;
  /** Descendants on the focused level */
  slices: ComposedScope[];
  /** True when another level is focused, so the active scope's own ground is faded */
  raisedLevel: boolean;
  hoverId?: string;
}

export function boardTransform(view: ViewState, width: number, height: number) {
  const scale = width / view.span;
  return {
    scale,
    toPx: (x: number, y: number): [number, number] => [width / 2 + (x - view.cx) * scale, height / 2 + (y - view.cy) * scale],
    toWorld: (px: number, py: number) => ({ x: view.cx + (px - width / 2) / scale, y: view.cy + (py - height / 2) / scale }),
  };
}

export function drawBoard(ctx: CanvasRenderingContext2D, width: number, height: number, view: ViewState, scene: BoardScene) {
  const { scale, toPx } = boardTransform(view, width, height);
  const { active } = scene;

  ctx.fillStyle = INK.table;
  ctx.fillRect(0, 0, width, height);

  // The active scope is the sheet of paper on the table
  const [ax, ay] = toPx(0, 0);
  ctx.save();
  ctx.shadowColor = 'rgba(40, 44, 48, 0.28)';
  ctx.shadowBlur = 14;
  ctx.shadowOffsetY = 3;
  ctx.fillStyle = INK.paper;
  ctx.fillRect(ax, ay, active.w * scale, active.d * scale);
  ctx.restore();
  if (hasGround(active)) drawGround(ctx, active, IDENTITY, scale, toPx);

  const step = [1, 2, 5, 10, 20, 50, 100].find((s) => s * scale >= 14) ?? 200;
  ctx.strokeStyle = hasGround(active) ? 'rgba(255, 255, 255, 0.16)' : INK.grid;
  ctx.lineWidth = 1;
  ctx.beginPath();
  for (let x = 0; x <= active.w + 1e-6; x += step) {
    const [px] = toPx(x, 0);
    ctx.moveTo(Math.round(px) + 0.5, ay);
    ctx.lineTo(Math.round(px) + 0.5, ay + active.d * scale);
  }
  for (let y = 0; y <= active.d + 1e-6; y += step) {
    const [, py] = toPx(0, y);
    ctx.moveTo(ax, Math.round(py) + 0.5);
    ctx.lineTo(ax + active.w * scale, Math.round(py) + 0.5);
  }
  ctx.stroke();

  ctx.globalAlpha = scene.raisedLevel ? 0.35 : 1;
  drawScope(ctx, active, IDENTITY, scene.activeFilled, scale, toPx);
  ctx.globalAlpha = 1;

  for (const c of scene.slices) drawScope(ctx, c.scope, c.transform, c.filledSlots, scale, toPx);

  // Names of the places one step in (rooms count through the floor that holds them; the level
  // stack already names the floors), where there is room to read them
  const parentId = (id: string) => resolvePlacement(scene.scopes, id)?.parentId;
  const oneStepIn = (c: ComposedScope) => {
    if (c.scope.tag === 'Floor') return false;
    const p = parentId(c.scope.id);
    return p === active.id || (!!p && scene.scopes[p]?.tag === 'Floor' && parentId(p) === active.id);
  };
  ctx.font = '500 12px "Barlow", system-ui, sans-serif';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  for (const c of scene.slices) {
    if (!oneStepIn(c)) continue;
    const f = footprint(c);
    const [x0, y0] = toPx(f.x0, f.y0);
    const [x1, y1] = toPx(f.x1, f.y1);
    const name = placeName(scene.scopes, c.scope.id);
    if (x1 - x0 < ctx.measureText(name).width + 12 || y1 - y0 < 20) continue;
    const cx = (x0 + x1) / 2;
    const cy = (y0 + y1) / 2;
    ctx.lineWidth = 4;
    ctx.strokeStyle = 'rgba(236, 238, 239, 0.9)';
    ctx.strokeText(name, cx, cy);
    ctx.fillStyle = INK.label;
    ctx.fillText(name, cx, cy);
  }

  const hover = scene.slices.find((c) => c.scope.id === scene.hoverId);
  if (hover) {
    const f = footprint(hover);
    const [x0, y0] = toPx(f.x0, f.y0);
    const [x1, y1] = toPx(f.x1, f.y1);
    ctx.strokeStyle = INK.focus;
    ctx.lineWidth = 2;
    ctx.strokeRect(x0 + 1, y0 + 1, x1 - x0 - 2, y1 - y0 - 2);
  }
}

function drawScope(
  ctx: CanvasRenderingContext2D,
  scope: ScopeNode,
  t: PlanTransform,
  filled: Set<string>,
  scale: number,
  toPx: (x: number, y: number) => [number, number]
) {
  const P = (x: number, y: number) => {
    const [wx, wy] = applyTransform(t, x, y);
    return toPx(wx, wy);
  };

  const quad = (x: number, y: number, w: number, d: number) => {
    const pts = [P(x, y), P(x + w, y), P(x + w, y + d), P(x, y + d)];
    ctx.moveTo(...pts[0]);
    pts.slice(1).forEach((pt) => ctx.lineTo(...pt));
    ctx.closePath();
  };

  // A floor is a solid slab; stairwells and voids are cut out so the level below shows as a well
  if (scope.tag === 'Floor') {
    const openings = floorOpenings(scope);
    ctx.fillStyle = INK.slab;
    ctx.beginPath();
    quad(0, 0, scope.w, scope.d);
    openings.forEach((o) => quad(o.x, o.y, o.w, o.d));
    ctx.fill('evenodd');
    for (const o of openings) {
      ctx.fillStyle = INK.opening;
      ctx.beginPath();
      quad(o.x, o.y, o.w, o.d);
      ctx.fill();
      ctx.strokeStyle = INK.rail;
      ctx.lineWidth = 1.5;
      ctx.stroke();
    }
  }

  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  drawMacro(ctx, scope, P, scale);

  for (const rt of scope.routes || []) {
    const style = routeStyle(rt.kind, (rt as any).fill);
    const w = Math.max(style.minWidth, rt.width * scale);
    const line = () => {
      ctx.beginPath();
      rt.points.forEach(([x, y], i) => (i ? ctx.lineTo(...P(x, y)) : ctx.moveTo(...P(x, y))));
    };
    ctx.strokeStyle = style.edge;
    ctx.lineWidth = w + Math.max(1, w * 0.18);
    line();
    ctx.stroke();
    ctx.strokeStyle = style.color;
    ctx.lineWidth = w;
    line();
    ctx.stroke();
  }

  const frames = (scope.frames || []).filter((f) => !filled.has(f.id) && !f.isLanding && f.fill !== 'ceiling_cutout_void');
  for (const f of frames) {
    const water = f.fill.includes('water');
    ctx.fillStyle = soften(f.color || MATERIAL_REGISTRY[f.fill]?.color || '#c9c3b8', water ? 0.1 : 0.5);
    ctx.beginPath();
    [P(f.x, f.y), P(f.x + f.w, f.y), P(f.x + f.w, f.y + f.d), P(f.x, f.y + f.d)].forEach(([x, y], i) =>
      i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)
    );
    ctx.closePath();
    ctx.fill();
    if (f.isVerticalConnector) {
      ctx.strokeStyle = INK.glazing;
      ctx.lineWidth = 1;
      const n = Math.max(3, Math.round(f.d * 2));
      for (let i = 1; i < n; i++) {
        ctx.beginPath();
        ctx.moveTo(...P(f.x, f.y + (f.d / n) * i));
        ctx.lineTo(...P(f.x + f.w, f.y + (f.d / n) * i));
        ctx.stroke();
      }
    }
  }

  if (scale >= 4) {
    for (const s of scope.stickers || []) {
      const { w, d } = getStickerDimensions(s);
      const turned = s.facing === 'E' || s.facing === 'W';
      const sw = turned ? d : w;
      const sd = turned ? w : d;
      ctx.fillStyle = INK.furniture;
      ctx.strokeStyle = INK.furnitureEdge;
      ctx.lineWidth = 1;
      ctx.beginPath();
      [P(s.x - sw / 2, s.y - sd / 2), P(s.x + sw / 2, s.y - sd / 2), P(s.x + sw / 2, s.y + sd / 2), P(s.x - sw / 2, s.y + sd / 2)].forEach(
        ([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y))
      );
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    }
  }

  for (const f of frames) if (f.stroke !== 'none' && !f.isVerticalConnector) drawWalls(ctx, f, scale, P);
}

/** Walls as solid strokes with gaps for doors and a thin glazing line across windows */
function drawWalls(ctx: CanvasRenderingContext2D, f: Frame, scale: number, P: (x: number, y: number) => [number, number]) {
  const stroke = MATERIAL_REGISTRY[f.stroke] || MATERIAL_REGISTRY.wall_drywall;
  const thick = Math.max(1.5, Math.max(0.12, stroke.defaultThickness || 0.14) * scale);
  const sides: Array<{ edge: 'N' | 'S' | 'W' | 'E'; len: number; at: (u: number) => [number, number] }> = [
    { edge: 'N', len: f.w, at: (u) => P(f.x + u, f.y) },
    { edge: 'S', len: f.w, at: (u) => P(f.x + u, f.y + f.d) },
    { edge: 'W', len: f.d, at: (u) => P(f.x, f.y + u) },
    { edge: 'E', len: f.d, at: (u) => P(f.x + f.w, f.y + u) },
  ];
  ctx.lineCap = 'square';
  for (const side of sides) {
    const openings = (f.portals || [])
      .filter((p) => p.edge === side.edge)
      .map((p) => ({ a: Math.max(0, p.offset - (p.width || 1) / 2), b: Math.min(side.len, p.offset + (p.width || 1) / 2), window: /WINDOW/.test(p.type) }))
      .sort((p, q) => p.a - q.a);
    let cursor = 0;
    const solid = (a: number, b: number) => {
      if (b - a <= 0.01) return;
      ctx.strokeStyle = INK.wall;
      ctx.lineWidth = thick;
      ctx.beginPath();
      ctx.moveTo(...side.at(a));
      ctx.lineTo(...side.at(b));
      ctx.stroke();
    };
    for (const o of openings) {
      solid(cursor, o.a);
      if (o.window) {
        ctx.strokeStyle = INK.glazing;
        ctx.lineWidth = Math.max(1, thick / 3);
        ctx.beginPath();
        ctx.moveTo(...side.at(o.a));
        ctx.lineTo(...side.at(o.b));
        ctx.stroke();
      }
      cursor = Math.max(cursor, o.b);
    }
    solid(cursor, side.len);
  }
}

const hasGround = (scope: ScopeNode) => scope.tag === 'World' || (scope.regions?.length ?? 0) > 0;

/** Biome territories as a soft raster: each region claims the ground nearest to it (minus its radius) */
function drawGround(
  ctx: CanvasRenderingContext2D,
  scope: ScopeNode,
  t: PlanTransform,
  scale: number,
  toPx: (x: number, y: number) => [number, number]
) {
  const regions = scope.regions || [];
  const cells = Math.max(8, Math.min(120, Math.round((scope.w * scale) / 6)));
  const cw = scope.w / cells;
  const rows = Math.max(1, Math.round(scope.d / cw));
  const cd = scope.d / rows;
  const off = document.createElement('canvas');
  off.width = cells;
  off.height = rows;
  const octx = off.getContext('2d')!;
  for (let j = 0; j < rows; j++) {
    for (let i = 0; i < cells; i++) {
      octx.fillStyle = biomeColor(biomeAt(scope, regions, (i + 0.5) * cw, (j + 0.5) * cd));
      octx.fillRect(i, j, 1, 1);
    }
  }
  const [x0, y0] = toPx(...(applyTransform(t, 0, 0) as [number, number]));
  const [x1, y1] = toPx(...(applyTransform(t, scope.w, scope.d) as [number, number]));
  ctx.save();
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(off, Math.min(x0, x1), Math.min(y0, y1), Math.abs(x1 - x0), Math.abs(y1 - y0));
  ctx.restore();
}

/** Painted areas (rivers, ocean, plazas), zones (PCG ranges) and the edges between regions */
function drawMacro(ctx: CanvasRenderingContext2D, scope: ScopeNode, P: (x: number, y: number) => [number, number], scale: number) {
  const poly = (pts: Array<[number, number]>) => {
    ctx.beginPath();
    pts.forEach(([x, y], i) => (i ? ctx.lineTo(...P(x, y)) : ctx.moveTo(...P(x, y))));
    ctx.closePath();
  };

  for (const b of scope.brushRegions || []) {
    if ((b.polygon?.length ?? 0) < 3) continue;
    const water = /water|ocean|river|sea|lake/i.test(b.fill);
    poly(b.polygon);
    ctx.fillStyle = fillColor(b.fill);
    ctx.fill();
    if (water) {
      ctx.strokeStyle = 'rgba(255, 255, 255, 0.45)';
      ctx.lineWidth = 1.5;
      ctx.stroke();
    }
  }

  ctx.font = '500 11px "Barlow", system-ui, sans-serif';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  for (const z of scope.zones || []) {
    const style = zoneStyle(z);
    if (z.shape === 'circle') {
      const [cx, cy] = P(z.x, z.y);
      ctx.beginPath();
      ctx.arc(cx, cy, (z.r ?? 8) * scale, 0, Math.PI * 2);
    } else if (z.shape === 'polygon' && z.polygon?.length) {
      poly(z.polygon);
    } else {
      poly([
        [z.x, z.y],
        [z.x + (z.w ?? 8), z.y],
        [z.x + (z.w ?? 8), z.y + (z.d ?? 6)],
        [z.x, z.y + (z.d ?? 6)],
      ]);
    }
    ctx.save();
    ctx.globalAlpha *= 0.55;
    ctx.fillStyle = style.fill;
    ctx.fill();
    ctx.restore();
    ctx.setLineDash([5, 4]);
    ctx.strokeStyle = style.line;
    ctx.lineWidth = 1.2;
    ctx.stroke();
    ctx.setLineDash([]);
    const [lx, ly] = P(z.shape === 'circle' ? z.x : z.x + (z.w ?? 8) / 2, z.shape === 'circle' ? z.y : z.y + (z.d ?? 6) / 2);
    const label = String(z.zoneType).replace(/^(BIOME|ZONE)_/, '').replace(/_/g, ' ').toLowerCase();
    if ((z.w ?? (z.r ?? 8) * 2) * scale > ctx.measureText(label).width + 10) {
      ctx.fillStyle = style.line;
      ctx.fillText(label.charAt(0).toUpperCase() + label.slice(1), lx, ly);
    }
  }

  // World edges where two regions meet: mountain ridge (inaccessible), ridge with a pass
  // (chokepoint), or a crossing mark (accessible)
  const regions = scope.regions || [];
  for (const e of scope.worldEdges || []) {
    const a = regions.find((r) => r.id === e.from);
    const b = regions.find((r) => r.id === e.to);
    if (!a || !b) continue;
    const [bx, by] = borderPoint(a, b);
    const len = Math.hypot(b.x - a.x, b.y - a.y) || 1;
    const [nx, ny] = [-(b.y - a.y) / len, (b.x - a.x) / len];
    const half = Math.min(a.r ?? 15, b.r ?? 15) * 0.8;
    ctx.lineWidth = 2;
    if (e.access === 'INACCESSIBLE' || e.access === 'CHOKEPOINT') {
      const water = /water|river|ocean|sea|lake/i.test(`${e.barrier ?? ''}`);
      ctx.strokeStyle = water ? '#4f7795' : '#6e665e';
      const steps = 14;
      ctx.beginPath();
      for (let k = 0; k <= steps; k++) {
        const u = -half + (2 * half * k) / steps;
        if (e.access === 'CHOKEPOINT' && Math.abs(u) < half * 0.18) {
          ctx.stroke();
          ctx.beginPath();
          continue;
        }
        const zig = water ? 0 : (k % 2 ? 1 : -1) * Math.min(half * 0.08, 3);
        const [px, py] = P(bx + nx * u + ((b.x - a.x) / len) * zig, by + ny * u + ((b.y - a.y) / len) * zig);
        ctx.lineTo(px, py);
      }
      ctx.stroke();
    } else if (e.access === 'ACCESSIBLE') {
      ctx.strokeStyle = 'rgba(46, 49, 52, 0.55)';
      ctx.setLineDash([4, 4]);
      ctx.beginPath();
      ctx.moveTo(...P(bx - nx * half * 0.3, by - ny * half * 0.3));
      ctx.lineTo(...P(bx + nx * half * 0.3, by + ny * half * 0.3));
      ctx.stroke();
      ctx.setLineDash([]);
    }
  }
}
