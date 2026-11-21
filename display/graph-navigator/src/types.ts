export interface NodeMedia {
  media_id: string; thumbnail_url: string; mime_type: 'image/webp'; role: string; slot?: string;
  workspace_id?: string | null; time_point?: string | null; source_node?: string;
  sequence?: number; label?: string; section?: 'appearance' | 'storyboard' | 'reference' | 'profile';
  width?: number | null; height?: number | null;
}
export interface TimePoint { id: string; index: number; label: string; start?: number; end?: number;
  /** Host-signed WebP thumbnail only, not the original. */
  thumbnail_url?: string; thumbnail_ratio?: number | null; media?: NodeMedia[]; props?: Record<string, unknown> }
export interface GNode { id: string; type: string; label: string; props?: Record<string, unknown>;
  thumbnail_url?: string; thumbnail_ratio?: number | null; media?: NodeMedia[] }
export interface GEdge { source: string; target: string; kind?: string }
export interface Graph {
  /** media: the pictures' state from Story Atom's bridge ('ready' | 'partial' | 'unavailable', pending previews). */
  project?: { id: string; name: string; note?: string; media?: { status: 'ready' | 'partial' | 'unavailable'; pending: number } };
  source?: { name: string; text: string };
  timepoints: TimePoint[]; nodes: GNode[]; edges: GEdge[];
}

/** Presentation-only state scoped by the host to the explicitly opened project. */
export interface NavigatorViewState {
  version: 1; center: number; span: number; windowStart: number; anchored: boolean; selected: string | null;
  centerId?: string; anchor?: { timepoint: string; offset: number };
  settled?: boolean;
  camera: { x: number; y: number; scale: number }; viewport: { width: number; height: number };
  panelOpen: boolean; detailScroll: number; tracksScroll: number;
  trackListScroll?: Record<string, number>;
  hiddenLevels: string[]; hiddenTypes: string[]; hiddenNodes: string[]; solo: string[]; expanded: string[];
  /** Focus (default) or Detailed. */
  mode?: 'focus' | 'detailed' | 'narrative';
  layout: { id: string; x: number; y: number; ox?: number; oy?: number }[];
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
// Each node type gets its own clearly separated hue. Red (≈0) is reserved for time points.
export const TYPE_HUE: Record<string, number> = {
  CAST: 135,          // green
  LOCATION: 275,      // violet
  PROP: 320,          // magenta
  TIME_OF_DAY: 48,    // gold
  DIALOGUE: 210,      // blue
  BEAT: 175,          // teal
};
export const typeHue = (t: string) => {
  const k = t.replace(/^L[1-6]\./, '');
  if (TYPE_HUE[k] !== undefined) return TYPE_HUE[k];
  // unknown types: spread by golden angle, skipping the red band reserved for time points
  let h = 0; for (const c of k) h = (h * 31 + c.charCodeAt(0)) % 997;
  return 30 + ((h * 137.5) % 300);
};
export const esc = (s: unknown) => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]!));

/** Explicit theme bridge for Graph Navigator DOM + PixiJS canvas surfaces. */
export interface GraphTheme {
  bg: number;
  bgCss: string;
  panelBg: string;
  border: string;
  textPrimary: number;
  textPrimaryCss: string;
  textMuted: string;
  focus: number;
  focusCss: string;
  soloCss: string;
  edgeDim: number;
  edgeMid: number;
  edgeFocus: number;
  dialogueBg: number;
  dialogueDim: number;
  dialogueText: number;
  fontSans: string;
  fontMono: string;
  reducedMotion?: boolean;
}

export const DEFAULT_GRAPH_THEME: GraphTheme = {
  bg: 0x0b1020,
  bgCss: '#0b1020',
  panelBg: '#0f1529',
  border: '#1f2944',
  textPrimary: 0xe4e8f4,
  textPrimaryCss: '#e4e8f4',
  textMuted: '#94a0c0',
  focus: 0x5cc8ff,
  focusCss: '#5cc8ff',
  soloCss: '#ffb547',
  edgeDim: 0x64748b,
  edgeMid: 0x9fb4d8,
  edgeFocus: 0xffffff,
  dialogueBg: 0xeef0f4,
  dialogueDim: 0x8a909c,
  dialogueText: 0x161922,
  fontSans: 'Segoe UI Variable Display, Segoe UI, system-ui, sans-serif',
  fontMono: 'Cascadia Mono, Cascadia Code, Consolas, monospace',
};


