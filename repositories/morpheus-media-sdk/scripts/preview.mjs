// Local preview of the inline workspace as ChatGPT would host it: a stand-in window.openai that proxies tool
// calls to an in-memory service (PGlite) seeded with a sample six-level vault project of 42 points. Media previews are
// generated SVGs; the sample clips have no playable file.
//   node scripts/preview.mjs [port]   then open /?mode=inline (in the chat) or /?mode=fullscreen (side tab, sidebar)
import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';
import { service } from '../src/service.js';
import { stack } from '../tests/stack.js';

const port = Number(process.argv[2] || 4317);
const html = await readFile(new URL('../dist/widget.html', import.meta.url), 'utf8');
const s = await stack({ service: { ...service, ui: html } });
const call = async (name, args) => {
  const result = (await s.rpc('tools/call', { name, arguments: args }, { client: 'chatgpt' })).body.result;
  if (result?.isError) throw Error(name + ': ' + JSON.stringify(result.content));
  return result;
};
const pad4 = n => String(n).padStart(4, '0');
// New projects are six-level vaults: each CHR event is a level-1 point during the root span.
const chr = n => 'point_' + pad4(n);

const created = await call('create_project', { idempotency_key: 'preview-create', name: 'Night Market' });
const id = created._meta?.['mw/payload']?.id ?? created.structuredContent?.project?.id;

const lines = [
  'Lanterns rise over the night market.', 'Mother Ash counts the day’s debts.', 'Ren cuts through the noodle stalls.', 'A parcel waits with no name on it.',
  'Mother Ash warns Ren off the job.', 'The parcel ticks, softly.', 'Rain starts on the canvas roofs.', 'The market swells after midnight.',
  'Ren takes a job he should refuse.', 'The parcel is heavier than promised.', 'Ren swears the courier’s oath.', 'Sable lights the debt lantern.',
  'Lantern row goes dark.', 'Collectors close the stalls.', 'Ren runs the alleys blind.', 'A lantern burns through its string.',
  'The debt comes due.', 'The market empties in a minute.', 'Ren hides the parcel under a fish cart.', 'Collectors search the cart line.',
  'Lantern row relights, one by one.', 'Sable finds Ren on the rooftops.', 'A deal, or a fall.', 'Collectors circle below.',
  'The market holds its breath.', 'Mother Ash calls in an old favour.', 'Ren jumps.', 'Water, cold and black.',
  'The harbor bell rings once.', 'Ren surfaces under the pier.', 'The old ferryman pulls him in.', 'The bell rings twice.',
  'Sable reaches the river gate.', 'The ferryman names his price.', 'The gate opens on the tide.', 'The ferryman keeps the parcel.',
  'Ren and Sable at the gate.', 'The parcel opens: lantern oil and a ledger.', 'The ledger lights.', 'Sable lets the debt burn.',
  'The ferryman rows away.', 'Dawn over the river gate.',
];
// Who takes part in which points (by number). Places within a place are a field of the location (vault §1.3).
const notes = [
  ['character_ren', 'character', 'Ren', 'A courier who knows every alley of the market.', [1, 3, 5, 9, 11, 15, 19, 22, 27, 30, 38, 42]],
  ['character_sable', 'character', 'Sable', 'Runs the lantern stalls and the debts behind them.', [12, 14, 17, 22, 24, 33, 40]],
  ['character_mother_ash', 'character', 'Mother Ash', 'Keeps the market’s ledger in her head.', [2, 4, 5, 26]],
  ['character_ferryman', 'character', 'Old ferryman', 'Rows the river gate on the tide.', [31, 34, 36, 41]],
  ['location_market', 'location', 'Night market', 'Canvas stalls under strings of paper lanterns.', [1, 2, 8, 9, 10, 13, 16, 18, 21, 25],
    { places: [{ at: 'point_0013', title: 'Lantern row', slug: 'lantern_row' }] }],
  ['location_river_gate', 'location', 'River gate', 'A tide gate where the river meets the harbor.', [33, 35, 37, 40, 42]],
  ['prop_lantern', 'prop', 'Paper lantern', 'A red paper lantern on a string.', [12, 16, 39]],
  ['prop_parcel', 'prop', 'The parcel', 'Wrapped in oilcloth, heavier than it should be.', [4, 6, 10, 19]],
  ['prop_harbor_bell', 'prop', 'Harbor bell', 'A bronze bell on the pier.', [29, 30, 32]],
];
const level = { character: 4, location: 4, prop: 4 };
await call('run_graph_batch', { project_id: id, idempotency_key: 'preview-graph-1', notes: [
  { id: 'span_main', level: 1, kind: 'span', title: 'Night Market', body: 'A courier carries a parcel he should not, through one night of a lantern market.', fields: { root: true, clock: 'world' } },
  { id: 'theme_debt', level: 1, kind: 'theme', title: 'Debts outlive the people who keep them', body: 'Every bargain in the market is paid by someone else.' },
  ...lines.map((title, i) => ({ id: chr(i + 1), level: 1, kind: 'point', title, body: title, during: ['span_main'] })),
] });
await call('run_graph_batch', { project_id: id, idempotency_key: 'preview-graph-2', notes: [
  ...notes.map(([nid, kind, title, body, at, fields]) => ({ id: nid, level: level[kind], kind, title, body, at: at.map(chr), ...(fields ? { fields } : {}) })),
] });
// One batch holds one level.
await call('run_graph_batch', { project_id: id, idempotency_key: 'preview-graph-3', notes: [
  { id: 'dialogue_0011_ren', level: 6, kind: 'dialogue', title: 'Ren: the courier’s oath', body: 'I carry. I never ask.', at: [chr(11)], depends_on: ['character_ren'],
    fields: { speaker: 'character_ren', speech_tag: 'quiet' } },
] });

// Images on four nodes and three CHR frames; clips on CHR 1–9; one video and one sound on no node.
async function upload(name, mime, link) {
  await call('reserve_media_upload', { project_id: id, idempotency_key: 'preview-up-' + name, filename: name, mime_type: mime, size: 10, metadata: { name } });
  const { asset_id, object_path } = (await s.db.query('select asset_id,object_path from public.mwcp_media where object_path like $1', ['%/' + name])).rows[0];
  await s.db.query("insert into storage.objects(bucket_id,name,metadata) values('mwcp-media',$1,$2)", [object_path, JSON.stringify({ size: 10, mimetype: mime })]);
  await call('finalize_media_upload', { project_id: id, idempotency_key: 'preview-fin-' + name, asset_id });
  if (link) await call('link_node_media', { project_id: id, idempotency_key: 'preview-link-' + name, cid: link, asset_id });
}
for (const [name, cid] of [['ren', 'character_ren'], ['sable', 'character_sable'], ['market', 'location_market'], ['lantern', 'prop_lantern']]) await upload(name + '.png', 'image/png', cid);
for (const n of [10, 11, 13]) await upload(chr(n) + '.png', 'image/png', chr(n));
for (let n = 1; n <= 9; n++) await upload(chr(n) + '.mp4', 'video/mp4', chr(n));
await upload('teaser.mp4', 'video/mp4', null);
await upload('market-ambience.mp3', 'audio/mpeg', null);

const palette = { ren: ['#4a3790', '#1a1236'], sable: ['#5a2d6e', '#1a1236'], market: ['#1d5a73', '#0b2029'], lantern: ['#7a4a14', '#2a1606'] };
const svg = name => {
  const [a, b] = palette[name] || ['#2b3a6e', '#121a33'];
  const figure = ['ren', 'sable'].includes(name)
    ? '<circle cx="120" cy="70" r="30" fill="rgba(244,246,250,.45)"/><path d="M60 180c4-40 30-56 60-56s56 16 60 56z" fill="rgba(244,246,250,.45)"/>'
    : '<path d="M0 180V110l50-40 40 30 60-60 90 70v70z" fill="rgba(5,7,11,.5)"/><circle cx="190" cy="44" r="16" fill="rgba(244,246,250,.5)"/>';
  return `<svg xmlns="http://www.w3.org/2000/svg" width="240" height="180"><defs><linearGradient id="g" x2="0" y2="1"><stop offset="0" stop-color="${a}"/><stop offset="1" stop-color="${b}"/></linearGradient></defs><rect width="240" height="180" fill="url(#g)"/>${figure}</svg>`;
};
const local = text => text.replaceAll('https://storage.test/', '/media/');
const first = await call('open_workspace', { project_id: id });
const shim = `<script>window.openai={theme:'dark',toolOutput:${local(JSON.stringify(first.structuredContent))},toolResponseMetadata:${local(JSON.stringify(first._meta))},
 callTool:(name,args)=>fetch('/call',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({name,args})}).then(r=>r.json()),
 displayMode:new URLSearchParams(location.search).get('mode')||'inline',
 sendFollowUpMessage:({prompt})=>{document.title='asked: '+prompt;return Promise.resolve();},setWidgetState:s=>{window.__widgetState=s;},
 requestDisplayMode:({mode})=>{window.openai.displayMode=mode;window.dispatchEvent(new Event('openai:set_globals'));return Promise.resolve({mode});}};</script>`;

createServer(async (req, res) => {
  const path = req.url.split('?')[0];
  // Read on every load, so `npm run build` shows up on a reload without restarting the preview.
  if (path === '/') return res.writeHead(200, { 'content-type': 'text/html' }).end((await readFile(new URL('../dist/widget.html', import.meta.url), 'utf8')).replace('<head>', '<head>' + shim));
  if (path.startsWith('/media/')) {
    const file = path.split('/').pop();
    if (!file.endsWith('.png')) return res.writeHead(404).end();
    return res.writeHead(200, { 'content-type': 'image/svg+xml' }).end(svg(file.replace('.png', '')));
  }
  if (path === '/call' && req.method === 'POST') {
    let body = '';
    for await (const chunk of req) body += chunk;
    const { name, args } = JSON.parse(body);
    return res.writeHead(200, { 'content-type': 'application/json' }).end(local(JSON.stringify(await call(name, args))));
  }
  res.writeHead(404).end();
}).listen(port, '127.0.0.1', () => console.log('Preview at http://127.0.0.1:' + port + ' (project ' + id + ')'));
