// Comic export (operator side): a workspace's comic pages as one PDF plus the page PNGs, in a single zip.
//   GET /studio-api/comic/:project/:workspace/pages  page list with fresh private links (for the Studio preview)
//   PUT /studio-api/comic/:project/:workspace/order  { media_ids } the person's saved page order (used by pages and zip)
//   GET /studio-api/comic/:project/:workspace/zip    comic.pdf + pages/page-001.png ... streamed as application/zip
// Pages are read as the signed-in person through studio/media.mjs, so the services enforce ownership.
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { ZipArchive } from 'archiver';
import { PDFDocument } from 'pdf-lib';
import sharp from 'sharp';
import { cachedFile, deliveredBytes, deliveryLink, listWorkspaces, mediaTools, workspaceMedia } from './media.mjs';
import { cachedMediaFile } from './state-supabase.mjs';

const HP = fileURLToPath(new URL('..', import.meta.url));
const PROJECT = /^project_[a-z0-9_]{1,160}$/;
const WORKSPACE = /^workspace_[a-z0-9_]{1,160}$/;
const MAX_PAGES = 300, MAX_PAGE_PIXELS = 64e6; // per export; one export per person at a time

/**
 * Writes the zip of the pages (reading order) to output. Returns { pages, pdf_bytes }.
 * The PDF page is exactly the image's pixel size in points with the image at 0,0, so nothing is rescaled or cropped.
 * PNG sources are stored byte-for-byte; JPEG/WebP are converted to PNG (the PDF embeds that same PNG).
 */
export async function buildComicZip(pages, output) {
  if (pages.length > MAX_PAGES) throw Object.assign(new Error('too_many_pages'), { status: 413 });
  const pdf = await PDFDocument.create();
  const pngFiles = [];
  for (const { file } of pages) {
    const raw = await readFile(file);
    const img = sharp(raw, { limitInputPixels: MAX_PAGE_PIXELS });
    const meta = await img.metadata();
    // Checked from the header for every format: PNG pages skip sharp's decode, so its own pixel limit would not apply.
    if (!(meta.width * meta.height <= MAX_PAGE_PIXELS)) throw Object.assign(new Error('page_too_large'), { status: 413 });
    // Converted pages go to disk next to their source, so the zip re-reads them instead of holding every page.
    const pngFile = meta.format === 'png' ? file : file + '.png';
    const png = meta.format === 'png' ? raw : await img.png().toBuffer();
    if (pngFile !== file) await writeFile(pngFile, png);
    const { width, height } = meta.format === 'png' ? meta : await sharp(png).metadata();
    const embedded = await pdf.embedPng(png);
    pdf.addPage([width, height]).drawImage(embedded, { x: 0, y: 0, width, height });
    pngFiles.push(pngFile);
  }
  const pdfBytes = Buffer.from(await pdf.save());

  // Only the PDF and one page at a time sit in memory; the zip itself streams to output.
  await new Promise((resolve, reject) => {
    const zip = new ZipArchive({ zlib: { level: 6 } });
    zip.on('error', reject);
    zip.on('warning', reject);
    output.on('error', reject);
    output.on('close', resolve);
    output.on('finish', resolve);
    zip.pipe(output);
    zip.append(pdfBytes, { name: 'comic.pdf' });
    pngFiles.forEach((f, i) => zip.file(f, { name: `pages/page-${String(i + 1).padStart(3, '0')}.png` }));
    zip.finalize().catch(reject);
  });
  return { pages: pages.length, pdf_bytes: pdfBytes.length };
}

/** Pages whose media_id is in order come first, in that order; the rest follow in their original order. Unknown ids are ignored. */
export function applyOrder(pages, order) {
  if (!Array.isArray(order) || !order.length) return [...pages];
  const rank = new Map();
  order.forEach(id => { if (!rank.has(id)) rank.set(id, rank.size); });
  const known = pages.filter(p => rank.has(p.media_id)).sort((a, b) => rank.get(a.media_id) - rank.get(b.media_id));
  return [...known, ...pages.filter(p => !rank.has(p.media_id))];
}

const slug = s => String(s || 'comic').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 60) || 'comic';

// db: a service-role Supabase client (studio/state-supabase.mjs). Set: page bytes are kept in the studio-cache bucket; without it
// they are cached under FILE_DIR/comic-cache.
export function registerComic(app, { personFor, mcp, recordCost, route, fail, env, store, db = null }) {
  const exporting = new Set(); // person ids with an export in flight
  const ids = req => {
    const { project, workspace } = req.params;
    if (!PROJECT.test(project)) throw fail(400, 'invalid_project');
    if (!WORKSPACE.test(workspace)) throw fail(400, 'invalid_workspace');
    return { project, workspace };
  };

  // The project's output workspaces (the Comic tab keeps the comic ones).
  app.get('/studio-api/outputs/:project/workspaces', route(async (req, res) => {
    const person = await personFor(req);
    if (!PROJECT.test(req.params.project)) throw fail(400, 'invalid_project');
    const list = await listWorkspaces(mediaTools(person, mcp), req.params.project);
    res.json({ workspaces: list.map(({ id, name, output }) => ({ id, name, output })) });
  }));

  app.get('/studio-api/comic/:project/:workspace/pages', route(async (req, res) => {
    const person = await personFor(req);
    const { project, workspace } = ids(req);
    const tools = mediaTools(person, mcp);
    const media = await workspaceMedia(tools, project, workspace);
    media.pages = applyOrder(media.pages, await store?.getComicOrder(person.id, project, workspace));
    const links = await Promise.all(media.pages.map(p => deliveryLink(tools, project, p.media_id).catch(() => null)));
    res.json({
      workspace: { id: media.workspace.id, name: media.workspace.name, output: media.workspace.output },
      pages: media.pages.map((p, i) => ({ media_id: p.media_id, index: i + 1, width: p.width, height: p.height, mime_type: p.mime_type, url: links[i]?.url ?? null })),
      expires_at: links.some(Boolean) ? Math.min(...links.filter(Boolean).map(l => l.expires_at)) : null, // earliest lapse
    });
  }));

  app.put('/studio-api/comic/:project/:workspace/order', route(async (req, res) => {
    const person = await personFor(req);
    const { project, workspace } = ids(req);
    const media_ids = await store.setComicOrder(person.id, project, workspace, req.body?.media_ids);
    res.json({ media_ids });
  }));

  app.get('/studio-api/comic/:project/:workspace/zip', route(async (req, res) => {
    const person = await personFor(req);
    const { project, workspace } = ids(req);
    if (exporting.has(person.id)) throw fail(429, 'export_running');
    exporting.add(person.id);
    try { await exportZip(person, project, workspace, res); } finally { exporting.delete(person.id); }
  }));
  async function exportZip(person, project, workspace, res) {
    const started = Date.now();
    const tools = mediaTools(person, mcp);
    const media = await workspaceMedia(tools, project, workspace);
    if (!media.pages.length) throw fail(404, 'no_pages');
    media.pages = applyOrder(media.pages, await store?.getComicOrder(person.id, project, workspace));
    // Per person: a cached page is only ever served back to someone whose own delivery lookup fetched it.
    // Supabase: the bytes are in the studio-cache bucket; this export works on scratch copies in a temporary folder removed at the end.
    const dir = db ? await mkdtemp(path.join(os.tmpdir(), 'studio-comic-')) : path.resolve(HP, env.FILE_DIR || '.data-loop', 'comic-cache', person.id, project);
    // Sequential: pages are large and links are short-lived but refreshed per download by cachedFile.
    const files = [];
    try {
      for (const p of media.pages) files.push({ file: db
        ? await cachedMediaFile({ client: db, user: person.id, project, media_id: p.media_id, mime_type: p.mime_type, dir, download: id => deliveredBytes(tools, project, id) })
        : await cachedFile(tools, project, p.media_id, dir, p.mime_type) });
      res.set({ 'Content-Type': 'application/zip', 'Content-Disposition': `attachment; filename="${slug(media.workspace.name)}-comic.zip"` });
      try { await buildComicZip(files, res); }
      catch (e) { res.destroy(e); return; } // headers are out: a clean error body is impossible, so cut the connection
    } finally { if (db) await rm(dir, { recursive: true, force: true }); }
    await recordCost({ kind: 'export', user: person.id, project, workspace, pages: files.length, ms: Date.now() - started }).catch(() => {});
  }
}
