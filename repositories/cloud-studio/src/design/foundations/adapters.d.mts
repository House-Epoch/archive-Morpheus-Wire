import type { DesignLook } from './tokens.mjs';

export interface GraphThemePayload {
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

export declare function toGraphThemeAdapter(
  look?: DesignLook,
  options?: { reducedMotion?: boolean },
): GraphThemePayload;

export declare function toSourceViewVars(look?: DesignLook): Record<string, string>;
