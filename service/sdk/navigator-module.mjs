import { readFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';

// The Graph Navigator for host pages: the ES module and stylesheet built by display/graph-navigator/vite.module.config.ts,
// served at /sdk/navigator/. A host (Morpheus Studio) imports this module, so it shows exactly the navigator this service
// ships. The files are read once and answered with an ETag and no-cache, so a host always revalidates against the
// deployed build. A checkout without the build answers 404 NAVIGATOR_NOT_BUILT (build it with npm run build:module).
export const NAVIGATOR_PATH = '/sdk/navigator/';
const TYPES = { 'graph-navigator.js': 'text/javascript; charset=utf-8', 'graph-navigator.css': 'text/css; charset=utf-8' };

export function navigatorModule({ dir = new URL('../../dist/navigator/', import.meta.url), headers = {} } = {}) {
  const files = new Map();
  const load = async name => {
    if (files.has(name)) return files.get(name);
    const body = await readFile(new URL(name, dir));
    const file = { body, etag: '"' + createHash('sha256').update(body).digest('base64url').slice(0, 32) + '"' };
    files.set(name, file);
    return file;
  };
  return async function serve(req, res, path) {
    const name = path.slice(NAVIGATOR_PATH.length);
    const json = (status, error) => { res.writeHead(status, { 'Content-Type': 'application/json', ...headers }); res.end(JSON.stringify({ error })); };
    if (!Object.hasOwn(TYPES, name)) return json(404, 'NOT_FOUND');
    let file;
    try { file = await load(name); }
    catch (e) { if (e?.code === 'ENOENT') return json(404, 'NAVIGATOR_NOT_BUILT'); throw e; }
    const head = { 'Content-Type': TYPES[name], 'Cache-Control': 'no-cache', ETag: file.etag, ...headers };
    if (req.headers['if-none-match'] === file.etag) { res.writeHead(304, head); return res.end(); }
    res.writeHead(200, { ...head, 'Content-Length': file.body.length });
    res.end(req.method === 'HEAD' ? undefined : file.body);
  };
}
