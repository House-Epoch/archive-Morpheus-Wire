// Story graph layout: one group per desktop category. Groups flow side by side and wrap onto new shelves at the
// frame's width, so the graph fits a chat column without sideways scrolling; a large category spreads over several
// sub-columns. Nodes with a linked image become framed cards; the rest are pills.
export const CATEGORY_ORDER = ['Characters', 'Places', 'Props', 'World', 'Story', 'Dialogue'];
export const COLORS = { Characters: '#c4a6ff', Places: '#8df0ff', Props: '#f3bf74', World: '#a4b5c8', Story: '#65d3ff', Dialogue: '#ffa6d2' };

const PAD = 16, HEAD = 28, CARD_W = 148, CARD_H = 116, PILL_H = 40, GAP_X = 14, GAP_Y = 12, GROUP_GAP = 22, PER_COLUMN = 4;

export function layoutGraph(nodes, assets, width) {
  const inner = Math.max(CARD_W, width - PAD * 2);
  const maxCols = Math.max(1, Math.floor((inner + GAP_X) / (CARD_W + GAP_X)));
  const bands = [];
  const placed = new Map();
  let x = PAD, shelfY = PAD, shelfBottom = PAD;
  for (const category of CATEGORY_ORDER) {
    const members = nodes.filter(n => n.category === category).map(n => ({ n, asset: n.media_id ? assets.get(n.media_id) : null }));
    if (!members.length) continue;
    const cols = Math.min(maxCols, Math.max(1, Math.ceil(members.length / PER_COLUMN)));
    const groupW = cols * CARD_W + (cols - 1) * GAP_X;
    if (x > PAD && x + groupW > PAD + inner) { x = PAD; shelfY = shelfBottom + GROUP_GAP; }
    bands.push({ name: category, x, y: shelfY, count: members.length });
    let y = shelfY + HEAD;
    for (let i = 0; i < members.length; i += cols) {
      const row = members.slice(i, i + cols);
      const rowH = row.some(r => r.asset) ? CARD_H : PILL_H;
      row.forEach(({ n, asset }, j) => {
        const h = asset ? CARD_H : PILL_H;
        placed.set(n.cid, { x: x + j * (CARD_W + GAP_X), y: y + (rowH - h) / 2, w: CARD_W, h, asset });
      });
      y += rowH + GAP_Y;
    }
    shelfBottom = Math.max(shelfBottom, y - GAP_Y);
    x += groupW + GROUP_GAP;
  }
  return { bands, placed, width: Math.max(width, CARD_W + PAD * 2), height: shelfBottom + PAD };
}

// Curves leave and enter on the facing sides: top/bottom between bands, left/right within a row.
export function edgePath(a, b) {
  const ac = [a.x + a.w / 2, a.y + a.h / 2], bc = [b.x + b.w / 2, b.y + b.h / 2];
  if (Math.abs(ac[1] - bc[1]) < 4) {
    const [l, r] = a.x < b.x ? [a, b] : [b, a];
    const y = l.y + l.h / 2, x1 = l.x + l.w, x2 = r.x, dx = Math.max(20, (x2 - x1) / 2);
    const lift = r.x - l.x > l.w + 20 ? -Math.min(60, (r.x - l.x) / 6) : 0;
    return `M ${x1} ${y} C ${x1 + dx} ${y + lift}, ${x2 - dx} ${y + lift}, ${x2} ${y}`;
  }
  const [top, bottom] = ac[1] < bc[1] ? [a, b] : [b, a];
  const x1 = top.x + top.w / 2, y1 = top.y + top.h, x2 = bottom.x + bottom.w / 2, y2 = bottom.y, dy = Math.max(24, (y2 - y1) / 2);
  return `M ${x1} ${y1} C ${x1} ${y1 + dy}, ${x2} ${y2 - dy}, ${x2} ${y2}`;
}
