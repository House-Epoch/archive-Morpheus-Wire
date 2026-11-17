export declare const OBSERVED_STUDIO_TOKENS: {
  readonly baseBg: '#05070b';
  readonly panelBg: '#0b1020';
  readonly cardBg: string;
  readonly barBg: string;
  readonly textPrimary: '#f4f6fa';
  readonly textMuted: '#9aa8cf';
  readonly borderQuiet: string;
  readonly borderStrong: string;
  readonly primaryGradient: string;
  readonly primaryText: '#0b0e14';
  readonly sendGradient: string;
  readonly sendText: '#060910';
  readonly focusRing: '#8df0ff';
  readonly focusMint: '#b4f0ce';
  readonly barHeightPx: 56;
  readonly roomGapPx: 14;
  readonly panelRadiusPx: 22;
  readonly tabMinHeightPx: 44;
  readonly buttonHeightPx: 40;
};

export declare const OBSERVED_BRAND_SWATCHES: ReadonlyArray<{ readonly name: string; readonly hex: string }>;

export declare const OBSERVED_GRAPH_INK_TOKENS: {
  readonly ink950: '#070b16';
  readonly ink900: '#0b1020';
  readonly ink850: '#0f1529';
  readonly ink800: '#151c33';
  readonly ink700: '#1f2944';
  readonly ink500: '#4a5578';
  readonly ink300: '#94a0c0';
  readonly ink100: '#e4e8f4';
  readonly focus: '#5cc8ff';
  readonly solo: '#ffb547';
};

export declare const OBSERVED_SOURCE_VIEW_TOKENS: {
  readonly aRgb: string;
  readonly bRgb: string;
  readonly dim: string;
  readonly mid: string;
  readonly hi: string;
  readonly accent: string;
};

export declare const OBSERVED_EDITOR_LANE_TOKENS: {
  readonly bg: '#0b1020';
  readonly card: string;
  readonly line: string;
  readonly lineStrong: string;
  readonly text: '#f4f6fa';
  readonly muted: string;
  readonly focus: '#b4f0ce';
  readonly bad: '#ff9a9a';
  readonly video: '#6f58e8';
  readonly audio: '#1f9c88';
  readonly dialogue: '#b8862b';
  readonly overlay: '#c0507f';
  readonly radiusPx: 10;
};

export declare const OFFLINE_FONT_STACKS: {
  readonly studioSans: string;
  readonly graphSans: string;
  readonly mono: string;
  readonly scriptMono: string;
};

export type DesignLook = 'studio' | 'graph' | 'source' | 'editor';
export declare const SEMANTIC_ROLES: Record<DesignLook, Readonly<Record<string, string>>>;
export declare const DESIGN_SYSTEM_LAYERS: readonly ['foundations', 'adapters', 'primitives', 'patterns', 'widgets'];
