// Crops the six mannequin stand-ins out of the client's reference sheet (Story House (6).png, 13542x4452, bottom row
// "SOURCE STAND-INS") into assets/guides/mannequin/*.jpg. Run only to change a stand-in on purpose:
//   node scripts/build-mannequin-crops.mjs "<path to Story House (6).png>"
// Boxes are in original pixels (x0, y0, x1, y1). They were refined by finding the photo's own edge against the white page
// (first/last column and row where most pixels are not pure white), then pulled in 6 px on every side so no page or frame
// pixel is inside a crop.
import { mkdir } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import sharp from 'sharp';

export const MANNEQUIN_BOXES = Object.freeze({
  front: [198, 3282, 745, 4270],
  back: [836, 3282, 1383, 4270],
  bust: [1474, 3282, 2462, 4270],
  eyes: [2554, 3282, 4900, 4270],
  profile: [4991, 3282, 5980, 4270],
  back_head: [6071, 3282, 7060, 4270],
});
const OUT = new URL('../assets/guides/mannequin/', import.meta.url);

const src = process.argv[2];
if (!src) throw Error('usage: node scripts/build-mannequin-crops.mjs <Story House (6).png>');
await mkdir(OUT, { recursive: true });
for (const [name, [x0, y0, x1, y1]] of Object.entries(MANNEQUIN_BOXES)) {
  await sharp(src, { limitInputPixels: false }).extract({ left: x0, top: y0, width: x1 - x0, height: y1 - y0 })
    .jpeg({ quality: 90 }).toFile(fileURLToPath(new URL(name + '.jpg', OUT)));
  console.log(name, x1 - x0 + 'x' + (y1 - y0));
}
