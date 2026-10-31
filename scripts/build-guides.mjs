// Builds the guide images every project's generations start from (EJ 2026-10-26): the cast turnaround sheet guide and the
// storyboard grids, black lines 3 px thick on white. They are shipped assets (assets/guides), built once and pinned by
// size and sha256 in src/core/compose/guides.js; nothing redraws them at run time. Run only to change a guide on purpose:
//   node scripts/build-guides.mjs        (writes the PNGs and prints the pins to paste into guides.js)
// Fonts render per machine, so a rebuild elsewhere changes the hashes: the committed files are the guides.
import { createHash } from 'node:crypto';
import { mkdir, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import sharp from 'sharp';
import { GUIDE_LINE, CAST_GUIDE_LINES, CAST_CELLS, STORYBOARD_GRIDS } from '../src/core/compose/guides.js';

const OUT = new URL('../assets/guides/', import.meta.url);
const LABEL = { fill: '#999999', font: "Inter, 'Segoe UI', Arial, sans-serif", weight: 700 };
const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;');
const text = (x, y, size, lines, gap = size * 1.2) => lines.map((l, i) => `<text x="${x}" y="${y + i * gap}" font-family="${LABEL.font}" font-size="${size}" font-weight="${LABEL.weight}" fill="${LABEL.fill}">${esc(l)}</text>`).join('');
const vline = (x, y0, y1) => `<rect x="${x}" y="${y0}" width="${GUIDE_LINE}" height="${y1 - y0}" fill="#000"/>`;
const hline = (y, x0, x1) => `<rect x="${x0}" y="${y}" width="${x1 - x0}" height="${GUIDE_LINE}" fill="#000"/>`;

// The cast sheet: the Story House frame's cells and labels (168:2247), each line 3 px, centered in the frame's 6 px gap so every
// cut box of dissect.js keeps a white pixel on both sides.
function castLines() {
  const { width: W, height: H, x, y } = CAST_GUIDE_LINES;
  let svg = hline(0, 0, W) + hline(H - GUIDE_LINE, 0, W) + vline(0, 0, H) + vline(W - GUIDE_LINE, 0, H);
  svg += vline(x.front_back, 0, H) + vline(x.back_right, 0, H);
  svg += hline(y.eyes_icon, x.back_right, W) + hline(y.icon_strip, x.back_right, W);
  return svg + vline(x.e1_e2, y.icon_strip, H) + vline(x.e2_e3, y.icon_strip, H);
}
function castGuide() {
  const { width: W, height: H } = CAST_GUIDE_LINES;
  let svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}"><rect width="100%" height="100%" fill="#fff"/>` + castLines();
  svg += text(61, 525, 48, ['A · FRONT', '648 × 1152', '9:16'], 58) + text(711, 525, 48, ['B · BACK', '648 × 1152', '9:16'], 58);
  svg += text(1330, 88, 28, ['D · EYES close-up · 752 × 197']) + text(1342, 537, 40, ['C · ICON (3/4 face)', '752 × 752 · 1:1'], 49);
  svg += text(1309, 1042, 22, ['E1 L-profile']) + text(1563, 1042, 22, ['E2 R-profile']) + text(1814, 1042, 22, ['E3 back of head']);
  return svg + '</svg>';
}
// The cast MANNEQUIN template (client spec): the same lines on white with a grey mannequin stand-in in every cell, no text. The
// stand-ins are the committed crops of assets/guides/mannequin (scripts/build-mannequin-crops.mjs); the lines go on top after the
// fills so every line stays intact and dissect.js still cuts on them. Image 1 of every cast_turnaround generation.
async function castMannequin() {
  const { width: W, height: H } = CAST_GUIDE_LINES, c = CAST_CELLS;
  const read = name => fileURLToPath(new URL('mannequin/' + name + '.jpg', OUT));
  const fill = async (name, cell, { position = 'centre', flop = false } = {}) => {
    let img = sharp(read(name));
    if (flop) img = img.flop();
    return { input: await img.resize(cell.w, cell.h, { fit: 'cover', position }).png().toBuffer(), left: cell.x, top: cell.y };
  };
  const layers = [
    await fill('front', c.front, { position: 'north' }), await fill('back', c.back, { position: 'north' }),
    await fill('eyes', c.eyes), await fill('bust', c.icon),
    await fill('profile', c.profile_left), await fill('profile', c.profile_right, { flop: true }), await fill('back_head', c.back_head),
    { input: Buffer.from(`<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}">${castLines()}</svg>`), left: 0, top: 0 },
  ];
  return sharp({ create: { width: W, height: H, channels: 3, background: '#fff' } }).composite(layers).png({ compressionLevel: 9 }).toBuffer();
}
// A storyboard grid: cols × rows cells, every cell edge a 3 px line drawn inside its own cell, no text (the cell guide writes
// each time point's text onto it per board).
function grid({ width, height, cols, rows }) {
  let svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}"><rect width="100%" height="100%" fill="#fff"/>`;
  const cw = width / cols, ch = height / rows;
  for (let i = 0; i < cols * rows; i++) {
    const x = Math.round((i % cols) * cw), y = Math.round(Math.floor(i / cols) * ch);
    const w = Math.round(((i % cols) + 1) * cw) - x, h = Math.round((Math.floor(i / cols) + 1) * ch) - y;
    svg += `<rect x="${x + GUIDE_LINE / 2}" y="${y + GUIDE_LINE / 2}" width="${w - GUIDE_LINE}" height="${h - GUIDE_LINE}" fill="none" stroke="#000" stroke-width="${GUIDE_LINE}"/>`;
  }
  return svg + '</svg>';
}

await mkdir(OUT, { recursive: true });
const builds = { cast_turnaround: ['cast-guide-2048x1152.png', castGuide()], cast_mannequin: ['cast-mannequin-2048x1152.png', null],
  ...Object.fromEntries(Object.entries(STORYBOARD_GRIDS).map(([name, g]) => [name, [g.file, grid(g)]])) };
for (const [name, [file, svg]] of Object.entries(builds)) {
  const bytes = name === 'cast_mannequin' ? await castMannequin() : await sharp(Buffer.from(svg)).png({ compressionLevel: 9 }).toBuffer();
  await writeFile(new URL(file, OUT), bytes);
  const meta = await sharp(bytes).metadata();
  console.log(name, file, meta.width + 'x' + meta.height, 'bytes', bytes.length, 'sha256', createHash('sha256').update(bytes).digest('hex'));
}
