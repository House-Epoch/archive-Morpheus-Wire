import { test } from 'node:test';
import assert from 'node:assert/strict';
import { graphSvg, markdown, table } from '../src/core/markdown.js';
import { DIRECTIVE, compact, render } from '../src/core/surfaces.js';

const config = { homepage: 'https://home.test', issuer: 'https://plugin.test' };
const tool = { name: 'open_workspace', render: 'workspace' };
const data = {
  project: { id: 'p1', name: 'Night | Market', revision: 3 },
  documents: [{ path: 'story/a.md', revision: 1, mime_type: 'text/markdown', bytes: 2048 }],
  graph: { nodes: [{ cid: 'cast_ren', type: 'cast', category: 'Characters', label: 'Ren', links: 1, media_id: 'm1' }], edges: [], counts: { Characters: 1 } },
  media: [{ asset_id: 'm1', mime_type: 'image/png', status: 'ready', size: 10 }],
};
const result = { data, summary: 'Opened Night Market.', meta: { previews: { m1: 'https://storage.test/m1' } }, view: { project_id: 'p1' } };

test('inline app: short content, compact structuredContent, heavy payload in _meta', () => {
  const out = render({ tool, result, profile: { surface: 'inline_app' }, config });
  assert.deepEqual(out.content, [{ type: 'text', text: 'Opened Night Market.' }]);
  assert.deepEqual(out.structuredContent, { project: { id: 'p1', name: 'Night | Market', revision: 3 }, documents: 1, graph: { nodes: 1, edges: 0 }, media: 1 });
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
