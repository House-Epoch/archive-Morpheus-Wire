import {
  OBSERVED_GRAPH_INK_TOKENS,
  OBSERVED_SOURCE_VIEW_TOKENS,
  OBSERVED_STUDIO_TOKENS,
  OFFLINE_FONT_STACKS,
} from './tokens.mjs';

/**
 * Build explicit DOM + PixiJS theme bridge payload for Story Atom Graph Navigator.
 */
export function toGraphThemeAdapter(look = 'graph', options = {}) {
  const reducedMotion = options.reducedMotion === undefined ? undefined : Boolean(options.reducedMotion);
  const motionOverride = reducedMotion === undefined ? {} : { reducedMotion };
  if (look === 'studio') {
    return {
      bg: 0x0b1020,
      bgCss: OBSERVED_STUDIO_TOKENS.panelBg,
      panelBg: '#0d1326',
      border: '#1f2944',
      textPrimary: 0xf4f6fa,
      textPrimaryCss: OBSERVED_STUDIO_TOKENS.textPrimary,
      textMuted: OBSERVED_STUDIO_TOKENS.textMuted,
      focus: 0x8df0ff,
      focusCss: OBSERVED_STUDIO_TOKENS.focusRing,
      soloCss: OBSERVED_GRAPH_INK_TOKENS.solo,
      edgeDim: 0x64748b,
      edgeMid: 0x9fb4d8,
      edgeFocus: 0xffffff,
      dialogueBg: 0xeef0f4,
      dialogueDim: 0x8a909c,
      dialogueText: 0x161922,
      fontSans: OFFLINE_FONT_STACKS.studioSans,
      fontMono: OFFLINE_FONT_STACKS.mono,
      ...motionOverride,
    };
  }
  return {
    bg: 0x0b1020,
    bgCss: OBSERVED_GRAPH_INK_TOKENS.ink900,
    panelBg: OBSERVED_GRAPH_INK_TOKENS.ink850,
    border: OBSERVED_GRAPH_INK_TOKENS.ink700,
    textPrimary: 0xe4e8f4,
    textPrimaryCss: OBSERVED_GRAPH_INK_TOKENS.ink100,
    textMuted: OBSERVED_GRAPH_INK_TOKENS.ink300,
    focus: 0x5cc8ff,
    focusCss: OBSERVED_GRAPH_INK_TOKENS.focus,
    soloCss: OBSERVED_GRAPH_INK_TOKENS.solo,
    edgeDim: 0x64748b,
    edgeMid: 0x9fb4d8,
    edgeFocus: 0xffffff,
    dialogueBg: 0xeef0f4,
    dialogueDim: 0x8a909c,
    dialogueText: 0x161922,
    fontSans: OFFLINE_FONT_STACKS.graphSans,
    fontMono: OFFLINE_FONT_STACKS.mono,
    ...motionOverride,
  };
}

/**
 * Build scoped `--sv-*` CSS variables for Story Atom Source View.
 */
export function toSourceViewVars(look = 'source') {
  const accent = look === 'studio' ? OBSERVED_STUDIO_TOKENS.focusRing : OBSERVED_SOURCE_VIEW_TOKENS.accent;
  const hi = look === 'studio' ? OBSERVED_STUDIO_TOKENS.textPrimary : OBSERVED_SOURCE_VIEW_TOKENS.hi;
  return {
    '--sv-a': OBSERVED_SOURCE_VIEW_TOKENS.aRgb,
    '--sv-b': OBSERVED_SOURCE_VIEW_TOKENS.bRgb,
    '--sv-dim': OBSERVED_SOURCE_VIEW_TOKENS.dim,
    '--sv-mid': OBSERVED_SOURCE_VIEW_TOKENS.mid,
    '--sv-hi': hi,
    '--sv-accent': accent,
    '--sv-font': OFFLINE_FONT_STACKS.graphSans,
    '--sv-mono': OFFLINE_FONT_STACKS.mono,
  };
}
