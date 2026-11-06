// Clicks on the graph. One details panel (Nik 2026-10-28, restated 2026-11-06): a single click on a node selects it and pulls out
// the side panel; a double-click opens that same panel. The second click of a double-click keeps the node the first click
// selected: selecting pulls the node and its neighbours toward the centre, so the second click can land on another node or on
// nothing. opensPanel tells that second click apart.

/** Where and when a click selected a node. */
export interface ClickMark { t: number; x: number; y: number; id: string }
/** The pointer fields a click is judged by (a PointerEvent has them). */
export interface ClickPoint { timeStamp: number; clientX: number; clientY: number }

export const DOUBLE_CLICK_MS = 450;
export const DOUBLE_CLICK_PX = 12;

/** The mark a click leaves when it selected a node (none when it selected nothing). */
export const clickMark = (ev: ClickPoint, id: string | null): ClickMark | null => (id ? { t: ev.timeStamp, x: ev.clientX, y: ev.clientY, id } : null);

/**
 * Whether this click is the second click of a double-click on the node the first click selected, and so opens the side panel
 * for that node instead of selecting again: soon enough, close enough, and that node still selected.
 */
export function opensPanel(last: ClickMark | null, ev: ClickPoint, selected: string | null): boolean {
  if (!last || last.id !== selected) return false;
  const dt = ev.timeStamp - last.t;
  return dt >= 0 && dt < DOUBLE_CLICK_MS && Math.hypot(ev.clientX - last.x, ev.clientY - last.y) < DOUBLE_CLICK_PX;
}
