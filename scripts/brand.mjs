// Builds every raster and colour variant of the Morpheus mark from the one silhouette, src/brand/morpheus-mark-white.svg
// (a single closed loop, heavier on the outer sides, tapering into the bottom tips). Run after changing that file:
//   node scripts/brand.mjs
// Writes src/brand/morpheus-mark-gradient.svg (the in-app mark, website gradient), src/brand/morpheus-icon.svg (the app
// tile: the gradient mark on the website's navy), PNGs of each under src/brand/png/, and src/brand/favicon.ico.
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { Resvg } from '@resvg/resvg-js';

const dir = new URL('../src/brand/', import.meta.url);
const white = readFileSync(new URL('morpheus-mark-white.svg', dir), 'utf8');
const paths = white.match(/<path [^>]*\/>/g).join('\n    ');
const gradient = '<linearGradient id="mw" gradientUnits="userSpaceOnUse" x1="8" y1="50" x2="92" y2="50">'
  + '<stop offset="0" stop-color="#c4a6ff"/><stop offset=".55" stop-color="#b9c6ff"/><stop offset="1" stop-color="#8df0ff"/></linearGradient>';

const mark = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" width="512" height="512">
  <title>Morpheus Wire</title>
  <defs>${gradient}</defs>
  <g fill="none" stroke="url(#mw)" stroke-linecap="round" stroke-linejoin="round">
    ${paths}
  </g>
</svg>
`;
// The tile: navy ground with the website's violet glow, the mark at 66% in the middle.
const icon = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" width="512" height="512">
  <title>Morpheus Wire</title>
  <defs>${gradient}<radialGradient id="glow" cx="50" cy="56" r="46" gradientUnits="userSpaceOnUse"><stop offset="0" stop-color="#2a1f63"/><stop offset="1" stop-color="#05070b" stop-opacity="0"/></radialGradient></defs>
  <rect width="100" height="100" rx="22" fill="#070a12"/>
  <rect width="100" height="100" rx="22" fill="url(#glow)"/>
  <rect x=".5" y=".5" width="99" height="99" rx="21.5" fill="none" stroke="#9baaff" stroke-opacity=".22"/>
  <g transform="translate(17 17) scale(.66)" fill="none" stroke="url(#mw)" stroke-linecap="round" stroke-linejoin="round">
    ${paths}
  </g>
</svg>
`;
writeFileSync(new URL('morpheus-mark-gradient.svg', dir), mark);
writeFileSync(new URL('morpheus-icon.svg', dir), icon);

mkdirSync(new URL('png/', dir), { recursive: true });
const render = (svg, size) => new Resvg(svg, { fitTo: { mode: 'width', value: size }, background: 'rgba(0,0,0,0)' }).render().asPng();
const out = {};
for (const size of [16, 32, 48, 64, 128, 180, 192, 256, 512]) {
  out[size] = render(icon, size);
  writeFileSync(new URL(`png/morpheus-icon-${size}.png`, dir), out[size]);
}
for (const size of [64, 192, 512]) {
  writeFileSync(new URL(`png/morpheus-mark-white-${size}.png`, dir), render(white, size));
  writeFileSync(new URL(`png/morpheus-mark-gradient-${size}.png`, dir), render(mark, size));
}

// favicon.ico: 16, 32 and 48 px tiles, stored as PNG entries.
const sizes = [16, 32, 48];
const head = Buffer.alloc(6 + 16 * sizes.length);
head.writeUInt16LE(0, 0); head.writeUInt16LE(1, 2); head.writeUInt16LE(sizes.length, 4);
let offset = head.length;
sizes.forEach((size, i) => {
  const at = 6 + 16 * i, png = out[size];
  head.writeUInt8(size, at); head.writeUInt8(size, at + 1); head.writeUInt8(0, at + 2); head.writeUInt8(0, at + 3);
  head.writeUInt16LE(1, at + 4); head.writeUInt16LE(32, at + 6); head.writeUInt32LE(png.length, at + 8); head.writeUInt32LE(offset, at + 12);
  offset += png.length;
});
writeFileSync(new URL('favicon.ico', dir), Buffer.concat([head, ...sizes.map(s => out[s])]));
console.log('Built the gradient mark, the app tile, ' + (Object.keys(out).length + 6) + ' PNGs and favicon.ico from morpheus-mark-white.svg.');
