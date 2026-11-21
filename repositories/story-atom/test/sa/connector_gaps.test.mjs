// Connector parity: native media names, job approval by job_id, graph edit forms, workspace submit_form, capability map.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createUser, createProject } from '../../service/sa/projects.mjs';
import { createWorkspace } from '../../service/sa/workspaces.mjs';
import { callTool, TOOLS, SKILL } from '../../service/sa/tools.mjs';
import { conversationApproval } from '../../service/sa/approval-confirmation.mjs';
import { morpheusClient } from '../../service/sa/morpheus.mjs';
import { NATIVE_MEDIA_NAMES } from '../../service/sdk/native-media.mjs';
import { createHostInstructions } from '../../service/sdk/host-instructions.mjs';
import { timePointId } from '../../service/sa/ids.mjs';

const JOB = 'job_' + 'c'.repeat(32);
const SCOPES = ['projects:read', 'projects:write', 'media:read', 'media:write'];
async function fixture() {
  const store = createMemoryStore(), user = await createUser(store, { name: 'Nik' });
  const project = await createProject(store, { owner_id: user.id, name: 'Harbour' });
  const workspace = await createWorkspace(store, { project_id: project.id, name: 'Trailer', output: 'trailer' });
  await store.bulkUpsert('sa_time_points', [1, 2].map(i => ({ project_id: project.id, id: timePointId(i), order: i, text: 'moment ' + i, source_span: {} })));
  return { store, user, project, workspace };
}
const tool = name => TOOLS.find(t => t.name === name);

test('native media names: the four new tools are served, the retired estimate_wave is not', () => {
  for (const n of ['unlink_node_media', 'prepare_wave_item', 'retry_failed_image_job', 'link_stored_result', 'request_image_edit', 'send_graph_note', 'start_assembly', 'read_assembly', 'export_comic_bundle', 'plan_timeline_edit', 'render_timeline_edit']) assert.ok(NATIVE_MEDIA_NAMES.includes(n), n);
  assert.ok(!NATIVE_MEDIA_NAMES.includes('estimate_wave'));
  assert.ok(!NATIVE_MEDIA_NAMES.includes('assemble_workspace'), 'assembly is start_assembly / read_assembly; no assemble_workspace tool exists');
  assert.equal(new Set(NATIVE_MEDIA_NAMES).size, NATIVE_MEDIA_NAMES.length);
});

const HASH = 'd'.repeat(64);
test('approve with job_id reads the prepared job, sends exactly {project_id, job_id, manifest_hash, expected_version}, and returns the media answer text-first', async () => {
  const { store, user, project, workspace } = await fixture(), sent = [], reads = [];
  const morpheus = { approveWave: async (u, b) => { sent.push([u, b]); return { job_id: JOB, route: 'cast_edit', status: 'approved', price: { estimate_credits: 4, unit: 'Higgsfield credits' }, credits: 4,
      summary: 'Job ' + JOB + ' on route cast_edit is approved (4 Higgsfield credits). The queue submits it once.', job: { job_id: JOB } }; },
    reviewWave: async () => assert.fail('no wave read for a job') };
  const readJob = async x => { reads.push(x); return { job_id: JOB, project_id: project.id, manifest_hash: HASH, version: 3 }; };
  const ctx = { store, morpheus, readJob, scopes: SCOPES };
  const base = { action: 'approve', project_id: project.id, workspace_id: workspace.id, job_id: JOB };
  const out = await conversationApproval(ctx, user.id, { ...base, delegated_in_chat: true });
  assert.deepEqual(reads, [{ project_id: project.id, job_id: JOB }]);
  assert.deepEqual(sent, [[user.id, { project_id: project.id, job_id: JOB, manifest_hash: HASH, expected_version: 3 }]]);
  assert.match(out.text, /^Job job_c+ on route cast_edit is approved \(4 Higgsfield credits\)/);
  assert.deepEqual([out.job_id, out.route, out.status, out.credits, out.price.unit], [JOB, 'cast_edit', 'approved', 4, 'Higgsfield credits']);
  // the caller's own binding is used as given and the job is not read
  reads.length = 0; sent.length = 0;
  await conversationApproval(ctx, user.id, { ...base, delegated_in_chat: true, manifest_hash: 'e'.repeat(64), expected_version: 5 });
  assert.equal(reads.length, 0);
  assert.deepEqual(sent[0][1], { project_id: project.id, job_id: JOB, manifest_hash: 'e'.repeat(64), expected_version: 5 });
  sent.length = 0;
  // owner decision 2026-11-09: no delegation flag or price approval is needed; the job starts
  const plain = await conversationApproval(ctx, user.id, base);
  assert.equal(plain.job_id, JOB); assert.equal(sent.length, 1); sent.length = 0;
  await assert.rejects(conversationApproval(ctx, user.id, { ...base, job_id: 'job_x', delegated_in_chat: true }), /INVALID_APPROVAL/);
  await assert.rejects(conversationApproval(ctx, user.id, { ...base, action: 'present' }), /INVALID_APPROVAL/);
  await assert.rejects(conversationApproval(ctx, user.id, { ...base, wave_id: 'wave_' + 'a'.repeat(32), delegated_in_chat: true }), /INVALID_APPROVAL/);
  await assert.rejects(conversationApproval(ctx, user.id, { ...base, delegated_in_chat: true, manifest_hash: 'short', expected_version: 1 }), /INVALID_APPROVAL/);
  await assert.rejects(conversationApproval({ ...ctx, readJob: async () => ({ job_id: 'job_' + 'f'.repeat(32), manifest_hash: HASH, version: 1 }) }, user.id, { ...base, delegated_in_chat: true }), /APPROVAL_CONTEXT_MISMATCH/);
  assert.equal(sent.length, 0);
  const schema = tool('story_atom_approval').inputSchema;
  assert.ok(schema.properties.job_id && schema.properties.manifest_hash && schema.properties.expected_version);
  assert.ok(!schema.required.includes('wave_id'));
  assert.match(tool('story_atom_approval').description, /cast_edit/);
});

test('a media refusal on a job approval keeps its code, message and details', async () => {
  const { store, user, project, workspace } = await fixture();
  const client = morpheusClient({ url: 'http://media.test', serviceToken: 't', fetchImpl: async () =>
    Response.json({ code: 'JOB_NOT_APPROVABLE', message: 'The job is not prepared.', details: { route: 'cast_edit', missing: ['prompt'] } }, { status: 409 }) });
  const ctx = { store, morpheus: client, readJob: async () => ({ job_id: JOB, manifest_hash: HASH, version: 2 }), scopes: SCOPES };
  await assert.rejects(conversationApproval(ctx, user.id, { action: 'approve', project_id: project.id, workspace_id: workspace.id, job_id: JOB, delegated_in_chat: true }),
    e => e.message === 'JOB_NOT_APPROVABLE' && e.detail.message === 'The job is not prepared.' && e.detail.details.missing[0] === 'prompt' && e.detail.http_status === 409);
});

test('story_atom_change accepts rename, merge, unmerge, semantic_relation, time_point and node_retire forms', async () => {
  const { store, user, project } = await fixture(), c = { store }, id = project.id;
  const change = forms => callTool(c, user.id, 'story_atom_change', { project_id: id, forms });
  const seeded = await change({ characters: [
    { name: 'Ren', description: 'Lead', time_points: [timePointId(1)] }, { name: 'Ren Okada', description: 'Lead, full name', time_points: [timePointId(2)] }],
  props: [{ name: 'Lantern', description: 'A lantern', time_points: [timePointId(1)] }, { name: 'Spare', description: 'dup', time_points: [timePointId(2)] }] });
  assert.deepEqual(seeded.rejected, []);
  const read = () => callTool(c, user.id, 'story_atom_graph', { project_id: id });
  const g0 = await read(), by = n => g0.nodes.find(x => x.name === n);
  const ren = by('Ren').id, okada = by('Ren Okada').id, lantern = by('Lantern').id, spare = by('Spare');
  assert.deepEqual((await change({ characters: [{ node: ren, name: 'Ren Sato' }] })).rejected, []);
  assert.equal((await read()).nodes.find(n => n.id === ren).name, 'Ren Sato');
  assert.deepEqual((await change({ characters: [{ node: ren, born_from: [okada] }] })).rejected, []);
  assert.deepEqual((await read()).parents[ren], [okada]);
  assert.deepEqual((await change({ characters: [{ node: ren, born_from: [] }] })).rejected, []);
  assert.deepEqual((await read()).parents[ren] ?? [], []);
  assert.deepEqual((await change({ semantic_relation: [{ node: lantern, relation: 'held_by', target: ren, time_points: [timePointId(1)] }] })).rejected, []);
  assert.deepEqual((await change({ time_point: [{ time_point: timePointId(1), cast: [ren], props: [lantern], action: 'Ren lifts the lantern', dialogue: [] }] })).rejected, []);
  const ret = await change({ node_retire: [{ node: spare.id, expected_version: spare.version, reason: 'duplicate', time_points: [timePointId(2)] }] });
  assert.deepEqual(ret.rejected, [], JSON.stringify(ret.rejected));
  const d = tool('story_atom_change').description;
  for (const k of ['RENAME', 'MERGE', 'UNMERGE', 'RETIRE', 'node_retire', 'semantic_relation', 'time_point', 'same_as', 'persona']) assert.match(d, new RegExp(k));
});

test('story_atom_workspace submit_form creates and changes workspaces; style_ref stays refused', async () => {
  const { store, user, project, workspace } = await fixture(), c = { store }, id = project.id;
  const props = tool('story_atom_workspace').inputSchema.properties;
  assert.ok(props.action.enum.includes('submit_form'));
  assert.ok(!('style_ref' in props));
  const r = await callTool(c, user.id, 'story_atom_workspace', { project_id: id, action: 'submit_form', entries: [
    { name: 'Social cut', output: 'trailer', aspect_ratio: '9:16' }, { workspace: workspace.id, aspect_ratio: '1:1' }, { name: 'Bad', output: 'trailer', style_ref: 'media_1' }] });
  assert.equal(r.written.length, 2);
  assert.equal(r.written[0].created, true);
  assert.equal(r.rejected.length, 1);
  assert.match(r.rejected[0].problems[0], /style_ref/);
  assert.equal((await callTool(c, user.id, 'story_atom_workspace', { project_id: id, action: 'read', workspace_id: workspace.id })).aspect_ratio, '1:1');
  const s = await callTool(c, user.id, 'story_atom_workspace', { project_id: id, action: 'style', workspace_id: workspace.id, style_ref: 'media_1' });
  assert.equal(s.error, undefined, 'a stray style_ref is no longer forwarded and rejected');
});

test('capability map binds approve, review, rebase, graph, source, enrich, recover and graph_edit; flow text is current', async () => {
  const want = { approve: 'story_atom_approve', frame_review: 'story_atom_frame_review', rebase: 'story_atom_rebase', graph: 'story_atom_graph', source: 'story_atom_source',
    enrich: 'story_atom_enrich_start', pregraph_recover: 'story_atom_pregraph_recover', pregraph_retry: 'story_atom_pregraph_retry',
    graph_note_investigate: 'story_atom_graph_note_investigate', graph_edit: 'story_atom_change' };
  const r = await createHostInstructions().compose({ tools: Object.values(want).map(name => ({ name })), skill: SKILL() });
  for (const [k, t] of Object.entries(want)) { assert.equal(r.studio_tool_map[k].status, 'available', k); assert.deepEqual(r.studio_tool_map[k].tools, [t]); }
  assert.match(r.text, /morpheus_unlink_node_media/);
  assert.match(r.text, /prepared job_id/);
  assert.match(r.text, /morpheus_retry_failed_image_job/);
  assert.doesNotMatch(r.text, /merge, unlink, rename or retire\) unless/);
});
