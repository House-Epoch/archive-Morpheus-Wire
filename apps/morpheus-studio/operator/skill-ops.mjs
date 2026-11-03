// Graph Note and Add Source operations. The Studio routes (studio/server.mjs) and the chat's tools (chatCtx) call the same
// named functions: each takes the signed-in person, the project (raw from the URL or the chat; validated here) and the body.
// Errors carry a status and a message. createSkillOps(deps) holds the state (open loops, add-source runs) and takes its
// services as deps, so this module imports nothing that starts a server.
import path from 'node:path';
import { randomUUID } from 'node:crypto';
import { graphNote } from './skills/graph-note/index.mjs';
import { suggestPlacement, submitPlacement } from './skills/add-source/index.mjs';
import { startEnrichment } from './skills/graph-enrichment/index.mjs';
import { unwrap } from './tool-helpers.mjs';
import { GraphNoteLoop, fileStateStore } from './skill/graph-note.mjs';
import { GraphNoteMesh } from './skill/graph-note-mesh.mjs';
import { Investigator } from './skill/investigator.mjs';
import { createSupabaseLogSink, createSupabaseStateStore } from './state-supabase.mjs';

const fail = (status, message) => Object.assign(new Error(message), { status });
const PROJECT_RE = /^(?:project_[a-z0-9_]{1,160}|local-[0-9a-f-]{36})$/;
export const projectParam = value => { if (typeof value !== 'string' || !PROJECT_RE.test(value)) throw fail(400, 'invalid_project'); return value; };

/**
 * deps: env, dataDir (the Studio's data folder), users (Set of allowed emails), maxWords, maxChars, pregraphActive (Set, shared
 * with the pregraph), mcp(person, service), livePerson(person), callWithSession(fn, opts), recordCost(entry), providerReady(),
 * callModel, config (the pregraph CONFIG), notify(person, project, result) (queues a chat notice; optional), invalidateStoryCache(project),
 * log(line) (errors are logged loudly, never swallowed), enrichPollMs, db (a service-role Supabase client: state goes to studio_skill_state and
 * studio_investigator_log; without it the state stays in FILE_DIR files).
 */
export function createSkillOps({ env = {}, dataDir, users, maxWords, maxChars, pregraphActive, mcp, livePerson, callWithSession, recordCost, providerReady, callModel, config, db = null, notify = null, invalidateStoryCache = () => undefined, log = line => console.error(JSON.stringify(line)), enrichPollMs = 5000 }) {
  // Graph Note (directive 55): one per project, grows the graph after the minimum viable graph. Default: GraphNoteMesh
  // (studio/skill/graph-note-mesh.mjs), a postman plus six parallel level specialists, medium effort, no cost rows (55g); state in
  // FILE_DIR/graph-note/<project>.mesh.json. GRAPH_NOTE_MODE=sequential keeps the old GraphNoteLoop (level by level,
  // state in FILE_DIR/graph-note/<project>.json). Same allowlist and project ownership as the pregraph; a restart resumes.
  const mode = env.GRAPH_NOTE_MODE === 'sequential' ? 'sequential' : 'mesh';
  const graphNotes = new Map();
  const graphNoteEvents = new Map();
  // Add Source (directive 62): one run per project; shared with the pregraph through addSourceBusy.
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
    const investDir = path.join(dataDir, 'investigator');
    // One state per person and project: a Supabase row when db is set, else the FILE_DIR file (the same contract either way).
    const stateStore = (folder, file, name) => db ? createSupabaseStateStore({ client: db, user: person.id, project, name }) : fileStateStore(folder, file);
    let investigator = null;   // the Investigator (directive 61): its own watcher, started with the mesh, woken by its change events
    const loop = mode === 'sequential'
      ? new GraphNoteLoop({ project, client, ask: callModel, config: { ...config, graphNoteEffort: env.GRAPH_NOTE_EFFORT || 'low' }, report,
        record: entry => recordCost({ user: person.id, ...entry }), store: stateStore(dir, project, 'graph-note') })
      : new GraphNoteMesh({ project, client, ask: callModel, config: { ...config, graphNoteEffort: env.GRAPH_NOTE_EFFORT || 'low' }, report,
        store: stateStore(dir, project + '.mesh', 'graph-note.mesh'), onChange: () => investigator?.notify() });   // no record: the mesh writes no cost rows (directive 55g)
    if (mode === 'mesh') {
      const sink = db ? createSupabaseLogSink({ client: db, user: person.id, project }) : null;
      investigator = new Investigator({ project, client, ask: callModel, config, mesh: loop, dir: investDir, sink,
        store: stateStore(investDir, project + '.state', 'investigator.state') });
    }
    if (investigator) loop.investigator = investigator;   // the graph note entry (graphNote start/resume) starts it with the mesh
    graphNotes.set(project, { user: person.id, loop, investigator });
    graphNoteEvents.set(project, events);
    return loop;
  }
  const graphNoteView = (loop, project) => ({ ...loop.status(), events: (graphNoteEvents.get(project) || []).slice(mode === 'mesh' ? -30 : -8) });

  /** GET /studio-api/graph-note/:project and the chat's graphNote.status. */
  async function graphNoteStatus(person, project) {
    project = projectParam(project);
    const loop = await graphNoteLoop(person, project);
    await graphNote(loop, { action: 'status' });
    return graphNoteView(loop, project);
  }
  /** POST /studio-api/graph-note/:project/start and the chat's graphNote.start. */
  async function graphNoteStart(person, project) {
    project = projectParam(project);
    const loop = await graphNoteLoop(person, project);
    await graphNote(loop, { action: 'start' });
    return graphNoteView(loop, project);
  }
  /** POST /studio-api/graph-note/:project/inbox (kind note, source or correction) and the chat's graphNote.note (kind note). */
  async function graphNoteInbox(person, project, body) {
    const { kind, text, name } = body || {};
    if (!['note', 'source', 'correction'].includes(kind) || typeof text !== 'string' || !text.trim()) throw fail(400, 'invalid_request');
    if (kind === 'correction' && mode !== 'mesh') throw fail(400, 'unsupported_kind');   // the sequential loop takes only note and source
    if (text.length > maxChars) throw fail(413, 'source_too_long');
    const loop = await graphNoteLoop(person, projectParam(project));
    return graphNote(loop, { action: kind, text, name });
  }
  /** GET /studio-api/graph-note/:project/receipt/:id. */
  async function graphNoteReceipt(person, project, id) {
    if (!/^inbox_\d+$/.test(String(id))) throw fail(400, 'invalid_request');
    const loop = await graphNoteLoop(person, projectParam(project));
    try { return await graphNote(loop, { action: 'receipt', id }); }
    catch (e) { if (e?.code === 'not_found') throw fail(404, 'not_found'); if (e?.code === 'invalid_request') throw fail(400, 'invalid_request'); throw e; }
  }
  /** GET /studio-api/investigator/:project (proof only: the Investigator's flags, queue and timeline). */
  function investigatorStatus(person, project) {
    const held = graphNotes.get(projectParam(project));
    if (!held || held.user !== person.id || !held.investigator) throw fail(404, 'not_found');
    return held.investigator.status();
  }

  // Step 1 (directive 70b): the agent reads the graph and fills the form. Nothing is written here.
  /** POST /studio-api/add-source/:project and the chat's addSource.suggest. */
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
      const state = { id, user: person.id, project, text, name: typeof name === 'string' ? name.slice(0, 200) : null, status: 'running', stage: 'suggest', requested: new Date().toISOString(), events: [], result: null };
      addSources.set(project, state);
      const stop = new AbortController();
      state.stop = stop;
      const live = livePerson(person);
      const report = e => { state.events.push({ at: new Date().toISOString(), ...e }); if (state.events.length > 60) state.events.shift(); };
      const client = { call: (n, a) => callWithSession(() => mcp(live, 'sa').then(c => c.call(n, a)), { report, signal: stop.signal }) };
      suggestPlacement({ client, project, text, effort: env.ADD_SOURCE_EFFORT || 'low', report, signal: stop.signal, record: entry => recordCost({ user: person.id, ...entry }) })
        .then(r => { state.result = r; state.status = 'suggested'; })
        .catch(e => { state.status = 'failed'; state.result = { error: e.code ?? e.message }; })
        .finally(() => { state.finished = new Date().toISOString(); addSourceActive.delete(person.id); });
      return { id, project, status: state.status };
    } catch (error) { addSourceActive.delete(person.id); throw error; }
  }
  /** GET /studio-api/add-source/:project and the chat's addSource.view. */
  function addSourceView(person, project) {
    const state = addSources.get(projectParam(project));
    if (!state || state.user !== person.id) throw fail(404, 'not_found');
    const { stop: _stop, ...shown } = state;
    return { ...shown, events: state.events.slice(-30) };
  }
  // Step 2 (directive 70b): the person confirms the placement. `after` is the time point the new text follows (null: it opens the
  // story). The submit is refused without `after`. Only then is the source added and pre-graphed, and posted to the inbox.
  /** POST /studio-api/add-source/:project/submit and the chat's addSource.submit (body {} until a placement is confirmed). */
  async function addSourceSubmit(person, project, body) {
    project = projectParam(project);
    if (!users.has(String(person.email || '').toLowerCase())) throw fail(403, 'pregraph_not_allowed');
    const ready = providerReady();
    if (!ready.ok) throw fail(503, (ready.missing_key_name || 'provider key') + ' is not set.');
    const state = addSources.get(project);
    if (!state || state.user !== person.id) throw fail(404, 'not_found');
    if (state.status !== 'suggested') throw fail(409, 'no_suggestion');
    // No confirmed placement yet: nothing is written; the suggested placement is returned for the person to confirm.
    if (!body || !('after' in body)) return { id: state.id, project, status: 'needs placement confirmation', suggested: state.result?.form ?? null, placement_written: false };
    const after = body.after;
    if (after !== null && (typeof after !== 'string' || !after)) throw fail(400, 'invalid_request');
    if (pregraphActive.has(person.id) || addSourceActive.has(person.id)) throw fail(409, 'pregraph_already_running');
    addSourceActive.add(person.id);
    try {
      const loop = await graphNoteLoop(person, project);
      await loop.ready;
      // Binding and the Graph Note specialists never run together (directive 55b): a running mesh blocks the add.
      if (loop.status().running) throw fail(409, 'graph_note_running');
      const stop = new AbortController();
      state.stop = stop;
      state.stage = 'submit';
      state.status = 'running';
      const live = livePerson(person);
      const report = e => { state.events.push({ at: new Date().toISOString(), ...e }); if (state.events.length > 60) state.events.shift(); };
      const client = { call: (n, a) => callWithSession(() => mcp(live, 'sa').then(c => c.call(n, a)), { report, signal: stop.signal }) };
      submitPlacement({ client, project, text: state.text, name: state.name ?? undefined, loop, form: state.result?.form ?? null, confirmed_after: after, report, signal: stop.signal, record: entry => recordCost({ user: person.id, ...entry }) })
        .then(r => { state.result = r; state.status = r.done ? 'done' : r.status; })
        .catch(e => { state.status = 'failed'; state.result = { ...(state.result ?? {}), error: e.code ?? e.message }; })
        .finally(() => { state.finished = new Date().toISOString(); addSourceActive.delete(person.id); });
      return { id: state.id, project, status: state.status };
    } catch (error) { addSourceActive.delete(person.id); throw error; }
  }
  /** DELETE /studio-api/add-source/:project and the chat's addSource.cancel. */
  function addSourceCancel(person, project) {
    const state = addSources.get(projectParam(project));
    if (!state || state.user !== person.id) throw fail(404, 'not_found');
    state.stop?.abort();
    return { id: state.id, cancelling: state.status === 'running' };
  }

  // Graph enrichment (Story Atom builds it; the Studio triggers and follows it): one live run per project. A second start while one
  // is live returns the first. The run goes on in the background; the story cache is dropped when it ends and the chat gets a notice.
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
  // Plain words for what enrichment wrote: characters are cast looks, wardrobe outfits, state condition continuity, action motion.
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
        const report = e => { st.events.push({ at: new Date().toISOString(), ...e }); if (st.events.length > 60) st.events.shift(); if (e?.run) st.run = e.run;
          // An already finished enrichment (start answered done, no force) is not announced again.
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

  return {
    enrichment,
    /** The person's enrichment run for a project as a view, or null (never throws: the pregraph run view reads it). */
    enrichmentSnapshot: (person, project) => { const st = enrichRuns.get(project); return st && st.user === person.id ? enrichView(st) : null; },
    graphNoteLoop, graphNoteStatus, graphNoteStart, graphNoteInbox, graphNoteReceipt, investigatorStatus,
    addSourceSuggest, addSourceView, addSourceSubmit, addSourceCancel,
    /** True while the person has an add-source run in flight (the pregraph shares the one-run-per-person slot). */
    addSourceBusy: personId => addSourceActive.has(personId),
    /** Drops finished add-source runs after an hour (called by the server's sweep). */
    sweep: (now = Date.now()) => { for (const [project, st] of addSources) if (st.finished && now - Date.parse(st.finished) > 3600000) addSources.delete(project); },
  };
}

/** The chat's ctx for the skill operations: each function bound to this person, with the names the chat tools use. */
export function skillToolCtx(ops, person) {
  return {
    graphNote: {
      status: project => ops.graphNoteStatus(person, project),
      start: project => ops.graphNoteStart(person, project),
      // The chat writes notes and corrections only; a source comes through addSource.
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
