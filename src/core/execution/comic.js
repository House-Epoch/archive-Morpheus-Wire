import { deflateRawSync, crc32 as zlibCrc32 } from 'node:zlib';
import sharp from 'sharp';
import { bytesOf, storeDerived } from '../compose/service.js';
import { linkMedia } from './links.js';

const PAGE_W = 612;
const PAGE_H = 918;

const fail = (message, status = 400) => Object.assign(new Error(message), { status });

export function orderedPages(pages = [], order = []) {
  if (!Array.isArray(pages) || !pages.length) return [];
  const byNode = new Map(pages.map(p => [p.node, p]));
  const seen = new Set();
  const out = [];
  for (const id of Array.isArray(order) ? order : []) {
    if (byNode.has(id) && !seen.has(id)) {
      seen.add(id);
      out.push(byNode.get(id));
    }
  }
  for (const p of pages) {
    if (!seen.has(p.node)) {
      seen.add(p.node);
      out.push(p);
    }
  }
  return out;
}

const slug = s => String(s || 'page').toLowerCase().replace(/[^a-z0-9_-]+/g, '-').replace(/^-+|-+$/g, '') || 'page';

function crc32(buf) {
  if (typeof zlibCrc32 === 'function') return zlibCrc32(buf) >>> 0;
  let c = 0xffffffff;
  for (let i = 0; i < buf.length; i++) {
    c ^= buf[i];
    for (let k = 0; k < 8; k++) c = (c >>> 1) ^ (0xedb88320 & -(c & 1));
  }
  return (c ^ 0xffffffff) >>> 0;
}

// Build a multi-page PDF (612x918 2:3 comic trim) with each page's image scaled and centered.
export async function buildComicPdf(pages = []) {
  if (!Array.isArray(pages) || !pages.length) throw fail('comic_pages_empty');
  const prepared = [];
  for (const p of pages) {
    if (!Buffer.isBuffer(p?.bytes) || !p.bytes.length) throw fail('comic_page_empty:' + (p?.node || 'unknown'));
    const img = sharp(p.bytes);
    const meta = await img.metadata();
    const w = meta.width || PAGE_W;
    const h = meta.height || PAGE_H;
    const jpeg = await img.jpeg({ quality: 92 }).toBuffer();
    const scale = Math.min(PAGE_W / w, PAGE_H / h);
    const drawW = Number((w * scale).toFixed(2));
    const drawH = Number((h * scale).toFixed(2));
    const x = Number(((PAGE_W - drawW) / 2).toFixed(2));
    const y = Number(((PAGE_H - drawH) / 2).toFixed(2));
    prepared.push({ jpeg, w, h, drawW, drawH, x, y });
  }

  // Object numbering:
  // 1: Catalog
  // 2: Pages
  // For page i (0..N-1):
  //   pageObj = 3 + i * 3
  //   contentObj = 4 + i * 3
  //   imageObj = 5 + i * 3
  const objects = [];
  const addObj = (id, bodyBuffer) => {
    objects.push({ id, buf: Buffer.concat([Buffer.from(`${id} 0 obj\n`), bodyBuffer, Buffer.from('\nendobj\n')]) });
  };

  const kids = prepared.map((_, i) => `${3 + i * 3} 0 R`).join(' ');
  addObj(1, Buffer.from('<< /Type /Catalog /Pages 2 0 R >>'));
  addObj(2, Buffer.from(`<< /Type /Pages /Kids [ ${kids} ] /Count ${prepared.length} >>`));

  for (let i = 0; i < prepared.length; i++) {
    const p = prepared[i];
    const pageId = 3 + i * 3;
    const contentId = 4 + i * 3;
    const imageId = 5 + i * 3;
    const imName = `/Im${i + 1}`;
    const contentStream = Buffer.from(`q ${p.drawW} 0 0 ${p.drawH} ${p.x} ${p.y} cm ${imName} Do Q`);

    addObj(
      pageId,
      Buffer.from(
        `<< /Type /Page /Parent 2 0 R /MediaBox [ 0 0 ${PAGE_W} ${PAGE_H} ] /Resources << /XObject << ${imName} ${imageId} 0 R >> >> /Contents ${contentId} 0 R >>`,
      ),
    );
    addObj(
      contentId,
      Buffer.concat([Buffer.from(`<< /Length ${contentStream.length} >>\nstream\n`), contentStream, Buffer.from('\nendstream')]),
    );
    addObj(
      imageId,
      Buffer.concat([
        Buffer.from(
          `<< /Type /XObject /Subtype /Image /Width ${p.w} /Height ${p.h} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${p.jpeg.length} >>\nstream\n`,
        ),
        p.jpeg,
        Buffer.from('\nendstream'),
      ]),
    );
  }

  const header = Buffer.from('%PDF-1.4\n%\xff\xff\xff\xff\n');
  const chunks = [header];
  const offsets = [0];
  let offset = header.length;
  for (const obj of objects) {
    offsets[obj.id] = offset;
    chunks.push(obj.buf);
    offset += obj.buf.length;
  }
  const totalObjs = objects.length + 1;
  const xrefLines = [`xref\n0 ${totalObjs}\n0000000000 65535 f \n`];
  for (let id = 1; id < totalObjs; id++) {
    xrefLines.push(`${String(offsets[id]).padStart(10, '0')} 00000 n \n`);
  }
  const trailer = Buffer.from(
    xrefLines.join('') + `trailer\n<< /Size ${totalObjs} /Root 1 0 R >>\nstartxref\n${offset}\n%%EOF\n`,
  );
  chunks.push(trailer);
  return Buffer.concat(chunks);
}

// Build a standard ZIP archive containing numbered PNG pages and manifest.json.
export async function buildComicZip(pages = []) {
  if (!Array.isArray(pages) || !pages.length) throw fail('comic_pages_empty');
  const files = [];
  const manifestPages = [];
  for (let i = 0; i < pages.length; i++) {
    const p = pages[i];
    if (!Buffer.isBuffer(p?.bytes) || !p.bytes.length) throw fail('comic_page_empty:' + (p?.node || i));
    const num = String(i + 1).padStart(3, '0');
    const name = `${num}-${slug(p.title || p.node)}.png`;
    const pngBytes = await sharp(p.bytes).png().toBuffer();
    files.push({ name, data: pngBytes });
    manifestPages.push({ page: i + 1, node: p.node, title: p.title || p.node, file: name });
  }
  files.push({
    name: 'manifest.json',
    data: Buffer.from(JSON.stringify({ page_count: pages.length, pages: manifestPages }, null, 2)),
  });

  const localParts = [];
  const centralParts = [];
  let offset = 0;

  for (const file of files) {
    const nameBuf = Buffer.from(file.name, 'utf8');
    const raw = file.data;
    const compressed = deflateRawSync(raw);
    const sum = crc32(raw);

    const localHeader = Buffer.alloc(30);
    localHeader.writeUInt32LE(0x04034b50, 0);
    localHeader.writeUInt16LE(20, 4); // version needed
    localHeader.writeUInt16LE(0, 6); // flags
    localHeader.writeUInt16LE(8, 8); // method: deflate
    localHeader.writeUInt16LE(0, 10); // mod time
    localHeader.writeUInt16LE(0, 12); // mod date
    localHeader.writeUInt32LE(sum, 14);
    localHeader.writeUInt32LE(compressed.length, 18);
    localHeader.writeUInt32LE(raw.length, 22);
    localHeader.writeUInt16LE(nameBuf.length, 26);
    localHeader.writeUInt16LE(0, 28);

    const localRecord = Buffer.concat([localHeader, nameBuf, compressed]);
    localParts.push(localRecord);

    const centralHeader = Buffer.alloc(46);
    centralHeader.writeUInt32LE(0x02014b50, 0);
    centralHeader.writeUInt16LE(20, 4); // version made by
    centralHeader.writeUInt16LE(20, 6); // version needed
    centralHeader.writeUInt16LE(0, 8);
    centralHeader.writeUInt16LE(8, 10); // deflate
    centralHeader.writeUInt16LE(0, 12);
    centralHeader.writeUInt16LE(0, 14);
    centralHeader.writeUInt32LE(sum, 16);
    centralHeader.writeUInt32LE(compressed.length, 20);
    centralHeader.writeUInt32LE(raw.length, 24);
    centralHeader.writeUInt16LE(nameBuf.length, 28);
    centralHeader.writeUInt16LE(0, 30);
    centralHeader.writeUInt16LE(0, 32);
    centralHeader.writeUInt16LE(0, 34);
    centralHeader.writeUInt16LE(0, 36);
    centralHeader.writeUInt32LE(0, 38);
    centralHeader.writeUInt32LE(offset, 42);

    centralParts.push(Buffer.concat([centralHeader, nameBuf]));
    offset += localRecord.length;
  }

  const centralDir = Buffer.concat(centralParts);
  const eocd = Buffer.alloc(22);
  eocd.writeUInt32LE(0x06054b50, 0);
  eocd.writeUInt16LE(0, 4);
  eocd.writeUInt16LE(0, 6);
  eocd.writeUInt16LE(files.length, 8);
  eocd.writeUInt16LE(files.length, 10);
  eocd.writeUInt32LE(centralDir.length, 12);
  eocd.writeUInt32LE(offset, 16);
  eocd.writeUInt16LE(0, 20);

  return Buffer.concat([...localParts, centralDir, eocd]);
}

export async function exportComicBundle(ctx, p) {
  const format = p.format === 'zip' ? 'zip' : 'pdf';
  const ordered = orderedPages(p.pages || [], p.order || []);
  if (!ordered.length) throw fail('comic_pages_empty');

  const loaded = [];
  for (const page of ordered) {
    const bytes = await bytesOf(ctx, p.project_id, page.media_id, { tagged: false });
    loaded.push({ node: page.node, title: page.title || page.node, media_id: page.media_id, bytes });
  }

  const bytes = format === 'zip' ? await buildComicZip(loaded) : await buildComicPdf(loaded);
  const mime_type = format === 'zip' ? 'application/zip' : 'application/pdf';
  const filename = `comic_${p.workspace_id}.${format}`;
  const details = {
    workspace_id: p.workspace_id,
    format,
    page_count: loaded.length,
    pages: loaded.map((pg, i) => ({ page: i + 1, node: pg.node, title: pg.title, media_id: pg.media_id })),
  };

  const media_id = await storeDerived(ctx, p.project_id, {
    bytes,
    mime_type,
    filename,
    kind: 'morpheus.comic_bundle/v1',
    details,
  });
  await linkMedia(
    ctx,
    p.project_id,
    {
      node: p.workspace_id,
      media_id,
      role: 'assembly',
      slot: 'comic_' + format,
      workspace_id: p.workspace_id,
      association_meta: { format, page_count: loaded.length, idempotency_key: p.idempotency_key },
    },
    { idempotency_key: 'comic-' + format + '-' + p.idempotency_key },
  );

  return {
    project_id: p.project_id,
    workspace_id: p.workspace_id,
    media_id,
    format,
    mime_type,
    filename,
    page_count: loaded.length,
    pages: details.pages,
  };
}
