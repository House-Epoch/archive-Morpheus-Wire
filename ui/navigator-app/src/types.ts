export interface TimePoint { id: string; index: number; label: string; start?: number; end?: number }
export interface GNode { id: string; type: string; label: string; props?: Record<string, unknown> }
export interface GEdge { source: string; target: string; kind?: string }
export interface Graph {
  project?: { id: string; name: string; note?: string };
  source?: { name: string; text: string };
  timepoints: TimePoint[]; nodes: GNode[]; edges: GEdge[];
}

export type Level = 'L1' | 'L2' | 'L3' | 'L4' | 'L5' | 'L6' | 'U';
export const LEVELS: Level[] = ['L6', 'L5', 'L4', 'L3', 'L2', 'L1'];
export const LEVEL_NAMES: Record<Level, string> = {
  L1: 'Root atoms', L2: 'Story foundations', L3: 'World & events',
  L4: 'Entities', L5: 'Structure', L6: 'Expression', U: 'Unassigned',
};
// one hue per level; types within a level get small hue offsets
export const LEVEL_HUE: Record<Level, number> = { L1: 268, L2: 228, L3: 168, L4: 38, L5: 330, L6: 196, U: 220 };
export const levelOf = (t: string): Level => { const m = t.match(/^L([1-6])(?![0-9])/); return (m ? 'L' + m[1] : 'U') as Level; };
export const typeName = (t: string) => t.replace(/^L[1-6]\./, '').replace(/_/g, ' ').toLowerCase();
export const typeHue = (t: string) => { let h = 0; for (const c of t) h = (h * 31 + c.charCodeAt(0)) % 997; return LEVEL_HUE[levelOf(t)] + ((h % 5) - 2) * 9; };
export const esc = (s: unknown) => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]!));
