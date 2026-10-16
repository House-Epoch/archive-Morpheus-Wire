import { test } from 'node:test';
import assert from 'node:assert/strict';
import { graphSvg, markdown, table } from '../src/core/markdown.js';
import { DIRECTIVE, compact, digest, envelope, render, renderError } from '../src/core/surfaces.js';

const config = { homepage: 'https://home.test', issuer: 'https://plugin.test' };
const tool = { name: 'open_workspace', render: 'workspace' };
const data = {
  project: { id: 'p1', name: 'Night | Market', revision: 3 },
  documents: [{ path: 'story/a.md', revision: 1, mime_type: 'text/markdown', bytes: 2048 }],
  graph: { nodes: [{ cid: 'cast_ren', type: 'cast', category: 'Characters', label: 'Ren', links: 1, media_id: 'm1' }], edges: [], counts: { Characters: 1 } },
  media: [{ asset_id: 'm1', mime_type: 'image/png', status: 'ready', size: 10 }],
};
const result = { data, summary: 'Opened Night Market.', meta: { previews: { m1: 'https://storage.test/m1' } }, view: { project_id: 'p1' } };

test('inline app: short content, an id-keeping digest for the model, heavy payload in _meta', () => {
  const out = render({ tool, result, profile: { surface: 'inline_app' }, config });
  assert.deepEqual(out.content, [{ type: 'text', text: 'Opened Night Market.' }]);
  assert.deepEqual(out.structuredContent, {
    kind: 'morpheus.llm_digest/v1', tool: 'open_workspace', summary: 'Opened Night Market.', project: { id: 'p1', name: 'Night | Market', revision: 3 },
    data: { graph: { nodes: ['cast_ren cast "Ren"'], edges_total: 0, counts: { Characters: 1 } }, media: ['m1 image/png ready'], documents: ['story/a.md r1'], selection: null },
  });
  assert.doesNotMatch(JSON.stringify(out.structuredContent), /storage\.test/);
  assert.equal(out._meta['mw/payload'], data);
  assert.equal(out._meta.previews.m1, 'https://storage.test/m1');
});

test('chat exposed: directive, escaped tables, diagram and returnDisplay', () => {
  const out = render({ tool, result, profile: { surface: 'chat_exposed' }, config });
  const text = out.content[0].text;
  assert.ok(text.startsWith(DIRECTIVE));
  assert.match(text, /## Night \| Market/);
  assert.match(text, /\| Ren \| cast \| Characters \| 1 \| linked \|/);
  assert.match(text, /!\[Story graph preview\]\(data:image\/svg\+xml;base64,/);
  assert.equal(out._meta.returnDisplay, markdown('workspace', data));
  assert.equal(out.structuredContent, undefined);
  assert.equal(render({ tool: { name: 'read_document', render: 'document' }, result: { data: { path: 'a', content: 'x' }, summary: 's' }, profile: { surface: 'chat_exposed' }, config }).content[0].text.includes(DIRECTIVE), false);
});

test('compact receipt with batch steps and a deep link', () => {
  const out = render({ tool: { ...tool, batch: ['open_project', 'list_media'] }, result, profile: { surface: 'compact_receipt' }, config });
  const receipt = JSON.parse(out.content[0].text);
  assert.deepEqual(receipt.batch, ['open_project', 'list_media']);
  assert.deepEqual(receipt.counts, { nodes: 1, edges: 0, media: 1, documents: 1 });
  assert.equal(receipt.open, 'https://home.test/#/workspace?project=p1&service=https%3A%2F%2Fplugin.test');
});

test('helpers', () => {
  assert.equal(table(['a'], [['x|y']]), '| a |\n| --- |\n| x\\|y |');
  assert.equal(compact({ a: { b: { c: 1 } }, s: 'x'.repeat(300) }).s.length, 201);
  // Project lists stay readable to the model: id and name, not a count.
  assert.deepEqual(compact({ projects: [{ id: 'p1', name: 'Night Market', revision: 3 }] }).projects, [{ id: 'p1', name: 'Night Market' }]);
  assert.match(graphSvg({ nodes: [{ cid: 'a', label: '<b>', category: 'World' }], edges: [] }), /&lt;b&gt;/);
});

test('digest keeps every id, drops bulk and URLs, and fits the budget', () => {
  const nodes = Array.from({ length: 300 }, (_, i) => ({ cid: 'cast_' + i, scope: null, type: 'cast', version: 2, is_stale: i === 3, label: 'Person ' + i, fields: { bio: 'x'.repeat(5000) } }));
  const out = digest({ name: 'query_graph', render: 'graph_rows' }, { summary: 's', data: { project_id: 'p1', nodes, url: 'https://storage.test/secret' } });
  assert.equal(out.project.id, 'p1');
  assert.ok(JSON.stringify(out).length <= 6000);
  assert.equal(out.data.nodes[3], 'cast_3 cast v2 STALE "Person 3"');
  assert.equal(out.data.nodes_total, 300);
  assert.doesNotMatch(JSON.stringify(out), /secret|xxxxx/);
  const page = digest({ name: 'read_document', render: 'document' }, { summary: 's', data: { path: 'story/a.md', content: 'y'.repeat(30000) } });
  assert.equal(page.data.content.length, 30000);
});

test('the 10-CHR window digest lists events, nodes, links and media as lines', () => {
  const data = {
    project_id: 'p1', project_revision: 9, scope: 'feature-length',
    window: { start_chr_index: 10, limit: 10, total_chr: 84, has_prev: true, has_next: true, chr_cids: ['chr_0011'] },
    chr_events: [{ cid: 'chr_0011', seq: 11, version: 2, media_state: 'frame', is_stale: false, label: 'Ren reaches the pier' }],
    nodes: [{ cid: 'cast_ren', scope: null, type: 'cast', version: 3, is_stale: false, label: 'Ren', in_window: 'first_degree' }, { cid: 'cast_mo', scope: null, type: 'cast', version: 1, label: 'Mo', in_window: 'speaker' }],
    edges: [{ from: { cid: 'cast_ren', scope: null }, to: { cid: 'chr_0011', scope: null }, type: 'participates_in' }],
    associations: [{ cid: 'chr_0011', scope: null, role: 'director_board', asset_id: 'a1', is_stale: true }], media: [],
  };
  const out = digest({ name: 'get_chr_window_graph', render: 'window' }, { summary: 's', data });
  assert.deepEqual(out.data, {
    window: '10..10/84', has_prev: true, has_next: true, scope: 'feature-length',
    chr_events: ['chr_0011 #11 v2 frame "Ren reaches the pier"'], nodes: ['cast_ren cast v3 "Ren"', 'cast_mo cast v1 speaker "Mo"'],
    links: ['cast_ren -participates_in-> chr_0011'], media: ['chr_0011 director_board a1 STALE'], truncated: undefined,
  });
});

test('errors carry the contract envelope', () => {
  const error = { details: { cid: 'chr_0007', scope: null, expected_version: 3, current_version: 4 } };
  const out = renderError({ tool: { name: 'graph_node' }, message: 'REVISION_CONFLICT', profile: { surface: 'chat_exposed' }, error });
  assert.equal(out.isError, true);
  assert.equal(out.content[0].text, 'REVISION_CONFLICT: chr_0007 (shared) is at version 4; you sent expected_version 3. Re-read it and retry.');
  assert.deepEqual(out.structuredContent, { kind: 'morpheus.error/v1', code: 'REVISION_CONFLICT', message: 'chr_0007 (shared) is at version 4; you sent expected_version 3. Re-read it and retry.', retryable: true, details: error.details });
  assert.deepEqual(envelope('dangling_edge'), { kind: 'morpheus.error/v1', code: 'dangling_edge', message: 'dangling_edge', retryable: false });
  const compactOut = JSON.parse(renderError({ tool: { name: 'set_cut' }, message: 'STAGE_DEPENDENCY_MISSING', profile: { surface: 'compact_receipt' },
    error: { details: { requested_stage: 'cut', missing_dependencies: [{ stage: 'story', requirement: 'At least one syn, cast and chr node' }] } } }).content[0].text);
  assert.equal(compactOut.message, 'cut needs: story (At least one syn, cast and chr node).');
});
