import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { composeStyleSheet, styleBand } from './style-sheet.mjs';

const tile = color => sharp({ create: { width: 400, height: 300, channels: 3, background: color } }).png().toBuffer();

test('the style reference sheet is 16:9, six cells, with the STYLE REFERENCE band through the middle', async () => {
  const pics = await Promise.all(['#c33', '#3c3', '#33c'].map(tile));
  const png = await composeStyleSheet(pics);
  const meta = await sharp(png).metadata();
  assert.equal(meta.format, 'png');
  assert.deepEqual([meta.width, meta.height], [1920, 1080]);
  // The band: black, with yellow STYLE REFERENCE text, on the diagonal through the centre.
  const svg = styleBand(1920, 1080);
  assert.match(svg, /fill="#000"/);
  assert.match(svg, /fill="#ffd400">STYLE REFERENCE</);
  assert.match(svg, /rotate\(-29\.\d+ 960 540\)/);
  // The centre pixel sits on the band (black or yellow), not on a picture.
  const { data } = await sharp(png).extract({ left: 960, top: 540, width: 1, height: 1 }).raw().toBuffer({ resolveWithObject: true });
  const [r, g, b] = data;
  assert.ok((r < 40 && g < 40 && b < 40) || (r > 200 && g > 170 && b < 80), `centre is band, got ${r},${g},${b}`);
  await assert.rejects(composeStyleSheet([]), /no_pictures/);
});
