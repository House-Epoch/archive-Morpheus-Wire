// The installed app's origin, app://studio: UI files from dist and project
// media from verified local project folders. Byte ranges let video seek.
const fs = require('node:fs');
const path = require('node:path');
const { Readable } = require('node:stream');

const TYPES = {
  '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json',
  '.svg': 'image/svg+xml', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp',
  '.gif': 'image/gif', '.ico': 'image/x-icon', '.woff2': 'font/woff2', '.woff': 'font/woff', '.mp4': 'video/mp4',
  '.webm': 'video/webm', '.mov': 'video/quicktime', '.mp3': 'audio/mpeg', '.wav': 'audio/wav', '.m4a': 'audio/mp4',
  '.md': 'text/markdown', '.pdf': 'application/pdf', '.txt': 'text/plain',
};

const notFound = () => new Response('Not found', { status: 404 });

function fileResponse(file, rangeHeader) {
  const size = fs.statSync(file).size;
  const headers = { 'Content-Type': TYPES[path.extname(file).toLowerCase()] || 'application/octet-stream', 'Accept-Ranges': 'bytes' };
  const range = /^bytes=(\d*)-(\d*)$/.exec(rangeHeader || '');
  if (range && (range[1] || range[2]) && size > 0) {
    let start = range[1] ? Number(range[1]) : size - Number(range[2]);
    let end = range[1] && range[2] ? Math.min(Number(range[2]), size - 1) : size - 1;
    start = Math.max(0, start);
    if (start > end || start >= size) return new Response(null, { status: 416, headers: { 'Content-Range': `bytes */${size}` } });
    return new Response(Readable.toWeb(fs.createReadStream(file, { start, end })), {
      status: 206, headers: { ...headers, 'Content-Range': `bytes ${start}-${end}/${size}`, 'Content-Length': String(end - start + 1) },
    });
  }
  return new Response(Readable.toWeb(fs.createReadStream(file)), { status: 200, headers: { ...headers, 'Content-Length': String(size) } });
}

/** Resolve one app:// request. `mediaFile(url)` is the project-media containment check. */
function handleAppRequest(request, { distDir, mediaFile }) {
  const rawPath = /^app:\/\/[^/?#]+([^?#]*)/i.exec(request.url)?.[1] || '/';
  if (/^\/(?:api|bridge)\/projects\//.test(rawPath)) {
    const file = mediaFile(`http://localhost${rawPath}`);
    return file ? fileResponse(file, request.headers.get('range')) : notFound();
  }
  let pathname;
  try { pathname = decodeURIComponent(rawPath); } catch { return notFound(); }
  const root = path.resolve(distDir);
  let target = path.resolve(root, '.' + (pathname === '/' ? '/index.html' : pathname));
  if (target !== root && !target.startsWith(root + path.sep)) return notFound();
  // Client-side routes have no file; they get the app shell.
  if (!fs.existsSync(target) || !fs.statSync(target).isFile()) {
    if (path.extname(pathname)) return notFound();
    target = path.join(root, 'index.html');
  }
  return fileResponse(target, request.headers.get('range'));
}

module.exports = { handleAppRequest };
