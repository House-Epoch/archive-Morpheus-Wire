const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const http = require('node:http');
const { containedProjectFile } = require('./local-projects.cjs');

function findRenderBrowser(env = process.env) {
  if (env.MORPHEUS_RENDER_BROWSER && fs.existsSync(env.MORPHEUS_RENDER_BROWSER)) return env.MORPHEUS_RENDER_BROWSER;
  // Prefer an already installed dedicated headless browser: desktop Edge starts
  // background Microsoft services even with Chromium's networking flags off.
  const cache=env.PLAYWRIGHT_BROWSERS_PATH || (env.LOCALAPPDATA && path.join(env.LOCALAPPDATA,'ms-playwright'));
  if (cache && fs.existsSync(cache)) {
    const versions=fs.readdirSync(cache).filter(n=>/^chromium_headless_shell-\d+$/.test(n)).sort((a,b)=>Number(b.split('-').at(-1))-Number(a.split('-').at(-1)));
    for (const version of versions) for (const relative of ['chrome-headless-shell-win64/chrome-headless-shell.exe','chrome-win/headless_shell.exe','chrome-headless-shell-linux64/chrome-headless-shell']) {
      const candidate=path.join(cache,version,relative);
      if(fs.existsSync(candidate))return candidate;
    }
  }
  return [env['PROGRAMFILES(X86)'] && path.join(env['PROGRAMFILES(X86)'],'Microsoft/Edge/Application/msedge.exe'),
    env.PROGRAMFILES && path.join(env.PROGRAMFILES,'Google/Chrome/Application/chrome.exe'),
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome','/usr/bin/chromium','/usr/bin/chromium-browser'].find(candidate=>candidate&&fs.existsSync(candidate));
}

function emptyTimeline() {
  return { version: 1, revision: 0, fps: 30, width: 1280, height: 720, tracks: [
    { id: 'v1', kind: 'video', name: 'Video 1', muted: false },
    { id: 'v2', kind: 'video', name: 'Video 2', muted: false },
    { id: 'a1', kind: 'audio', name: 'Audio 1', muted: false },
    { id: 'a2', kind: 'audio', name: 'Audio 2', muted: false }], clips: [] };
}
function validateTimeline(root, timeline) {
  const fail = (text) => { throw new Error(text); };
  if (timeline.version !== 1 || !Number.isInteger(timeline.revision)) fail('Unsupported timeline format.');
  for (const [key, min, max] of [['fps', 1, 60], ['width', 16, 3840], ['height', 16, 2160]]) {
    if (!Number.isInteger(timeline[key]) || timeline[key] < min || timeline[key] > max) fail(`Invalid ${key}.`);
  }
  if (timeline.width % 2 || timeline.height % 2) fail('Output dimensions must be even.');
  if (!Array.isArray(timeline.tracks) || !timeline.tracks.length || timeline.tracks.length > 32 || !Array.isArray(timeline.clips) || timeline.clips.length > 2000) fail('Invalid tracks or clips.');
  const tracks = new Map();
  for (const track of timeline.tracks) {
    if (!/^[a-zA-Z0-9_-]{1,80}$/.test(track.id) || tracks.has(track.id) || !['video', 'audio'].includes(track.kind) || typeof track.muted !== 'boolean') fail('Invalid or duplicate track.');
    tracks.set(track.id, track);
  }
  const ids = new Set();
  for (const clip of timeline.clips) {
    const track = tracks.get(clip.trackId);
    if (!track || typeof clip.id !== 'string' || !/^[a-zA-Z0-9_-]{1,80}$/.test(clip.id) || ids.has(clip.id)) fail('Invalid clip identity or track.');
    ids.add(clip.id);
    if (!['image', 'video', 'audio'].includes(clip.kind) || (track.kind === 'audio') !== (clip.kind === 'audio')) fail('Clip kind does not match track.');
    for (const key of ['start', 'trim', 'duration']) if (!Number.isInteger(clip[key]) || clip[key] < (key === 'duration' ? 1 : 0) || clip[key] > 648000) fail(`Invalid clip ${key}.`);
    if (clip.start + clip.duration > 648000 || !Number.isFinite(clip.volume) || clip.volume < 0 || clip.volume > 2) fail('Invalid clip length or volume.');
    const file = containedProjectFile(root, clip.path);
    if (!file || !/\.(png|jpe?g|webp|mp4|webm|mov|mp3|wav|m4a|ogg)$/i.test(file)) fail('Clip must reference an existing project media file.');
    if (clip.kind === 'image' && !/\.(png|jpe?g|webp)$/i.test(file)) fail('Image clip requires an image.');
  }
  return timeline;
}
function timelinePath(root) {
  const resolved = fs.realpathSync(root);
  const dir = path.join(resolved, 'video-editor');
  fs.mkdirSync(dir, { recursive: true });
  if (fs.realpathSync(dir) !== dir) throw new Error('Timeline directory must not be a link.');
  return path.join(dir, 'timeline.json');
}
function readTimeline(root) {
  const file = timelinePath(root);
  return fs.existsSync(file) ? validateTimeline(root, JSON.parse(fs.readFileSync(file, 'utf8'))) : emptyTimeline();
}
function saveTimeline(root, timeline, expectedRevision) {
  const file = timelinePath(root), lock = file + '.lock';
  let fd;
  try { fd = fs.openSync(lock, 'wx'); } catch { throw new Error('Another timeline writer is active.'); }
  try {
    const current = readTimeline(root);
    if (current.revision !== expectedRevision) throw new Error('Timeline changed on disk. Reload before saving.');
    const saved = { ...validateTimeline(root, timeline), revision: current.revision + 1 };
    const temp = file + '.' + crypto.randomUUID() + '.tmp';
    fs.writeFileSync(temp, JSON.stringify(saved, null, 2));
    fs.renameSync(temp, file);
    return saved;
  } finally { fs.closeSync(fd); fs.unlinkSync(lock); }
}
const durationOf = (timeline) => Math.max(1, ...timeline.clips.map(c => c.start + c.duration));

async function renderTimeline(root, timeline = readTimeline(root)) {
  const lock = timelinePath(root) + '.render-lock';
  let handle;
  try { handle = fs.openSync(lock, 'wx'); } catch { throw new Error('Another local render owns this project.'); }
  try { return await performRender(root, timeline); }
  finally { fs.closeSync(handle); fs.unlinkSync(lock); }
}
async function performRender(root, timeline) {
  validateTimeline(root, timeline);
  if (!timeline.clips.length) throw new Error('Add media before rendering.');
  const { bundle } = require('@remotion/bundler');
  const { selectComposition, renderMedia } = require('@remotion/renderer');
  const token = crypto.randomBytes(24).toString('hex');
  const files = new Map(timeline.clips.map(c => [c.id, containedProjectFile(root, c.path)]));
  const server = http.createServer((req, res) => {
    const url = new URL(req.url, 'http://localhost');
    const file = url.searchParams.get('token') === token ? files.get(url.pathname.slice(1)) : null;
    if (!file) { res.writeHead(404); res.end(); return; }
    const size = fs.statSync(file).size;
    const match = /^bytes=(\d+)-(\d*)$/.exec(req.headers.range || '');
    const start = match ? Number(match[1]) : 0, end = match && match[2] ? Math.min(size - 1, Number(match[2])) : size - 1;
    if (start > end) { res.writeHead(416); res.end(); return; }
    const types = {'.mp4':'video/mp4','.webm':'video/webm','.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg','.webp':'image/webp','.wav':'audio/wav','.mp3':'audio/mpeg'};
    res.writeHead(match ? 206 : 200, { 'Content-Type': types[path.extname(file)] || 'application/octet-stream', 'Access-Control-Allow-Origin': '*', 'Accept-Ranges':'bytes', 'Content-Length': end - start + 1, ...(match ? {'Content-Range':`bytes ${start}-${end}/${size}`} : {}) });
    fs.createReadStream(file, { start, end }).pipe(res);
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  try {
    const props = { timeline: { ...timeline, clips: timeline.clips.map(c => ({ ...c, src: `http://127.0.0.1:${server.address().port}/${c.id}?token=${token}` })) } };
    const serveUrl = await bundle({ entryPoint: path.resolve(__dirname, '../src/video/Root.tsx') });
    const browserExecutable = findRenderBrowser();
    if (!browserExecutable) throw new Error('Install a local Chromium browser or set MORPHEUS_RENDER_BROWSER. Rendering never downloads a browser.');
    const composition = await selectComposition({ serveUrl, id: 'MorpheusTimeline', inputProps: props, browserExecutable });
    const outputDir = path.join(fs.realpathSync(root), 'video-editor', 'renders');
    fs.mkdirSync(outputDir, { recursive: true });
    if (fs.realpathSync(outputDir) !== outputDir) throw new Error('Render directory must not be a link.');
    const outputLocation = path.join(outputDir, `cut-r${timeline.revision}-${crypto.randomUUID()}.mp4`);
    await renderMedia({ composition, serveUrl, codec: 'h264', outputLocation, inputProps: props, browserExecutable, concurrency: 2 });
    return { path: outputLocation, relativePath: path.relative(root, outputLocation).replaceAll('\\', '/'), bytes: fs.statSync(outputLocation).size, revision: timeline.revision, frames: durationOf(timeline) };
  } finally { await new Promise(resolve => server.close(resolve)); }
}
module.exports = { emptyTimeline, validateTimeline, readTimeline, saveTimeline, renderTimeline, durationOf, findRenderBrowser };
if (require.main === module) {
  const [action, root, input] = process.argv.slice(2);
  Promise.resolve().then(() => {
    if (action === 'rpc') {
      const request = JSON.parse(fs.readFileSync(0, 'utf8'));
      if (request.operation === 'timeline_read') return readTimeline(root);
      if (request.operation === 'timeline_save') return saveTimeline(root, request.timeline, request.expectedRevision);
      if (request.operation === 'timeline_render') {
        const current = readTimeline(root);
        if (current.revision !== request.expectedRevision) throw new Error('Timeline changed before rendering.');
        return renderTimeline(root, current);
      }
      throw new Error('Unknown timeline operation.');
    }
    if (action === 'read') return readTimeline(root);
    if (action === 'render') return renderTimeline(root);
    if (action === 'save') { const data = JSON.parse(fs.readFileSync(input, 'utf8')); return saveTimeline(root, data, data.revision); }
    throw new Error('Usage: node video-editor.cjs read|save|render PROJECT [TIMELINE_JSON]');
  }).then(result => process.stdout.write(JSON.stringify(result))).catch(error => { console.error(error.message); process.exitCode = 1; });
}
