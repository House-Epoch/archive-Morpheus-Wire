import { test } from 'node:test';
import assert from 'node:assert/strict';
import { markdown, table } from '../src/core/markdown.js';
import { DIRECTIVE, digest, envelope, render, renderError } from '../src/core/surfaces.js';

const config = { homepage: 'https://home.test', issuer: 'https://plugin.test' };
const tool = { name: 'list_node_media', render: 'links' };
const data = {
  project_id: 'project_julie', node: 'character_julie',
  links: [{ link_id: 'link_' + 'a'.repeat(32), node: 'character_julie', media_id: 'media_' + 'b'.repeat(32), role: 'reference', slot: 'cast_turnaround', workspace_id: 'workspace_trailer', is_current: true, is_stale: false, association_meta: { big: 'x'.repeat(500) } }],
  media: [{ media_id: 'media_' + 'b'.repeat(32), mime_type: 'image/png', status: 'ready', size: 10, metadata: { secret: 1 } }],
};
const result = { data, summary: 'One link on character_julie.', meta: { previews: { m1: 'https://storage.test/m1' } }, view: { project_id: 'project_julie' } };

test('inline app: short content, an id-keeping digest for the model, heavy payload in _meta', () => {
  const out = render({ tool, result, profile: { surface: 'inline_app' }, config });
  assert.deepEqual(out.content, [{ type: 'text', text: 'One link on character_julie.' }]);
  assert.equal(out.structuredContent.kind, 'morpheus.llm_digest/v2');
  assert.deepEqual(out.structuredContent.project, { id: 'project_julie' });
  assert.deepEqual(out.structuredContent.data.links[0], { link_id: data.links[0].link_id, node: 'character_julie', media_id: data.media[0].media_id, role: 'reference', slot: 'cast_turnaround', workspace_id: 'workspace_trailer', is_current: true, is_stale: false });
  assert.doesNotMatch(JSON.stringify(out.structuredContent), /storage\.test|secret|xxxxx/);
  assert.equal(out._meta['mw/payload'], data);
  assert.equal(out._meta.previews.m1, 'https://storage.test/m1');
});

test('chat exposed: directive, escaped tables and returnDisplay', () => {
  const out = render({ tool, result, profile: { surface: 'chat_exposed' }, config });
  const text = out.content[0].text;
  assert.ok(text.startsWith(DIRECTIVE));
  assert.match(text, /\| character_julie \| reference \| cast_turnaround \| workspace_trailer \| — \| media_b+ \| yes \| — \|/);
  assert.equal(out._meta.returnDisplay, markdown('links', data));
  assert.equal(out.structuredContent, undefined);
  const wave = markdown('wave', { items: [{ key: 'character_julie:cast_turnaround', label: 'Julie turnaround', route: 'cast_turnaround', model: 'seedream_5_flash', credits: 1 }], estimate_credits: 1 });
  assert.match(wave, /Julie turnaround \| cast_turnaround \| seedream_5_flash \| 1 \|/); assert.match(wave, /about 1 credits/);
  assert.equal(render({ tool: { name: 'get_skill', render: 'document' }, result: { data: { path: 'a', content: 'x' }, summary: 's' }, profile: { surface: 'chat_exposed' }, config }).content[0].text.includes(DIRECTIVE), false);
});

test('chat exposed for the Studio host: the same text, plus the tool data as structuredContent (its editor and wave prepare read it)', () => {
  const out = render({ tool, result, profile: { surface: 'chat_exposed', host: 'studio' }, config });
  assert.ok(out.content[0].text.startsWith(DIRECTIVE));
  assert.equal(out._meta.returnDisplay, markdown('links', data));
  assert.deepEqual(out.structuredContent.links.map(l => l.media_id), [data.media[0].media_id]);
  assert.equal(render({ tool, result, profile: { surface: 'chat_exposed', host: 'claude' }, config }).structuredContent, undefined, 'other chat hosts keep text only');
});

test('compact receipt with batch steps and a deep link', () => {
  const out = render({ tool: { ...tool, batch: ['link_node_media ×N'] }, result: { ...result, data: { ...data, media_id: 'media_' + 'c'.repeat(32), held: true } }, profile: { surface: 'compact_receipt' }, config });
  const receipt = JSON.parse(out.content[0].text);
  assert.deepEqual(receipt.batch, ['link_node_media ×N']);
  assert.deepEqual([receipt.project_id, receipt.node, receipt.held], ['project_julie', 'character_julie', true]);
  assert.equal(receipt.open, 'https://home.test/#/media?project=project_julie&service=https%3A%2F%2Fplugin.test');
});

test('helpers and the digest budget', () => {
  assert.equal(table(['a'], [['x|y']]), '| a |\n| --- |\n| x\\|y |');
  const links = Array.from({ length: 300 }, (_, i) => ({ link_id: 'link_' + i, node: 'time_point_' + String(i).padStart(4, '0'), role: 'frame', is_stale: i === 3, association_meta: { note: 'x'.repeat(5000) } }));
  const out = digest({ name: 'list_node_media', render: 'links' }, { summary: 's', data: { project_id: 'project_julie', links, url: 'https://storage.test/secret' } });
  assert.equal(out.project.id, 'project_julie');
  assert.ok(JSON.stringify(out).length <= 6000);
  assert.equal(out.data.links[3].is_stale, true);
  assert.ok(out.data.links_total >= 60);
  assert.doesNotMatch(JSON.stringify(out), /secret|xxxxx/);
  const page = digest({ name: 'get_skill', render: 'document' }, { summary: 's', data: { path: 'skills/a.md', content: 'y'.repeat(30000) } });
  assert.equal(page.data.content.length, 30000);
});

test('errors carry the contract envelope', () => {
  const out = renderError({ tool: { name: 'prepare_provider_job' }, message: 'WAVE_ITEM_MISMATCH', profile: { surface: 'chat_exposed' },
    error: { details: { item_key: 'character_julie:cast_turnaround', route: 'cast_turnaround', models: ['seedream_5_flash', null], job_model: 'soul_2' } } });
  assert.equal(out.isError, true);
  assert.equal(out.content[0].text, 'WAVE_ITEM_MISMATCH: character_julie:cast_turnaround was approved for seedream_5_flash on route cast_turnaround; the job asked for soul_2.');
  assert.equal(out.structuredContent.code, 'WAVE_ITEM_MISMATCH');
  // Graceful chat intake: a common refusal reads in plain words; a code with no plain text keeps its code as its message.
  assert.deepEqual(envelope('story_atom_unavailable'), { kind: 'morpheus.error/v1', code: 'story_atom_unavailable', message: 'Story Atom is reconnecting. Nothing new was started; try again in a minute.', retryable: false });
  assert.deepEqual(envelope('media_not_tagged'), { kind: 'morpheus.error/v1', code: 'media_not_tagged', message: 'media_not_tagged', retryable: false });
  const compact = JSON.parse(renderError({ tool: { name: 'prepare_provider_job' }, message: 'WAVE_ITEM_USED', profile: { surface: 'compact_receipt' }, error: { details: { item_key: 'k', max_jobs: 2 } } }).content[0].text);
  assert.equal(compact.message, 'k already ran its approved 2 job(s); a new run needs a new wave.');
  assert.match(renderError({ message: 'APPROVAL_REQUIRED', profile: { surface: 'chat_exposed' }, error: {} }).content[0].text, /not started yet: start its wave with Story Atom story_atom_approval action approve/);
});
