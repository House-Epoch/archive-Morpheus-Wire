/**
 * What a wall or floor looks like in a render. A painter works from these pictures, so a surface should look like what it is:
 * glass can be seen through, brick and tile show their pattern. A flat colour leaves it guessing, and it reinterprets the room.
 */
export interface SurfaceMaterial {
  id?: string;
  pattern: string;
  color: string;
  accentColor: string;
}

export type SurfaceLook =
  | { kind: 'flat'; casts: boolean }
  | { kind: 'glass'; casts: false }
  | { kind: 'tiled'; pattern: string; color: string; accent: string; casts: boolean };

/** One repeat of a surface pattern covers this many metres */
const PATTERN_METRES = 1.4;

export function tileRepeat(across: number, up: number): [number, number] {
  return [Math.max(1, across / PATTERN_METRES), Math.max(1, up / PATTERN_METRES)];
}

const tiled = (m: SurfaceMaterial): SurfaceLook => ({ kind: 'tiled', pattern: m.pattern, color: m.color, accent: m.accentColor, casts: true });

export function wallLookOf(stroke: SurfaceMaterial, { railing = false }: { railing?: boolean } = {}): SurfaceLook {
  if (railing) return { kind: 'flat', casts: true };
  if (String(stroke.id).includes('glass')) return { kind: 'glass', casts: false };
  return tiled(stroke);
}

export function floorLookOf(frame: { fill: string; color?: string }, material?: SurfaceMaterial): SurfaceLook {
  if (!material || frame.color || frame.fill.includes('water')) return { kind: 'flat', casts: false };
  return { ...tiled(material), casts: false };
}
