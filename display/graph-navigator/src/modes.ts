// View modes (Nik 2026-11-06): a toggle at the top centre of the navigator.
// - Focus (the default): the story on screen, only characters, locations, wardrobe, dialogue, actions and time points.
// - Detailed: the whole graph, every kind.
// Switching keeps the selection, the positions and the zoom; nodes the mode hides fade out, nodes it shows fade in.

export type ViewMode = 'focus' | 'detailed' | 'narrative';
export const DEFAULT_MODE: ViewMode = 'focus';
/** Client-facing names, in the toggle's order. */
export const MODE_LABELS: Record<ViewMode, string> = { focus: 'Focus', detailed: 'Detailed', narrative: 'Narrative' };
/** What each view shows (the toggle's tooltip). */
export const MODE_HINTS: Record<ViewMode, string> = {
  focus: 'Characters, locations, wardrobe, dialogue, actions and time points',
  detailed: 'Everything in the story graph, including themes, arcs and time of day',
  narrative: 'Story, characters, dialogue and time points',
};

const TIME_POINT = 'TIME_POINT';
const NARRATIVE_KINDS = /(^|\.)(story|root|cast|characters?|dialogues?)$/i;
const FOCUS_KINDS = /(^|\.)(cast|characters?|locations?|places?|settings?|wardrobes?|dialogues?|actions?)$/i;

/** Whether a node of this type shows in this mode. Time points always show. */
export const shownIn = (mode: ViewMode, type: string) => mode === 'detailed' || type === TIME_POINT || (mode === 'narrative' ? NARRATIVE_KINDS : FOCUS_KINDS).test(type || '');

/** A saved or host-given mode, else the default. */
export const asMode = (v: unknown): ViewMode => v === 'detailed' || v === 'focus' || v === 'narrative' ? v : DEFAULT_MODE;
