#!/usr/bin/env node
// Rasterize public/morpheus-logo-icon.svg into transparent PNGs + favicon.ico so
// browsers that don't prefer SVG favicons (Safari < 16, some pinned-tab
// surfaces, Windows tile previews) still get the brand mark.
//
// Uses `sharp` (libvips-backed) for the rasterization, then hand-emits
// a BMP-based ICO with multiple frames. Pillow is not available in this
// repo's Python runtime on Windows ARM64; Node + sharp is already in
// node_modules so we stay within the frontend toolchain.

const fs = require('fs');
const path = require('path');
const sharp = require('sharp');

const PUBLIC_DIR = path.resolve(__dirname, '..', 'public');
const SRC_SVG = path.join(PUBLIC_DIR, 'morpheus-logo-icon.svg');
const OUT_ICO = path.join(PUBLIC_DIR, 'favicon.ico');
const OUT_APPLE = path.join(PUBLIC_DIR, 'apple-touch-icon.png');
const OUT_PNG_192 = path.join(PUBLIC_DIR, 'favicon-192.png');
const OUT_PNG_512 = path.join(PUBLIC_DIR, 'favicon-512.png');

const ICO_SIZES = [16, 32, 48, 64];

// Inset the logo so the ribbon stroke stays inside the favicon safe area
// without adding any background plate. The SVG and generated rasters should
// stay transparent.
const LOGO_INSET_RATIO = 0.09;

async function rasterize(size) {
  const inset = Math.max(1, Math.round(size * LOGO_INSET_RATIO));
  const innerSize = size - inset * 2;

  const transparentCanvas = Buffer.from(
    `<svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}" viewBox="0 0 ${size} ${size}">` +
      `</svg>`,
  );

  // Rasterize the logo at inner dimensions. Density scales the
  // rasterizer's DPI; at small sizes we still need a high density so
  // the thin ribbon strokes don't vanish.
  const logoBuffer = await sharp(SRC_SVG, { density: Math.max(72, size * 4) })
    .resize(innerSize, innerSize)
    .png({ compressionLevel: 9 })
    .toBuffer();

  return sharp(transparentCanvas)
    .composite([{ input: logoBuffer, top: inset, left: inset }])
    .png({ compressionLevel: 9 })
    .toBuffer();
}

// Build an ICO from a list of PNG buffers. Each entry in the directory
// header points at the embedded PNG frame; modern browsers read the PNG
// payload directly without needing BMP DIB encoding.
function buildIco(frames) {
  const count = frames.length;
  const headerSize = 6;
  const dirEntrySize = 16;
  const dirSize = headerSize + count * dirEntrySize;

  const header = Buffer.alloc(headerSize);
  header.writeUInt16LE(0, 0); // reserved
  header.writeUInt16LE(1, 2); // type = 1 (icon)
  header.writeUInt16LE(count, 4); // image count

  const entries = Buffer.alloc(count * dirEntrySize);
  let offset = dirSize;
  frames.forEach((f, i) => {
    const entryOff = i * dirEntrySize;
    // Widths/heights: 0 means 256 per the ICO spec.
    entries.writeUInt8(f.size >= 256 ? 0 : f.size, entryOff + 0);
    entries.writeUInt8(f.size >= 256 ? 0 : f.size, entryOff + 1);
    entries.writeUInt8(0, entryOff + 2); // palette
    entries.writeUInt8(0, entryOff + 3); // reserved
    entries.writeUInt16LE(1, entryOff + 4); // colour planes
    entries.writeUInt16LE(32, entryOff + 6); // bits per pixel
    entries.writeUInt32LE(f.buffer.length, entryOff + 8); // size in bytes
    entries.writeUInt32LE(offset, entryOff + 12); // offset to data
    offset += f.buffer.length;
  });

  return Buffer.concat([header, entries, ...frames.map((f) => f.buffer)]);
}

async function main() {
  if (!fs.existsSync(SRC_SVG)) {
    throw new Error(`Source SVG not found: ${SRC_SVG}`);
  }

  const icoFrames = [];
  for (const size of ICO_SIZES) {
    const buffer = await rasterize(size);
    icoFrames.push({ size, buffer });
    console.log(`Rasterized ${size}x${size} (${buffer.length} bytes)`);
  }
  fs.writeFileSync(OUT_ICO, buildIco(icoFrames));
  console.log(`Wrote ${OUT_ICO}`);

  const apple = await rasterize(180);
  fs.writeFileSync(OUT_APPLE, apple);
  console.log(`Wrote ${OUT_APPLE}`);

  const png192 = await rasterize(192);
  fs.writeFileSync(OUT_PNG_192, png192);
  console.log(`Wrote ${OUT_PNG_192}`);

  const png512 = await rasterize(512);
  fs.writeFileSync(OUT_PNG_512, png512);
  console.log(`Wrote ${OUT_PNG_512}`);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
