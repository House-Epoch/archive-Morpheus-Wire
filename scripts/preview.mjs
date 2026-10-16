// Local preview of the inline workspace as ChatGPT would host it: a stand-in window.openai that proxies tool
// calls to an in-memory service (PGlite) seeded with a sample project of 42 CHR events. Media previews are
// generated SVGs; the sample clips have no playable file.
//   node scripts/preview.mjs [port]   then open /?mode=inline (in the chat) or /?mode=fullscreen (side tab, sidebar)
import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';
import { service } from '../src/service.js';
import { stack } from '../tests/stack.js';

const port = Number(process.argv[2] || 4317);
const html = await readFile(new URL('../dist/widget.html', import.meta.url), 'utf8');
const s = await stack({ service: { ...service, ui: html } });
const call = async (name, args) => (await s.rpc('tools/call', { name, arguments: args }, { client: 'chatgpt' })).body.result;
const pad4 = n => String(n).padStart(4, '0');
const chr = n => 'chr_' + pad4(n);

const id = (await call('create_project', { idempotency_key: 'preview-create', name: 'Night Market' })).structuredContent.id;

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
// Who takes part in which CHR events (by number).
const cast = [
  ['cast_ren', 'cast', { name: 'Ren' }, 'A courier who knows every alley of the market.', [1, 3, 5, 9, 11, 15, 19, 22, 27, 30, 38, 42]],
  ['cast_sable', 'cast', { name: 'Sable' }, 'Runs the lantern stalls and the debts behind them.', [12, 14, 17, 22, 24, 33, 40]],
  ['cast_mother_ash', 'cast', { name: 'Mother Ash' }, 'Keeps the market’s ledger in her head.', [2, 4, 5, 26]],
  ['cast_ferryman', 'cast', { name: 'Old ferryman' }, null, [31, 34, 36, 41]],
  ['crd_collectors', 'crd', { name: 'Collectors' }, 'Sable’s debt collectors.', [14, 17, 20, 23]],
  ['loc_market', 'loc', { name: 'Night market' }, 'Canvas stalls under strings of paper lanterns.', [1, 2, 8, 9, 10, 18, 25]],
  ['subloc_market_row', 'subloc', { name: 'Lantern row' }, null, [13, 16, 21]],
  ['loc_river_gate', 'loc', { name: 'River gate' }, null, [33, 35, 37, 40, 42]],
  ['prop_lantern', 'prop', { name: 'Paper lantern' }, null, [12, 16, 39]],
  ['prop_parcel', 'prop', { name: 'The parcel' }, 'Wrapped in oilcloth, heavier than it should be.', [4, 6, 10, 19]],
  ['prop_harbor_bell', 'prop', { name: 'Harbor bell' }, null, [29, 30, 32]],
  ['thm_debt', 'thm', { name: 'Debt' }, null, [17, 33]],
];
const extra = {
  cast_sable: [{ to_cid: 'prop_lantern', type: 'owns' }, { to_cid: 'cast_ren', type: 'related_to' }],
  subloc_market_row: [{ to_cid: 'loc_market', type: 'belongs_to' }],
};
const scenes = [['scene_0001', 'The market at night', 1, 10], ['scene_0002', 'The debt lantern', 11, 20], ['scene_0003', 'Rooftops and water', 21, 32], ['scene_0004', 'The river gate', 33, 42]];

const chrNodes = lines.map((title, i) => ({ cid: chr(i + 1), type: 'chr', fields: { title } }));
await call('run_graph_batch', { project_id: id, idempotency_key: 'preview-graph-1', nodes: chrNodes.slice(0, 40) });
await call('run_graph_batch', {
  project_id: id, idempotency_key: 'preview-graph-2',
  nodes: [
    ...chrNodes.slice(40),
    ...cast.map(([cid, type, fields, body, events]) => ({
      cid, type, fields, ...(body ? { body } : {}),
      edges: [...events.map(n => ({ to_cid: chr(n), type: 'participates_in' })), ...(extra[cid] || [])],
    })),
    { cid: 'dlgx_oath', type: 'dlgx', fields: { title: 'Courier’s oath', text: 'I carry. I never ask.' }, edges: [{ to_cid: chr(11), type: 'belongs_to' }] },
    ...scenes.map(([cid, title, a, b]) => ({ cid, type: 'scene', fields: { title }, edges: Array.from({ length: b - a + 1 }, (_, k) => ({ to_cid: chr(a + k), type: 'cites' })) })),
    { cid: 'syn_main', type: 'syn', fields: { title: 'Night Market' }, body: 'A courier carries a parcel he should not, through one night of a lantern market.' },
  ],
});

// Images on four nodes and three CHR frames; clips on CHR 1–9; one video and one sound on no node.
async function upload(name, mime, link) {
  await call('reserve_media_upload', { project_id: id, idempotency_key: 'preview-up-' + name, filename: name, mime_type: mime, size: 10, metadata: { name } });
  const { asset_id, object_path } = (await s.db.query('select asset_id,object_path from public.mwcp_media where object_path like $1', ['%/' + name])).rows[0];
  await s.db.query("insert into storage.objects(bucket_id,name,metadata) values('mwcp-media',$1,$2)", [object_path, JSON.stringify({ size: 10, mimetype: mime })]);
  await call('finalize_media_upload', { project_id: id, idempotency_key: 'preview-fin-' + name, asset_id });
  if (link) await call('link_node_media', { project_id: id, idempotency_key: 'preview-link-' + name, cid: link, asset_id });
}
for (const [name, cid] of [['ren', 'cast_ren'], ['sable', 'cast_sable'], ['market', 'loc_market'], ['lantern', 'prop_lantern']]) await upload(name + '.png', 'image/png', cid);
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
