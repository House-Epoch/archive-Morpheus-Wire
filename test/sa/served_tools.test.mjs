// SA-2 item 1: the served MCP tools go through the store-backed core (forms, validator, runs, sources) with
// project ownership checks. Drives the real HTTP app end to end: sign-in, start, the job loop, reads, change,
// workspaces, flags, add_source → rehydrate.
import test from 'node:test';
import assert from 'node:assert/strict';
import { startStoryAtom } from '../helpers/sa_server.mjs';
import { issueToken } from '../../service/sa/auth.mjs';
import { settled } from '../../service/sa/runs.mjs';
// WP4: these tests check ingest / loop mechanics on counts written for the legacy 25-token cut; they pin it (SA_SLICER=legacy).
// The boundary cut that new builds use is tested in wp4_reads.test.mjs.
process.env.SA_SLICER = 'legacy';

const words = (n, w = 'word') => Array.from({ length: n }, (_, i) => `${w}${i}`).join(' ');
const tp = n => `time_point_${String(n).padStart(4, '0')}`;

async function pollJob(sa, token, project_id) {
  for (let i = 0; i < 50; i++) {
    const r = await sa.call(token, 'story_atom_next', { project_id });
    if (r.status !== 'running') return r;
    await settled(r.run);
  }
  throw new Error('ingest never finished');
}

test('OAuth surface: tools/list is open; a tool call without a token is 401 + WWW-Authenticate pointing at the resource metadata', async () => {
  const sa = await startStoryAtom();
  try {
    const list = await sa.mcp(null, 'tools/list', {});
    const names = list.tools.map(t => t.name);
    for (const n of ['story_atom_start', 'story_atom_find', 'story_atom_node', 'story_atom_window', 'story_atom_source',
      'story_atom_add_source', 'story_atom_change', 'story_atom_skill', 'story_atom_states', 'story_atom_workspace']) assert.ok(names.includes(n), n);
    // CONFIRM STATES and the workspace aspect action are served with their actions and shape field
    const states = list.tools.find(t => t.name === 'story_atom_states').inputSchema.properties.action.enum;
    assert.deepEqual(['suggest', 'accept', 'decline'].filter(a => !states.includes(a)), []);
    const workspace = list.tools.find(t => t.name === 'story_atom_workspace').inputSchema;
    assert.ok(workspace.properties.action.enum.includes('aspect'));
    assert.ok(workspace.properties.aspect_ratio, 'aspect_ratio is a served field');
    assert.deepEqual(list.tools.find(t => t.name === 'story_atom_start')._meta['openai/fileParams'], ['file']);
    assert.deepEqual(list.tools.find(t => t.name === 'story_atom_add_source')._meta['openai/fileParams'], ['file']);
    assert.ok(names.includes('story_atom_pregraph_start'), 'the one-call graph build is served');
    assert.ok(!names.includes('story_atom_next') && !names.includes('story_atom_submit'), 'an unknown host is not shown the window loop');
    const r = await sa.mcp(null, 'tools/call', { name: 'story_atom_skill', arguments: {} }, { raw: true });
    assert.equal(r.status, 401);
    assert.equal(r.headers.get('www-authenticate'), 'Bearer resource_metadata="https://storyatom.example/.well-known/oauth-protected-resource"');
    const meta = await (await fetch(sa.url + '/.well-known/oauth-protected-resource')).json();
    assert.deepEqual([meta.resource, meta.authorization_servers], ['https://storyatom.example/mcp', ['https://home.example']]);
    assert.equal((await sa.mcp('story_atom_token_forged_forged_forged', 'tools/call', { name: 'story_atom_skill', arguments: {} }, { raw: true })).status, 401);
    const init = await sa.mcp(null, 'initialize', { protocolVersion: '2025-06-18', clientInfo: { name: 'ChatGPT' } });
    assert.match(init.instructions, /story_atom_start/);
  } finally { await sa.close(); }
});

test('the whole loop over HTTP: start → extract → cleanup → L5 → living stage (validator) → satisfied; reads return source', async () => {
  const sa = await startStoryAtom();
  const nik = await sa.signIn('Nik');
  try {
    const start = await sa.call(nik.token, 'story_atom_start', { text: words(60), name: 'Julie' });
    assert.equal(start.done, false);
    assert.match(start.continuation, /Ingestion is running/);
    assert.match(start.project_id, /^project_[a-f0-9]{32}$/);
    assert.equal(start.status, 'running');
    const project_id = start.project_id;
    let job = await pollJob(sa, nik.token, project_id);
    assert.deepEqual([job.stage, job.job, job.time_points], ['extract', 'extract_time_point_0001', 'time_point_0001..time_point_0003']);
    assert.equal(job.loop_status, 'NOT SATISFIED');
    assert.match(job.continuation, /story_atom_submit/);
    assert.match(job.source, /^\[time_point_0001\] word0 /);
    assert.match(job.instructions, /STORY ATOM — TEMPORAL PASS/);
    assert.ok(job.forms.characters && job.forms.time_point && !job.forms.goals);
    // a submit for another job is refused and the current job comes back
    const wrong = await sa.call(nik.token, 'story_atom_submit', { project_id, job: 'extract_time_point_0003', forms: {} });
    assert.equal(wrong.done, false);
    assert.match(wrong.continuation, /returned job/);
    assert.deepEqual([wrong.accepted, wrong.next.job], [false, 'extract_time_point_0001']);
    let r = await sa.call(nik.token, 'story_atom_submit', { project_id, job: job.job, forms: {
      characters: [{ name: 'Julie', appearance: 'red coat', time_points: [tp(1)] }, { name: 'Julie', time_points: [tp(2)] }],
      locations: [{ name: 'Last Light Bar', interior_exterior: 'interior', time_points: [tp(1)] }],
      time_point: [{ time_point: tp(1), location: 'location_last_light_bar', cast: [], props: [], action: 'Julie waits.', dialogue: [] }],
      goals: [{ name: 'Not now', time_points: [tp(1)] }],
    } });
    assert.equal(r.accepted, true);
    assert.equal(r.done, false);
    assert.equal(r.loop_status, 'NOT SATISFIED');
    assert.match(r.continuation, /^NOT SATISFIED/);
    assert.deepEqual(r.rejected_kinds, []);                      // the extract stage does not list goals: written as a generic node, not refused
    assert.deepEqual(r.rejected, []);
    const loose = await sa.call(nik.token, 'story_atom_node', { project_id, node: 'information_not_now' });
    assert.equal(loose.node.kind, 'information');
    assert.equal(loose.node.name, 'Not now');
    assert.equal(loose.node.fields.notes, ['form: goals', 'time_points: ["time_point_0001"]'].join('\n'));
    assert.ok(r.written >= 3);
    assert.ok(r.flags === undefined);
    // one 4-point window covers the 3 time points: its submit merges and the pass moves on to cleanup
    assert.deepEqual(r.windows, { staged: 1, of: 1, merged: 1 });
    assert.equal(r.next.stage, 'cleanup');
    assert.equal(r.next.time_points, 'time_point_0001..time_point_0003');
    r = await sa.call(nik.token, 'story_atom_submit', { project_id, job: r.next.job, forms: {
      time: [{ name: 'Story', time_points: [tp(1)] }],
      era: [{ name: 'Now', born_from: ['time_story'], time_points: [tp(1)] }],
    } });
    assert.equal(r.next.stage, 'l5_pass');
    r = await sa.call(nik.token, 'story_atom_submit', { project_id, job: r.next.job, forms: { goals: [{ name: 'Get out', born_from: ['character_julie'], time_points: [tp(1)] }] } });
    assert.equal(r.next.stage, 'living_stage');
    assert.match(r.next.instructions, /core memory/);
    r = await sa.call(nik.token, 'story_atom_submit', { project_id, job: 'living_stage', forms: {} });
    assert.equal(r.accepted, true);
    // characters / locations have empty born_from: a readiness count, not a failure (live run 2026-11-11, item 9)
    assert.ok(r.validation.readiness.born_from_pending >= 2);
    assert.equal(r.next.done, true);
    assert.equal(r.next.stage, 'satisfied');
    assert.equal(r.done, true);
    assert.doesNotMatch(r.continuation, /[Rr]epair/);
    assert.ok(r.next.validation.readiness.born_from_pending >= 2);
    assert.equal(r.next.validation.rejects, r.next.validation.problems.length);
    // reads
    const found = await sa.call(nik.token, 'story_atom_find', { project_id, query: 'julie' });
    // the same name twice in a window is one node with both time points
    assert.deepEqual(found.nodes.map(n => n.node), ['character_julie']);
    assert.deepEqual((await sa.call(nik.token, 'story_atom_node', { project_id, node: 'character_julie' })).node.time_points, 2);   // the node read gives the count
    assert.match(found.source[0].text, /^word0/);
    const node = await sa.call(nik.token, 'story_atom_node', { project_id, node: 'goal_get_out' });
    assert.deepEqual(node.born_from, [{ node: 'character_julie', kind: 'characters', status: 'resolved' }]);
    const win = await sa.call(nik.token, 'story_atom_window', { project_id, from: tp(1), to: tp(2) });
    assert.deepEqual([win.time_points.length, win.time_points[0].location], [2, 'location_last_light_bar']);
    const src = await sa.call(nik.token, 'story_atom_source', { project_id, time_points: [tp(3)] });
    assert.equal(src.source[0].text, words(60).split(' ').slice(50).join(' '));
    // living stage writes through the same forms: born_from is now enforced, and first write wins
    const unparented = await sa.call(nik.token, 'story_atom_change', { project_id, forms: { characters: [{ node: 'character_julie', expected_version: 1, appearance: 'green coat' }] } });
    assert.equal(unparented.written, 1);
    assert.deepEqual(unparented.rejected, []);
    const ch = await sa.call(nik.token, 'story_atom_change', { project_id, forms: { goals: [{ node: 'goal_get_out', expected_version: 1, description: 'Leave before the storm.' }] } });
    assert.equal(ch.written, 1);
    const late = await sa.call(nik.token, 'story_atom_change', { project_id, forms: { goals: [{ node: 'goal_get_out', expected_version: 1, description: 'Stay.' }] } });
    assert.equal(late.written, 1);   // stale expected_version: re-read and applied to the current version
    assert.deepEqual(late.rejected, []);
    assert.equal((await sa.call(nik.token, 'story_atom_node', { project_id, node: 'goal_get_out' })).node.version, 3);
    // run status, scoped to the owner
    assert.equal((await sa.call(nik.token, 'story_atom_run', { run: start.run })).status, 'done');
  } finally { await sa.close(); }
});

test('project ownership: another user cannot read, write or poll a project or run that is not theirs', async () => {
  const sa = await startStoryAtom();
  const nik = await sa.signIn('Nik'), eve = await sa.signIn('Eve');
  try {
    const start = await sa.call(nik.token, 'story_atom_start', { text: words(10), name: 'Julie' });
    await settled(start.run);
    for (const [name, args] of [['story_atom_next', {}], ['story_atom_find', {}], ['story_atom_node', { node: 'x' }], ['story_atom_source', { time_points: [tp(1)] }],
      ['story_atom_change', { forms: {} }], ['story_atom_add_source', { text: 'more' }], ['story_atom_flags', {}], ['story_atom_workspace', { action: 'list' }]]) {
      const r = await sa.call(eve.token, name, { project_id: start.project_id, ...args });
      assert.equal(r.error?.code, 'NO_SUCH_PROJECT', name);
    }
    assert.equal((await sa.call(eve.token, 'story_atom_run', { run: start.run })).error.code, 'NO_SUCH_RUN');
    assert.deepEqual((await sa.call(eve.token, 'story_atom_projects', { action: 'list' })).projects, []);
    const projects = (await sa.call(nik.token, 'story_atom_projects', { action: 'list' })).projects;
    assert.deepEqual(projects.map(p => p.project_id), [start.project_id]);
    assert.equal(projects[0].legacy_project_id, 'project_julie');
    // a read-only token cannot write
    const ro = (await issueToken(sa.store, { user_id: nik.user, scopes: ['projects:read'] })).access_token;
    assert.equal((await sa.call(ro, 'story_atom_change', { project_id: start.project_id, forms: {} })).error.code, 'FORBIDDEN_SCOPE');
    assert.ok((await sa.call(ro, 'story_atom_find', { project_id: start.project_id })).nodes);
  } finally { await sa.close(); }
});

test('the Claude fallback API key works as the bearer on /mcp', async () => {
  const sa = await startStoryAtom();
  const nik = await sa.signIn('Nik');
  try {
    const key = (await sa.internal('/internal/api_keys', {}, { user: nik.user })).body.api_key;
    assert.deepEqual((await sa.call(key, 'story_atom_projects', { action: 'list' })).projects, []);
  } finally { await sa.close(); }
});

test('attachment paths and malformed file objects fail before project or run creation; full-text fallback stays lossless',async()=>{
  const delivered=[];
  const sa=await startStoryAtom({deps:{getDocument:async file=>{delivered.push(file);return {text:'A complete uploaded second scene.',file_name:file.file_name,format:'docx'};}}}),owner=await sa.signIn('Attachment Owner');
  try{
    const invalid=await sa.call(owner.token,'story_atom_start',{name:'Must not be created',file:'/workspace/InterKnotted_Episode_1_The_Last_Fall(1)(1).docx'});
    assert.equal(invalid.error.code,'INVALID_FILE');
    assert.match(invalid.text,/complete source|complete.*text/);
    assert.equal((await sa.store.list('sa_projects')).length,0);
    assert.equal((await sa.store.list('sa_runs')).length,0);
    const text='INT. ROOM — NIGHT\n\nREN: The entire scene stays here.\nNo lines are summarized, reordered, or silently removed.';
    const started=await sa.call(owner.token,'story_atom_start',{name:'Attachment fallback',text});
    await settled(started.run);
    assert.equal((await sa.store.list('sa_sources',{project_id:started.project_id}))[0].text,text);
    const runs=(await sa.store.list('sa_runs')).length;
    for(const file of ['/workspace/source.docx',null,[],{}, {file_id:'valid'}, {file_id:'',download_url:'https://files.example/source.docx'}, {file_id:'valid',download_url:'https://files.example/source.docx',file_name:123}]){
      const refused=await sa.call(owner.token,'story_atom_add_source',{project_id:started.project_id,file});
      assert.ok(['INVALID_FILE','INVALID_FILE_URL'].includes(refused.error.code));
      assert.equal((await sa.store.list('sa_runs')).length,runs,'invalid transport never queues a doomed ingest run');
      assert.equal((await sa.store.list('sa_sources')).length,1);
    }
    const file={file_id:'host-uploaded-file',download_url:'https://files.example/source.docx',file_name:'source.docx'};
    const uploaded=await sa.call(owner.token,'story_atom_add_source',{project_id:started.project_id,file});
    await settled(uploaded.run);
    assert.deepEqual(delivered,[file],'a correctly transformed host upload still uses the existing document converter');
    assert.equal((await sa.store.list('sa_sources',{project_id:started.project_id}))[1].text,'A complete uploaded second scene.');
  }finally{await sa.close();}
});

test('workspaces, flags and add_source → rehydrate through the served tools', async () => {
  const sa = await startStoryAtom();
  const nik = await sa.signIn('Nik');
  try {
    const start = await sa.call(nik.token, 'story_atom_start', { text: words(25), name: 'Julie' });
    const project_id = start.project_id;
    let job = await pollJob(sa, nik.token, project_id);
    while (!job.done) job = (await sa.call(nik.token, 'story_atom_submit', { project_id, job: job.job, forms: job.stage === 'extract' ? { time: [{ name: 'Story', time_points: [tp(1)] }] } : {} })).next;
    const ws = await sa.call(nik.token, 'story_atom_workspace', { project_id, action: 'create', name: 'Trailer', output: 'trailer' });
    assert.deepEqual([ws.id, ws.time_points], ['workspace_trailer', [tp(1)]]);
    // F2: the person's shape goes in through the tool and comes back on read
    assert.equal((await sa.call(nik.token, 'story_atom_workspace', { project_id, action: 'aspect', workspace_id: ws.id, aspect_ratio: '9:16' })).aspect_ratio, '9:16');
    assert.equal((await sa.call(nik.token, 'story_atom_workspace', { project_id, action: 'read', workspace_id: ws.id })).aspect_ratio, '9:16');
    assert.equal((await sa.call(nik.token, 'story_atom_workspace', { project_id, action: 'aspect', workspace_id: ws.id, aspect_ratio: '7:3' })).error.code, 'INVALID_WORKSPACE');
    assert.equal((await sa.call(nik.token, 'story_atom_workspace', { project_id, action: 'create', name: 'X', output: 'podcast' })).error.code, 'INVALID_WORKSPACE');
    assert.equal((await sa.call(nik.token, 'story_atom_projects', { action: 'open', project_id })).current_workspace_id, 'workspace_trailer');
    const flags = await sa.call(nik.token, 'story_atom_flags', { project_id, entries: [{ kind: 'review_finding', node: tp(1), message: 'Check the opening line.' }] });
    assert.equal(flags.form.raised.length, 1);
    // story_atom_flags returns groups by kind (WP4: no `open` list); each item carries its flag id
    const flag = flags.groups.find(g => g.kind === 'review_finding').items[0];
    const answered = await sa.call(nik.token, 'story_atom_flags', { project_id, entries: [{ flag: flag.flag, status: 'dismissed' }] });
    assert.ok(!answered.groups.some(g => g.items.some(f => f.flag === flag.flag)));
    assert.equal((await sa.call(nik.token, 'story_atom_rebase', { project_id, workspace_id: 'workspace_trailer' })).form, 'rebase_form');
    // new source: extract the new time point, then REHYDRATE instead of the living stage
    const add = await sa.call(nik.token, 'story_atom_add_source', { project_id, text: words(25, 'new') });
    await settled(add.run);
    job = await pollJob(sa, nik.token, project_id);
    assert.deepEqual([job.stage, job.job], ['extract', 'extract_time_point_0002']);
    while (job.stage !== 'rehydrate') job = (await sa.call(nik.token, 'story_atom_submit', { project_id, job: job.job, forms: {} })).next;
    assert.match(job.instructions, /REHYDRATE AFFECTED KNOWLEDGE/);
  } finally { await sa.close(); }
});

test('every tool call is observed: tool, user, latency, ok/error code, args size, never the arguments', async () => {
  const sa = await startStoryAtom();
  const nik = await sa.signIn('Nik');
  try {
    await sa.call(nik.token, 'story_atom_start', { text: 'secret screenplay words', name: 'Julie' });
    await sa.call(nik.token, 'story_atom_node', { project_id: 'project_julie', node: 'character_nobody' });
    const rows = await sa.store.list('sh_observations', {});
    assert.deepEqual(rows.map(r => [r.tool, r.ok, r.error_code]), [['story_atom_start', true, null], ['story_atom_node', false, 'NO_SUCH_NODE']]);
    assert.ok(rows.every(r => r.user_id === 'user_nik' && r.args_size > 0 && r.service === 'story_atom'));
    assert.ok(!JSON.stringify(rows).includes('secret screenplay'));
    assert.ok(!JSON.stringify(sa.logs).includes('secret screenplay'));
  } finally { await sa.close(); }
});

