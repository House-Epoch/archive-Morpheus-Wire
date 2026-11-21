import { MATERIAL_REGISTRY } from '../core/registry.js';
import type { BrushRegion, Region, ScopeNode, SemanticBrushKind, Zone } from '../core/schema.js';

/**
 * The macro layer of a world, shared by the plan and the model: biome ground (Voronoi territories
 * of the regions), painted brush areas (rivers, ocean, plazas, semantic foliage/rock/surface brushes),
 * zones (PCG ranges), routes by kind and world edges.
 */

export type ScatterKind = 'trees' | 'orchard' | 'crops' | 'shrubs' | 'scrub' | 'grass' | 'rocks' | 'snow' | 'none';

export interface SemanticBrushStyle {
  fill: string;
  line: string;
  scatter: ScatterKind;
  roughness: number;
  metalness: number;
  label: string;
}

export const SEMANTIC_BRUSH_STYLES: Record<SemanticBrushKind, SemanticBrushStyle> = {
  foliage_dense: {
    fill: '#6c8762',
    line: '#496340',
    scatter: 'shrubs',
    roughness: 0.95,
    metalness: 0,
    label: 'Dense foliage',
  },
  foliage_scrub: {
    fill: '#889c74',
    line: '#637851',
    scatter: 'scrub',
    roughness: 0.95,
    metalness: 0,
    label: 'Scrub brush',
  },
  canopy_trees: {
    fill: '#68825e',
    line: '#486040',
    scatter: 'trees',
    roughness: 0.95,
    metalness: 0,
    label: 'Canopy trees',
  },
  tall_grass: {
    fill: '#97ab78',
    line: '#718554',
    scatter: 'grass',
    roughness: 0.95,
    metalness: 0,
    label: 'Tall grass',
  },
  rock_talus: {
    fill: '#9b968e',
    line: '#726d66',
    scatter: 'rocks',
    roughness: 0.9,
    metalness: 0.05,
    label: 'Rocky talus',
  },
  wet_asphalt: {
    fill: '#4e5258',
    line: '#35383d',
    scatter: 'none',
    roughness: 0.22,
    metalness: 0.25,
    label: 'Wet asphalt',
  },
  mud_track: {
    fill: '#7d674e',
    line: '#5c4b37',
    scatter: 'none',
    roughness: 0.65,
    metalness: 0.05,
    label: 'Mud track',
  },
  water_pond: {
    fill: '#6389a6',
    line: '#466a85',
    scatter: 'none',
    roughness: 0.18,
    metalness: 0.15,
    label: 'Water pond',
  },
  snow_drift: {
    fill: '#e6eaed',
    line: '#bcc4ca',
    scatter: 'snow',
    roughness: 0.85,
    metalness: 0.05,
    label: 'Snow drift',
  },
};

export function resolveSemanticBrush(brushOrFill?: string): SemanticBrushStyle | null {
  if (!brushOrFill) return null;
  const k = brushOrFill.trim().toLowerCase() as SemanticBrushKind;
  return SEMANTIC_BRUSH_STYLES[k] ?? null;
}

const BIOME_KEYS: Array<[RegExp, string]> = [
  [/OCEAN|SEA|LAKE|WATER|RIVER|BAY|HARBOUR|HARBOR|DEEP/, '#6f93ad'],
  [/SNOW|ICE|ALPINE|TUNDRA|GLACIER/, '#d9dde0'],
  [/DESERT|DUNE|SAND|ARID|BEACH/, '#d4c39c'],
  [/RED_ROCK|CANYON|MESA|BADLAND/, '#b98f73'],
  [/VOLCAN|ASH|LAVA/, '#6d6966'],
  [/SWAMP|MARSH|MANGROVE|BOG|WETLAND/, '#7f8b66'],
  [/PINE|FOREST|WOOD|JUNGLE|TAIGA|HIGHLAND/, '#6f8a68'],
  [/COAST|SHORE/, '#a9b48f'],
  [/MOUNTAIN|ROCK|CLIFF|STONE|QUARRY/, '#a39d93'],
  [/URBAN|CITY|TOWN|INDUSTRIAL|CORE/, '#b9b5ad'],
  [/INTERIOR|SLAB/, '#c4c6c8'],
  [/FARM|AGRI|CROP|FIELD/, '#b9bb83'],
  [/GRASS|MEADOW|VALLEY|PLAIN|LUSH|PASTURE|PRAIRIE|STEPPE/, '#9fb08a'],
];

export function biomeColor(biome: string | undefined): string {
  const key = String(biome ?? '').toUpperCase();
  return BIOME_KEYS.find(([re]) => re.test(key))?.[1] ?? '#a9ad9f';
}

export const isWaterBiome = (biome: string | undefined) =>
  /OCEAN|SEA|LAKE|WATER|RIVER|BAY|HARBOUR|HARBOR|DEEP/i.test(String(biome ?? ''));

export interface RouteStyle {
  color: string;
  /** Darker edge drawn under the surface (kerbs, verges) */
  edge: string;
  minWidth: number;
}

const ROUTE_KEYS: Array<[RegExp, RouteStyle]> = [
  [/RAIL/, { color: '#7b7570', edge: '#4f4b48', minWidth: 2.5 }],
  [/ASPHALT|STREET|ROAD_2|HIGHWAY|AVENUE|BOULEVARD/, { color: '#6c7076', edge: '#4c5055', minWidth: 3 }],
  [/DIRT|TRAIL|RUTTED|TRACK|PATH|FOOT/, { color: '#a58a66', edge: '#86704f', minWidth: 1.5 }],
  [/SIDEWALK|PAVER|FOOTWAY|PLAZA/, { color: '#cbc7bf', edge: '#a9a49b', minWidth: 1.2 }],
  [/BRIDGE|QUAY|DOCK|PIER|BOARD/, { color: '#9c8668', edge: '#6f5d48', minWidth: 2 }],
  [/STONE|LANE|COBBLE|FLAG/, { color: '#bfb3a0', edge: '#9a8f7e', minWidth: 1.5 }],
  [/HALL|CORRIDOR|GALLERY/, { color: '#cbc4b8', edge: '#b3ab9e', minWidth: 1 }],
  [/ROAD/, { color: '#8a8378', edge: '#6a645b', minWidth: 2 }],
];

export function routeStyle(kind: string | undefined, fill?: string): RouteStyle {
  const key = `${kind ?? ''} ${fill ?? ''}`.toUpperCase();
  return ROUTE_KEYS.find(([re]) => re.test(key))?.[1] ?? { color: '#bdb6aa', edge: '#9d968a', minWidth: 1.2 };
}

export interface ZoneStyle {
  fill: string;
  line: string;
  /** What the 3D model scatters in it, if anything */
  scatter: ScatterKind;
  roughness?: number;
  metalness?: number;
}

export function zoneStyle(zone: Pick<Zone, 'zoneType' | 'color' | 'brush'>): ZoneStyle {
  const sem = resolveSemanticBrush(zone.brush || zone.zoneType);
  if (sem) {
    return {
      fill: zone.color ?? sem.fill,
      line: sem.line,
      scatter: sem.scatter,
      roughness: sem.roughness,
      metalness: sem.metalness,
    };
  }
  const t = String(zone.zoneType ?? '').toUpperCase();
  if (/ORCHARD/.test(t)) return { fill: '#a7b77f', line: '#6f8250', scatter: 'orchard' };
  if (/FOREST|WOOD|PINE|JUNGLE|TAIGA/.test(t)) return { fill: '#7f9873', line: '#55704b', scatter: 'trees' };
  if (/SHRUB|FOLIAGE|BUSH/.test(t)) return { fill: '#78926b', line: '#526b47', scatter: 'shrubs' };
  if (/ROCK|TALUS|BOULDER/.test(t)) return { fill: '#9b968e', line: '#726d66', scatter: 'rocks' };
  if (/FARM|CROP|AGRI|FIELD|PASTURE|MEADOW/.test(t)) return { fill: '#c5c08a', line: '#9a9454', scatter: 'crops' };
  if (/PARK(?!ING)|GARDEN|GREEN/.test(t)) return { fill: '#a5b892', line: '#6f8a62', scatter: 'trees' };
  if (/PARKING|LOT|TRANSIT/.test(t)) return { fill: '#b5b8bb', line: '#7e8388', scatter: 'none' };
  if (/DESERT|DUNE|SAND/.test(t)) return { fill: '#d6c7a2', line: '#a8956a', scatter: 'none' };
  if (/URBAN|CITY|COMMERCIAL|RESIDENT|SUBURB|INDUSTR/.test(t)) return { fill: '#c3c0b9', line: '#8f8b83', scatter: 'none' };
  return { fill: zone.color ?? '#c2c5b8', line: '#8b8f80', scatter: 'none' };
}

export function brushRegionStyle(b: Pick<BrushRegion, 'fill' | 'brush'>): SemanticBrushStyle {
  const sem = resolveSemanticBrush(b.brush || b.fill);
  if (sem) return sem;
  const water = /water|ocean|river|sea|lake|pond/i.test(b.fill);
  return {
    fill: fillColor(b.fill),
    line: '#7c8078',
    scatter: 'none',
    roughness: water ? 0.22 : 0.95,
    metalness: water ? 0.12 : 0,
    label: b.fill.replace(/[_-]+/g, ' '),
  };
}

/** Colour of a painted surface (brush region or frame fill) */
export function fillColor(fill: string | undefined): string {
  const f = String(fill ?? '');
  const sem = resolveSemanticBrush(f);
  if (sem) return sem.fill;
  if (/water|ocean|river|sea|lake/i.test(f)) return '#6f93ad';
  return MATERIAL_REGISTRY[f]?.color ?? biomeColor(f);
}

/**
 * The biome under a point: the region whose territory claims it (additively weighted Voronoi:
 * the smallest distance minus radius wins), else the scope's base biome.
 */
export function biomeAt(scope: Pick<ScopeNode, 'baseBiome'>, regions: Region[], x: number, y: number): string {
  let best = scope.baseBiome;
  let score = Infinity;
  for (const r of regions) {
    const s = Math.hypot(x - r.x, y - r.y) - (r.r ?? 15);
    if (s < score) [score, best] = [s, r.biome];
  }
  return best;
}

/** Where two regions' territories meet on the line between their centres */
export function borderPoint(a: Region, b: Region): [number, number] {
  const d = Math.hypot(b.x - a.x, b.y - a.y) || 1;
  const t = Math.min(0.95, Math.max(0.05, (d + (a.r ?? 15) - (b.r ?? 15)) / (2 * d)));
  return [a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t];
}

/** Deterministic 0..1 noise for scatter (same world, same layout) */
export function hash01(n: number): number {
  const x = Math.sin(n * 127.1 + 311.7) * 43758.5453;
  return x - Math.floor(x);
}
