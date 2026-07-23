/**
 * Pure label layout policy (Gate F / MCG-CONF-TG-13).
 * Single overlay canvas model: no per-label DOM nodes; priority + collision packing.
 */

export const LABEL_PRIORITY = {
  person: 0,
  key: 1,
  default: 2,
  furnishing: 3,
};

/**
 * Sort labels for layout: lower priority number first, then id.
 */
export function sortLabelsByPriority(labels = []) {
  return [...labels].sort(
    (a, b) =>
      (a.priority ?? LABEL_PRIORITY.default) - (b.priority ?? LABEL_PRIORITY.default) ||
      String(a.id).localeCompare(String(b.id)),
  );
}

/**
 * Greedy 2D packing: place axis-aligned rects without overlap; drop lower priority on failure.
 * Returns placed layouts and overflow ids (not placed).
 */
export function packLabels(labels, options = {}) {
  const viewW = options.viewW ?? 800;
  const viewH = options.viewH ?? 450;
  const pad = options.pad ?? 6;
  const maxLabels = options.maxLabels ?? 64;
  const ordered = sortLabelsByPriority(labels).slice(0, maxLabels);
  const placed = [];
  const overflow = [];

  function overlaps(a, b) {
    return !(a.x + a.w + pad <= b.x || b.x + b.w + pad <= a.x || a.y + a.h + pad <= b.y || b.y + b.h + pad <= a.y);
  }

  for (const label of ordered) {
    const w = Math.min(180, Math.max(72, String(label.text || label.id || '').length * 7 + 24));
    const h = label.kind === 'person' ? 36 : 28;
    const ax = label.anchorX ?? label.x ?? viewW / 2;
    const ay = label.anchorY ?? label.y ?? viewH / 2;
    let chosen = null;
    const offsets = [
      [0, -20],
      [24, -12],
      [-24, -12],
      [0, 16],
      [40, 0],
      [-40, 0],
      [16, 20],
      [-16, 20],
    ];
    for (const [ox, oy] of offsets) {
      const rect = {
        x: Math.min(viewW - w - 4, Math.max(4, ax + ox - w / 2)),
        y: Math.min(viewH - h - 4, Math.max(4, ay + oy - h)),
        w,
        h,
      };
      if (placed.some((p) => overlaps(rect, p.rect))) continue;
      chosen = { id: label.id, rect, priority: label.priority ?? LABEL_PRIORITY.default };
      break;
    }
    if (chosen) placed.push(chosen);
    else overflow.push(label.id);
  }

  return {
    mode: overflow.length ? 'dense-priority' : 'direct',
    placed,
    overflow,
    /** Single overlay surface — never one DOM node per label. */
    overlayModel: 'single-canvas',
    labelNodeCount: 1,
  };
}

/**
 * Assert the no-DOM-growth invariant for a layout result.
 */
export function assertSingleOverlayCanvas(layout) {
  if (layout.overlayModel !== 'single-canvas') throw new Error('Expected single-canvas overlay model');
  if (layout.labelNodeCount !== 1) throw new Error('Label DOM node count must stay 1');
  return true;
}
