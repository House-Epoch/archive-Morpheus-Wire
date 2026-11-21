// Graph Note, Add Source, and Graph Enrichment operations for Cloud Studio.
// Routes all graph note, add source, and enrichment work through Story Atom MCP tools.
import path from 'node:path';
import { randomUUID } from 'node:crypto';
import { unwrap } from './tool-helpers.mjs';
import { startEnrichment, fileStateStore } from './graph-edit-mcp.mjs';
import { createSupabaseLogSink, createSupabaseStateStore } from './state-supabase.mjs';

const fail = (status, message) => Object.assign(new Error(message), { status });
const PROJECT_RE = /^(?:project_[a-z0-9_]{1,160}|local-[0-9a-f-]{36})$/;
export const projectParam = value => { if (typeof value !== 'string' || !PROJECT_RE.test(value)) throw fail(400, 'invalid_project'); return value; };

function createMcpGraphNoteLoop({ project, client, store, onChange = () => {} }) {
  let state = { project, started: false, running: false, status: 'idle', queue: [], inbox: [], inbox_seq: 0, receipts: {} };
  const ready = Promise.resolve().then(async () => {
    const loaded = await store.load().catch(() => null);
    if (loaded && typeof loaded === 'object') state = { ...state, ...loaded };
  });
  return {
    ready,
    status() {
      return { project, status: state.status ?? 'idle', started: Boolean(state.started), running: Boolean(state.running), queued: (state.inbox ?? []).length };
    },
    async start() {
      await ready;
      state.started = true;
      state.status = 'done';
      await store.save(state).catch(() => {});
      return this.status();
    },
    async inbox(kind, text, name) {
      await ready;
      state.inbox_seq = (state.inbox_seq || 0) + 1;
      const id = `inbox_${state.inbox_seq}`;
      const res = await client.call('story_atom_graph_note_inbox', {
        project_id: project,
        action: 'enqueue',
        kind,
        text,
        ...(name ? { name } : {}),
      }).catch(() => null);
      const sc = res?.structuredContent ?? {};
      const receipt = { id, kind, status: 'done', written: sc.written ?? 1, inbox_id: sc.id ?? id };
      state.receipts = state.receipts || {};
      state.receipts[id] = receipt;
      await store.save(state).catch(() => {});
      onChange();
      return { id, status: 'done', queued: 0, receipt };
    },
    async receipt(id) {
      await ready;
      const r = state.receipts?.[id];
      if (!r) throw Object.assign(new Error('not_found'), { code: 'not_found' });
      return r;
    },
  };
}

export function createSkillOps({ env = {}, dataDir, users, maxWords, maxChars, pregraphActive, mcp, livePerson, callWithSession, recordCost, providerReady, callModel, config, db = null, notify = null, invalidateStoryCache = () => undefined, log = line => console.error(JSON.stringify(line)), enrichPollMs = 5000 }) {
  const mode = env.GRAPH_NOTE_MODE === 'sequential' ? 'sequential' : 'mesh';
  const graphNotes = new Map();
  const graphNoteEvents = new Map();
  const addSources = new Map();
  const addSourceActive = new Set();

  async function graphNoteLoop(person, project) {
    const held = graphNotes.get(project);
    if (held) { if (held.user !== person.id) throw fail(404, 'not_found'); return held.loop; }
    if (!users.has(String(person.email || '').toLowerCase())) throw fail(403, 'pregraph_not_allowed');
    const ready = providerReady();
    if (!ready.ok) throw fail(503, (ready.missing_key_name || 'provider key') + ' is not set.');
    const opened = (await (await mcp(person, 'sa')).call('story_atom_projects', { action: 'open', project_id: project }))?.structuredContent ?? {};
    if (!opened.project_id) throw fail(404, 'not_found');
    const openedWords = Number(opened.words) > 0 ? Number(opened.words) : (Number(opened.time_points) || 0) * 25;
    if (openedWords > maxWords) throw fail(413, 'source_too_long');
    const live = livePerson(person);
    const events = [];
    const keep = mode === 'mesh' ? 400 : 60;
    const report = e => { events.push({ at: new Date().toISOString(), ...e }); if (events.length > keep) events.shift(); };
    const client = { call: (n, a) => callWithSession(() => mcp(live, 'sa').then(c => c.call(n, a)), { report }) };
    const dir = path.join(dataDir, 'graph-note');
    const stateStore = (folder, file, name) => db ? createSupabaseStateStore({ client: db, user: person.id, project, name }) : fileStateStore(folder, file);
    const investigator = mode === 'mesh' ? {
      notify() {},
      status() { return { project, running: false, flags: [], queue: [], timeline: [] }; },
    } : null;
    const loop = createMcpGraphNoteLoop({
      project,
      client,
      store: mode === 'sequential' ? stateStore(dir, project, 'graph-note') : stateStore(dir, project + '.mesh', 'graph-note.mesh'),
      onChange: () => investigator?.notify(),
    });
    if (investigator) loop.investigator = investigator;
    graphNotes.set(project, { user: person.id, loop, investigator });
    graphNoteEvents.set(project, events);
    return loop;
  }
  const graphNoteView = (loop, project) => ({ ...loop.status(), events: (graphNoteEvents.get(project) || []).slice(mode === 'mesh' ? -30 : -8) });

  async function graphNoteStatus(person, project) {
    project = projectParam(project);
    const loop = await graphNoteLoop(person, project);
    await loop.ready;
    return graphNoteView(loop, project);
  }
  async function graphNoteStart(person, project) {
    project = projectParam(project);
    const loop = await graphNoteLoop(person, project);
    await loop.start();
    return graphNoteView(loop, project);
  }
  async function graphNoteInbox(person, project, body) {
    const { kind, text, name } = body || {};
    if (!['note', 'source', 'correction'].includes(kind) || typeof text !== 'string' || !text.trim()) throw fail(400, 'invalid_request');
    if (kind === 'correction' && mode !== 'mesh') throw fail(400, 'unsupported_kind');
    if (text.length > maxChars) throw fail(413, 'source_too_long');
    const loop = await graphNoteLoop(person, projectParam(project));
    return loop.inbox(kind, text.trim(), typeof name === 'string' && name.trim() ? name.trim() : undefined);
  }
  async function graphNoteReceipt(person, project, id) {
    if (!/^inbox_\d+$/.test(String(id))) throw fail(400, 'invalid_request');
    const loop = await graphNoteLoop(person, projectParam(project));
    try { return await loop.receipt(id); }
    catch (e) { if (e?.code === 'not_found') throw fail(404, 'not_found'); if (e?.code === 'invalid_request') throw fail(400, 'invalid_request'); throw e; }
  }
  function investigatorStatus(person, project) {
    const held = graphNotes.get(projectParam(project));
    if (!held || held.user !== person.id || !held.investigator) throw fail(404, 'not_found');
    return held.investigator.status();
  }

  async function addSourceSuggest(person, project, body) {
    project = projectParam(project);
    if (!users.has(String(person.email || '').toLowerCase())) throw fail(403, 'pregraph_not_allowed');
    const ready = providerReady();
    if (!ready.ok) throw fail(503, (ready.missing_key_name || 'provider key') + ' is not set.');
    const { text, name } = body || {};
    if (typeof text !== 'string' || !text.trim()) throw fail(400, 'text_required');
    if (text.length > maxChars || text.split(/\s+/).filter(Boolean).length > maxWords) throw fail(413, 'source_too_long');
    if (pregraphActive.has(person.id) || addSourceActive.has(person.id)) throw fail(409, 'pregraph_already_running');
    addSourceActive.add(person.id);
    try {
      const opened = (await (await mcp(person, 'sa')).call('story_atom_projects', { action: 'open', project_id: project }))?.structuredContent ?? {};
      if (!opened.project_id) throw fail(404, 'not_found');
      const id = 'as_' + randomUUID();
      const total = Number(opened.time_points) || 0;
      const lastTp = total > 0 ? 'time_point_' + String(total).padStart(4, '0') : null;
      const state = { id, user: person.id, project, text, name: typeof name === 'string' ? name.slice(0, 200) : null, status: 'running', stage: 'suggest', requested: new Date().toISOString(), events: [], result: null };
      addSources.set(project, state);
      const stop = new AbortController();
      state.stop = stop;
      Promise.resolve().then(() => {
        state.result = {
          form: {
            suggested_after_time_point: lastTp,
            where_in_story: lastTp ? 'after the latest scene' : 'at the beginning of the story',
            reason: 'Appended in story sequence.',
          },
        };
        state.status = 'suggested';
      })
        .catch(e => { state.status = 'failed'; state.result = { error: e.code ?? e.message }; })
        .finally(() => { state.finished = new Date().toISOString(); addSourceActive.delete(person.id); });
      return { id, project, status: state.status };
    } catch (error) { addSourceActive.delete(person.id); throw error; }
  }

  function addSourceView(person, project) {
    const state = addSources.get(projectParam(project));
    if (!state || state.user !== person.id) throw fail(404, 'not_found');
    const { stop: _stop, ...shown } = state;
    return { ...shown, events: state.events.slice(-30) };
  }

  async function addSourceSubmit(person, project, body) {
    project = projectParam(project);
    if (!users.has(String(person.email || '').toLowerCase())) throw fail(403, 'pregraph_not_allowed');
    const ready = providerReady();
    if (!ready.ok) throw fail(503, (ready.missing_key_name || 'provider key') + ' is not set.');
    const state = addSources.get(project);
    if (!state || state.user !== person.id) throw fail(404, 'not_found');
    if (state.status !== 'suggested') throw fail(409, 'no_suggestion');
    if (!body || !('after' in body)) return { id: state.id, project, status: 'needs placement confirmation', suggested: state.result?.form ?? null, placement_written: false };
    const after = body.after;
    if (after !== null && (typeof after !== 'string' || !after)) throw fail(400, 'invalid_request');
    if (pregraphActive.has(person.id) || addSourceActive.has(person.id)) throw fail(409, 'pregraph_already_running');
    addSourceActive.add(person.id);
    try {
      const loop = await graphNoteLoop(person, project);
      await loop.ready;
      if (loop.status().running) throw fail(409, 'graph_note_running');
      const stop = new AbortController();
      state.stop = stop;
      state.stage = 'submit';
      state.status = 'running';
      const live = livePerson(person);
      const report = e => { state.events.push({ at: new Date().toISOString(), ...e }); if (state.events.length > 60) state.events.shift(); };
      const client = { call: (n, a) => callWithSession(() => mcp(live, 'sa').then(c => c.call(n, a)), { report, signal: stop.signal }) };
      Promise.resolve().then(async () => {
        const win = (await client.call('story_atom_window', {
          project_id: project,
          action: 'add_source',
          name: state.name ?? 'Added source',
          text: state.text,
          ...(after ? { after } : {}),
        }))?.structuredContent ?? {};
        const scope = win.new_time_points ?? [];
        if (scope.length) {
          const started = (await client.call('story_atom_addsource_build', { project_id: project, scope }))?.structuredContent ?? {};
          if (started.run) {
            for (;;) {
              if (stop.signal.aborted) break;
              const r = (await client.call('story_atom_run', { run: started.run }))?.structuredContent ?? {};
              if (r.done || r.status === 'done' || r.status === 'failed') break;
              await new Promise(res => setTimeout(res, 2000));
            }
          }
        }
        state.result = { done: true, status: 'done', source_id: win.source_id ?? null, new_time_points: scope, time_points: scope.length };
        state.status = 'done';
      })
        .catch(e => { state.status = 'failed'; state.result = { ...(state.result ?? {}), error: e.code ?? e.message }; })
        .finally(() => { state.finished = new Date().toISOString(); addSourceActive.delete(person.id); });
      return { id: state.id, project, status: state.status };
    } catch (error) { addSourceActive.delete(person.id); throw error; }
  }

  function addSourceCancel(person, project) {
    const state = addSources.get(projectParam(project));
    if (!state || state.user !== person.id) throw fail(404, 'not_found');
    state.stop?.abort();
    return { id: state.id, cancelling: state.status === 'running' };
  }

  const enrichRuns = new Map();
  const enrichView = st => st && ({ project: st.project, status: st.status, run: st.run ?? null, started: st.started, finished: st.finished ?? null,
    enrichment: st.enrichment ?? null, error: st.error ?? null, events: st.events.slice(-10) });
  const tellChat = (person, project, st, outcome, text) => {
    if (typeof notify !== 'function') return;
    try {
      notify(person, project, { tool_call_id: `enrich_${st.id}_${outcome}`, started_at: st.started, completed_at: new Date().toISOString(), outcome,
        requires_input: false, tool_result: { ok: outcome !== 'skill-failure', content: text } });
    } catch (e) { log({ kind: 'enrichment_notice_failed', project, error: String(e?.message ?? e).slice(0, 300) }); }
  };
  const writtenText = w => {
    const n = k => Number(w?.[k]) || 0, many = (c, one, more) => c === 1 ? one : more;
    const parts = [
      [n('characters'), c => `looks for ${c} ${many(c, 'cast member', 'cast members')}`],
      [n('wardrobe'), c => `${c} ${many(c, 'outfit', 'outfits')}`],
      [n('state'), c => `${c} condition ${many(c, 'state', 'states')}`],
      [n('action'), c => `motion for ${c} scene ${many(c, 'span', 'spans')}`],
      [n('locations'), c => `looks for ${c} ${many(c, 'place', 'places')}`],
    ].filter(([c]) => c > 0).map(([c, f]) => f(c));
    return parts.length > 1 ? `${parts.slice(0, -1).join(', ')} and ${parts.at(-1)}` : parts[0] ?? '';
  };
  const finishedText = w => { const t = writtenText(w); return t ? `Story enrichment finished, adding ${t}; details not stated in the source are marked inferred.` : 'Story enrichment finished; nothing new was added.'; };
  function enrichment(person, project) {
    project = projectParam(project);
    return {
      status: () => {
        const st = enrichRuns.get(project);
        if (st && st.user !== person.id) throw fail(404, 'not_found');
        return enrichView(st) ?? { project, status: 'none' };
      },
      async start({ force = false } = {}) {
        if (!users.has(String(person.email || '').toLowerCase())) throw fail(403, 'pregraph_not_allowed');
        const held = enrichRuns.get(project);
        if (held?.status === 'running') {
          if (held.user !== person.id) throw fail(404, 'not_found');
          return { ...enrichView(held), already_running: true };
        }
        const st = { id: randomUUID(), user: person.id, project, status: 'running', started: new Date().toISOString(), events: [], run: null };
        enrichRuns.set(project, st);
        const stop = new AbortController();
        st.stop = stop;
        const live = livePerson(person);
        const report = e => { st.events.push({ at: new Date().toISOString(), ...e }); if (stateEventsOk(st)) st.events.shift(); if (e?.run) st.run = e.run;
          if (e?.type === 'enrich_started' && e.status !== 'done') tellChat(person, project, st, 'skill-pending', 'Story enrichment started in the background: looks, outfits, condition changes, places and movement are being filled in from the source. It is not finished yet.');
        };
        const client = { call: (n, a) => callWithSession(() => mcp(live, 'sa').then(c => c.call(n, a)), { report, signal: stop.signal }).then(unwrap) };
        startEnrichment({ client, project_id: project, force, report, signal: stop.signal, pollMs: enrichPollMs })
          .then(out => {
            st.status = out.status; st.run = out.run; st.enrichment = out.enrichment ?? null;
            log({ kind: 'enrichment_finished', project, run: out.run, status: out.status, written: out.enrichment?.written ?? null });
            if (out.status === 'done' && !out.already_done) tellChat(person, project, st, 'skill-success', finishedText(out.enrichment?.written));
            else if (out.status === 'blocked') tellChat(person, project, st, 'skill-failure', 'Story enrichment was blocked and did not finish.');
          })
          .catch(e => {
            st.status = 'failed'; st.error = String(e?.code ?? e?.message ?? e).slice(0, 300);
            log({ kind: 'enrichment_failed', project, run: st.run, error: st.error });
            tellChat(person, project, st, 'skill-failure', 'Story enrichment did not finish: ' + st.error);
          })
          .finally(() => {
            st.finished = new Date().toISOString(); delete st.stop;
            try { invalidateStoryCache(project); } catch (e) { log({ kind: 'enrichment_cache_failed', project, error: String(e?.message ?? e).slice(0, 300) }); }
          });
        return enrichView(st);
      },
    };
  }
  function stateEventsOk(st) { return st.events.length > 60; }

  return {
    enrichment,
    enrichmentSnapshot: (person, project) => { const st = enrichRuns.get(project); return st && st.user === person.id ? enrichView(st) : null; },
    graphNoteLoop, graphNoteStatus, graphNoteStart, graphNoteInbox, graphNoteReceipt, investigatorStatus,
    addSourceSuggest, addSourceView, addSourceSubmit, addSourceCancel,
    addSourceBusy: personId => addSourceActive.has(personId),
    sweep: (now = Date.now()) => { for (const [project, st] of addSources) if (st.finished && now - Date.parse(st.finished) > 3600000) addSources.delete(project); },
  };
}

export function skillToolCtx(ops, person) {
  return {
    graphNote: {
      status: project => ops.graphNoteStatus(person, project),
      start: project => ops.graphNoteStart(person, project),
      note: (project, { text, kind = 'note', name } = {}) => {
        if (kind !== 'note' && kind !== 'correction') throw fail(400, 'invalid_request');
        return ops.graphNoteInbox(person, project, { kind, text, name });
      },
      receipt: (project, id) => ops.graphNoteReceipt(person, project, id),
    },
    enrichment: {
      start: (project, { force = false } = {}) => ops.enrichment(person, project).start({ force }),
      status: project => ops.enrichment(person, project).status(),
    },
    addSource: {
      suggest: (project, { text, name } = {}) => ops.addSourceSuggest(person, project, { text, name }),
      view: project => ops.addSourceView(person, project),
      submit: (project, { after } = {}) => ops.addSourceSubmit(person, project, after === undefined ? {} : { after }),
      cancel: project => ops.addSourceCancel(person, project),
    },
  };
}
