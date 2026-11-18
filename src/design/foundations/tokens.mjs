/**
 * Layer 1: Semantic Foundations & Observed Look Tokens (`T-17` / `T42`).
 * Preserves exact Studio, Brand, Graph Ink, Source View, and Editor lane values
 * without replacing existing palettes or claiming unbundled remote fonts offline.
 */

export const OBSERVED_STUDIO_TOKENS = Object.freeze({
  baseBg: '#05070b',
  panelBg: '#0b1020',
  cardBg: 'rgba(6, 9, 16, 0.55)',
  barBg: 'rgba(5, 7, 11, 0.88)',
  textPrimary: '#f4f6fa',
  textMuted: '#9aa8cf',
  borderQuiet: 'rgba(155, 170, 255, 0.16)',
  borderStrong: 'rgba(155, 170, 255, 0.35)',
  primaryGradient: 'linear-gradient(110deg, #c4a6ff, #b9c6ff 55%, #8df0ff)',
  primaryText: '#0b0e14',
  sendGradient: 'linear-gradient(135deg, #7b5cff, #8df0ff)',
  sendText: '#060910',
  focusRing: '#8df0ff',
  focusMint: '#b4f0ce',
  barHeightPx: 56,
  roomGapPx: 14,
  panelRadiusPx: 22,
  tabMinHeightPx: 44,
  buttonHeightPx: 40,
});

export const OBSERVED_BRAND_SWATCHES = Object.freeze([
  { name: 'Night', hex: '#0B0E14' },
  { name: 'Slate', hex: '#151B25' },
  { name: 'Violet', hex: '#7B5CFF' },
  { name: 'Dream', hex: '#4DC9FF' },
  { name: 'Lilac', hex: '#C4A6FF' },
  { name: 'Periwinkle', hex: '#B9C6FF' },
  { name: 'Ice', hex: '#8DF0FF' },
  { name: 'Cloud', hex: '#F4F6FA' },
]);

export const OBSERVED_GRAPH_INK_TOKENS = Object.freeze({
  ink950: '#070b16',
  ink900: '#0b1020',
  ink850: '#0f1529',
  ink800: '#151c33',
  ink700: '#1f2944',
  ink500: '#4a5578',
  ink300: '#94a0c0',
  ink100: '#e4e8f4',
  focus: '#5cc8ff',
  solo: '#ffb547',
});

export const OBSERVED_SOURCE_VIEW_TOKENS = Object.freeze({
  aRgb: '92, 200, 255',
  bRgb: '255, 181, 71',
  dim: '#8b98bc',
  mid: '#94a0c0',
  hi: '#e4e8f4',
  accent: '#5cc8ff',
});

export const OBSERVED_EDITOR_LANE_TOKENS = Object.freeze({
  bg: '#0b1020',
  card: 'rgba(6, 9, 16, 0.55)',
  line: 'rgba(155, 170, 255, 0.16)',
  lineStrong: 'rgba(155, 170, 255, 0.28)',
  text: '#f4f6fa',
  muted: '#aab4d4',
  focus: '#b4f0ce',
  bad: '#ff9a9a',
  video: '#6f58e8',
  audio: '#1f9c88',
  dialogue: '#b8862b',
  overlay: '#c0507f',
  radiusPx: 10,
});

export const OFFLINE_FONT_STACKS = Object.freeze({
  // The observed declared stacks (PLAN-022 design spec section 1), with Manrope and JetBrains Mono bundled locally
  // (@fontsource, OFL-1.1, imported in src/main.tsx), so the named fonts resolve offline with no remote font request.
  studioSans: "'Segoe UI Variable Display', 'Segoe UI', 'Manrope', system-ui, -apple-system, sans-serif",
  graphSans: "'Segoe UI Variable Display', 'Segoe UI', 'Manrope', system-ui, -apple-system, sans-serif",
  mono: "'JetBrains Mono', 'Cascadia Mono', 'Cascadia Code', Consolas, ui-monospace, monospace",
  scriptMono: "'Courier Prime', 'Courier New', Consolas, ui-monospace, monospace",
});

export const SEMANTIC_ROLES = Object.freeze({
  studio: Object.freeze({
    'surface.canvas': OBSERVED_STUDIO_TOKENS.baseBg,
    'surface.panel': OBSERVED_STUDIO_TOKENS.panelBg,
    'surface.elevated': OBSERVED_STUDIO_TOKENS.cardBg,
    'text.primary': OBSERVED_STUDIO_TOKENS.textPrimary,
    'text.muted': OBSERVED_STUDIO_TOKENS.textMuted,
    'border.quiet': OBSERVED_STUDIO_TOKENS.borderQuiet,
    'action.primary': OBSERVED_STUDIO_TOKENS.primaryGradient,
    'focus.ring': OBSERVED_STUDIO_TOKENS.focusRing,
    'selection.active': '#7B5CFF',
    'status.ok': '#b5f1d1',
    'status.warn': '#ffd58a',
    'status.failed': '#ff9f9f',
    'category.cast': '#4dc9ff',
    'category.location': '#7b5cff',
    'category.prop': '#c4a6ff',
  }),
  graph: Object.freeze({
    'surface.canvas': OBSERVED_GRAPH_INK_TOKENS.ink950,
    'surface.panel': OBSERVED_GRAPH_INK_TOKENS.ink900,
    'surface.elevated': OBSERVED_GRAPH_INK_TOKENS.ink850,
    'text.primary': OBSERVED_GRAPH_INK_TOKENS.ink100,
    'text.muted': OBSERVED_GRAPH_INK_TOKENS.ink300,
    'border.quiet': OBSERVED_GRAPH_INK_TOKENS.ink700,
    'action.primary': OBSERVED_GRAPH_INK_TOKENS.focus,
    'focus.ring': OBSERVED_GRAPH_INK_TOKENS.focus,
    'selection.active': OBSERVED_GRAPH_INK_TOKENS.focus,
    'status.ok': '#b5f1d1',
    'status.warn': OBSERVED_GRAPH_INK_TOKENS.solo,
    'status.failed': '#ff9f9f',
    'category.cast': 'hsl(135 80% 62%)',
    'category.location': 'hsl(275 80% 62%)',
    'category.prop': 'hsl(320 80% 62%)',
  }),
  source: Object.freeze({
    'surface.canvas': OBSERVED_GRAPH_INK_TOKENS.ink950,
    'surface.panel': OBSERVED_GRAPH_INK_TOKENS.ink900,
    'surface.elevated': OBSERVED_GRAPH_INK_TOKENS.ink850,
    'text.primary': OBSERVED_SOURCE_VIEW_TOKENS.hi,
    'text.muted': OBSERVED_SOURCE_VIEW_TOKENS.mid,
    'border.quiet': OBSERVED_GRAPH_INK_TOKENS.ink700,
    'action.primary': OBSERVED_SOURCE_VIEW_TOKENS.accent,
    'focus.ring': OBSERVED_SOURCE_VIEW_TOKENS.accent,
    'selection.active': OBSERVED_SOURCE_VIEW_TOKENS.accent,
    'status.ok': '#b5f1d1',
    'status.warn': '#ffb547',
    'status.failed': '#ff9f9f',
  }),
  editor: Object.freeze({
    'surface.canvas': OBSERVED_EDITOR_LANE_TOKENS.bg,
    'surface.panel': OBSERVED_EDITOR_LANE_TOKENS.bg,
    'surface.elevated': OBSERVED_EDITOR_LANE_TOKENS.card,
    'text.primary': OBSERVED_EDITOR_LANE_TOKENS.text,
    'text.muted': OBSERVED_EDITOR_LANE_TOKENS.muted,
    'border.quiet': OBSERVED_EDITOR_LANE_TOKENS.line,
    'action.primary': OBSERVED_STUDIO_TOKENS.primaryGradient,
    'focus.ring': OBSERVED_EDITOR_LANE_TOKENS.focus,
    'selection.active': '#ffffff',
    'status.ok': '#b5f1d1',
    'status.warn': '#ffd58a',
    'status.failed': OBSERVED_EDITOR_LANE_TOKENS.bad,
    'lane.video': OBSERVED_EDITOR_LANE_TOKENS.video,
    'lane.audio': OBSERVED_EDITOR_LANE_TOKENS.audio,
    'lane.dialogue': OBSERVED_EDITOR_LANE_TOKENS.dialogue,
    'lane.overlay': OBSERVED_EDITOR_LANE_TOKENS.overlay,
  }),
});

export const DESIGN_SYSTEM_LAYERS = Object.freeze([
  'foundations',
  'adapters',
  'primitives',
  'patterns',
  'widgets',
]);
