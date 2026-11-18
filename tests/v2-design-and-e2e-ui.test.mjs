import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

import {
  DESIGN_SYSTEM_LAYERS,
  OBSERVED_BRAND_SWATCHES,
  OBSERVED_EDITOR_LANE_TOKENS,
  OBSERVED_GRAPH_INK_TOKENS,
  OBSERVED_SOURCE_VIEW_TOKENS,
  OBSERVED_STUDIO_TOKENS,
  OFFLINE_FONT_STACKS,
  SEMANTIC_ROLES,
} from '../src/design/foundations/tokens.mjs';
import { toGraphThemeAdapter, toSourceViewVars } from '../src/design/foundations/adapters.mjs';
import { assertZeroGhostCopy, validateChromeCopy } from '../src/design/foundations/copyValidator.mjs';

const require = createRequire(import.meta.url);
const { chromium } = require('playwright');

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const STUDIO_ROOT = path.resolve(__dirname, '..');
const DIST_DIR = process.env.STUDIO_DIST_DIR ? path.resolve(process.env.STUDIO_DIST_DIR) : path.join(STUDIO_ROOT, 'dist');
const STORY_ATOM_ROOT = fs.existsSync(path.resolve(STUDIO_ROOT, '..', 'story-atom'))
  ? path.resolve(STUDIO_ROOT, '..', 'story-atom')
  : path.resolve(STUDIO_ROOT, '..', 'morpheus-v2-story-atom');
const NAV_DIST_DIR = path.join(STORY_ATOM_ROOT, 'dist', 'navigator');
const SV_DIST_DIR = path.join(STORY_ATOM_ROOT, 'display', 'source-view', 'dist');
const EDGE_PATH = 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe';

const MIME_TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.mjs': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.ico': 'image/x-icon',
  '.json': 'application/json; charset=utf-8',
};

const SAMPLE_GRAPH = {
  project: { id: 'project_lantern', name: 'Lantern Harbor' },
  timepoints: [
    { id: 'tp_0001', index: 0, label: 'Wet Pier', start: 0, end: 5 },
    { id: 'tp_0002', index: 1, label: 'Lighthouse Door', start: 5, end: 10 },
    { id: 'tp_0003', index: 2, label: 'Lantern Room', start: 10, end: 15 },
    { id: 'tp_0004', index: 3, label: 'Harbor Bell', start: 15, end: 20 },
  ],
  nodes: [
    { id: 'ent_mara', type: 'L4.CAST', label: 'Mara' },
    { id: 'ent_pier', type: 'L3.LOCATION', label: 'North Pier' },
    { id: 'ent_lantern', type: 'L4.PROP', label: 'Brass Lantern' },
    { id: 'dlg_1', type: 'L6.DIALOGUE', label: 'The boat is late.' },
  ],
  edges: [
    { source: 'ent_mara', target: 'tp_0001', kind: 'time_point' },
    { source: 'ent_mara', target: 'tp_0002', kind: 'time_point' },
    { source: 'ent_mara', target: 'tp_0003', kind: 'time_point' },
    { source: 'ent_pier', target: 'tp_0001', kind: 'time_point' },
    { source: 'ent_lantern', target: 'tp_0003', kind: 'time_point' },
    { source: 'dlg_1', target: 'tp_0001', kind: 'time_point' },
    { source: 'dlg_1', target: 'ent_mara', kind: 'spoken_by' },
  ],
};

function startLocalStudioServer() {
  const connections = [
    {
      connection_id: 'conn_hf_1',
      provider: 'higgsfield_api_key',
      connected: true,
      key_hint_last4: '4321',
      label: 'Studio Key',
      status: 'connected',
      updated_at: '2026-11-17T12:00:00Z',
    },
  ];

  const server = http.createServer((req, res) => {
    const reqUrl = new URL(req.url || '/', 'http://127.0.0.1');
    const pathname = reqUrl.pathname;

    // Auth / homepage API mocks
    if (pathname === '/api/config') {
      const addr = server.address();
      const port = typeof addr === 'object' && addr ? addr.port : 0;
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(
        JSON.stringify({
          supabaseUrl: `http://127.0.0.1:${port}`,
          supabaseKey: 'sb_publishable_local_test',
          termsVersion: '1',
          termsAgreement: 'I agree',
          teamDomain: 'morpheuswire.io',
          release: {
            version: '0.5.0',
            fileName: 'MorpheusWire.exe',
            sizeBytes: 1048576,
            sha256: null,
            platform: 'windows',
            available: true,
          },
        }),
      );
      return;
    }

    if (pathname === '/oauth/session') {
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ access_token: 'sa_local_test_token', expires_in: 3600 }));
      return;
    }

    if (pathname === '/api/me') {
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(
        JSON.stringify({
          email: 'director@morpheuswire.io',
          createdAt: '2026-11-01T00:00:00Z',
          lastSignInAt: '2026-11-17T00:00:00Z',
          team: false,
          accepted: true,
          acceptances: [{ version: '1', sha256: 'abc123', acceptedAt: '2026-11-01T00:00:00Z', ip: null }],
          downloads: [],
        }),
      );
      return;
    }

    if (pathname.startsWith('/api/terms/')) {
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(
        JSON.stringify({
          version: '1',
          title: 'Beta terms',
          lines: ['Internal preview access'],
          sha256: 'abc123',
          publishedAt: '2026-11-01T00:00:00Z',
        }),
      );
      return;
    }

    if (pathname === '/auth/v1/user') {
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ id: 'user-1', email: 'director@morpheuswire.io', aud: 'authenticated' }));
      return;
    }

    // Studio API mocks
    if (pathname === '/studio-api/projects') {
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(
        JSON.stringify({
          projects: [
            { project_id: 'project_lantern', name: 'Lantern Harbor', created_at: '2026-11-10T00:00:00Z' },
          ],
        }),
      );
      return;
    }

    if (pathname === '/studio-api/projects/project_lantern') {
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ project_id: 'project_lantern', name: 'Lantern Harbor' }));
      return;
    }

    if (pathname === '/studio-api/projects/project_lantern/opened') {
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ opened_at: '2026-11-17T12:00:00Z' }));
      return;
    }

    if (pathname === '/studio-api/conversations') {
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(
        JSON.stringify({
          available: true,
          default_conversation_id: 'conv_1',
          conversations: [
            {
              id: 'conv_1',
              title: 'Main cut',
              workspace_id: 'ws_comic_1',
              output: 'comic',
              aspect_ratio: '2:3',
              media_style: 'media_style_ink_wash',
            },
          ],
        }),
      );
      return;
    }

    if (pathname === '/studio-api/chat') {
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(
        JSON.stringify({
          messages: [
            { role: 'user', content: 'Mara steps onto the wet pier at dusk.', tools: [] },
            { role: 'assistant', content: 'Indexed 4 time points for Lantern Harbor.', tools: [] },
          ],
        }),
      );
      return;
    }

    if (pathname === '/studio-api/outputs/project_lantern/workspaces') {
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(
        JSON.stringify({
          workspaces: [{ id: 'ws_comic_1', name: 'Issue 1', output: 'comic' }],
        }),
      );
      return;
    }

    if (pathname === '/studio-api/v2/connections') {
      if (req.method === 'PUT') {
        let body = '';
        req.on('data', (c) => (body += c));
        req.on('end', () => {
          const parsed = JSON.parse(body || '{}');
          const masked = {
            connection_id: `conn_${parsed.provider}`,
            provider: parsed.provider,
            connected: true,
            key_hint_last4: typeof parsed.secret === 'string' ? parsed.secret.slice(-4) : null,
            label: parsed.label ?? null,
            status: 'connected',
            updated_at: new Date().toISOString(),
          };
          const idx = connections.findIndex((c) => c.provider === parsed.provider);
          if (idx >= 0) connections[idx] = masked;
          else connections.push(masked);
          res.writeHead(200, { 'Content-Type': 'application/json' });
          res.end(JSON.stringify({ connection: masked, connections }));
        });
        return;
      }
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ connections }));
      return;
    }

    if (pathname === '/studio-api/v2/projects/project_lantern/overview') {
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(
        JSON.stringify({
          projectId: 'project_lantern',
          name: 'Lantern Harbor',
          outputs: [{ id: 'ws_comic_1', name: 'Issue 1', output: 'comic_book' }],
          queue: {
            ready: [{ step_id: 'spatial_previs', destination: 'scenes', label: 'SpatialLang 3D Previs', status: 'ready', prerequisite_notice: null }],
            pending: [],
            completed: [{ step_id: 'story_intake', destination: 'story', label: 'Story Intake', status: 'completed', prerequisite_notice: null }],
            prerequisite_notices: [],
            steps: [
              { step_id: 'story_intake', destination: 'story', label: 'Story Intake', status: 'completed', prerequisite_notice: null },
              { step_id: 'spatial_previs', destination: 'scenes', label: 'SpatialLang 3D Previs', status: 'ready', prerequisite_notice: null },
            ],
          },
          spend: { usd_cap: 20, spent_usd: 0, remaining_usd: 20, by_provider: { anthropic: 0, openai: 0, higgsfield: 0 }, entries: [] },
          story: {
            source_name: 'lantern.txt',
            source_format: 'text',
            word_count: 42,
            comprehended_at: '2026-11-17T12:00:00Z',
            scenes: [{ sceneId: 'sc_01', title: 'North Pier', summary: 'Dusk arrival' }],
            characters: [{ entityId: 'ent_mara', name: 'Mara', role: 'character' }],
            locations: [{ entityId: 'ent_pier', name: 'North Pier', role: 'location' }],
            props: [{ entityId: 'ent_lantern', name: 'Brass Lantern', role: 'prop' }],
            timePoints: [{ tp_id: 'tp_0001', ordinal: 0, label: 'Wet Pier', duration_seconds: 5, duration_source: 'model_estimate', timeAnchorMode: 'opus_context' }],
          },
          cards: { starter_generated: true, items: [], alerts: [], last_validated_at: null },
          spatial: { revision: 0, stages: [], scene_graph: null, scene_jsx: '', patch_history: [], checkReport: null, assets: { locationGrid: null, blockingStill: null, previsVideo: null } },
          references: { style_collage: null, location_reference: null, entity_stamps: [] },
          production: {
            video_gate: { resolution: '720p', duration_seconds: 5, approved: false, approval_token: null, approved_at: null },
            video_quality_table: [],
            continuity_mode: 'starts',
            shot_packets: [],
            generations: [],
            balloon_patches: [],
            flipbook: {
              contract: 'media.comic_flipbook/1',
              flipbook_id: 'fb_1',
              projectId: 'project_lantern',
              outputWorkspaceId: 'ws_comic_1',
              presentation_plan_revision: 1,
              timeAnchorMode: 'opus_context',
              aspect_ratio: '2:3',
              total_duration_seconds: 5,
              pages: [{ page_shot_id: 'page_1', page_number: 1, tp_span: ['tp_0001', 'tp_0001'], duration_seconds: 5, clean_art_asset_id: 'a1', composited_asset_id: 'a1', audio_segments: [] }],
              export_formats: ['mp4', 'interactive_flipbook'],
              mp4_url: null,
            },
          },
          activity_log: [],
        }),
      );
      return;
    }

    if (pathname === '/studio-api/comic/project_lantern/ws_comic_1/pages') {
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ workspace: { id: 'ws_comic_1', name: 'Issue 1', output: 'comic' }, pages: [], expires_at: Math.floor(Date.now() / 1000) + 300 }));
      return;
    }

    if (pathname === '/studio-api/v2/projects/project_lantern/delivery') {
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(
        JSON.stringify({
          project_id: 'project_lantern',
          scorecard: { quality_score: 80, accuracy_score: 96, completion_score: 25, passed_checks: 2, total_checks: 8, checks: [] },
          deliverables: [],
          spend_receipt: { usd_cap: 20, spent_usd: 0, remaining_usd: 20, by_provider: { anthropic: 0, openai: 0, higgsfield: 0 }, entry_count: 0, redacted: true },
        }),
      );
      return;
    }

    if (pathname === '/studio-api/stream') {
      res.writeHead(200, {
        'Content-Type': 'text/event-stream',
        'Cache-Control': 'no-cache',
        Connection: 'keep-alive',
      });
      res.write(`event: snapshot\ndata: ${JSON.stringify({ revision: 'rev_1', graph: SAMPLE_GRAPH })}\n\n`);
      const keepAlive = setInterval(() => {
        if (!res.writableEnded) res.write(': ping\n\n');
      }, 15000);
      req.on('close', () => clearInterval(keepAlive));
      return;
    }

    if (pathname === '/studio-api/navigator/graph-navigator.js') {
      const buf = fs.readFileSync(path.join(NAV_DIST_DIR, 'graph-navigator.js'));
      res.writeHead(200, { 'Content-Type': 'application/javascript; charset=utf-8' });
      res.end(buf);
      return;
    }

    if (pathname === '/studio-api/navigator/graph-navigator.css') {
      const buf = fs.readFileSync(path.join(NAV_DIST_DIR, 'graph-navigator.css'));
      res.writeHead(200, { 'Content-Type': 'text/css; charset=utf-8' });
      res.end(buf);
      return;
    }

    if (pathname === '/studio-api/source-view/source-view.css') {
      const buf = fs.readFileSync(path.join(SV_DIST_DIR, 'source-view.css'));
      res.writeHead(200, { 'Content-Type': 'text/css; charset=utf-8' });
      res.end(buf);
      return;
    }

    // Dedicated interactive GraphNavigator + Input Isolation harness served from built bundle
    if (pathname === '/harness/graph-nav.html') {
      res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
      res.end(`<!doctype html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>Graph Navigator Verification Harness</title>
  <link rel="stylesheet" href="/studio-api/navigator/graph-navigator.css" />
  <link rel="stylesheet" href="/studio-api/source-view/source-view.css" />
  <style>
    html, body { margin: 0; height: 100%; background: #05070b; color: #f4f6fa; font-family: 'Segoe UI Variable Display', 'Segoe UI', system-ui, sans-serif; }
    .wrap { display: grid; grid-template-rows: auto 1fr; height: 100vh; gap: 8px; padding: 12px; box-sizing: border-box; }
    .inputs { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
    .inputs input, .inputs textarea, .inputs select, .inputs [contenteditable] {
      background: #0b1020; color: #f4f6fa; border: 1px solid rgba(155,170,255,0.35); border-radius: 6px; padding: 6px 10px; font: inherit;
    }
    #graph-host { min-height: 460px; height: 100%; border: 1px solid rgba(155,170,255,0.2); border-radius: 12px; overflow: hidden; }
  </style>
</head>
<body>
  <div class="wrap">
    <div class="inputs">
      <input id="test-input" type="text" value="scene alpha" aria-label="Test input" />
      <textarea id="test-textarea" rows="1" aria-label="Test textarea">dialogue line</textarea>
      <select id="test-select" aria-label="Test select"><option value="a">Option A</option><option value="b">Option B</option></select>
      <div id="test-editable" contenteditable="true" aria-label="Test editable">editable note</div>
    </div>
    <div id="graph-host"></div>
  </div>
  <script type="module">
    import { GraphNavigator } from '/studio-api/navigator/graph-navigator.js';
    const host = document.getElementById('graph-host');
    const nav = new GraphNavigator(host, {
      theme: ${JSON.stringify(toGraphThemeAdapter('studio'))},
    });
    window.__nav = nav;
    await nav.load(${JSON.stringify(SAMPLE_GRAPH)});
    nav.setWindow(1, 2);
  </script>
</body>
</html>`);
      return;
    }

    // Serve Studio Vite build assets from dist/
    const rel = pathname === '/' ? 'index.html' : pathname.replace(/^\/+/, '');
    const candidate = path.resolve(DIST_DIR, rel);
    if (candidate.startsWith(DIST_DIR) && fs.existsSync(candidate) && fs.statSync(candidate).isFile()) {
      const ext = path.extname(candidate).toLowerCase();
      res.writeHead(200, { 'Content-Type': MIME_TYPES[ext] || 'application/octet-stream' });
      fs.createReadStream(candidate).pipe(res);
      return;
    }

    res.writeHead(404, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ error: 'not_found', path: pathname }));
  });

  return new Promise((resolve) => {
    server.listen(0, '127.0.0.1', () => {
      const addr = server.address();
      resolve({ server, port: addr.port, origin: `http://127.0.0.1:${addr.port}` });
    });
  });
}

test('5-layer design system preserves observed Studio/Graph/Source/Editor tokens and rejects ghost/wallet copy', () => {
  assert.deepEqual(DESIGN_SYSTEM_LAYERS, ['foundations', 'adapters', 'primitives', 'patterns', 'widgets']);
  assert.equal(OBSERVED_STUDIO_TOKENS.baseBg, '#05070b');
  assert.equal(OBSERVED_STUDIO_TOKENS.panelBg, '#0b1020');
  assert.deepEqual(
    OBSERVED_BRAND_SWATCHES.map((s) => s.hex),
    ['#0B0E14', '#151B25', '#7B5CFF', '#4DC9FF', '#C4A6FF', '#B9C6FF', '#8DF0FF', '#F4F6FA'],
  );
  assert.equal(OBSERVED_GRAPH_INK_TOKENS.ink950, '#070b16');
  assert.equal(OBSERVED_GRAPH_INK_TOKENS.ink100, '#e4e8f4');
  assert.equal(OBSERVED_GRAPH_INK_TOKENS.focus, '#5cc8ff');
  assert.equal(OBSERVED_GRAPH_INK_TOKENS.solo, '#ffb547');
  assert.equal(OBSERVED_SOURCE_VIEW_TOKENS.accent, '#5cc8ff');
  assert.equal(OBSERVED_EDITOR_LANE_TOKENS.video, '#6f58e8');
  assert.equal(OBSERVED_EDITOR_LANE_TOKENS.audio, '#1f9c88');
  assert.equal(OBSERVED_EDITOR_LANE_TOKENS.dialogue, '#b8862b');
  assert.equal(OBSERVED_EDITOR_LANE_TOKENS.overlay, '#c0507f');
  assert.ok(SEMANTIC_ROLES.studio['surface.canvas']);
  assert.ok(SEMANTIC_ROLES.graph['focus.ring']);
  assert.ok(SEMANTIC_ROLES.source['text.primary']);
  assert.ok(SEMANTIC_ROLES.editor['lane.video']);
  // The observed stacks name Manrope and JetBrains Mono, now bundled locally: no remote font host anywhere in the stacks.
  assert.equal(/fonts\.googleapis/.test(Object.values(OFFLINE_FONT_STACKS).join()), false);
  assert.match(OFFLINE_FONT_STACKS.studioSans, /'Manrope'/);
  assert.match(OFFLINE_FONT_STACKS.mono, /^'JetBrains Mono'/);

  const graphTheme = toGraphThemeAdapter('studio', { reducedMotion: true });
  assert.equal(graphTheme.bgCss, '#0b1020');
  assert.equal(graphTheme.focusCss, '#8df0ff');
  assert.equal(graphTheme.reducedMotion, true);
  assert.equal(toSourceViewVars('source')['--sv-accent'], '#5cc8ff');

  // Built index.html has zero external Google Fonts links
  const builtHtml = fs.readFileSync(path.join(DIST_DIR, 'index.html'), 'utf8');
  assert.equal(/fonts\.googleapis\.com|fonts\.gstatic\.com/.test(builtHtml), false);
  const builtAssets = fs.readdirSync(path.join(DIST_DIR, 'assets'));
  assert.ok(builtAssets.some((f) => /^manrope-latin-400-normal.*\.woff2$/.test(f)), 'Manrope is bundled into the build');
  assert.ok(builtAssets.some((f) => /^jetbrains-mono-latin-400-normal.*\.woff2$/.test(f)), 'JetBrains Mono is bundled into the build');

  // Copy validator catches ghost copy and wallet chrome while leaving user story content untouched
  const bad = validateChromeCopy([
    { text: 'A project holds one story: its script, graph, video and comic.', location: 'shelf' },
    { text: 'Morpheus Wallet', location: 'header' },
    { text: 'For example: trim the first clip to five seconds.', location: 'editor' },
    { text: 'Mara steps onto the wet pier and checks her brass lantern.', location: 'story', kind: 'user_content' },
  ]);
  assert.equal(bad.valid, false);
  assert.equal(bad.violations.length, 3);
  assert.doesNotThrow(() =>
    assertZeroGhostCopy([
      { text: 'Mara steps onto the wet pier and checks her brass lantern.', kind: 'user_content' },
      { text: 'Connections & Keys', kind: 'chrome' },
      { text: 'Where to fix:', kind: 'chrome' },
    ]),
  );
});

test('real headless msedge.exe verifies desktop >=1280px & mobile <=760px, contrast, offline fonts, zero ghost copy, Pixi freeze, and arrow-key isolation (T42/T46)', async () => {
  assert.equal(fs.existsSync(EDGE_PATH), true, `Expected Edge at ${EDGE_PATH}`);
  assert.equal(fs.existsSync(path.join(DIST_DIR, 'index.html')), true, 'Studio Vite dist/ must be built first');
  assert.equal(fs.existsSync(path.join(NAV_DIST_DIR, 'graph-navigator.js')), true, 'GraphNavigator module dist/ must be built first');

  const srv = await startLocalStudioServer();
  const browser = await chromium.launch({
    executablePath: EDGE_PATH,
    headless: true,
    args: ['--no-sandbox', '--disable-gpu-sandbox'],
  });

  try {
    const context = await browser.newContext({ viewport: { width: 1280, height: 800 } });
    await context.addInitScript(() => {
      const exp = Math.floor(Date.now() / 1000) + 3600;
      localStorage.setItem(
        'sb-127-auth-token',
        JSON.stringify({
          access_token: 'local-e2e-jwt',
          refresh_token: 'local-e2e-refresh',
          expires_in: 3600,
          expires_at: exp,
          token_type: 'bearer',
          user: { id: 'user-1', aud: 'authenticated', role: 'authenticated', email: 'director@morpheuswire.io' },
        }),
      );
    });

    const page = await context.newPage();
    const consoleErrors = [];
    const pageErrors = [];
    const externalRequests = [];
    const failedLocalRequests = [];

    page.on('console', (msg) => {
      if (msg.type() === 'error') consoleErrors.push(msg.text());
    });
    page.on('pageerror', (err) => pageErrors.push(String(err)));
    page.on('request', (req) => {
      const url = req.url();
      if (!url.startsWith(srv.origin) && !url.startsWith('data:') && !url.startsWith('blob:')) {
        externalRequests.push(url);
      }
    });
    page.on('response', (res) => {
      if (res.url().startsWith(srv.origin) && res.status() >= 400 && !res.url().includes('/api/terms/')) {
        failedLocalRequests.push(`${res.status()} ${res.url()}`);
      }
    });

    // Helper: inspect rendered DOM contrast & extract visible chrome strings
    const auditVisiblePage = async (label) => {
      const audit = await page.evaluate(() => {
        const parseColor = (str) => {
          if (!str || str === 'transparent') return null;
          const m = str.match(/rgba?\((\d+(?:\.\d+)?),\s*(\d+(?:\.\d+)?),\s*(\d+(?:\.\d+)?)(?:,\s*(\d+(?:\.\d+)?))?\)/);
          if (!m) return null;
          return { r: Number(m[1]), g: Number(m[2]), b: Number(m[3]), a: m[4] === undefined ? 1 : Number(m[4]) };
        };
        const parseGradientColors = (bgImg) => {
          if (!bgImg || bgImg === 'none') return [];
          const matches = bgImg.match(/rgba?\([^)]+\)/g) || [];
          return matches.map(parseColor).filter((c) => c && c.a > 0.2);
        };
        const blend = (fg, bg) => {
          const a = fg.a;
          return {
            r: fg.r * a + bg.r * (1 - a),
            g: fg.g * a + bg.g * (1 - a),
            b: fg.b * a + bg.b * (1 - a),
            a: 1,
          };
        };
        const luminance = (c) => {
          const ch = [c.r, c.g, c.b].map((v) => {
            const s = v / 255;
            return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
          });
          return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2];
        };
        const contrastRatio = (c1, c2) => {
          const l1 = luminance(c1);
          const l2 = luminance(c2);
          return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
        };
        const effectiveBgs = (el) => {
          const chain = [];
          let cur = el;
          while (cur) {
            const cs = getComputedStyle(cur);
            const gradStops = parseGradientColors(cs.backgroundImage);
            const bg = parseColor(cs.backgroundColor);
            if (gradStops.length) {
              chain.unshift(gradStops);
            } else if (bg && bg.a > 0) {
              chain.unshift([bg]);
            }
            cur = cur.parentElement;
          }
          let candidates = [{ r: 5, g: 7, b: 11, a: 1 }];
          for (const stops of chain) {
            const next = [];
            for (const base of candidates) {
              for (const stop of stops) next.push(blend(stop, base));
            }
            candidates = next.slice(0, 8);
          }
          return candidates;
        };

        const lowContrast = [];
        const chromeTexts = [];
        const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
        let node;
        while ((node = walker.nextNode())) {
          const text = (node.nodeValue || '').trim();
          if (!text) continue;
          const el = node.parentElement;
          if (!el) continue;
          const style = getComputedStyle(el);
          if (style.display === 'none' || style.visibility === 'hidden' || Number(style.opacity) === 0) continue;
          const rect = el.getBoundingClientRect();
          if (rect.width === 0 || rect.height === 0) continue;

          // Exclude user-authored message text from chrome copy validation
          const isUserContent = Boolean(el.closest('.st-msg.is-user .st-md, .st-msg.is-user p'));
          if (!isUserContent) chromeTexts.push({ text, location: el.tagName.toLowerCase() });

          const fg = parseColor(style.color);
          if (!fg || fg.a === 0) continue;
          const bgs = effectiveBgs(el);
          let ratio = Infinity;
          for (const bg of bgs) {
            const compositedFg = blend(fg, bg);
            ratio = Math.min(ratio, contrastRatio(compositedFg, bg));
          }
          const fontSize = parseFloat(style.fontSize) || 14;
          const fontWeight = parseInt(style.fontWeight, 10) || 400;
          const isLarge = fontSize >= 24 || (fontSize >= 18.66 && fontWeight >= 700);
          const minRatio = isLarge ? 3.0 : 4.5;
          if (ratio < minRatio) {
            lowContrast.push({
              text: text.slice(0, 60),
              ratio: Number(ratio.toFixed(2)),
              minRatio,
              color: style.color,
              tag: el.tagName,
              cls: el.className,
            });
          }
        }

        for (const el of document.querySelectorAll('[placeholder],[aria-label],[title]')) {
          for (const attr of ['placeholder', 'aria-label', 'title']) {
            const v = el.getAttribute(attr);
            if (v && v.trim()) chromeTexts.push({ text: v.trim(), location: `${el.tagName.toLowerCase()}[${attr}]` });
          }
        }

        const overflowX = document.documentElement.scrollWidth > window.innerWidth + 1;
        return { lowContrast, chromeTexts, overflowX };
      });

      assert.deepEqual(audit.lowContrast, [], `[${label}] Low contrast elements found: ${JSON.stringify(audit.lowContrast)}`);
      assertZeroGhostCopy(audit.chromeTexts);
      return audit;
    };

    // 1. Desktop 1280x800: Studio Shelf
    await page.goto(`${srv.origin}/#/studio`, { waitUntil: 'networkidle' });
    await page.waitForSelector('[data-testid="studio-shelf"]');
    await page.waitForSelector('[data-testid="tape-project_lantern"]');
    await page.waitForSelector('[data-testid="byo-connections-status"]');
    assert.equal(await page.locator('[data-testid="payer-pill"]').count(), 0);
    assert.equal(await page.locator('[data-testid="wallet-panel"]').count(), 0);
    await auditVisiblePage('desktop-shelf');

    // 2. Desktop 1280x800: the room, walked through the PLAN-022 destinations, lenses and disclosures
    await page.click('[data-testid="tape-project_lantern"]');
    await page.waitForSelector('[data-testid="studio-room"]');
    await page.waitForSelector('[data-testid="dest-view-overview"]');
    const destinations = await page.$$eval('[role="tab"][id^="dest-tab-"]', (els) => els.map((e) => e.textContent));
    assert.deepEqual(destinations, ['Overview', 'Story', 'Scenes', 'References', 'Production', 'Delivery']);
    assert.match(await page.textContent('[data-testid="v2-breadcrumb"]'), /Lantern Harbor.*Project-wide/);
    await auditVisiblePage('desktop-room-overview');

    // Activity and Details are disclosures on every destination
    await page.click('[data-testid="v2-activity-toggle"]');
    await page.waitForSelector('[data-testid="v2-activity-drawer"]');
    await page.click('[data-testid="v2-details-toggle"]');
    await page.waitForSelector('[data-testid="v2-details-drawer"]');
    assert.match(await page.textContent('[data-testid="v2-details-drawer"]'), /project_lantern/);
    await page.click('[data-testid="v2-activity-toggle"]');
    await page.click('[data-testid="v2-details-toggle"]');

    // Connections & Keys under Settings: masked readback, zero wallet chrome
    await page.click('[data-testid="v2-settings-toggle"]');
    await page.click('[data-testid="v2-vault-toggle"]');
    await page.waitForSelector('[data-testid="connections-vault-panel"]');
    await page.waitForFunction(() => /Connected/.test(document.querySelector('[data-testid="vault-status-higgsfield_api_key"]')?.textContent || ''));
    assert.match((await page.textContent('[data-testid="vault-status-higgsfield_api_key"]')) || '', /Connected.*••••4321/);
    await auditVisiblePage('desktop-vault');
    await page.click('[data-testid="v2-settings-toggle"]');
    await page.click('[data-testid="v2-vault-toggle"]');

    // Story: the graph lens, then List and Timeline; the lens is in the URL and the navigator follows it
    await page.click('[data-testid="dest-tab-story"]');
    await page.waitForSelector('.sa-graph-navigator canvas', { state: 'visible' });
    await page.click('[data-testid="lens-detailed"]');
    await page.waitForFunction(() => location.hash.includes('lens=detailed'));
    await page.click('[data-testid="lens-list"]');
    await page.waitForSelector('[data-testid="dest-view-story"]');
    await page.waitForSelector('[data-testid="tp-row-tp_0001"]');
    await auditVisiblePage('desktop-story-list');
    await page.click('[data-testid="lens-timeline"]');
    await page.waitForSelector('[data-testid="story-timeline"]');
    await page.waitForSelector('[data-testid="timeline-item-tp_0001"]');

    // Search moves the one selected context
    await page.fill('[data-testid="project-search"]', 'Mara');
    await page.waitForSelector('[data-testid="project-search-results"]');
    await page.keyboard.press('Enter');
    await page.waitForFunction(() => location.hash.includes('/references') && location.hash.includes('entity=ent_mara'));
    await page.waitForSelector('[data-testid="ref-entity-ent_mara"]');
    await auditVisiblePage('desktop-references');

    // Scenes: roster and staging
    await page.click('[data-testid="dest-tab-scenes"]');
    await page.waitForSelector('[data-testid="scene-card-sc_01"]');
    await page.waitForSelector('[data-testid="scenes-staging"]');
    await page.waitForSelector('[data-testid="previs-direct"]');
    await auditVisiblePage('desktop-scenes');

    // Production: Shots with the audio anchor (Hands-on opens the manual controls), then Delivery's flipbook player
    await page.click('[data-testid="involvement-hands_on"]');
    await page.click('[data-testid="dest-tab-production"]');
    await page.click('[data-testid="output-view-shots"]');
    await page.waitForSelector('[data-testid="dest-view-shots"]');
    await page.waitForSelector('[data-testid="time-anchor-controls"]');
    await auditVisiblePage('desktop-production');

    await page.click('[data-testid="dest-tab-delivery"]');
    await page.waitForSelector('[data-testid="flipbook-player"]');
    await auditVisiblePage('desktop-delivery');

    // Branding page: verify offline type cards & preserved brand swatches
    await page.goto(`${srv.origin}/#/branding`, { waitUntil: 'networkidle' });
    await page.waitForSelector('[data-testid="branding"]');
    await auditVisiblePage('desktop-branding');

    // 3. Mobile 390x844 (<=760px)
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`${srv.origin}/#/studio/project_lantern/overview`, { waitUntil: 'networkidle' });
    await page.waitForSelector('[data-testid="studio-room"]');
    const mobileAudit = await auditVisiblePage('mobile-room');
    assert.equal(mobileAudit.overflowX, false, 'Mobile room must not overflow horizontally at 390px');
    await page.click('#st-mtab-panel');
    await page.waitForSelector('[data-testid="dest-tab-story"]', { state: 'visible' });
    const mobilePanelAudit = await auditVisiblePage('mobile-panel');
    assert.equal(mobilePanelAudit.overflowX, false, 'Mobile project panel must not overflow horizontally at 390px');
    await page.waitForSelector('[data-testid="v2-settings-toggle"]', { state: 'visible' });
    await page.click('[data-testid="v2-settings-toggle"]');
    await page.click('[data-testid="v2-vault-toggle"]');
    await page.waitForSelector('[data-testid="connections-vault-panel"]');
    const mobileVaultAudit = await auditVisiblePage('mobile-vault');
    assert.equal(mobileVaultAudit.overflowX, false, 'Mobile vault must not overflow horizontally at 390px');

    // 4. Dedicated GraphNavigator Browser Test: Arrow-Key Isolation, Native A11y Tree, & Reduced Motion Freeze
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto(`${srv.origin}/harness/graph-nav.html`, { waitUntil: 'networkidle' });
    await page.waitForSelector('.sa-graph-navigator canvas');

    // Confirm Pixi ticker starts running under normal motion
    const runningBefore = await page.evaluate(() => window.__nav.isTickerRunning());
    assert.equal(runningBefore, true, 'Pixi ticker runs when reduced-motion is off');

    // Arrow keys inside <input>, <textarea>, <select>, [contenteditable] must NEVER hijack graph window!
    const windowBefore = await page.evaluate(() => window.__nav.snapshot().window);
    for (const sel of ['#test-input', '#test-textarea', '#test-select', '#test-editable']) {
      await page.click(sel);
      await page.keyboard.press('ArrowRight');
      await page.keyboard.press('ArrowLeft');
      await page.keyboard.press('ArrowUp');
      await page.keyboard.press('ArrowDown');
    }
    const windowAfterInputs = await page.evaluate(() => window.__nav.snapshot().window);
    assert.deepEqual(windowAfterInputs, windowBefore, 'Arrow keys in inputs/textarea/select/contenteditable must not hijack graph');

    // Arrow key when graph stage itself is focused SHOULD advance window
    await page.focus('[data-stage]');
    await page.keyboard.press('ArrowRight');
    const windowAfterStage = await page.evaluate(() => window.__nav.snapshot().window);
    assert.notDeepEqual(windowAfterStage, windowBefore, 'ArrowRight on focused graph stage navigates time window');

    // Native accessible keyboard tree/list mirror selects node without mouse click on canvas
    await page.click('[data-a11y-toggle]');
    await page.waitForSelector('[data-a11y-tree]:not([hidden])');
    const maraItem = page.locator('[data-a11y-id="ent_mara"]');
    await maraItem.focus();
    await page.keyboard.press('Enter');
    const selectedSnap = await page.evaluate(() => window.__nav.snapshot().selected);
    assert.equal(selectedSnap?.id, 'ent_mara');
    assert.equal(selectedSnap?.label, 'Mara');

    // Emulate prefers-reduced-motion: reduce -> Pixi ticker & motion freeze cleanly
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await page.waitForFunction(() => window.__nav.isMotionFrozen() === true && window.__nav.isTickerRunning() === false);
    const frozenState = await page.evaluate(() => ({
      frozen: window.__nav.isMotionFrozen(),
      running: window.__nav.isTickerRunning(),
      attr: document.querySelector('.sa-graph-navigator')?.getAttribute('data-reduced-motion'),
    }));
    assert.equal(frozenState.frozen, true);
    assert.equal(frozenState.running, false);
    assert.equal(frozenState.attr, 'true');

    assert.deepEqual(externalRequests, [], `Zero external network/font requests allowed offline: ${externalRequests.join(', ')}`);
    assert.deepEqual(failedLocalRequests, [], `Unexpected local HTTP errors: ${failedLocalRequests.join(', ')}`);
    assert.deepEqual(pageErrors, [], `Uncaught page errors: ${pageErrors.join(' | ')}`);
    assert.deepEqual(consoleErrors, [], `Console errors: ${consoleErrors.join(' | ')}`);
  } finally {
    await browser.close();
    srv.server.close();
  }
});
