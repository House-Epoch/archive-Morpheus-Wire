// Proof: three different-size/format pages -> buildComicZip -> read the zip back and compare sizes and formats.
//   node studio/proof/comic-export.mjs
import { createWriteStream } from 'node:fs';
import { mkdir, readFile, readdir, rm, writeFile } from 'node:fs/promises';
import { execFileSync } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { PDFDocument } from 'pdf-lib';
import sharp from 'sharp';
import { buildComicZip } from '../comic.mjs';

const HP = fileURLToPath(new URL('../..', import.meta.url));
const fix = path.join(HP, 'logs', 'fixtures', 'comic');
const out = path.join(HP, 'logs', 'proof');
const zipPath = path.join(out, 'comic-export.zip');
const dir = path.join(out, 'comic-export');
await rm(dir, { recursive: true, force: true });
await mkdir(fix, { recursive: true }); await mkdir(dir, { recursive: true });

const page = (w, h, n, a, b) => sharp(Buffer.from(`<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}">
  <defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${a}"/><stop offset="1" stop-color="${b}"/></linearGradient></defs>
  <rect width="${w}" height="${h}" fill="url(#g)"/><rect x="40" y="40" width="${w - 80}" height="${h - 80}" fill="none" stroke="#fff" stroke-width="12"/>
  <circle cx="${w / 2}" cy="${h / 2}" r="${w / 4}" fill="#000" fill-opacity=".35"/>
  <text x="${w / 2}" y="${h / 2 + w / 8}" font-size="${w / 3}" font-family="Arial" font-weight="bold" fill="#fff" text-anchor="middle">${n}</text></svg>`));
const specs = [
  { name: 'page-a.png', w: 1024, h: 1536, fmt: 'png', make: p => page(1024, 1536, 1, '#d7263d', '#f46036').png().toFile(p) },
  { name: 'page-b.jpg', w: 1024, h: 1536, fmt: 'jpeg', make: p => page(1024, 1536, 2, '#1b998b', '#2e294e').jpeg({ quality: 90 }).toFile(p) },
  { name: 'page-c.webp', w: 832, h: 1248, fmt: 'webp', make: p => page(832, 1248, 3, '#3a86ff', '#ffbe0b').webp({ quality: 90 }).toFile(p) },
];
for (const s of specs) { s.file = path.join(fix, s.name); await s.make(s.file); }

const result = await buildComicZip(specs.map(s => ({ file: s.file })), createWriteStream(zipPath));
console.log('buildComicZip ->', JSON.stringify(result));

// Relative paths + cwd: GNU tar on PATH reads "C:" as a host and cannot read zip; use Windows bsdtar.
const tar = args => execFileSync(path.join(process.env.SystemRoot || 'C:/Windows', 'System32', 'tar.exe'), args, { cwd: out }).toString();
tar(['-xf', 'comic-export.zip', '-C', 'comic-export']);
const entries = [...(await readdir(dir)), ...(await readdir(path.join(dir, 'pages'))).map(f => 'pages/' + f)];
console.log('zip entries:', entries.join(', '));
console.log('tar -tvf:\n' + tar(['-tvf', 'comic-export.zip']).trim());

let bad = 0;
const check = (label, ok, detail) => { console.log((ok ? 'PASS ' : 'FAIL ') + label + ' ' + detail); if (!ok) bad++; };
check('page count', result.pages === 3, String(result.pages));
const pdf = await PDFDocument.load(await readFile(path.join(dir, 'comic.pdf')));
check('pdf page count', pdf.getPageCount() === specs.length, String(pdf.getPageCount()));
for (const [i, s] of specs.entries()) {
  const { width, height } = pdf.getPage(i).getSize();
  check(`pdf page ${i + 1} size`, width === s.w && height === s.h, `${width}x${height} (source ${s.fmt} ${s.w}x${s.h})`);
  const f = path.join(dir, 'pages', `page-${String(i + 1).padStart(3, '0')}.png`);
  const m = await sharp(f).metadata();
  check(`page-${String(i + 1).padStart(3, '0')}.png`, m.format === 'png' && m.width === s.w && m.height === s.h, `${m.format} ${m.width}x${m.height}`);
}
// PNG source must be kept byte-for-byte.
const same = Buffer.compare(await readFile(specs[0].file), await readFile(path.join(dir, 'pages', 'page-001.png'))) === 0;
check('png source byte-for-byte', same, String(same));
console.log(bad ? `FAILED (${bad})` : 'ALL PASS');
process.exit(bad ? 1 : 0);
