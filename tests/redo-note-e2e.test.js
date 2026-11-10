import test from 'node:test';
import assert from 'node:assert/strict';
import { prepareWaveItem } from '../src/core/tools/execution.js';
import { submitReview } from '../src/core/execution/review.js';
import { priceSlot } from '../src/core/execution/waves.js';
import { CAST_TEMPLATE } from '../src/core/compose/cast-template.js';

// End to end through the real functions: a redo note given in submitReview is stored on the redo wave's item (priceSlot),
// prepareWaveItem reads that item back and prepareProviderJob builds the final prompt with the note in it. A prompt_append given
// to prepareWaveItem lands after the note. Nothing here calls a provider or the database; the fakes follow media-wiring.test.js,
// advisory-gates.test.js and media-review.test.js.

const OWNER = 'user_julie_writer';
const PROJECT = 'project_julie';
const WS = 'workspace_0001';
const TEMPLATE = 'media_' + 'd'.repeat(32);
const STYLE = 'media_' + 'e'.repeat(32);
const NOTE = 'Move the scar to the right cheek.';
const APPEND = 'Soft window light from the left.';

const TOOL = { name: 'generate_image', description: '', inputSchema: { type: 'object', properties: { params: { type: 'object', properties: {
  prompt: { type: 'string' }, model: { type: 'string' }, aspect_ratio: { type: 'string' }, medias: { type: 'array' } } } } } };

const JULIE = priceSlot(WS, { node: 'character_julie', slot: 'cast_turnaround', kind: 'cast' });
const EVAN = priceSlot(WS, { node: 'character_evan', slot: 'cast_turnaround', kind: 'cast' });
const JOB_JULIE = { job_id: 'job_julie', item_key: JULIE.key, state: 'ingested', spec: { route: 'cast_turnaround', association: { node: 'character_julie', role: 'reference' } },
  outputs: [{ media_id: 'media_' + 'a'.repeat(32), status: 'ready' }], error_code: null };
const JOB_EVAN = { job_id: 'job_evan', item_key: EVAN.key, state: 'ingested', spec: { route: 'cast_turnaround', association: { node: 'character_evan', role: 'reference' } },
  outputs: [{ media_id: 'media_' + 'b'.repeat(32), status: 'ready' }], error_code: null };
const REFERENCES_ID = 'wave_' + '1'.repeat(32);
const REFERENCES = { wave_id: REFERENCES_ID, workspace_id: WS, wave: 'references', state: 'approved', items: [JULIE, EVAN], estimate_credits: JULIE.credits + EVAN.credits,
  jobs: [{ job_id: 'job_julie', item_key: JULIE.key, state: 'ingested' }, { job_id: 'job_evan', item_key: EVAN.key, state: 'ingested' }] };

// The graph answers for a cast member: identity and style fields, the style reference a media id, the story confirmed.
const GRAPH = { style_ref: STYLE, style_line: 'Oil paint, muted palette.', story_confirmed: true,
  identity: { character_name: 'Julie', appearance: 'red coat, late 30s', age: 38, wardrobe: 'red wool coat' } };

// One in-memory fake context. repo.wave keeps what 'request' receives and returns it on 'read'; a redo wave is approved for
// prepare (the fake stands for the person's approval). repo.execution reads the finished jobs and records 'prepare'.
function fakeCtx() {
  const h = { prepared: [], waves: new Map([[REFERENCES_ID, structuredClone(REFERENCES)]]), decisions: [], jobs: new Map([[JOB_JULIE.job_id, JOB_JULIE], [JOB_EVAN.job_id, JOB_EVAN]]) };
  h.spec = () => h.prepared.at(-1).spec;
  h.ctx = {
    owner: OWNER, config: {},
    providers: { list: async () => ({ connections: [{ provider: 'higgsfield' }] }), session: async (provider, owner, fn) => fn({ tools: async () => [TOOL] }) },
    repo: {
      wave: async (owner, action, p) => {
        if (action === 'read') {
          const w = h.waves.get(p.wave_id);
          if (!w) throw Object.assign(new Error('not_found'), { status: 404 });
          return { ...w, state: 'approved' };
        }
        if (action === 'request') {
          const wave_id = 'wave_' + String(h.waves.size + 1).padStart(32, '0');
          const w = { wave_id, workspace_id: p.workspace_id, wave: p.wave, state: 'pending_approval', items: structuredClone(p.items), jobs: [],
            estimate_credits: p.items.reduce((s, i) => s + i.credits, 0), idempotency_key: p.idempotency_key };
          h.waves.set(wave_id, w);
          return w;
        }
        if (action === 'review_record') { h.decisions.push(...p.decisions.map(d => ({ ...d, wave_id: p.wave_id, redo_wave_id: p.redo_wave_id }))); return { recorded: p.decisions.length }; }
        if (action === 'review_read') return { decisions: h.decisions };
        throw new Error('unexpected wave action ' + action);
      },
      execution: async (owner, action, p) => {
        if (action === 'read') {
          const job = h.jobs.get(p.job_id);
          if (!job) throw Object.assign(new Error('not_found'), { status: 404 });
          return job;
        }
        if (action !== 'prepare') throw new Error('unexpected execution action ' + action);
        h.prepared.push(p);
        return { job_id: 'job_redo_julie', project_id: PROJECT, state: 'prepared', version: 1, spec: p.spec, outputs: [], inputs_bound: [] };
      },
      media: async (owner, action, p) => {
        if (action === 'node_links') return { links: [] };
        // The cast template is reserved, stored and finalized by the service (castTemplateMediaId): the fake keeps it ready.
        if (action === 'reserve_media_upload') return { media_id: TEMPLATE, status: 'pending', object_path: 'tpl/' + TEMPLATE };
        if (action === 'finalize_media_upload') return { media_id: p.media_id, status: 'ready' };
        if (action === 'media_capability') return p.media_id === TEMPLATE ? { status: 'ready', media_id: TEMPLATE, sha256: CAST_TEMPLATE.sha256 } : { status: 'ready', media_id: p.media_id };
        throw new Error('unexpected media action ' + action);
      },
    },
    storyAtom: { graphFields: async () => GRAPH },
  };
  return h;
}

// Review Julie's cast sheet with a redo note (Evan is kept) and return the redo wave the review proposed.
async function redoJulie(h, note) {
  const r = await submitReview(h.ctx, { project_id: PROJECT, wave_id: REFERENCES_ID, decisions: [
    { item: 'job_julie', decision: 'redo', note }, { item: 'job_evan', decision: 'keep' }] });
  assert.equal(r.redo.state, 'pending_approval', 'the redo waits for its approval');
  assert.deepEqual(r.warnings, []);
  return r.redo;
}

test('a redone cast sheet prompt contains the redo note: submitReview stores it on the redo item and prepareWaveItem puts it in the final prompt', async () => {
  const h = fakeCtx();
  const redo = await redoJulie(h, NOTE);
  const stored = h.waves.get(redo.wave_id).items.find(i => i.key === JULIE.key);
  assert.equal(stored.route, 'cast_turnaround', 'the stored item keeps its route');
  assert.equal(stored.redo_note, NOTE, 'the review note is on the redo wave item');
  const out = await prepareWaveItem(h.ctx, { project_id: PROJECT, wave_id: redo.wave_id, item: JULIE.key, provider: 'higgsfield', idempotency_key: 'redo-note-prepare-0001' });
  assert.ok(out.data.final_prompt.includes('Redo note: ' + NOTE), 'the final prompt carries the note');
  assert.equal(h.spec().arguments.params.prompt, out.data.final_prompt, 'the prepared job carries the same final prompt');
  assert.ok(out.data.final_prompt.includes('Julie'), 'the template is built from the graph fields');
  assert.equal(out.data.final_prompt.split('Redo note:').length, 2, 'the note appears once');
});

test('a prompt_append given to prepareWaveItem lands after the redo note in the final prompt', async () => {
  const h = fakeCtx();
  const redo = await redoJulie(h, NOTE);
  const out = await prepareWaveItem(h.ctx, { project_id: PROJECT, wave_id: redo.wave_id, item: JULIE.key, provider: 'higgsfield',
    idempotency_key: 'redo-note-prepare-0002', prompt_append: APPEND });
  const fp = out.data.final_prompt;
  assert.ok(fp.includes('Redo note: ' + NOTE), 'the note is still there');
  assert.ok(fp.includes(APPEND), 'the append is there');
  assert.ok(fp.indexOf('Redo note: ' + NOTE) < fp.indexOf(APPEND), 'the append comes after the note');
  assert.ok(fp.endsWith(APPEND), 'the append is the last text of the prompt');
  assert.equal(h.spec().arguments.params.prompt, fp);
});
