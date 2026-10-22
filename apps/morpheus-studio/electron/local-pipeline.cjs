// Run the real local Python pipeline and decode its NDJSON contract.
const { spawn } = require('node:child_process');
const { randomUUID } = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const { runJsonProcess } = require('./local-projects.cjs');

function createLocalPipeline({ python, cwd, database, verifyProject, finishCancelled }) {
  const active = new Map();
  // How each project's last stage ended, so a chat opened later can report it.
  const lastRuns = new Map();
  function record(value) {
    const line = JSON.stringify({ timestamp: new Date().toISOString(), operation: 'local_pipeline', ...value });
    console.info(line);
    try {
      const dir = path.join(os.homedir(), '.morpheuswire', 'logs');
      fs.mkdirSync(dir, { recursive: true });
      fs.appendFileSync(path.join(dir, 'local-pipeline.jsonl'), line + '\n', 'utf8');
    } catch { /* Diagnostics cannot turn a failed pipeline into a successful one. */ }
  }
  async function state(projectDir) {
    const inspection = await verifyProject(projectDir);
    if (inspection?.outcome !== 'ok') throw new Error('Open an existing local project first.');
    const saved = await runJsonProcess(python(), ['-B', '-m', 'cli.morpheus_cli', 'local-run-state', inspection.path], { cwd });
    const entry = [...active.entries()].find(([, item]) => item.projectDir === inspection.path);
    return { ...saved, active_run: entry ? { run_id: entry[0], stage: entry[1].stage } : null,
      last_run: lastRuns.get(inspection.path) ?? null };
  }
  async function run({ projectDir, stage, runId, testModelOverride, mediaAuthorized = false, redo = [] }, onProgress = () => {}) {
    const stages = new Set(['story', 'world', 'scenes', 'shots', 'moodboard', 'references', 'cover', 'frames', 'video', 'voiceover', 'clip_edit', 'stitch', 'all']);
    if (!stages.has(stage)) throw new Error('Choose a supported local pipeline stage.');
    const inspection = await verifyProject(projectDir);
    if (inspection?.outcome !== 'ok') throw new Error('Open an existing, valid local project before running a stage.');
    if (mediaAuthorized === true && require('node:fs').existsSync(require('node:path').join(inspection.path, 'graph', 'project_graph.json'))) {
      throw new Error('Native media requires a frozen provider job and its in-app approval card. Broad stage authorization is disabled for this project.');
    }
    if ([...active.values()].some(item => item.projectDir === inspection.path)) {
      throw new Error('A local pipeline stage is already running for this project.');
    }
    const id = runId || randomUUID();
    if (typeof id !== 'string' || !/^[a-zA-Z0-9_-]{1,128}$/.test(id)) throw new Error('Invalid local run identifier.');
    if (active.has(id)) throw new Error('This local run identifier is already active.');
    const args = ['-B', '-m', 'cli.morpheus_cli', 'run', inspection.path, '--stage', stage, '--json'];
    if (mediaAuthorized === true) args.push('--authorize-media');
    const moments = (Array.isArray(redo) ? redo : []).filter(m => typeof m === 'string' && /^[\w-]{1,64}$/.test(m)).slice(0, 60);
    if (moments.length && ['references', 'moodboard', 'frames', 'video', 'clip_edit'].includes(stage)) args.push('--redo', moments.join(','));
    if (testModelOverride) args.push('--test-provider', String(testModelOverride.providerId || ''),
      '--test-model', String(testModelOverride.modelId || ''), '--test-effort', String(testModelOverride.reasoningEffort || ''));
    return new Promise((resolve, reject) => {
      let buffered = ''; let result = null; let bytes = 0; let diagnostics = '';
      const proc = spawn(python(), args, { cwd, shell: false, windowsHide: true,
        env: { ...process.env, PYTHONIOENCODING: 'utf-8', PYTHONDONTWRITEBYTECODE: '1',
          MORPHEUSWIRE_LOCAL_PIPELINE_EXECUTION: '1', MORPHEUS_LOCAL_RUN_ID: id,
          MORPHEUS_LOCAL_WORKSPACE_DB: database },
      });
      const item = { proc, stage, projectDir: inspection.path, cancelled: false };
      active.set(id, item);
      record({ run_id: id, stage, outcome: 'started' });
      function decode(line) {
        if (!line.trim()) return;
        try {
          const value = JSON.parse(line);
          if (value.event === 'progress') onProgress({ ...value, run_id: id, stage });
          else if (typeof value.ok === 'boolean') result = value;
        } catch { /* Unstructured output can never establish successful execution. */ }
      }
      proc.stdout.on('data', data => {
        bytes += data.length;
        if (bytes > 16 * 1024 * 1024) { proc.kill(); return; }
        buffered += data.toString();
        const lines = buffered.split('\n'); buffered = lines.pop() || '';
        for (const line of lines) decode(line);
      });
      proc.stderr.on('data', data => {
        // Python emits pipeline diagnostics, never account/credential values.
        // Preserve a bounded final error while discarding verbose history.
        diagnostics = (diagnostics + data.toString()).slice(-4000);
      });
      proc.once('error', () => { active.delete(id); reject(new Error('The local Python runtime could not start.')); });
      proc.once('close', async code => {
        decode(buffered);
        if (result?.busy) {
          // Another run holds this project; this one never started, so there is no run state of ours to finalize.
          active.delete(id);
          record({ run_id: id, stage, outcome: 'busy', exit_code: code });
          reject(new Error(String(result.error || 'Another run is already working on this project.')));
          return;
        }
        if (code !== 0 || !result?.ok) {
          try {
            await runJsonProcess(python(), ['-B', '-m', 'cli.morpheus_cli', 'local-run-state', inspection.path,
              '--run-id', id, '--outcome', item.cancelled ? 'cancelled' : 'failed'], { cwd });
          } catch {
            active.delete(id);
            record({ run_id: id, stage, outcome: 'recovery_failed', exit_code: code });
            reject(new Error('The local process stopped, but its saved run state could not be finalized. Inspect the project before retrying.'));
            return;
          }
        }
        active.delete(id);
        const outcome = code === 0 && result?.ok ? 'succeeded' : item.cancelled ? 'cancelled' : 'failed';
        record({ run_id: id, stage, outcome, exit_code: code });
        lastRuns.set(inspection.path, { run_id: id, stage, outcome, at: new Date().toISOString(),
          error: outcome === 'failed' ? String(result?.error || diagnostics.trim().split('\n').pop() || `exit ${code}`).slice(0, 600) : null });
        if (item.cancelled && !(code === 0 && result?.ok)) return resolve({ ok: false, cancelled: true, stage, run_id: id });
        if (code !== 0) return reject(new Error(result?.error || diagnostics.trim() || `Local ${stage} failed (exit ${code}).`));
        if (bytes > 16 * 1024 * 1024 || !result?.ok) return reject(new Error(`Local ${stage} returned no valid completed result. Inspect the saved project run.`));
        resolve({ ...result, run_id: id });
      });
    });
  }
  async function cancel(runId) {
    const item = active.get(runId);
    if (!item?.proc.pid || item.proc.exitCode !== null || item.proc.signalCode !== null) {
      return { ok: false, message: 'No active local run was found.' };
    }
    item.cancelled = true;
    try { if (process.platform === 'win32') {
      await new Promise((resolve, reject) => {
        const killer = spawn('taskkill', ['/PID', String(item.proc.pid), '/T', '/F'], { windowsHide: true, stdio: 'ignore' });
        killer.once('error', reject); killer.once('close', code => code === 0 ? resolve() : reject(new Error('Local cancellation could not stop the process.')));
      });
    } else item.proc.kill('SIGTERM'); }
    catch (error) { item.cancelled = false; throw error; }
    if (item.stage === 'world') await finishCancelled(runId);
    return { ok: true, run_id: runId };
  }
  /** Cancel every running stage (restart and quit): each is recorded as cancelled, not failed. */
  function stopAll() {
    return Promise.allSettled([...active.keys()].map(cancel));
  }
  return { run, cancel, stopAll, state };
}
module.exports = { createLocalPipeline };
