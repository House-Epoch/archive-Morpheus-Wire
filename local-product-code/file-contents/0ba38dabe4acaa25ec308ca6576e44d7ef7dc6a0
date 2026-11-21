// The real bridge graph() read (open_workspace with a project id, the same read the navigator and the graph stream use)
// over more than 1000 nodes, time points and edges. The store is the Supabase store over a PostgREST stand-in that returns
// at most 300 rows per response, so every list has to page on the rows actually received. Nothing is stubbed in the read.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createSdkBridge } from '../../service/sdk/bridge.mjs';
import { createSupabaseStore } from '../../service/sa/store/supabase.mjs';
import { createFakePostgrest } from '../helpers/fake_postgrest.mjs';
import { createUser, createProject } from '../../service/sa/projects.mjs';
import { issueToken } from '../../service/sa/auth.mjs';

const NODES = 1200, TIME_POINTS = 1200, SERVER_PAGE = 300;

// A fetch that returns at most SERVER_PAGE rows for every GET, as a PostgREST with a lower max-rows setting would.
function cappedFetch(fake) {
  return async (url, init) => {
    const res = await fake.fetchImpl(url, init);
    if (init?.method !== 'GET' || !res.ok) return res;
    const rows = await res.json();
    return Response.json(rows.slice(0, SERVER_PAGE));
  };
}

async function fixture() {
  const fake = createFakePostgrest();
  const store = createSupabaseStore({ url: 'https://db.example', key: 'sb_secret_test_key', fetchImpl: cappedFetch(fake) });
  const u = await createUser(store, { name: 'Owner' });
  const p = await createProject(store, { owner_id: u.id, name: 'Graph read' });
  const token = (await issueToken(store, { user_id: u.id })).access_token;
  const env = { SERVICE_TOKEN: 'service_secret_1234567890', SDK_RESOURCE: 'https://sdk.example/mcp', MW_INTERNAL_URL: 'http://media.internal', RAILWAY_GIT_COMMIT_SHA: 'test-sha' };
  const bridge = createSdkBridge({ store, env, morpheus: {}, deps: { widgetHtml: '<html>navigator</html>',
    fetchImpl: async url => Response.json(url.endsWith('/internal/project_media') ? { media: [], links: [], previews: {} } : { status: 'ok' }) } });
  const headers = { authorization: 'Bearer ' + env.SERVICE_TOKEN, 'x-storyatom-authorization': 'Bearer ' + token };
  const call = async (name, args = {}) => (await bridge(headers, { jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name, arguments: args } })).body.result;
  const tp = i => `time_point_${String(i).padStart(4, '0')}`;
  const timePoints = Array.from({ length: TIME_POINTS }, (_, i) => ({ project_id: p.id, id: tp(i + 1), order: i + 1, text: `words ${i + 1}`, source_span: {} }));
  const nodes = Array.from({ length: NODES }, (_, i) => ({ project_id: p.id, id: `character_person_${String(i + 1).padStart(4, '0')}`, kind: 'characters',
    name: `Person ${i + 1}`, level: 1, version: 1, time_points: [tp(i + 1)], fields: {}, description: null, confidence: null, stale: false }));
  // one born_from edge per node after the first: a chain of NODES - 1 edges
  const edges = nodes.slice(1).map((n, i) => ({ project_id: p.id, child_id: n.id, parent_id: nodes[i].id, parent_kind: 'characters', relation: 'born_from', status: 'resolved' }));
  await store.bulkUpsert('sa_time_points', timePoints);
  await store.bulkUpsert('sa_nodes', nodes);
  await store.bulkUpsert('sa_edges', edges);
  return { call, p, nodes, edges, timePoints };
}

test(`the real graph read returns all ${NODES} nodes, ${TIME_POINTS} time points and every edge when the server pages at ${SERVER_PAGE} rows`, async () => {
  const x = await fixture();
  const ws = await x.call('open_workspace', { project_id: x.p.id });
  assert.equal(ws.isError, undefined);
  const graph = ws._meta.graph;
  assert.equal(graph.project.id, x.p.id);
  assert.equal(graph.nodes.length, NODES);
  assert.equal(graph.timepoints.length, TIME_POINTS);
  assert.deepEqual(new Set(graph.nodes.map(n => n.id)), new Set(x.nodes.map(n => n.id)), 'every node id is there once');
  assert.deepEqual(new Set(graph.timepoints.map(t => t.id)), new Set(x.timePoints.map(t => t.id)), 'every time point id is there once');
  const born = graph.edges.filter(e => e.kind === 'born_from');
  assert.equal(born.length, x.edges.length, 'every born_from edge is in the graph');
  const timeLinks = graph.edges.filter(e => e.kind === 'time_point');
  assert.equal(timeLinks.length, NODES, 'every node links to its time point');
});
