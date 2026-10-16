// The Morpheus mark as raster files and a favicon, for hosts and browsers that do not take SVG (ChatGPT shows a blank
// plugin tile for an SVG-only icon). Built from the one silhouette by scripts/brand.mjs; served in front of the core.
import { readFileSync, readdirSync } from 'node:fs';
import express from 'express';

const dir = new URL('./brand/', import.meta.url);
const files = new Map([
  ['/favicon.ico', ['favicon.ico', 'image/x-icon']],
  ['/brand/favicon.ico', ['favicon.ico', 'image/x-icon']],
  ['/brand/morpheus-icon.svg', ['morpheus-icon.svg', 'image/svg+xml']],
  ['/brand/morpheus-mark-gradient.svg', ['morpheus-mark-gradient.svg', 'image/svg+xml']],
  ...readdirSync(new URL('png/', dir)).filter(f => f.endsWith('.png')).map(f => ['/brand/png/' + f, ['png/' + f, 'image/png']]),
].map(([path, [file, type]]) => [path, { body: readFileSync(new URL(file, dir)), type }]));

export const brandPaths = [...files.keys()];

export function withBrand(app) {
  const outer = express();
  outer.disable('x-powered-by');
  outer.get([...files.keys()], (q, s) => {
    const f = files.get(q.path);
    s.set('Cache-Control', 'public, max-age=86400').set('Access-Control-Allow-Origin', '*').type(f.type).send(f.body);
  });
  outer.use(app);
  return outer;
}
