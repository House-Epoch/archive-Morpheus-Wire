// SAMO pipeline: 03 section 2, 02 stage timing, 05/10 exact skill bodies.
// This module plans operational work; the host fills every graph form.
import { isTimePointId } from './level_contract.mjs';
import { EventEmitter } from 'node:events';
import { submissionHash } from './storage.mjs';
import { readableUploadError } from './upload.mjs';
import { INSTR, INSTR_B, INSTR_DEVELOPMENT, INSTR_C, INSTR_REHYDRATE, reinforce } from './schema_mode.mjs';

const invalid = code => { throw Object.assign(new Error(code), { code }); };
const pipelineKinds = new Set(['initial_source', 'additional_source']);
export const HOST_STAGES = Object.freeze(['extract', 'cleanup', 'development', 'living', 'rehydrate', 'graph_change']);
export const instructionsForStage = stage => ({
  extract: INSTR, cleanup: INSTR_B, development: INSTR_DEVELOPMENT,
  living: INSTR_C, rehydrate: INSTR_REHYDRATE, graph_change: INSTR_C,
})[stage] || null;
export const reinforceResponse = response => ({ ...response, reinforcement: reinforce('') });

export function buildPipeline({ kind, time_points }) {
  if (!pipelineKinds.has(kind)) invalid('INVALID_PIPELINE_KIND');
  if (!Array.isArray(time_points) || !time_points.length) invalid('EMPTY_SOURCE');
  const identifiers = time_points.map(point => point?.id);
  if (identifiers.some(identifier => !isTimePointId(identifier)) || new Set(identifiers).size !== identifiers.length) invalid('INVALID_TIME_POINTS');
  const jobs = identifiers.map(identifier => ({ stage: 'extract', time_points: [identifier] }));
  for (let offset = 0; offset < identifiers.length; offset += 30) {
    const window = identifiers.slice(offset, offset + 30);
    jobs.push({ stage: 'cleanup', time_points: [...window] }, { stage: 'development', time_points: [...window] });
  }
  jobs.push({ stage: 'validation', time_points: [...identifiers] },
    { stage: kind === 'initial_source' ? 'living' : 'rehydrate', time_points: [...identifiers] },
    { stage: 'completion_validation', time_points: [...identifiers] });
  return { kind, jobs };
}

// Owner/project scope is supplied by authenticated server handlers, never by a filled form.
// All lifecycle, source, graph and issued-template truth lives in the supplied storage.
// There is deliberately no filesystem fallback or in-flight restart recovery here.
export function createPipelineRuntime({ storage, forms, schedule = setImmediate, onBackgroundFailure = () => {} }) {
  if (!storage || !forms?.issueNodeForm || !forms?.compileNodeForm || !forms?.defaultEntryDescriptors || !forms?.publicNodeForm) invalid('PIPELINE_NOT_CONFIGURED');
  const events = new EventEmitter();
  const currentJob = run => run.pipeline?.jobs?.[run.cursor] || null;
  const complete = run => run.source_status === 'ready' && Array.isArray(run.pipeline?.jobs) && run.cursor >= run.pipeline.jobs.length;
  const summary = run => ({ run: run.id, project_id: run.project_id, name: run.name, source_status: run.source_status,
    ...(run.source_error ? { source_error: run.source_error } : {}), paused: !!run.paused,
    job_index: run.cursor, jobs_total: run.pipeline?.jobs?.length || 0,
    stage: run.source_status === 'ready' ? currentJob(run)?.stage || 'complete' : 'source_preparation',
    done: complete(run), satisfaction: complete(run) ? 'SATISFIED' : 'UNSATISFIED' });
  const respond = value => reinforceResponse(value);
  const notify = run => {
    try { events.emit('progress', summary(run)); }
    catch { onBackgroundFailure({ run: run.id, code: 'PROGRESS_DELIVERY_FAILED' }); }
  };
  const blocked = run => respond({ ...summary(run), instructions: run.source_status === 'failed'
    ? 'Read source_error and correct or attach the source again to start a new run.'
    : 'Source preparation is running in the background. Call story_atom_next with this run to check progress.' });
  const validationContext = (job, done = true) => ({ stage: job.stage, time_points: job.time_points,
    stage_complete: done, living_complete: job.stage === 'completion_validation' || (done && ['living', 'rehydrate', 'graph_change'].includes(job.stage)),
    validate_all: ['validation', 'completion_validation'].includes(job.stage) || (done && ['living', 'rehydrate', 'graph_change'].includes(job.stage)) });
  const persistFlags = async (scope, flags) => {
    for (const flag of flags || []) await storage.raiseFlag({ ...scope, flag });
  };
  const rejection = async (scope, run, code, flags = []) => {
    if (!flags.length) flags = [{ id: 'flag_pipeline_' + run.id + '_' + run.version + '_' + code.toLowerCase(), source: 'system',
      kind: 'pipeline_failure', target: run.id, message: code }];
    await persistFlags(scope, flags);
    return respond({ ...summary(run), rejected: code, flags });
  };
  const safeCode = error => /^[A-Z][A-Z0-9_]*$/.test(error?.code || error?.message || '') ? error.code || error.message : 'SOURCE_PREPARATION_FAILED';

  const runtime = {
    events,
    async start(scope, { text, name, pipeline_kind = 'initial_source', workspace_id } = {}, { loadSource } = {}) {
      if (!pipelineKinds.has(pipeline_kind)) invalid('INVALID_PIPELINE_KIND');
      if (!loadSource) {
        if (typeof text !== 'string') invalid('MISSING_SOURCE');
        loadSource = () => ({ text });
      }
      const title = String(name || 'source_run').normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
        .replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
      if (!/^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$/.test(title)) invalid('INVALID_RUN_NAME');
      const epoch = Date.now();
      let run, runScope;
      for (let sequence = 1; ; sequence++) {
        runScope = { ...scope, run_id: 'run_' + epoch + '_' + String(sequence).padStart(4, '0') };
        try { run = await storage.openRun({ ...runScope, name: title, pipeline_kind, ...(workspace_id ? { workspace_id } : {}) }); break; }
        catch (error) { if ((error.code || error.message) !== 'RUN_ALREADY_EXISTS') throw error; }
      }
      schedule(() => {
        Promise.resolve().then(loadSource).then(document => storage.completeSource({ ...runScope,
          source_id: 'source_' + run.id, text: document?.text, buildPipeline })).then(notify).catch(async error => {
          const code = safeCode(error);
          try { notify(await storage.failSource({ ...runScope, code, message: readableUploadError(new Error(code)) })); }
          catch (failure) { onBackgroundFailure({ run: run.id, code: safeCode(failure) }); }
        });
      });
      return blocked(run);
    },
    async startChange(scope) {
      const graph = await storage.readGraph(scope);
      const points = graph.time_points.map(point => point.id);
      const pipeline = { kind: 'graph_change', jobs: [{ stage: 'graph_change', time_points: points },
        { stage: 'completion_validation', time_points: [...points] }] };
      const epoch = Date.now();
      for (let sequence = 1; ; sequence++) {
        const run_id = 'run_' + epoch + '_' + String(sequence).padStart(4, '0');
        try {
          const run = await storage.openFormRun({ ...scope, run_id, name: 'graph_change', pipeline });
          return respond({ ...summary(run), instructions: 'Call story_atom_next with this run to receive the preloaded change form.' });
        } catch (error) { if ((error.code || error.message) !== 'RUN_ALREADY_EXISTS') throw error; }
      }
    },
    async status(scope) { return respond(summary(await storage.readRun(scope))); },
    async next(scope) {
      let run = await storage.readRun(scope);
      if (run.source_status !== 'ready') return blocked(run);
      if (run.paused || complete(run)) return respond(summary(run));
      const job = currentJob(run);
      if (!job) return rejection(scope, run, 'PIPELINE_NOT_READY');
      if (['validation', 'completion_validation'].includes(job.stage)) {
        try {
          await storage.commitForm({ ...scope, job_index: run.cursor, expected_run_version: run.version, nodes: [], flags: [],
            advance: true, validation_context: validationContext(job) });
        } catch (error) {
          return respond({ ...summary(run), rejected: error.code || 'GRAPH_VALIDATION_FAILED', ...(error.details?.flags ? { flags: error.details.flags } : {}) });
        }
        return runtime.next(scope);
      }
      if (!HOST_STAGES.includes(job.stage)) return rejection(scope, run, 'UNKNOWN_PIPELINE_STAGE');
      const graph = await storage.readGraph(scope);
      if (!run.issued_form) {
        const template = forms.issueNodeForm({ form_id: 'form_' + run.id + '_' + run.version, stage: job.stage,
          time_points: job.time_points, graph, source_id: run.source_id, entries: forms.defaultEntryDescriptors({ stage: job.stage, graph, time_points: job.time_points }) });
        run = await storage.issueForm({ ...scope, expected_run_version: run.version, job_index: run.cursor, form: template });
      }
      const selected = new Set(job.time_points);
      return respond({ ...summary(run), instructions: instructionsForStage(job.stage), form: forms.publicNodeForm(run.issued_form),
        source: graph.time_points.filter(point => selected.has(point.id)).map(point => ({ id: point.id, text: point.text })) });
    },
    async submit(scope, filled) {
      const run = await storage.readRun(scope);
      if (run.source_status !== 'ready') return blocked(run);
      if (run.paused) return respond(summary(run));
      const prefix = 'form_' + run.id + '_';
      const versionText = typeof filled?.form_id === 'string' && filled.form_id.startsWith(prefix) ? filled.form_id.slice(prefix.length) : '';
      const version = Number(versionText);
      if (!/^[1-9][0-9]*$/.test(versionText) || !Number.isSafeInteger(version)) return rejection(scope, run, 'INVALID_FORM');
      const receipt = await storage.readSubmission({ ...scope, expected_run_version: version });
      if (receipt) {
        if (receipt.issued_form?.form_id !== filled.form_id || receipt.form_hash !== submissionHash(filled)) return rejection(scope, run, 'SUBMISSION_CONFLICT');
        return respond({ ...summary(run), accepted: true, replayed: true, receipt: receipt.result });
      }
      const job = currentJob(run);
      if (!job || !HOST_STAGES.includes(job.stage) || !run.issued_form || version !== run.version) return rejection(scope, run, 'FORM_NOT_ISSUED');
      const graph = await storage.readGraph(scope);
      const context = validationContext(job, filled?.control?.completion === 'done');
      const result = forms.compileNodeForm(run.issued_form, filled, graph, context);
      if (!result.accepted) return rejection(scope, run, 'FORM_REJECTED', result.flags);
      try {
        await storage.commitForm({ ...scope, job_index: run.cursor, expected_run_version: run.version,
          nodes: result.nodes, flags: result.flags, audit: result.audit || [], ...(result.removals ? { removals: result.removals } : {}),
          ...(result.placements ? { placements: result.placements, expected_time_point_order: result.expected_time_point_order } : {}),
          advance: result.done, validation_context: result.validation_context, submitted_form: filled });
      } catch (error) {
        return respond({ ...summary(await storage.readRun(scope)), rejected: error.code || 'FORM_COMMIT_FAILED', ...(error.details?.flags ? { flags: error.details.flags } : {}) });
      }
      const next = await runtime.next(scope);
      notify(await storage.readRun(scope));
      return next;
    },
  };
  return Object.freeze(runtime);
}
