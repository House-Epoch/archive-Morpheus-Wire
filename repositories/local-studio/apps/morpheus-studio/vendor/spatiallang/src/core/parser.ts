import { normalizeRotation } from './nesting.js';
import { parse } from '@babel/parser';
import { STICKER_REGISTRY, PREFAB_REGISTRY, type LayerId } from './registry.js';
import { isSeatingProp } from './navigation.js';
import type {
  ScopeNode,
  Region,
  WorldEdge,
  Zone,
  BrushRegion,
  Route,
  Frame,
  Portal,
  Sticker,
  UsePrefab,
  Actor,
  Pin,
  Timeline,
  AnimationTrack,
  PathingTrack,
  CameraTrack,
  LayerVariant,
} from './schema.js';
import { RoofSchema, getStickerSupports } from './schema.js';

export interface ParsedJSXElement {
  tag: string;
  props: Record<string, any>;
  children: ParsedJSXElement[];
}

function evaluateASTNode(node: any): any {
  if (!node) return undefined;
  switch (node.type) {
    case 'StringLiteral':
    case 'NumericLiteral':
    case 'BooleanLiteral':
      return node.value;
    case 'NullLiteral':
      return null;
    case 'Identifier':
      if (node.name === 'undefined') return undefined;
      return node.name;
    case 'UnaryExpression':
      if (node.operator === '-') return -Number(evaluateASTNode(node.argument));
      if (node.operator === '+') return +Number(evaluateASTNode(node.argument));
      if (node.operator === '!') return !evaluateASTNode(node.argument);
      return undefined;
    case 'ArrayExpression':
      return node.elements.map((el: any) => evaluateASTNode(el));
    case 'ObjectExpression': {
      const obj: Record<string, any> = {};
      for (const prop of node.properties || []) {
        if (prop.type === 'ObjectProperty') {
          const key =
            prop.key.type === 'Identifier'
              ? prop.key.name
              : prop.key.type === 'StringLiteral'
              ? prop.key.value
              : String(evaluateASTNode(prop.key));
          obj[key] = evaluateASTNode(prop.value);
        }
      }
      return obj;
    }
    case 'JSXExpressionContainer':
      if (node.expression.type === 'JSXEmptyExpression') return undefined;
      return evaluateASTNode(node.expression);
    default:
      return undefined;
  }
}

function convertJSXElement(jsxEl: any): ParsedJSXElement | null {
  if (!jsxEl || jsxEl.type !== 'JSXElement') return null;
  const opening = jsxEl.openingElement;
  const tag = opening.name.type === 'JSXIdentifier' ? opening.name.name : 'Unknown';
  const props: Record<string, any> = {};

  for (const attr of opening.attributes || []) {
    if (attr.type === 'JSXAttribute' && attr.name?.type === 'JSXIdentifier') {
      const name = attr.name.name;
      if (attr.value === null || attr.value === undefined) {
        props[name] = true;
      } else {
        props[name] = evaluateASTNode(attr.value);
      }
    }
  }

  const children: ParsedJSXElement[] = [];
  for (const child of jsxEl.children || []) {
    if (child.type === 'JSXElement') {
      const converted = convertJSXElement(child);
      if (converted) children.push(converted);
    }
  }

  return { tag, props, children };
}

/**
 * Parses a JSX snippet (single root or multiple sibling tags) using @babel/parser
 */
export function parseJSXSnippet(jsxString: string): ParsedJSXElement[] {
  const trimmed = jsxString.trim();
  if (!trimmed) return [];

  let ast: any;
  try {
    ast = parse(`(<>\n${trimmed}\n</>)`, {
      sourceType: 'module',
      plugins: ['jsx'],
    });
  } catch (err: any) {
    throw new Error(`Spatial JSX Parse Error: ${err?.message || String(err)}`);
  }

  const stmt = ast.program?.body?.[0];
  if (!stmt || stmt.type !== 'ExpressionStatement') return [];
  const expr = stmt.expression;

  if (expr.type === 'JSXFragment') {
    const out: ParsedJSXElement[] = [];
    for (const ch of expr.children || []) {
      if (ch.type === 'JSXElement') {
        const parsed = convertJSXElement(ch);
        if (parsed) out.push(parsed);
      }
    }
    return out;
  } else if (expr.type === 'JSXElement') {
    const parsed = convertJSXElement(expr);
    return parsed ? [parsed] : [];
  }
  return [];
}

function mergeById<T extends { id?: string }>(existing: T[], incoming: T, matchFn?: (a: T, b: T) => boolean): T[] {
  const idx = existing.findIndex((item) =>
    matchFn ? matchFn(item, incoming) : item.id && incoming.id && item.id === incoming.id
  );
  if (idx >= 0) {
    const next = [...existing];
    next[idx] = { ...next[idx], ...incoming };
    return next;
  }
  return [...existing, incoming];
}

function elementToPortal(el: ParsedJSXElement): Portal {
  const p = el.props;
  const rawEdge = String(p.edge || p.wall || 'S').toUpperCase();
  const edge: 'N' | 'S' | 'E' | 'W' =
    rawEdge.startsWith('N') ? 'N' : rawEdge.startsWith('E') ? 'E' : rawEdge.startsWith('W') ? 'W' : 'S';
  return {
    id: p.id || p.stitchId || `portal_${Math.random().toString(36).slice(2, 6)}`,
    stitchId: p.stitchId || p.id,
    edge,
    offset: Number(p.offset ?? 1.0),
    width: Number(p.width ?? 1.0),
    type: p.type || 'DOOR_HINGED',
    connectsTo: p.connectsTo || p.stitchTo || p.leadsTo,
    stitchTo: p.stitchTo || p.connectsTo || p.leadsTo,
    elevationZ: p.elevationZ !== undefined ? Number(p.elevationZ) : undefined,
    heightZ: p.heightZ !== undefined ? Number(p.heightZ) : undefined,
    state: p.state,
    label: p.label,
    descriptor: p.descriptor,
    calloutId: p.calloutId,
  };
}

function rotateLocalOffset(dx: number, dy: number, facing: 'N' | 'S' | 'E' | 'W' = 'S'): [number, number] {
  switch (facing) {
    case 'N':
      return [-dx, -dy];
    case 'E':
      return [dy, -dx];
    case 'W':
      return [-dy, dx];
    case 'S':
    default:
      return [dx, dy];
  }
}

/**
 * Generates perimeter or linear repeated stickers around a parent Sticker (§4.5)
 */
function generateChildrenRepeatStickers(parent: Sticker): Sticker[] {
  const spec = parent.childrenRepeat;
  if (!spec || !spec.type) return [];
  const def = STICKER_REGISTRY[spec.type] || STICKER_REGISTRY.CUSTOM;
  const parentDef = STICKER_REGISTRY[parent.type] || STICKER_REGISTRY.CUSTOM;
  const pw = parent.w ?? parentDef.w;
  const pd = parent.d ?? parentDef.d;
  const count = Math.max(1, Math.min(24, Number(spec.count ?? 4)));
  const out: Sticker[] = [];

  if (spec.pattern === 'perimeter') {
    const rx = pw / 2 + def.w / 2 + 0.12;
    const ry = pd / 2 + def.d / 2 + 0.12;
    for (let i = 0; i < count; i++) {
      const angle = (i / count) * Math.PI * 2;
      const cx = +(parent.x + Math.cos(angle) * rx).toFixed(2);
      const cy = +(parent.y + Math.sin(angle) * ry).toFixed(2);
      let facing: 'N' | 'S' | 'E' | 'W' = 'S';
      if (Math.abs(Math.cos(angle)) > Math.abs(Math.sin(angle))) {
        facing = Math.cos(angle) > 0 ? 'W' : 'E';
      } else {
        facing = Math.sin(angle) > 0 ? 'N' : 'S';
      }
      out.push({
        id: `${parent.id}_rep_${i + 1}`,
        type: spec.type,
        x: cx,
        y: cy,
        w: def.w,
        d: def.d,
        h: def.h,
        facing,
        layer: 'L4',
        tuckedUnder: parent.id,
      });
    }
  } else {
    const spacing = spec.spacing ?? 1.0;
    for (let i = 0; i < count; i++) {
      out.push({
        id: `${parent.id}_rep_${i + 1}`,
        type: spec.type,
        x: +(parent.x + (i - (count - 1) / 2) * spacing).toFixed(2),
        y: +(parent.y + pd / 2 + def.d / 2 + 0.15).toFixed(2),
        w: def.w,
        d: def.d,
        h: def.h,
        facing: 'N',
        layer: 'L4',
      });
    }
  }
  return out;
}

/**
 * Generates repeated stickers along a Route spline (§4.5)
 */
function generateRouteRepeatStickers(route: Route): Sticker[] {
  const spec = route.repeatStickers;
  if (!spec || !spec.type || !route.points || route.points.length < 2) return [];
  const def = STICKER_REGISTRY[spec.type] || STICKER_REGISTRY.CUSTOM;
  const spacing = Math.max(2.0, Number(spec.spacing ?? 12.0));
  const offsetDist = route.width / 2 + Number(spec.offset ?? 0.8);
  const out: Sticker[] = [];
  let idx = 1;

  for (let i = 0; i < route.points.length - 1; i++) {
    const [x1, y1] = route.points[i];
    const [x2, y2] = route.points[i + 1];
    const dx = x2 - x1;
    const dy = y2 - y1;
    const segLen = Math.hypot(dx, dy);
    if (segLen < 0.5) continue;
    const nx = -dy / segLen;
    const ny = dx / segLen;

    for (let dist = spacing / 2; dist <= segLen; dist += spacing) {
      const t = dist / segLen;
      const bx = x1 + dx * t;
      const by = y1 + dy * t;
      if (spec.side === 'left' || spec.side === 'both') {
        out.push({
          id: `${route.id}_rep_L${idx}`,
          type: spec.type,
          x: +(bx + nx * offsetDist).toFixed(2),
          y: +(by + ny * offsetDist).toFixed(2),
          w: def.w,
          d: def.d,
          h: def.h,
          facing: 'S',
          layer: 'L4',
        });
      }
      if (spec.side === 'right' || spec.side === 'both') {
        out.push({
          id: `${route.id}_rep_R${idx}`,
          type: spec.type,
          x: +(bx - nx * offsetDist).toFixed(2),
          y: +(by - ny * offsetDist).toFixed(2),
          w: def.w,
          d: def.d,
          h: def.h,
          facing: 'N',
          layer: 'L4',
        });
      }
      if (spec.side === 'center') {
        out.push({
          id: `${route.id}_rep_C${idx}`,
          type: spec.type,
          x: +bx.toFixed(2),
          y: +by.toFixed(2),
          w: def.w,
          d: def.d,
          h: def.h,
          facing: 'S',
          layer: 'L4',
        });
      }
      idx++;
    }
  }
  return out;
}

/**
 * Applies parsed JSX elements into an existing ScopeNode (merge or replace mode)
 */
export function applyParsedElementsToScope(
  scope: ScopeNode,
  elements: ParsedJSXElement[],
  mode: 'merge' | 'replace' = 'merge'
): ScopeNode {
  let updated: ScopeNode =
    mode === 'replace'
      ? {
          ...scope,
          regions: [],
          worldEdges: [],
          zones: [],
          brushRegions: [],
          routes: [],
          frames: [],
          stickers: [],
          prefabs: [],
          actors: [],
          lights: [],
          timelines: [],
        }
      : {
          ...scope,
          regions: [...(scope.regions || [])],
          worldEdges: [...(scope.worldEdges || [])],
          zones: [...(scope.zones || [])],
          brushRegions: [...(scope.brushRegions || [])],
          routes: [...(scope.routes || [])],
          frames: [...(scope.frames || [])],
          stickers: [...(scope.stickers || [])],
          prefabs: [...(scope.prefabs || [])],
          actors: [...(scope.actors || [])],
          lights: [...(scope.lights || [])],
          timelines: [...(scope.timelines || [])],
          variants: scope.variants ? { ...scope.variants } : undefined,
        };

  const processElement = (el: ParsedJSXElement, parentFrame?: Frame, parentSticker?: Sticker) => {
    const p = el.props;

    const scopeTailId = (scope.id || '').split('/').filter(Boolean).pop() || '';
    const isExplicitRootTag =
      el.tag === 'Scope' ||
      el.tag === 'World' ||
      el.tag === 'Floor' ||
      el.tag === 'Batch' ||
      el.tag === 'Place' ||
      el.tag === 'Lot' ||
      el.tag === 'Interior' ||
      el.tag === 'Site' ||
      el.tag === 'District' ||
      el.tag === 'Neighborhood' ||
      el.tag === 'City';

    const isRootWrapperBuildingOrRoom =
      !parentFrame &&
      !parentSticker &&
      (el.tag === 'Building' || el.tag === 'Room' || el.tag === 'Frame') &&
      (p.id === scope.id ||
        (p.id && String(p.id) === scopeTailId) ||
        (scope.id !== '/world' &&
          p.x === undefined &&
          p.y === undefined &&
          p.pos === undefined &&
          (el.children.length > 0 || p.w !== undefined || p.d !== undefined || p.title !== undefined || p.name !== undefined)));

    // Root container tags (<Scope>, <World>, <Floor>, <Batch>, or root <Building>/<Place>)
    if (!parentFrame && !parentSticker && (isExplicitRootTag || isRootWrapperBuildingOrRoom)) {
      if (el.tag !== 'Batch') {
        // Keep the target scope's canonical ID so a root element never hijacks or corrupts another scope path
        updated.id = scope.id;
        if (p.title || p.name || p.label) updated.title = String(p.title || p.name || p.label);
        if (p.w !== undefined) updated.w = Number(p.w);
        if (p.d !== undefined) updated.d = Number(p.d);
        if (p.heightZ !== undefined) updated.heightZ = Number(p.heightZ);
        if (p.unit) updated.unit = String(p.unit);
        if (p.baseBiome) updated.baseBiome = String(p.baseBiome);
        if (p.autoResolveBorders !== undefined) updated.autoResolveBorders = Boolean(p.autoResolveBorders);
        if (p.fill) updated.fill = String(p.fill);
        if (p.stroke) updated.stroke = String(p.stroke);
        if (p.roof !== undefined) (updated as any).roof = p.roof ? RoofSchema.parse(p.roof) : undefined;
        if (p.level !== undefined && typeof p.level === 'number') updated.level = Number(p.level);
        if (p.elevationZ !== undefined) updated.elevationZ = Number(p.elevationZ);
        if (p.detached !== undefined) updated.detached = Boolean(p.detached);
        if (p.parent) updated.parent = String(p.parent);
        if (p.scale) updated.scale = p.scale;
        if (p.bindVehicle) updated.bindVehicle = String(p.bindVehicle);

        const floorMatch = /^(.+)\/f(-?\d+)$/i.exec(scope.id);
        if (el.tag === 'Floor' || floorMatch) {
          updated.tag = 'Floor';
          if (updated.level === undefined && floorMatch) {
            updated.level = Number(floorMatch[2]);
          }
          if (!updated.parent && floorMatch) {
            updated.parent = floorMatch[1];
          }
        } else if (el.tag === 'World' || scope.id === '/world') {
          updated.tag = 'World';
        } else if (el.tag === 'Building') {
          updated.tag = 'Building';
        } else if (!updated.tag || updated.tag === 'Scope') {
          updated.tag = isExplicitRootTag && (el.tag === 'Scope' || el.tag === 'World' || el.tag === 'Floor') ? el.tag : updated.tag || 'Scope';
        }
      }
      for (const ch of el.children) {
        processElement(ch);
      }
      return;
    }

    switch (el.tag) {
      // <Roof target="frameId" type="hip_gable" pitch={28} /> roofs an existing frame without
      // restating its geometry; nested inside a <Frame> it roofs that frame
      case 'Roof': {
        const targets = parentFrame
          ? [parentFrame.id]
          : String(p.target ?? p.frame ?? '')
              .split(',')
              .map((t) => t.trim())
              .filter(Boolean);
        const { id: _id, target: _t, frame: _f, ...spec } = p;
        for (const t of targets) {
          const idx = updated.frames.findIndex((f) => f.id === t);
          if (idx >= 0) updated.frames[idx] = { ...updated.frames[idx], roof: spec.type === 'none' ? undefined : RoofSchema.parse(spec) };
        }
        return;
      }
      case 'Environment': {
        const prevEnv = updated.environment;
        updated.environment = {
          sky: p.sky ?? prevEnv?.sky ?? 'SUNSET_CLEAR',
          ...(p.horizon !== undefined ? { horizon: String(p.horizon) } : prevEnv?.horizon !== undefined ? { horizon: prevEnv.horizon } : {}),
          fogDensity: Number(p.fogDensity ?? prevEnv?.fogDensity ?? 0.015),
          wind: p.wind !== undefined ? p.wind : prevEnv?.wind ?? { dir: 'NW', speed: 3.5 },
          timeOfDay: Number(p.timeOfDay ?? prevEnv?.timeOfDay ?? 16.5),
        };
        break;
      }

      case 'Region': {
        const posArr = Array.isArray(p.pos) ? p.pos : undefined;
        const sizeArr = Array.isArray(p.size) ? p.size : undefined;
        const reg: Region = {
          id: p.id || `region_${updated.regions.length + 1}`,
          x: Number(p.x ?? posArr?.[0] ?? 0),
          y: Number(p.y ?? posArr?.[1] ?? 0),
          r: Number(p.r ?? p.radius ?? (sizeArr ? Math.max(sizeArr[0], sizeArr[1]) / 2 : 15)),
          biome: p.biome || p.material || 'TEMPERATE_GRASSLAND',
          color: p.color,
          label: p.label,
        };
        updated.regions = mergeById(updated.regions, reg);
        break;
      }

      case 'WorldEdge': {
        const edge: WorldEdge = {
          id: p.id || `edge_${p.from || p.side}_${p.to || 'border'}`,
          from: String(p.from || p.side || 'north'),
          to: String(p.to || p.type || 'border'),
          access: p.access || (p.barrier ? 'INACCESSIBLE' : 'ACCESSIBLE'),
          barrier: p.barrier || p.type,
          corridor: p.corridor?.trim(),
          peakZ: p.peakZ ?? p.meta?.peakElevationZ,
          depthZ: p.depthZ ?? p.depth ?? p.meta?.canyonDepthZ,
          width: p.width ?? p.meta?.width,
          chokepointId: p.chokepointId ?? p.meta?.chokepointId,
          meta: p.meta,
        };
        updated.worldEdges = mergeById(
          updated.worldEdges,
          edge,
          (a, b) =>
            (a.from === b.from && a.to === b.to) ||
            (a.from === b.to && a.to === b.from) ||
            Boolean(a.id && a.id === b.id)
        );
        break;
      }

      case 'Zone': {
        const zone: Zone = {
          id: p.id || `zone_${updated.zones.length + 1}`,
          shape: p.shape || (p.r !== undefined ? 'circle' : p.polygon ? 'polygon' : 'box'),
          x: Number(p.x ?? 0),
          y: Number(p.y ?? 0),
          w: p.w !== undefined ? Number(p.w) : undefined,
          d: p.d !== undefined ? Number(p.d) : undefined,
          r: p.r !== undefined ? Number(p.r) : undefined,
          polygon: p.polygon,
          zoneType: p.zoneType || p.brush || 'URBAN_COMMERCIAL_CORE',
          brush: p.brush,
          density: p.density !== undefined ? Number(p.density) : undefined,
          seed: p.seed !== undefined ? Number(p.seed) : undefined,
          calloutId: p.calloutId,
          descriptor: p.descriptor || p.prompt,
          color: p.color,
          pcgDensity: p.pcgDensity ?? p.density ?? p.pcg?.density ?? 0.8,
          pcg: p.pcg,
          relations: p.relations,
          meta: p.meta,
        };
        updated.zones = mergeById(updated.zones, zone);
        break;
      }

      case 'BrushRegion': {
        const br: BrushRegion = {
          id: p.id || `brush_${(updated.brushRegions?.length || 0) + 1}`,
          polygon: Array.isArray(p.polygon) ? p.polygon : [[0, 0], [4, 0], [4, 4], [0, 4]],
          fill: p.fill || p.brush || 'stone_flagstone',
          stroke: p.stroke || 'none',
          elevationZ: Number(p.elevationZ ?? p.meta?.elevationZ ?? 0.02),
          brush: p.brush,
          density: p.density !== undefined ? Number(p.density) : undefined,
          seed: p.seed !== undefined ? Number(p.seed) : undefined,
          calloutId: p.calloutId,
          descriptor: p.descriptor || p.prompt,
          label: p.label,
          meta: p.meta,
        };
        updated.brushRegions = mergeById(updated.brushRegions || [], br);
        break;
      }

      case 'Route':
      case 'Spline': {
        const route: Route = {
          id: p.id || `route_${updated.routes.length + 1}`,
          kind: p.kind || p.type || p.fill || 'ASPHALT_STREET',
          points: Array.isArray(p.points) ? p.points : [[0, 0], [10, 0]],
          curve: p.curve || 'linear',
          width: Number(p.width ?? 3.0),
          fill: p.fill,
          stroke: p.stroke,
          color: p.color,
          sidewalks: p.sidewalks,
          repeatStickers: p.repeatStickers,
          meta: p.meta,
        };
        updated.routes = mergeById(updated.routes, route);
        if (route.repeatStickers) {
          for (const repSt of generateRouteRepeatStickers(route)) {
            updated.stickers = mergeById(updated.stickers, repSt);
          }
        }
        break;
      }

      case 'Building':
      case 'Frame':
      case 'Room': {
        const childPortals: Portal[] = Array.isArray(p.portals)
          ? p.portals.map((pt: any, i: number) => ({
              id: pt.id || pt.stitchId || `${p.id}_portal_${i + 1}`,
              stitchId: pt.stitchId || pt.id,
              edge: pt.edge || 'S',
              offset: Number(pt.offset ?? 1.0),
              width: Number(pt.width ?? 1.0),
              type: pt.type || 'DOOR_HINGED',
              connectsTo: pt.connectsTo || pt.stitchTo,
              stitchTo: pt.stitchTo || pt.connectsTo,
              elevationZ: pt.elevationZ,
              state: pt.state,
            }))
          : Array.isArray(p.entryPortals)
          ? p.entryPortals.map((pt: any, i: number) => ({
              id: pt.id || pt.stitchId || `${p.id}_entry_${i + 1}`,
              stitchId: pt.stitchId || pt.id,
              edge: pt.edge || 'S',
              offset: Number(pt.offset ?? 1.0),
              width: Number(pt.width ?? 2.0),
              type: pt.type || 'DOOR_DOUBLE_GLASS',
              connectsTo: pt.connectsTo || pt.stitchTo,
              stitchTo: pt.stitchTo || pt.connectsTo,
              state: pt.state,
            }))
          : [];

        for (const ch of el.children) {
          if (ch.tag === 'Portal' || ch.tag === 'Door') {
            childPortals.push(elementToPortal(ch));
          }
        }

        const posArr = Array.isArray(p.pos) ? p.pos : undefined;
        const sizeArr = Array.isArray(p.size) ? p.size : undefined;
        const scale3dArr = Array.isArray(p.scale3d) ? p.scale3d : undefined;

        const baseX = (parentFrame ? parentFrame.x : 0) + Number(p.x ?? posArr?.[0] ?? 0);
        const baseY = (parentFrame ? parentFrame.y : 0) + Number(p.y ?? posArr?.[1] ?? 0);
        const frameW = Number(p.w ?? sizeArr?.[0] ?? scale3dArr?.[0] ?? 6);
        const frameD = Number(p.d ?? p.h ?? sizeArr?.[1] ?? scale3dArr?.[1] ?? 5);

        const frameId = p.id || `frame_${updated.frames.length + 1}`;
        const prevFrame = updated.frames.find((f) => f.id === frameId);

        const frame: Frame = {
          id: frameId,
          x: baseX,
          y: baseY,
          w: frameW,
          d: frameD,
          heightZ: Number(p.heightZ ?? p.wallHeight ?? scale3dArr?.[2] ?? p.strokeMeta?.heightZ ?? p.ceiling?.heightZ ?? 3.0),
          fill: p.fill || p.material || p.style || (el.tag === 'Building' ? 'concrete_pad' : 'hardwood_oak'),
          stroke: p.stroke || p.wallMaterial || (el.tag === 'Building' ? 'wall_brick_exterior' : 'wall_drywall'),
          strokeAlign: p.strokeAlign || (el.tag === 'Building' ? 'outer' : 'center'),
          color: p.color,
          strokeMeta: p.strokeMeta,
          portals: childPortals.length > 0 ? childPortals : prevFrame?.portals || [],
          ceiling: p.ceiling,
          roof: p.roof !== undefined ? (p.roof ? RoofSchema.parse(p.roof) : undefined) : prevFrame?.roof,
          enclosure: p.enclosure || 'indoor',
          foundation: p.foundation || 'flatten_terrace',
          childScope: (() => {
            const explicitLink = p.scopeLink || p.childScope || p.route;
            if (explicitLink) return String(explicitLink);
            if (el.tag !== 'Building') return undefined;
            const rawId = String(p.id || frameId);
            if (rawId === updated.id) return undefined;
            if (rawId.startsWith('/')) return rawId;
            return `${updated.id === '/world' ? '/world' : updated.id}/${rawId}`;
          })(),
          rotation: p.rotation !== undefined ? normalizeRotation(p.rotation) : prevFrame?.rotation,
          elevationZ: p.elevationZ !== undefined ? Number(p.elevationZ) : prevFrame?.elevationZ,
          scale: p.scale ?? prevFrame?.scale,
          bindVehicle: p.bindVehicle ?? prevFrame?.bindVehicle,
          calloutId: p.calloutId ?? prevFrame?.calloutId,
          descriptor: p.descriptor ?? p.prompt ?? prevFrame?.descriptor,
          label: p.label,
          locked: Boolean(p.locked),
          levels: Array.isArray(p.levels) ? p.levels : Array.isArray(p.floors) ? p.floors : undefined,
          triggers: p.triggers,
          audio: p.audio,
        };

        // Cross-Layer Seam Solver (Seam 1): If Frame moved, cascade delta to wall-bound L4 Stickers & docked L5 Actors
        if (prevFrame && (prevFrame.x !== frame.x || prevFrame.y !== frame.y)) {
          const dx = frame.x - prevFrame.x;
          const dy = frame.y - prevFrame.y;
          const shiftedStickerIds = new Set<string>();
          for (const st of updated.stickers) {
            const insidePrev =
              st.x >= prevFrame.x - 0.5 &&
              st.x <= prevFrame.x + prevFrame.w + 0.5 &&
              st.y >= prevFrame.y - 0.5 &&
              st.y <= prevFrame.y + prevFrame.d + 0.5;
            if (insidePrev && (st.attachedWall || st.snap?.edge)) {
              st.x = +(st.x + dx).toFixed(2);
              st.y = +(st.y + dy).toFixed(2);
              shiftedStickerIds.add(st.id);
            }
          }
          for (const act of updated.actors) {
            const dockTarget = act.dockedTo?.split('#')[0];
            if ((dockTarget && shiftedStickerIds.has(dockTarget)) || act.attachedWall) {
              act.x = +(act.x + dx).toFixed(2);
              act.y = +(act.y + dy).toFixed(2);
            }
          }
        }

        updated.frames = mergeById(updated.frames, frame);

        // Process nested children (Stickers, Frames, Actors, VerticalConnectors)
        for (const ch of el.children) {
          if (ch.tag !== 'Portal' && ch.tag !== 'Door') {
            processElement(ch, frame);
          }
        }
        break;
      }

      case 'Portal':
      case 'Door': {
        const portal = elementToPortal(el);
        if (parentFrame) {
          parentFrame.portals = mergeById(parentFrame.portals || [], portal);
        } else if (updated.frames.length > 0) {
          const targetFrame = updated.frames[0];
          targetFrame.portals = mergeById(targetFrame.portals || [], portal);
        }
        break;
      }

      case 'VerticalConnector':
      case 'VerticalLanding':
      case 'Stairwell': {
        const vc: Frame = {
          id: p.id || `stairs_${updated.frames.length + 1}`,
          x: (parentFrame ? parentFrame.x : 0) + Number(p.x ?? 2),
          y: (parentFrame ? parentFrame.y : 0) + Number(p.y ?? 2),
          w: Number(p.w ?? 2.0),
          d: Number(p.d ?? p.h ?? 4.0),
          heightZ: Number(p.heightZ ?? (el.tag === 'VerticalLanding' ? 1.1 : 3.2)),
          fill: el.tag === 'VerticalLanding' ? 'ceiling_cutout_void' : 'stair_treads',
          stroke: el.tag === 'VerticalLanding' ? 'railing_glass' : 'railing_steel',
          strokeAlign: 'center',
          color: '#0284c7',
          enclosure: 'indoor',
          foundation: 'flatten_terrace',
          isVerticalConnector: true,
          connectorType: p.type || 'STAIRS_STRAIGHT',
          fromLevel: Number(p.fromLevel ?? 1),
          toLevel: Number(p.toLevel ?? (Array.isArray(p.connectsTo) ? p.connectsTo[0] : 2)),
          entryEdge: p.entryEdge || 'S',
          exitEdge: p.exitEdge || p.arrivalEdge || 'N',
          arrivalEdge: p.arrivalEdge || p.exitEdge || 'N',
          railingEdges: Array.isArray(p.railingEdges) ? p.railingEdges : ['E', 'W', 'S'],
          ceilingCutout: p.ceilingCutout ?? true,
          isLanding: el.tag === 'VerticalLanding',
          sourceId: p.sourceId,
          locked: el.tag === 'VerticalLanding' ? true : Boolean(p.locked),
          childScope: p.childScope || p.scopeLink,
          label: p.label,
        };
        updated.frames = mergeById(updated.frames, vc);
        break;
      }

      case 'Repeat':
      case 'LinearArray':
      case 'GridArray': {
        const count = Number(p.count ?? 4);
        const rows = Number(p.rows ?? 1);
        const cols = Number(p.cols ?? count);
        const stepArr = Array.isArray(p.step) ? p.step : undefined;
        const startArr = Array.isArray(p.start) ? p.start : undefined;
        const dx = Number(p.dx ?? p.spacingX ?? stepArr?.[0] ?? 1.5);
        const dy = Number(p.dy ?? p.spacingY ?? stepArr?.[1] ?? 0);

        const templateChildren: ParsedJSXElement[] =
          el.children.length > 0
            ? el.children
            : p.type
            ? [
                {
                  tag: 'Sticker',
                  props: {
                    id: p.id || 'item',
                    type: p.type,
                    x: Number(p.x ?? startArr?.[0] ?? 0),
                    y: Number(p.y ?? startArr?.[1] ?? 0),
                    facing: p.facing || 'S',
                  },
                  children: [],
                },
              ]
            : [];

        for (const ch of templateChildren) {
          if (el.tag === 'GridArray') {
            for (let r = 0; r < rows; r++) {
              for (let c = 0; c < cols; c++) {
                const clone: ParsedJSXElement = {
                  ...ch,
                  props: {
                    ...ch.props,
                    id: `${ch.props.id || p.id || 'item'}_${r + 1}_${c + 1}`,
                    x: Number(ch.props.x ?? 0) + c * dx,
                    y: Number(ch.props.y ?? 0) + r * (dy || 1.5),
                  },
                };
                processElement(clone, parentFrame, parentSticker);
              }
            }
          } else {
            for (let i = 0; i < count; i++) {
              const clone: ParsedJSXElement = {
                ...ch,
                props: {
                  ...ch.props,
                  id: `${ch.props.id || p.id || 'item'}_${i + 1}`,
                  x: Number(ch.props.x ?? 0) + i * dx,
                  y: Number(ch.props.y ?? 0) + i * dy,
                },
              };
              processElement(clone, parentFrame, parentSticker);
            }
          }
        }
        break;
      }

      case 'UsePrefab': {
        const prefabId = p.id || `prefab_${(updated.prefabs?.length || 0) + 1}`;
        const rawSrc = String(p.src || 'standard_hotel_suite').replace(/^prefabs\//, '');
        const up: UsePrefab = {
          id: prefabId,
          src: rawSrc,
          x: Number(p.x ?? 0),
          y: Number(p.y ?? 0),
          mirror: p.mirror || 'NONE',
          overrides: p.overrides,
        };
        updated.prefabs = mergeById(updated.prefabs || [], up);

        // Expand built-in prefab template into concrete Frame/Sticker/Actor nodes
        const tpl = PREFAB_REGISTRY[rawSrc];
        if (tpl) {
          const tplElements = parseJSXSnippet(tpl.jsx);
          for (const tel of tplElements) {
            const origId = tel.props.id || 'node';
            const overrideProps = p.overrides?.[origId] || {};
            const localX = Number(tel.props.x ?? 0);
            const localY = Number(tel.props.y ?? 0);
            const mirroredX = up.mirror === 'X' || up.mirror === 'XY' ? tpl.w - localX - Number(tel.props.w ?? 0) : localX;
            const mirroredY = up.mirror === 'Y' || up.mirror === 'XY' ? tpl.d - localY - Number(tel.props.d ?? 0) : localY;

            const expandedEl: ParsedJSXElement = {
              ...tel,
              props: {
                ...tel.props,
                ...overrideProps,
                id: `${prefabId}_${origId}`,
                x: +(up.x + mirroredX).toFixed(2),
                y: +(up.y + mirroredY).toFixed(2),
              },
              children: tel.children.map((ch) => ({
                ...ch,
                props: {
                  ...ch.props,
                  id: `${prefabId}_${ch.props.id || 'portal'}`,
                },
              })),
            };
            processElement(expandedEl, parentFrame);
          }
        }
        break;
      }

      case 'Sticker':
      case 'Box':
      case 'Circle':
      case 'Prop': {
        const stType = p.type || (el.tag === 'Box' || el.tag === 'Circle' ? 'CUSTOM' : 'FURN_DESK');
        // Check if this is actually an Actor written as <Sticker type="ACTOR_PERSON" ... /> (§7.2 Pattern A/B)
        if (String(stType).startsWith('ACTOR_') && (p.relation || p.relations || p.pose)) {
          processElement({ ...el, tag: 'Actor' }, parentFrame, parentSticker);
          break;
        }

        const def = STICKER_REGISTRY[stType] || STICKER_REGISTRY.CUSTOM;
        const scale3d = (p.scale3d ?? p.meta?.scale3d) as [number, number, number] | undefined;

        const rawRelations: any[] = Array.isArray(p.relations)
          ? p.relations
          : Array.isArray(p.meta?.relations)
          ? p.meta.relations
          : [];

        let tuckedUnder = p.tuckedUnder;
        let attachedWall = p.attachedWall || p.snap?.edge;
        const collectedSupports: string[] = [];

        const pushSupport = (rawVal: any) => {
          if (!rawVal) return;
          if (Array.isArray(rawVal)) {
            for (const item of rawVal) pushSupport(item);
            return;
          }
          for (const part of String(rawVal).split(',')) {
            const trimmed = part.trim();
            if (trimmed && !collectedSupports.includes(trimmed)) {
              collectedSupports.push(trimmed);
            }
          }
        };

        pushSupport(p.stackedOn);
        pushSupport(p.supports);
        pushSupport(p.restingOn);
        pushSupport(p.onTopOf);
        if (p.stack === 'on_top' && parentSticker) {
          pushSupport(`${parentSticker.id}#surface_center`);
        }

        for (const r of rawRelations) {
          if (typeof r === 'string') {
            if (r.startsWith('tucked_under:')) tuckedUnder = r.split(':')[1];
            if (r.startsWith('on_top_of:')) pushSupport(r.split(':')[1]);
            if (r.startsWith('seam_bound:wall_')) attachedWall = r.replace('seam_bound:wall_', '') as any;
          } else if (r && typeof r === 'object') {
            if (r.type === 'tucked_under' || r.type === 'underneath') tuckedUnder = r.target;
            if (r.type === 'on_top_of') pushSupport(r.socket ? `${r.target}#${r.socket}` : r.target);
            if (r.type === 'mounted_on' || r.type === 'leaning_against') attachedWall = r.edge || 'N';
          }
        }

        const stackedOn: string | string[] | undefined =
          collectedSupports.length > 1
            ? collectedSupports
            : collectedSupports.length === 1
            ? collectedSupports[0]
            : undefined;
        const supports: string[] | undefined = collectedSupports.length > 1 ? collectedSupports : undefined;

        const posArr = Array.isArray(p.pos) ? p.pos : undefined;
        const sizeArr = Array.isArray(p.size) ? p.size : undefined;

        const sx = parentSticker
          ? +(parentSticker.x + Number(p.x ?? posArr?.[0] ?? 0)).toFixed(2)
          : +((parentFrame ? parentFrame.x : 0) + Number(p.x ?? posArr?.[0] ?? 1)).toFixed(2);
        const sy = parentSticker
          ? +(parentSticker.y + Number(p.y ?? posArr?.[1] ?? 0)).toFixed(2)
          : +((parentFrame ? parentFrame.y : 0) + Number(p.y ?? posArr?.[1] ?? 1)).toFixed(2);

        const parentTopZ = parentSticker ? (parentSticker.z ?? 0) + (parentSticker.h ?? def.h) : 0;
        let supportTopZ = 0;
        if (collectedSupports.length > 0) {
          for (const supRef of collectedSupports) {
            const supId = supRef.split('#')[0].trim();
            const supNode = updated.stickers.find((s) => s.id === supId);
            if (supNode) {
              const supDef = STICKER_REGISTRY[supNode.type] || STICKER_REGISTRY.CUSTOM;
              const top = (supNode.z ?? 0) + (supNode.h ?? supDef.h);
              if (top > supportTopZ) supportTopZ = top;
            }
          }
        }
        const sz =
          p.z !== undefined
            ? Number(p.z)
            : p.stack === 'on_top'
            ? parentTopZ
            : supportTopZ > 0
            ? +supportTopZ.toFixed(2)
            : 0;

        const rotToFacing = (rot?: number): 'N' | 'S' | 'E' | 'W' => {
          if (rot === undefined) return 'S';
          const norm = ((rot % 360) + 360) % 360;
          if (norm >= 45 && norm < 135) return 'E';
          if (norm >= 135 && norm < 225) return 'N';
          if (norm >= 225 && norm < 315) return 'W';
          return 'S';
        };

        const sticker: Sticker = {
          id: p.id || `sticker_${updated.stickers.length + 1}`,
          type: stType,
          x: sx,
          y: sy,
          z: sz,
          w: p.w !== undefined ? Number(p.w) : sizeArr?.[0] ?? ( p.r !== undefined ? Number(p.r) * 2 : scale3d?.[0] ?? def.w ),
          d: p.d !== undefined ? Number(p.d) : sizeArr?.[1] ?? ( p.r !== undefined ? Number(p.r) * 2 : scale3d?.[1] ?? def.d ),
          h: p.h !== undefined ? Number(p.h) : scale3d?.[2] ?? def.h,
          facing: p.facing || p.meta?.facing || rotToFacing(p.rot),
          angleOffsetDeg: p.angleOffsetDeg,
          layer: p.layer || 'L4',
          subLayer: p.subLayer,
          label: p.label,
          calloutId: p.calloutId,
          descriptor: p.descriptor || p.assetPrompt || p.meta?.descriptor || p.meta?.assetPrompt,
          color: p.color,
          assetId: p.assetId ?? p.meta?.assetId,
          assetPrompt: p.assetPrompt ?? p.meta?.assetPrompt,
          physics: p.physics ?? def.physics,
          snap: p.snap,
          stack: p.stack,
          tuckedUnder,
          stackedOn,
          supports,
          attachedWall,
          articulationAngle: p.articulationAngle ?? p.articulation?.angleDeg ?? p.meta?.swingDeg,
          articulation: p.articulation,
          childrenRepeat: p.childrenRepeat,
          locked: Boolean(p.locked),
          meta: p.meta,
        };
        updated.stickers = mergeById(updated.stickers, sticker);

        if (sticker.childrenRepeat) {
          for (const childRep of generateChildrenRepeatStickers(sticker)) {
            updated.stickers = mergeById(updated.stickers, childRep);
          }
        }

        for (const ch of el.children) {
          processElement(ch, parentFrame, sticker);
        }
        break;
      }

      case 'Actor':
      case 'Person': {
        const poseChild = el.children.find((c) => c.tag === 'Pose');
        const pathingChild = el.children.find((c) => c.tag === 'Pathing');
        const poseProps = poseChild?.props || p.pose || {};
        const pathProps = pathingChild?.props || {};

        let dockedTo = p.dockedTo || p.bind || poseProps.pelvis?.target;
        if (!dockedTo && Array.isArray(p.relations)) {
          const sitRel = p.relations.find(
            (r: any) => r.type === 'sitting_on' || r.type === 'lying_on' || r.type === 'lying_in' || r.type === 'inside_of'
          );
          if (sitRel) {
            dockedTo = sitRel.socket ? `${sitRel.target}#${sitRel.socket}` : sitRel.target;
          }
        }
        if (!dockedTo && parentSticker && (p.relation === 'sitting_on' || p.relation === 'lying_on' || p.relation === 'inside_of')) {
          dockedTo = p.socket ? `${parentSticker.id}#${p.socket}` : `${parentSticker.id}#seat_0`;
        }

        const posArr = Array.isArray(p.pos) ? p.pos : undefined;
        let ax = p.x !== undefined ? Number(p.x) : posArr?.[0] !== undefined ? Number(posArr[0]) : parentSticker ? parentSticker.x : 2.0;
        let ay = p.y !== undefined ? Number(p.y) : posArr?.[1] !== undefined ? Number(posArr[1]) : parentSticker ? parentSticker.y : 2.0;
        let az = p.z !== undefined ? Number(p.z) : posArr?.[2] !== undefined ? Number(posArr[2]) : 0.0;
        let resolvedFacing: 'N' | 'S' | 'E' | 'W' = p.facing || 'S';

        // Deterministic seating invariant: If actor placed within 0.45m of a seating prop, auto-dock
        if (!dockedTo) {
          const seatSticker = updated.stickers.find(
            (st) => isSeatingProp(st) && Math.hypot(st.x - ax, st.y - ay) <= 0.45
          );
          if (seatSticker) {
            dockedTo = seatSticker.id;
          }
        }

        if (dockedTo) {
          const [targetId, socketId] = String(dockedTo).split('#');
          const host = updated.stickers.find((s) => s.id === targetId);
          if (host) {
            const def = STICKER_REGISTRY[host.type] || STICKER_REGISTRY.CUSTOM;
            const sock =
              def.sockets.find((sk) => sk.name === (socketId || 'seat_0') || (sk as any).id === (socketId || 'seat_0')) ||
              def.sockets[0];
            if (p.x === undefined && posArr === undefined) {
              const [rx, ry] = rotateLocalOffset(sock?.dx ?? 0, sock?.dy ?? 0, host.facing);
              ax = +(host.x + rx).toFixed(2);
              ay = +(host.y + ry).toFixed(2);
            }
            az = sock?.dz ?? 0.45;
            if (!p.facing) {
              resolvedFacing = sock?.facing && sock.facing !== 'parent' ? sock.facing : host.facing;
            }
          }
        }

        const actor: Actor = {
          id: p.id || `actor_${updated.actors.length + 1}`,
          name: p.name || p.label || p.id || 'Actor',
          type: p.type || 'ACTOR_PERSON',
          role: p.role,
          calloutId: p.calloutId,
          descriptor: p.descriptor || p.prompt || p.role,
          x: ax,
          y: ay,
          z: az,
          facing: resolvedFacing,
          poseBase: poseProps.base || p.pose || p.poseBase || p.meta?.pose || (dockedTo ? 'SIT_WORK' : 'IDLE_STAND'),
          pose: poseChild
            ? {
                base: poseProps.base || 'SIT_WORK',
                pelvis: poseProps.pelvis,
                leftHand: poseProps.leftHand,
                rightHand: poseProps.rightHand,
                feet: poseProps.feet,
                gaze: poseProps.gaze,
              }
            : undefined,
          dockedTo,
          leftHandTarget: poseProps.leftHand?.target || p.leftHandTarget || p.reachTarget,
          rightHandTarget: poseProps.rightHand?.target || p.rightHandTarget,
          gazeTarget: poseProps.gaze?.target || p.gazeTarget || p.meta?.lookAt,
          feetTarget: poseProps.feet?.target || p.feetTarget,
          attachedWall: p.attachedWall,
          pathingMode: pathProps.mode || p.pathingMode || 'PREFER_ROUTES',
          waypoints: pathProps.waypoints || p.waypoints || [[ax, ay]],
          locked: Boolean(p.locked),
        };
        updated.actors = mergeById(updated.actors, actor);
        break;
      }

      case 'Timeline':
      case 'Sequence': {
        const tracks: AnimationTrack[] = [];
        const pathings: PathingTrack[] = [];
        const cameraTracks: CameraTrack[] = [];

        for (const ch of el.children) {
          const cp = ch.props;
          if (ch.tag === 'Pathing') {
            pathings.push({
              id: cp.id || `pathing_${pathings.length + 1}`,
              target: String(cp.target || cp.actor || 'actor_1'),
              start: Number(cp.start ?? 0),
              end: Number(cp.end ?? 5),
              mode: cp.mode || 'PREFER_ROUTES',
              from: cp.from,
              via: cp.via,
              to: cp.to,
              routeId: cp.routeId,
              lane: cp.lane,
              waypoints: cp.waypoints,
              avoid: cp.avoid,
              gazeLockTo: cp.gazeLockTo,
            });
          } else if (ch.tag === 'CameraTrack') {
            const railChild = ch.children.find((c) => c.tag === 'Rail');
            const lookChild = ch.children.find((c) => c.tag === 'LookAt');
            cameraTracks.push({
              id: cp.id || `cam_track_${cameraTracks.length + 1}`,
              start: Number(cp.start ?? 0),
              end: Number(cp.end ?? 5),
              mode: cp.mode || 'DOLLY_SPLINE',
              splineId: cp.splineId || railChild?.props?.splineId,
              elevationZ: Number(cp.elevationZ ?? railChild?.props?.elevationZ ?? 1.65),
              lookAtTarget: cp.lookAt || lookChild?.props?.target,
              damping: Number(lookChild?.props?.damping ?? 0.15),
              waypoints: cp.waypoints,
            });
          } else if (ch.tag === 'Track' || ch.tag === 'Act' || ch.tag === 'Cue') {
            const wpChild = ch.children.find((c) => c.tag === 'Waypoints');
            const gazeChild = ch.children.find((c) => c.tag === 'Gaze');
            const kfChild = ch.children.find((c) => c.tag === 'Keyframe');
            const poseChild = ch.children.find((c) => c.tag === 'Pose');

            tracks.push({
              id: cp.id || `track_${tracks.length + 1}`,
              target: String(cp.target || 'actor_1'),
              start: Number(cp.start ?? 0),
              end: Number(cp.end ?? 5),
              action: cp.action || 'WALK_PATH',
              from: cp.from || wpChild?.props?.from,
              via: cp.via || wpChild?.props?.via,
              to: cp.to || wpChild?.props?.to,
              waypoints: cp.waypoints || wpChild?.props?.waypoints,
              gazeLockTo: cp.gazeLockTo || gazeChild?.props?.lockTo,
              keyframe: kfChild
                ? {
                    part: kfChild.props.part || 'door_right',
                    fromAngle: Number(kfChild.props.fromAngle ?? 0),
                    toAngle: Number(kfChild.props.toAngle ?? 75),
                    easing: kfChild.props.easing || 'easeOutCubic',
                  }
                : undefined,
              pose: poseChild ? (poseChild.props as any) : undefined,
            });
          }
        }

        const tl: Timeline = {
          id: p.id || `timeline_${(updated.timelines?.length || 0) + 1}`,
          duration: Number(p.duration ?? 10.0),
          fps: Number(p.fps ?? 30),
          loop: Boolean(p.loop),
          tracks,
          pathings,
          cameraTracks,
        };
        updated.timelines = mergeById(updated.timelines || [], tl);
        break;
      }

      case 'LayerVariant': {
        const varId = String(p.id || 'variant_1');
        const tempScope: ScopeNode = {
          ...updated,
          stickers: [],
          actors: [],
          timelines: [],
        };
        const appliedVar = applyParsedElementsToScope(tempScope, el.children, 'replace');
        const variantObj: LayerVariant = {
          id: varId,
          label: p.label || varId,
          stickers: appliedVar.stickers,
          actors: appliedVar.actors,
          timelines: appliedVar.timelines || [],
        };
        updated.variants = {
          ...(updated.variants || {}),
          [varId]: variantObj,
        };
        break;
      }

      case 'Pin':
      case 'CameraPin':
      case 'Anchor': {
        const posArr = Array.isArray(p.pos) ? p.pos : undefined;
        const pin: Pin = {
          id: p.id || `pin_${updated.lights.length + 1}`,
          type: p.type || 'CAMERA_VIEW',
          x: Number(p.x ?? posArr?.[0] ?? 2),
          y: Number(p.y ?? posArr?.[1] ?? 2),
          z: Number(p.elevationZ ?? p.z ?? posArr?.[2] ?? 1.65),
          elevationZ: Number(p.elevationZ ?? p.z ?? posArr?.[2] ?? 1.65),
          facing: p.facing,
          yaw: Number(p.yaw ?? p.rot ?? 180),
          pitch: Number(p.pitch ?? -10),
          fov: Number(p.fov ?? 70),
          lookAt: p.lookAt,
          next: p.next,
          label: p.label || p.note,
          follow: p.follow,
          followOffset: Array.isArray(p.followOffset) && p.followOffset.length === 3 ? (p.followOffset.map(Number) as [number, number, number]) : undefined,
        };
        updated.lights = mergeById(updated.lights, pin);
        break;
      }

      default:
        for (const ch of el.children) {
          processElement(ch, parentFrame, parentSticker);
        }
        break;
    }
  };

  for (const el of elements) {
    processElement(el);
  }

  return updated;
}

export interface SerializeJSXOptions {
  activeLayer?: LayerId;
  contextLayers?: LayerId[];
  northWallShift?: number;
}

/**
 * Serializes a ScopeNode into clean, canonical, git-diffable Spatial JSX
 */
export function serializeScopeToJSX(scope: ScopeNode, options: SerializeJSXOptions = {}): string {
  const shift = options.northWallShift ?? 0;
  const activeLayer = options.activeLayer;
  const shouldInclude = (layer: LayerId) => {
    if (!activeLayer) return true;
    if (activeLayer === layer) return true;
    if (options.contextLayers?.includes(layer)) return true;
    return false;
  };

  const lines: string[] = [];
  const rootTag = scope.tag || 'Scope';
  lines.push(
    `<${rootTag} id="${scope.id}" title="${scope.title || scope.id}" w={${scope.w}} d={${scope.d}} unit="${scope.unit}" baseBiome="${scope.baseBiome}"${scope.scale ? ` scale="${scope.scale}"` : ''}${scope.bindVehicle ? ` bindVehicle="${scope.bindVehicle}"` : ''}${scope.level !== undefined ? ` level={${scope.level}}` : ''}${scope.elevationZ !== undefined ? ` elevationZ={${scope.elevationZ}}` : ''}${scope.detached ? ` detached={true}` : ''}${scope.activeVariant ? ` activeVariant="${scope.activeVariant}"` : ''}>`
  );

  // When activeLayer === 'L5', emit compact context_sockets summary if L4 is not in active/context
  if (activeLayer === 'L5' && !shouldInclude('L4') && scope.stickers?.length) {
    const socketSummary: string[] = [];
    for (const s of scope.stickers) {
      const def = STICKER_REGISTRY[s.type] || STICKER_REGISTRY.CUSTOM;
      for (const sk of def.sockets) {
        socketSummary.push(`${s.id}#${sk.name}`);
      }
    }
    lines.push(`  {/* CONTEXT SOCKETS (L4 Collapsed): ${JSON.stringify(socketSummary)} */}`);
  }

  // L0: Environment, Regions & WorldEdges
  if (shouldInclude('L0') && (scope.environment || scope.regions?.length || scope.worldEdges?.length)) {
    lines.push(`  {/* L0: ZERO-VOID VORONOI BIOME SEEDS & WORLD EDGES */}`);
    if (scope.environment) {
      const env = scope.environment;
      const horizonAttr = env.horizon ? ` horizon="${env.horizon}"` : '';
      const windAttr =
        env.wind !== undefined
          ? typeof env.wind === 'string'
            ? ` wind="${env.wind}"`
            : ` wind={${JSON.stringify(env.wind)}}`
          : '';
      const timeAttr = env.timeOfDay !== undefined ? ` timeOfDay={${env.timeOfDay}}` : '';
      lines.push(
        `  <Environment sky="${env.sky}"${horizonAttr} fogDensity={${env.fogDensity}}${windAttr}${timeAttr} />`
      );
    }
    for (const r of scope.regions || []) {
      lines.push(
        `  <Region id="${r.id}" x={${r.x}} y={${r.y}} r={${r.r}} biome="${r.biome}"${r.label ? ` label="${r.label}"` : ''}${r.color ? ` color="${r.color}"` : ''} />`
      );
    }
    for (const e of scope.worldEdges || []) {
      const attrs = [
        e.id ? `id="${e.id}"` : '',
        `from="${e.from}"`,
        `to="${e.to}"`,
        `access="${e.access}"`,
        e.barrier ? `barrier="${e.barrier}"` : '',
        e.corridor ? `corridor="${e.corridor}"` : '',
      ]
        .filter(Boolean)
        .join(' ');
      lines.push(`  <WorldEdge ${attrs} />`);
    }
  }

  // L1: 1px PCG Zones & BrushRegions
  if (shouldInclude('L1') && (scope.zones?.length || scope.brushRegions?.length)) {
    lines.push(`\n  {/* L1: 1-PIXEL ZERO-FILL PCG ZONES */}`);
    for (const z of scope.zones || []) {
      const zExtras = [
        z.brush ? `brush="${z.brush}"` : '',
        z.calloutId ? `calloutId="${z.calloutId}"` : '',
        z.descriptor ? `descriptor="${z.descriptor}"` : '',
      ]
        .filter(Boolean)
        .join(' ');
      const zTail = zExtras ? ` ${zExtras}` : '';
      if (z.shape === 'circle') {
        lines.push(
          `  <Zone id="${z.id}" shape="circle" x={${z.x}} y={${z.y}} r={${z.r ?? 10}} zoneType="${z.zoneType}" pcg={{ density: ${z.pcgDensity ?? 0.8} }}${zTail} />`
        );
      } else if (z.shape === 'polygon' && z.polygon) {
        lines.push(
          `  <Zone id="${z.id}" shape="polygon" polygon={${JSON.stringify(z.polygon)}} zoneType="${z.zoneType}" pcg={{ density: ${z.pcgDensity ?? 0.8} }}${zTail} />`
        );
      } else {
        lines.push(
          `  <Zone id="${z.id}" shape="box" x={${z.x}} y={${z.y}} w={${z.w ?? 10}} d={${z.d ?? 10}} zoneType="${z.zoneType}" pcg={{ density: ${z.pcgDensity ?? 0.8} }}${zTail} />`
        );
      }
    }
    for (const br of scope.brushRegions || []) {
      const brExtras = [
        br.brush ? `brush="${br.brush}"` : '',
        br.density !== undefined ? `density={${br.density}}` : '',
        br.seed !== undefined ? `seed={${br.seed}}` : '',
        br.calloutId ? `calloutId="${br.calloutId}"` : '',
        br.descriptor ? `descriptor="${br.descriptor}"` : '',
      ]
        .filter(Boolean)
        .join(' ');
      lines.push(
        `  <BrushRegion id="${br.id}" polygon={${JSON.stringify(br.polygon)}} fill="${br.fill}" stroke="${br.stroke}" elevationZ={${br.elevationZ}}${brExtras ? ` ${brExtras}` : ''} />`
      );
    }
  }

  // L2: Static Routes
  if (shouldInclude('L2') && scope.routes?.length) {
    lines.push(`\n  {/* L2: STATIC PHYSICAL ROUTES (STREETS, SIDEWALKS, HALLWAYS) */}`);
    for (const rt of scope.routes) {
      lines.push(
        `  <Route id="${rt.id}" kind="${rt.kind}" width={${rt.width}} points={${JSON.stringify(rt.points)}}${rt.curve && rt.curve !== 'linear' ? ` curve="${rt.curve}"` : ''}${rt.color ? ` color="${rt.color}"` : ''} />`
      );
    }
  }

  // L3: Structural Frames, Portals & VerticalConnectors
  if (shouldInclude('L3') && scope.frames?.length) {
    lines.push(`\n  {/* L3: STRUCTURAL FRAMES (FILL=FLOOR, STROKE=3D WALL) & PORTALS */}`);
    for (const f of scope.frames) {
      const yVal = +(f.y - shift).toFixed(2);
      const dVal = +(f.d + shift).toFixed(2);
      const ceilingAttr =
        (f.ceiling ? ` ceiling={${JSON.stringify(f.ceiling)}}` : '') + (f.roof ? ` roof={${JSON.stringify(f.roof)}}` : '');

      if (f.isVerticalConnector) {
        const tag = f.isLanding ? 'VerticalLanding' : 'VerticalConnector';
        lines.push(
          `  <${tag} id="${f.id}" type="${f.connectorType || 'STAIRS_STRAIGHT'}" x={${f.x}} y={${f.y}} w={${f.w}} d={${f.d}} fromLevel={${f.fromLevel ?? 1}} toLevel={${f.toLevel ?? 2}} ceilingCutout={true}${f.sourceId ? ` sourceId="${f.sourceId}"` : ''}${f.label ? ` label="${f.label}"` : ''}${f.childScope ? ` scopeLink="${f.childScope}"` : ''} />`
        );
      } else if (f.portals && f.portals.length > 0) {
        lines.push(
          `  <Frame id="${f.id}" x={${f.x}} y={${yVal}} w={${f.w}} d={${dVal}} fill="${f.fill}" stroke="${f.stroke}" heightZ={${f.heightZ}}${ceilingAttr}${f.enclosure && f.enclosure !== 'indoor' ? ` enclosure="${f.enclosure}"` : ''}${f.label ? ` label="${f.label}"` : ''}${f.color ? ` color="${f.color}"` : ''}${f.calloutId ? ` calloutId="${f.calloutId}"` : ''}${f.descriptor ? ` descriptor="${f.descriptor}"` : ''}${f.childScope ? ` scopeLink="${f.childScope}"` : ''}${f.rotation ? ` rotation={${f.rotation}}` : ''}${f.elevationZ ? ` elevationZ={${f.elevationZ}}` : ''}${f.locked ? ` locked={true}` : ''}>`
        );
        for (const p of f.portals) {
          lines.push(
            `    <Portal id="${p.id}"${p.stitchId ? ` stitchId="${p.stitchId}"` : ''} edge="${p.edge}" offset={${p.offset}} width={${p.width}} type="${p.type || 'DOOR_HINGED'}"${p.stitchTo || p.connectsTo ? ` stitchTo="${p.stitchTo || p.connectsTo}"` : ''}${p.label ? ` label="${p.label}"` : ''}${p.descriptor ? ` descriptor="${p.descriptor}"` : ''}${p.calloutId ? ` calloutId="${p.calloutId}"` : ''} />`
          );
        }
        lines.push(`  </Frame>`);
      } else {
        lines.push(
          `  <Frame id="${f.id}" x={${f.x}} y={${yVal}} w={${f.w}} d={${dVal}} fill="${f.fill}" stroke="${f.stroke}" heightZ={${f.heightZ}}${ceilingAttr}${f.enclosure && f.enclosure !== 'indoor' ? ` enclosure="${f.enclosure}"` : ''}${f.label ? ` label="${f.label}"` : ''}${f.color ? ` color="${f.color}"` : ''}${f.calloutId ? ` calloutId="${f.calloutId}"` : ''}${f.descriptor ? ` descriptor="${f.descriptor}"` : ''}${f.childScope ? ` scopeLink="${f.childScope}"` : ''}${f.rotation ? ` rotation={${f.rotation}}` : ''}${f.elevationZ ? ` elevationZ={${f.elevationZ}}` : ''}${f.locked ? ` locked={true}` : ''} />`
        );
      }
    }
  }

  // L4: Stickers & Prefabs
  if (shouldInclude('L4') && (scope.stickers?.length || scope.prefabs?.length)) {
    lines.push(`\n  {/* L4: ENUM STICKERS WITH CLEARANCE HALOS & AFFORDANCE SOCKETS */}`);
    for (const pf of scope.prefabs || []) {
      lines.push(
        `  <UsePrefab id="${pf.id}" src="${pf.src}" x={${pf.x}} y={${pf.y}}${pf.mirror !== 'NONE' ? ` mirror="${pf.mirror}"` : ''} />`
      );
    }
    for (const s of scope.stickers || []) {
      const def = STICKER_REGISTRY[s.type] || STICKER_REGISTRY.CUSTOM;
      const yShift = s.attachedWall === 'N' ? +(s.y - shift).toFixed(2) : s.y;
      const w = s.w ?? def.w;
      const d = s.d ?? def.d;
      const h = s.h ?? def.h;
      const rels: string[] = [];
      if (s.tuckedUnder) rels.push(`tucked_under:${s.tuckedUnder}`);
      const supportIds = getStickerSupports(s);
      if (Array.isArray(s.stackedOn)) {
        for (const sup of s.stackedOn) rels.push(`on_top_of:${sup}`);
      } else if (typeof s.stackedOn === 'string') {
        rels.push(`on_top_of:${s.stackedOn}`);
      } else if (supportIds.length > 0) {
        for (const sup of supportIds) rels.push(`on_top_of:${sup}`);
      }
      if (s.attachedWall) rels.push(`seam_bound:wall_${s.attachedWall}`);

      const stackedAttr =
        Array.isArray(s.stackedOn) && s.stackedOn.length > 1
          ? ` stackedOn={${JSON.stringify(s.stackedOn)}}`
          : '';

      lines.push(
        `  <Sticker id="${s.id}" type="${s.type}" x={${s.x}} y={${yShift}}${s.z ? ` z={${s.z}}` : ''} facing="${s.facing}"${stackedAttr}${s.label ? ` label="${s.label}"` : ''}${s.calloutId ? ` calloutId="${s.calloutId}"` : ''}${s.descriptor ? ` descriptor="${s.descriptor}"` : ''}${s.assetPrompt ? ` assetPrompt="${s.assetPrompt}"` : ''}${s.locked ? ` locked={true}` : ''} meta={{ shape3d: "${s.meta?.shape3d ?? def.shape3d}", scale3d: [${w}, ${d}, ${h}]${s.meta?.form ? `, form: "${s.meta.form}"` : ''}${s.meta?.material ? `, material: "${s.meta.material}"` : ''}${rels.length ? `, relations: ${JSON.stringify(rels)}` : ''}${s.articulationAngle ? `, swingDeg: ${s.articulationAngle}` : ''} }} />`
      );
    }
  }

  // L5: Actors, Poses, Timelines & Pathing
  if (shouldInclude('L5') && (scope.actors?.length || scope.timelines?.length)) {
    lines.push(`\n  {/* L5: ACTORS, MULTI-EFFECTOR IK POSES & ANIMATION PATHING */}`);
    for (const a of scope.actors || []) {
      const yShift = a.attachedWall === 'N' ? +(a.y - shift).toFixed(2) : a.y;
      lines.push(`  <Actor id="${a.id}" name="${a.name || a.id}" x={${a.x}} y={${yShift}} z={${a.z}} facing="${a.facing}">`);
      lines.push(
        `    <Pose base="${a.poseBase}" pelvis={{ relation: "sitting_on", target: "${a.dockedTo || 'floor'}" }}${a.leftHandTarget ? ` leftHand={{ op: "GRASP", target: "${a.leftHandTarget}" }}` : ''}${a.rightHandTarget ? ` rightHand={{ op: "OPERATE", target: "${a.rightHandTarget}" }}` : ''}${a.gazeTarget ? ` gaze={{ op: "LOOK_AT", target: "${a.gazeTarget}" }}` : ''} />`
      );
      if (a.waypoints && a.waypoints.length > 0) {
        lines.push(`    <Pathing mode="${a.pathingMode}" waypoints={${JSON.stringify(a.waypoints)}} />`);
      }
      lines.push(`  </Actor>`);
    }

    for (const tl of scope.timelines || []) {
      lines.push(`  <Timeline id="${tl.id}" duration={${tl.duration}} fps={${tl.fps}} loop={${tl.loop}}>`);
      for (const tr of tl.tracks || []) {
        lines.push(`    <Track target="${tr.target}" start={${tr.start}} end={${tr.end}} action="${tr.action}">`);
        if (tr.from || tr.to || tr.waypoints) {
          lines.push(
            `      <Waypoints${tr.from ? ` from="${tr.from}"` : ''}${tr.to ? ` to="${tr.to}"` : ''}${tr.waypoints ? ` waypoints={${JSON.stringify(tr.waypoints)}}` : ''} />`
          );
        }
        if (tr.keyframe) {
          lines.push(
            `      <Keyframe part="${tr.keyframe.part}" fromAngle={${tr.keyframe.fromAngle}} toAngle={${tr.keyframe.toAngle}} easing="${tr.keyframe.easing}" />`
          );
        }
        lines.push(`    </Track>`);
      }
      for (const pt of tl.pathings || []) {
        lines.push(
          `    <Pathing id="${pt.id}" target="${pt.target}" start={${pt.start}} end={${pt.end}} mode="${pt.mode}"${pt.from ? ` from="${pt.from}"` : ''}${pt.to ? ` to="${pt.to}"` : ''}${pt.waypoints ? ` waypoints={${JSON.stringify(pt.waypoints)}}` : ''} />`
        );
      }
      for (const ct of tl.cameraTracks || []) {
        lines.push(
          `    <CameraTrack id="${ct.id}" start={${ct.start}} end={${ct.end}} mode="${ct.mode}"${ct.splineId ? ` splineId="${ct.splineId}"` : ''}${ct.lookAtTarget ? ` lookAt="${ct.lookAtTarget}"` : ''} />`
        );
      }
      lines.push(`  </Timeline>`);
    }
  }

  // L6: Camera Pins & Lights
  if (shouldInclude('L6') && scope.lights?.length) {
    lines.push(`\n  {/* L6: CAMERA VIEWPORT PINS & CEILING LIGHTING */}`);
    for (const lt of scope.lights) {
      lines.push(
        `  <Pin id="${lt.id}" type="${lt.type}" x={${lt.x}} y={${lt.y}} elevationZ={${lt.elevationZ ?? lt.z ?? 1.65}} yaw={${lt.yaw ?? 180}} pitch={${lt.pitch ?? -10}} fov={${lt.fov ?? 70}}${lt.lookAt ? ` lookAt="${lt.lookAt}"` : ''}${lt.label ? ` label="${lt.label}"` : ''}${lt.follow ? ` follow="${lt.follow}"` : ''}${lt.followOffset ? ` followOffset={[${lt.followOffset.join(', ')}]}` : ''} />`
      );
    }
  }

  lines.push(`</${rootTag}>`);
  return lines.join('\n');
}
