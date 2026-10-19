/**
 * Board Export — export board frames as webp, png_zip, jpeg_zip, pdf, or mp4.
 *
 * Dependencies:
 *   - sharp (installed)
 *   - archiver + @types/archiver (npm install archiver @types/archiver)
 *   - ffmpeg on PATH (for mp4 export)
 *
 * PDF export uses Sharp to convert frames to JPEG, then builds a minimal PDF
 * with one image per page (no external PDF library needed).
 */

import { execFile } from 'node:child_process';
import { mkdir, readFile, writeFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { promisify } from 'node:util';
import { randomUUID } from 'node:crypto';
import sharp from 'sharp';
import archiver from 'archiver';
import { PassThrough } from 'node:stream';
import { eq, and, asc } from 'drizzle-orm';
import { db } from '../db/index.js';
import { points, sources } from '../db/schema.js';
import { supabase } from './supabase.js';

const execFileAsync = promisify(execFile);

// ═══════════════════════════════════════════════════════════════════════
// TYPES
// ═══════════════════════════════════════════════════════════════════════

export type ExportFormat = 'webp' | 'png_zip' | 'jpeg_zip' | 'pdf' | 'mp4';
export type Resolution = '480p' | '720p' | '1080p' | '4k';
export type Quality = 'low' | 'medium' | 'high';

export interface ExportConfig {
  format: ExportFormat;
  resolution: Resolution;
  quality: Quality;
  aspectRatio: '16:9' | '9:16' | '1:1' | '4:5';
}

export interface ExportResult {
  success: boolean;
  url: string | null;
  error: string | null;
}

// ═══════════════════════════════════════════════════════════════════════
// CONSTANTS
// ═══════════════════════════════════════════════════════════════════════

const RESOLUTIONS: Record<Resolution, { width: number; height: number }> = {
  '480p': { width: 854, height: 480 },
  '720p': { width: 1280, height: 720 },
  '1080p': { width: 1920, height: 1080 },
  '4k': { width: 3840, height: 2160 },
};

const CRF_MAP: Record<Quality, number> = {
  low: 28,
  medium: 23,
  high: 18,
};

const ASPECT_RATIOS: Record<string, { w: number; h: number }> = {
  '16:9': { w: 16, h: 9 },
  '9:16': { w: 9, h: 16 },
  '1:1': { w: 1, h: 1 },
  '4:5': { w: 4, h: 5 },
};

// ═══════════════════════════════════════════════════════════════════════
// HELPERS
// ═══════════════════════════════════════════════════════════════════════

/** Compute output dimensions from resolution + aspect ratio (even numbers for H.264). */
function resolveOutputDims(resolution: Resolution, aspectRatio: string): { width: number; height: number } {
  const base = RESOLUTIONS[resolution];
  const ar = ASPECT_RATIOS[aspectRatio] ?? ASPECT_RATIOS['16:9'];

  let width: number;
  let height: number;

  if (ar.w >= ar.h) {
    height = base.height;
    width = Math.round(height * ar.w / ar.h);
  } else {
    width = base.height; // use height value as the short edge for portrait
    height = Math.round(width * ar.h / ar.w);
  }

  // H.264 requires even dimensions
  width += width % 2;
  height += height % 2;
  return { width, height };
}

/** Download an image from URL and return as Buffer. */
async function downloadImage(url: string): Promise<Buffer> {
  const resp = await fetch(url, { signal: AbortSignal.timeout(60_000) });
  if (!resp.ok) throw new Error(`Failed to download image: HTTP ${resp.status}`);
  return Buffer.from(await resp.arrayBuffer());
}

/** Resize/pad an image to target dimensions with black letterbox bars. */
async function resizeAndPad(
  input: Buffer,
  width: number,
  height: number,
): Promise<Buffer> {
  return sharp(input)
    .resize(width, height, {
      fit: 'contain',
      background: { r: 0, g: 0, b: 0, alpha: 1 },
    })
    .toBuffer();
}

// ═══════════════════════════════════════════════════════════════════════
// COLLECT BOARD IMAGES
// ═══════════════════════════════════════════════════════════════════════

export interface BoardImage {
  pointId: string;
  ordinal: number;
  imageUrl: string;
  title: string;
}

/** Gather all board images for a source, ordered by ordinal. */
export async function collectBoardImages(sourceId: string): Promise<BoardImage[]> {
  const rows = await db
    .select({
      id: points.id,
      ordinal: points.ordinal,
      title: points.title,
      boardImageUrl: points.boardImageUrl,
      draftImageUrl: points.draftImageUrl,
    })
    .from(points)
    .where(
      and(
        eq(points.sourceId, sourceId),
        eq(points.pointClass, 'grain'),
      ),
    )
    .orderBy(asc(points.ordinal));

  const results: BoardImage[] = [];
  for (const row of rows) {
    const imageUrl = row.boardImageUrl ?? row.draftImageUrl;
    if (!imageUrl) continue;
    results.push({
      pointId: row.id,
      ordinal: row.ordinal ?? 0,
      imageUrl,
      title: row.title ?? `Frame ${row.ordinal ?? results.length + 1}`,
    });
  }

  return results;
}

// ═══════════════════════════════════════════════════════════════════════
// EXPORT BOARDS — main entry point
// ═══════════════════════════════════════════════════════════════════════

export async function exportBoards(
  sourceId: string,
  config: ExportConfig,
): Promise<ExportResult> {
  try {
    // 1. Collect board images
    const boardImages = await collectBoardImages(sourceId);
    if (boardImages.length === 0) {
      return { success: false, url: null, error: 'No board images found for this source' };
    }

    // 2. Get projectId for storage path
    const [src] = await db
      .select({ projectId: sources.projectId })
      .from(sources)
      .where(eq(sources.id, sourceId))
      .limit(1);
    if (!src) return { success: false, url: null, error: `Source not found: ${sourceId}` };

    const projectId = src.projectId;

    // 3. Download all images
    const { width, height } = resolveOutputDims(config.resolution, config.aspectRatio);
    const frames: Array<{ label: string; buffer: Buffer }> = [];

    for (const img of boardImages) {
      try {
        const raw = await downloadImage(img.imageUrl);
        const resized = await resizeAndPad(raw, width, height);
        frames.push({
          label: `frame_${String(img.ordinal).padStart(3, '0')}`,
          buffer: resized,
        });
      } catch (err) {
        console.warn(`[BoardExport] Skipping frame ${img.pointId}: ${err}`);
      }
    }

    if (frames.length === 0) {
      return { success: false, url: null, error: 'All image downloads failed' };
    }

    // 4. Package based on format
    let data: Buffer;
    let ext: string;
    let contentType: string;

    switch (config.format) {
      case 'webp':
        ({ data, ext, contentType } = await packageWebp(frames, width, height));
        break;
      case 'png_zip':
        ({ data, ext, contentType } = await packageZip(frames, 'png'));
        break;
      case 'jpeg_zip':
        ({ data, ext, contentType } = await packageZip(frames, 'jpeg'));
        break;
      case 'pdf':
        ({ data, ext, contentType } = await packagePdf(frames, width, height));
        break;
      case 'mp4':
        ({ data, ext, contentType } = await packageMp4(frames, width, height, config.quality));
        break;
    }

    // 5. Upload to Supabase
    const timestamp = Date.now();
    const storagePath = `exports/${projectId}/${sourceId}/export_${timestamp}.${ext}`;

    const { error: uploadError } = await supabase.storage
      .from('generated')
      .upload(storagePath, data, { contentType, upsert: false });

    if (uploadError) {
      return { success: false, url: null, error: `Upload failed: ${uploadError.message}` };
    }

    // 6. Create signed URL (2-hour expiry)
    const { data: signedData, error: signError } = await supabase.storage
      .from('generated')
      .createSignedUrl(storagePath, 7200);

    if (signError || !signedData?.signedUrl) {
      return { success: false, url: null, error: `Signed URL failed: ${signError?.message}` };
    }

    return { success: true, url: signedData.signedUrl, error: null };
  } catch (err) {
    return {
      success: false,
      url: null,
      error: err instanceof Error ? err.message : String(err),
    };
  }
}

// ═══════════════════════════════════════════════════════════════════════
// FORMAT PACKAGERS
// ═══════════════════════════════════════════════════════════════════════

interface PackageResult {
  data: Buffer;
  ext: string;
  contentType: string;
}

/** Single WebP (1 frame) or animated WebP (multiple frames). */
async function packageWebp(
  frames: Array<{ label: string; buffer: Buffer }>,
  width: number,
  height: number,
): Promise<PackageResult> {
  if (frames.length === 1) {
    const data = await sharp(frames[0].buffer).webp({ quality: 90 }).toBuffer();
    return { data, ext: 'webp', contentType: 'image/webp' };
  }

  // Animated WebP: Sharp doesn't natively support animated WebP creation,
  // so for multiple frames we fall back to a ZIP of WebPs
  const archiverBuf = await createZipBuffer(async (archive) => {
    for (const frame of frames) {
      const webpBuf = await sharp(frame.buffer).webp({ quality: 85 }).toBuffer();
      archive.append(webpBuf, { name: `${frame.label}.webp` });
    }
  });

  return { data: archiverBuf, ext: 'zip', contentType: 'application/zip' };
}

/** ZIP of PNGs or JPEGs. */
async function packageZip(
  frames: Array<{ label: string; buffer: Buffer }>,
  imgFormat: 'png' | 'jpeg',
): Promise<PackageResult> {
  const fileExt = imgFormat === 'jpeg' ? 'jpg' : 'png';

  const data = await createZipBuffer(async (archive) => {
    for (const frame of frames) {
      let buf: Buffer;
      if (imgFormat === 'jpeg') {
        buf = await sharp(frame.buffer).jpeg({ quality: 95 }).toBuffer();
      } else {
        buf = await sharp(frame.buffer).png().toBuffer();
      }
      archive.append(buf, { name: `${frame.label}.${fileExt}` });
    }
  });

  return { data, ext: 'zip', contentType: 'application/zip' };
}

/** Helper: create a ZIP buffer using archiver. */
async function createZipBuffer(
  addEntries: (archive: archiver.Archiver) => Promise<void>,
): Promise<Buffer> {
  return new Promise<Buffer>(async (resolve, reject) => {
    const chunks: Buffer[] = [];
    const passthrough = new PassThrough();
    passthrough.on('data', (chunk: Buffer) => chunks.push(chunk));
    passthrough.on('end', () => resolve(Buffer.concat(chunks)));
    passthrough.on('error', reject);

    const archive = archiver('zip', { zlib: { level: 6 } });
    archive.on('error', reject);
    archive.pipe(passthrough);

    await addEntries(archive);
    await archive.finalize();
  });
}

/** PDF with one frame per page. Uses Sharp JPEG output + minimal PDF structure. */
async function packagePdf(
  frames: Array<{ label: string; buffer: Buffer }>,
  width: number,
  height: number,
): Promise<PackageResult> {
  // Build a minimal PDF manually — each page contains one JPEG image.
  // This avoids the pdfkit dependency while producing a valid PDF.
  const jpegBuffers: Buffer[] = [];
  for (const frame of frames) {
    const jpeg = await sharp(frame.buffer).jpeg({ quality: 95 }).toBuffer();
    jpegBuffers.push(jpeg);
  }

  const pdf = buildMinimalPdf(jpegBuffers, width, height);
  return { data: pdf, ext: 'pdf', contentType: 'application/pdf' };
}

/** Build a valid PDF containing JPEG images, one per page. */
function buildMinimalPdf(jpegs: Buffer[], width: number, height: number): Buffer {
  // PDF uses 72 DPI points; scale image to fit a page matching the frame aspect ratio
  const pageW = width * 0.5; // scale down to reasonable PDF point sizes
  const pageH = height * 0.5;

  const objects: string[] = [];
  const offsets: number[] = [];
  let body = '';

  const addObj = (content: string): number => {
    const num = objects.length + 1;
    offsets.push(body.length);
    const obj = `${num} 0 obj\n${content}\nendobj\n`;
    body += obj;
    objects.push(obj);
    return num;
  };

  // Object 1: Catalog
  const catalogId = addObj('<< /Type /Catalog /Pages 2 0 R >>');

  // Object 2: Pages (placeholder — we'll rewrite after building pages)
  const pagesPlaceholder = objects.length;
  addObj('PLACEHOLDER');

  // Build pages + image xobjects
  const pageRefs: number[] = [];

  for (let i = 0; i < jpegs.length; i++) {
    // Image XObject (stream)
    const imgLen = jpegs[i].length;
    const imgObjId = addObj(
      `<< /Type /XObject /Subtype /Image /Width ${width} /Height ${height} ` +
      `/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${imgLen} >>`,
    );

    // We need to append the stream data — PDF streams need special handling
    // Rewrite the last object to include the stream
    const streamObj =
      `${imgObjId} 0 obj\n` +
      `<< /Type /XObject /Subtype /Image /Width ${width} /Height ${height} ` +
      `/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${imgLen} >>\n` +
      `stream\n`;
    const streamEnd = `\nendstream\nendobj\n`;

    // We'll handle binary concatenation at the end
    // For now track object positions differently

    // Page content stream: draw image scaled to page
    const contentStr = `q ${pageW} 0 0 ${pageH} 0 0 cm /Img${i} Do Q`;
    const contentId = addObj(
      `<< /Length ${contentStr.length} >>\nstream\n${contentStr}\nendstream`,
    );

    // Page object
    const pageId = addObj(
      `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${pageW} ${pageH}] ` +
      `/Contents ${contentId} 0 R /Resources << /XObject << /Img${i} ${imgObjId} 0 R >> >> >>`,
    );
    pageRefs.push(pageId);
  }

  // Rewrite Pages object
  const kids = pageRefs.map((id) => `${id} 0 R`).join(' ');
  const pagesContent = `<< /Type /Pages /Kids [${kids}] /Count ${jpegs.length} >>`;
  // Rebuild body with corrected Pages object
  objects[pagesPlaceholder] = `2 0 obj\n${pagesContent}\nendobj\n`;

  // Rebuild body and offsets from objects
  let finalBody = '';
  const finalOffsets: number[] = [];
  for (const obj of objects) {
    finalOffsets.push(finalBody.length);
    finalBody += obj;
  }

  // For the minimal PDF without binary streams, we need to handle JPEG data.
  // Instead of embedding binary in the text body, we'll build the PDF as a Buffer.
  const headerBuf = Buffer.from('%PDF-1.4\n');
  const bodyParts: Buffer[] = [headerBuf];
  const objPositions: number[] = [];
  let pos = headerBuf.length;

  for (let i = 0; i < jpegs.length; i++) {
    const jpeg = jpegs[i];

    // Image XObject
    objPositions.push(pos);
    const imgObjNum = 3 + i * 3; // objects: 1=catalog, 2=pages, then per-frame: img, content, page
    const imgHeader = Buffer.from(
      `${imgObjNum} 0 obj\n` +
      `<< /Type /XObject /Subtype /Image /Width ${width} /Height ${height} ` +
      `/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${jpeg.length} >>\n` +
      `stream\n`,
    );
    const imgFooter = Buffer.from(`\nendstream\nendobj\n`);
    bodyParts.push(imgHeader, jpeg, imgFooter);
    pos += imgHeader.length + jpeg.length + imgFooter.length;

    // Content stream
    objPositions.push(pos);
    const contentObjNum = imgObjNum + 1;
    const contentStr = `q ${pageW} 0 0 ${pageH} 0 0 cm /Img${i} Do Q`;
    const contentBuf = Buffer.from(
      `${contentObjNum} 0 obj\n` +
      `<< /Length ${contentStr.length} >>\nstream\n${contentStr}\nendstream\nendobj\n`,
    );
    bodyParts.push(contentBuf);
    pos += contentBuf.length;

    // Page object
    objPositions.push(pos);
    const pageObjNum = contentObjNum + 1;
    const pageBuf = Buffer.from(
      `${pageObjNum} 0 obj\n` +
      `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${pageW} ${pageH}] ` +
      `/Contents ${contentObjNum} 0 R ` +
      `/Resources << /XObject << /Img${i} ${imgObjNum} 0 R >> >> >>\n` +
      `endobj\n`,
    );
    bodyParts.push(pageBuf);
    pos += pageBuf.length;
  }

  // Now write Catalog (obj 1) and Pages (obj 2) at the start — but we already have header.
  // Actually, let's rebuild properly: header, then catalog, pages, then per-frame objects.

  const pdfParts: Buffer[] = [Buffer.from('%PDF-1.4\n')];
  const xrefPositions: number[] = [];
  let offset = pdfParts[0].length;

  // Object 1: Catalog
  xrefPositions.push(offset);
  const catalogBuf = Buffer.from(`1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n`);
  pdfParts.push(catalogBuf);
  offset += catalogBuf.length;

  // Object 2: Pages
  xrefPositions.push(offset);
  const pageKids = jpegs.map((_, i) => `${5 + i * 3} 0 R`).join(' ');
  const pagesBuf = Buffer.from(
    `2 0 obj\n<< /Type /Pages /Kids [${pageKids}] /Count ${jpegs.length} >>\nendobj\n`,
  );
  pdfParts.push(pagesBuf);
  offset += pagesBuf.length;

  // Per-frame objects: img(3+i*3), content(4+i*3), page(5+i*3)
  for (let i = 0; i < jpegs.length; i++) {
    const jpeg = jpegs[i];
    const imgNum = 3 + i * 3;
    const contentNum = 4 + i * 3;
    const pageNum = 5 + i * 3;

    // Image XObject
    xrefPositions.push(offset);
    const ih = Buffer.from(
      `${imgNum} 0 obj\n` +
      `<< /Type /XObject /Subtype /Image /Width ${width} /Height ${height} ` +
      `/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${jpeg.length} >>\n` +
      `stream\n`,
    );
    const iFooter = Buffer.from(`\nendstream\nendobj\n`);
    pdfParts.push(ih, jpeg, iFooter);
    offset += ih.length + jpeg.length + iFooter.length;

    // Content stream
    xrefPositions.push(offset);
    const cs = `q ${pageW} 0 0 ${pageH} 0 0 cm /Img${i} Do Q`;
    const cb = Buffer.from(
      `${contentNum} 0 obj\n<< /Length ${cs.length} >>\nstream\n${cs}\nendstream\nendobj\n`,
    );
    pdfParts.push(cb);
    offset += cb.length;

    // Page
    xrefPositions.push(offset);
    const pb = Buffer.from(
      `${pageNum} 0 obj\n` +
      `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${pageW} ${pageH}] ` +
      `/Contents ${contentNum} 0 R ` +
      `/Resources << /XObject << /Img${i} ${imgNum} 0 R >> >> >>\n` +
      `endobj\n`,
    );
    pdfParts.push(pb);
    offset += pb.length;
  }

  // Xref table
  const xrefOffset = offset;
  const totalObjs = 2 + jpegs.length * 3; // catalog + pages + 3 per frame
  const xrefLines = [`xref\n0 ${totalObjs + 1}\n0000000000 65535 f \n`];
  for (const xpos of xrefPositions) {
    xrefLines.push(`${String(xpos).padStart(10, '0')} 00000 n \n`);
  }
  const xrefBuf = Buffer.from(xrefLines.join(''));
  pdfParts.push(xrefBuf);

  // Trailer
  const trailerBuf = Buffer.from(
    `trailer\n<< /Size ${totalObjs + 1} /Root 1 0 R >>\n` +
    `startxref\n${xrefOffset}\n%%EOF\n`,
  );
  pdfParts.push(trailerBuf);

  return Buffer.concat(pdfParts);
}

/** MP4 via ffmpeg — 3 seconds per frame, H.264. */
async function packageMp4(
  frames: Array<{ label: string; buffer: Buffer }>,
  width: number,
  height: number,
  quality: Quality,
): Promise<PackageResult> {
  const crf = CRF_MAP[quality];
  const tmpDir = join(tmpdir(), `board-export-${randomUUID()}`);
  await mkdir(tmpDir, { recursive: true });

  try {
    // Write frames as numbered PNGs
    for (let i = 0; i < frames.length; i++) {
      const pngBuf = await sharp(frames[i].buffer).png().toBuffer();
      await writeFile(join(tmpDir, `frame_${String(i).padStart(3, '0')}.png`), pngBuf);
    }

    const outputPath = join(tmpDir, 'output.mp4');
    const vf = `scale=${width}:${height}:force_original_aspect_ratio=decrease,` +
      `pad=${width}:${height}:(ow-iw)/2:(oh-ih)/2:black`;

    await execFileAsync('ffmpeg', [
      '-y',
      '-framerate', '1/3',
      '-i', join(tmpDir, 'frame_%03d.png'),
      '-c:v', 'libx264',
      '-crf', String(crf),
      '-pix_fmt', 'yuv420p',
      '-vf', vf,
      '-movflags', '+faststart',
      outputPath,
    ], { timeout: 300_000 });

    const data = await readFile(outputPath);
    return { data, ext: 'mp4', contentType: 'video/mp4' };
  } finally {
    await rm(tmpDir, { recursive: true, force: true }).catch(() => {});
  }
}
