// Local preview of the inline workspace as ChatGPT would host it: a stand-in window.openai that proxies tool
// calls to an in-memory service (PGlite) seeded with a sample project. Media previews are generated SVGs.
//   node scripts/preview.mjs [port]   then open /?mode=inline (in the chat) or /?mode=fullscreen (side tab, sidebar)
import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';
import { service } from '../src/service.js';
import { stack } from '../tests/stack.js';

const port = Number(process.argv[2] || 4317);
const html = await readFile(new URL('../dist/widget.html', import.meta.url), 'utf8');
const s = await stack({ service: { ...service, ui: html } });
const call = async (name, args) => (await s.rpc('tools/call', { name, arguments: args }, { client: 'chatgpt' })).body.result;

const id = (await call('create_project', { idempotency_key: 'preview-create', name: 'Night Market' })).structuredContent.id;
const nodes = [
  ['cast_ren', 'cast', { name: 'Ren' }, 'A courier who knows every alley of the market.'],
  ['cast_sable', 'cast', { name: 'Sable' }, 'Runs the lantern stalls and the debts behind them.'],
  ['loc_market', 'loc', { name: 'Night market' }, null],
  ['prop_lantern', 'prop', { name: 'Paper lantern' }, null],
  ['scene_open', 'scene', { title: 'Opening', order: 1 }, 'Lanterns go up over the market; Ren takes a job he should refuse.'],
  ['scene_chase', 'scene', { title: 'The chase', order: 3 }, "Sable's collectors run Ren through the stalls."],
  ['beat_debt', 'beat', { title: 'The debt comes due', order: 2 }, null],
  ['thm_debt', 'thm', { name: 'Debt' }, null],
];
await call('run_graph_batch', {
  project_id: id, idempotency_key: 'preview-graph',
  nodes: nodes.map(([cid, type, fields, body]) => ({ cid, type, fields, ...(body ? { body } : {}) })),
});
const edges = [['cast_ren', 'scene_open', 'participates_in'], ['cast_sable', 'scene_chase', 'participates_in'], ['loc_market', 'scene_open', 'appears_in'],
  ['loc_market', 'scene_chase', 'appears_in'], ['prop_lantern', 'cast_sable', 'owns'], ['thm_debt', 'cast_sable', 'related_to'], ['scene_open', 'scene_chase', 'related_to'], ['cast_sable', 'beat_debt', 'participates_in']];
for (const [from, to, type] of edges) await call('graph_node', { project_id: id, idempotency_key: 'preview-edge-' + from + to, cid: from, edges: [{ to_cid: to, type }] });

const palette = { ren: ['#4a3790', '#1a1236'], sable: ['#5a2d6e', '#1a1236'], market: ['#1d5a73', '#0b2029'], lantern: ['#7a4a14', '#2a1606'] };
for (const [name, cid] of [['ren', 'cast_ren'], ['sable', 'cast_sable'], ['market', 'loc_market'], ['lantern', 'prop_lantern']]) {
  await call('reserve_media_upload', { project_id: id, idempotency_key: 'preview-up-' + name, filename: name + '.png', mime_type: 'image/png', size: 10, metadata: { name: name + '.png' } });
  const { asset_id, object_path } = (await s.db.query("select asset_id,object_path from public.mwcp_media where object_path like $1", ['%/' + name + '.png'])).rows[0];
  await s.db.query("insert into storage.objects(bucket_id,name,metadata) values('mwcp-media',$1,'{\"size\":10,\"mimetype\":\"image/png\"}')", [object_path]);
  await call('finalize_media_upload', { project_id: id, idempotency_key: 'preview-fin-' + name, asset_id });
  await call('link_node_media', { project_id: id, idempotency_key: 'preview-link-' + name, cid, asset_id });
}
// One video on the chase scene, for the Video tab (the preview serves no playable file).
{
  await call('reserve_media_upload', { project_id: id, idempotency_key: 'preview-up-chase', filename: 'chase.mp4', mime_type: 'video/mp4', size: 10, metadata: { name: 'chase.mp4' } });
  const { asset_id, object_path } = (await s.db.query("select asset_id,object_path from public.mwcp_media where object_path like '%/chase.mp4'")).rows[0];
  await s.db.query("insert into storage.objects(bucket_id,name,metadata) values('mwcp-media',$1,'{\"size\":10,\"mimetype\":\"video/mp4\"}')", [object_path]);
  await call('finalize_media_upload', { project_id: id, idempotency_key: 'preview-fin-chase', asset_id });
  await call('link_node_media', { project_id: id, idempotency_key: 'preview-link-chase', cid: 'scene_chase', asset_id });
}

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
 sendFollowUpMessage:({prompt})=>{document.title='asked: '+prompt;return Promise.resolve();},setWidgetState:()=>{},
 requestDisplayMode:({mode})=>{window.openai.displayMode=mode;window.dispatchEvent(new Event('openai:set_globals'));return Promise.resolve({mode});}};</script>`;

createServer(async (req, res) => {
  if (req.url.split('?')[0] === '/') return res.writeHead(200, { 'content-type': 'text/html' }).end(html.replace('<head>', '<head>' + shim));
  if (req.url.startsWith('/media/')) return res.writeHead(200, { 'content-type': 'image/svg+xml' }).end(svg(req.url.split('/').pop().replace('.png', '')));
  if (req.url === '/call' && req.method === 'POST') {
    let body = '';
    for await (const chunk of req) body += chunk;
    const { name, args } = JSON.parse(body);
    return res.writeHead(200, { 'content-type': 'application/json' }).end(local(JSON.stringify(await call(name, args))));
  }
  res.writeHead(404).end();
}).listen(port, '127.0.0.1', () => console.log('Preview at http://127.0.0.1:' + port + ' (project ' + id + ')'));
