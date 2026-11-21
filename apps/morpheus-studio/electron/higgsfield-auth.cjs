// Shared by Electron and the local web bridge. No credentials or OAuth URL
// leave the official CLI; only fixed diagnostics reach the renderer/logs.
const { spawn } = require('node:child_process');
const { randomUUID } = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');

function createHiggsfieldAuth(readStatus) {
  let session = null;
  let starting = null;
  const probing = new Map();
  let lastCheck = null;
  function record(value) {
    const line = JSON.stringify({ timestamp: new Date().toISOString(), ...value });
    console.info(line);
    try {
      const dir = path.join(os.homedir(), '.morpheuswire', 'logs');
      fs.mkdirSync(dir, { recursive: true });
      fs.appendFileSync(path.join(dir, 'higgsfield-auth.jsonl'), line + '\n', 'utf8');
    } catch { /* A diagnostics failure must not change the CLI's auth outcome. */ }
  }
  const publicSession = () => session ? {
    session_id: session.id, state: session.state, message: session.message,
    exit_code: session.exitCode ?? null,
  } : null;
  function finish(current, state, message, exitCode) {
    if (current.state !== 'awaiting_browser') return;
    clearTimeout(current.timer);
    Object.assign(current, { state, message, exitCode });
    record({ operation: 'higgsfield_auth', session_id: current.id, outcome: state, exit_code: exitCode ?? null });
  }
  async function status(live = false) {
    // Coalesce repeated UI checks and expose only the safe projection.
    if (!probing.has(live)) probing.set(live, readStatus(live).finally(() => { probing.delete(live); }));
    const result = await probing.get(live);
    const { path: _path, ...safe } = result;
    if (live) {
      const requestId = randomUUID();
      lastCheck = { ...safe, request_id: requestId, checked_at: new Date().toISOString() };
      record({ operation: 'higgsfield_account_check', request_id: requestId, outcome: safe.state, exit_code: safe.exit_code ?? null });
    }
    return { ...(lastCheck?.version === safe.version && safe.installed ? lastCheck : safe), login: publicSession() };
  }
  async function start() {
    if (starting) return starting;
    if (session?.state === 'awaiting_browser') return publicSession();
    starting = (async () => {
      const info = await readStatus(false);
      if (!info.installed || !info.path) return { state: info.state, message: info.message };
      const current = { id: randomUUID(), state: 'awaiting_browser',
        message: 'Complete Higgsfield sign-in and account approval in your browser, then check the connection.' };
      session = current;
      lastCheck = null;
      // Pipe the CLI so we can open the sign-in page ourselves. A detached hidden
      // process reports that it exited immediately and never brings the page forward.
      current.process = spawn(info.path, ['auth', 'login', '--no-color'], {
        shell: false, windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'],
      });
      let opened = false;
      const reveal = (chunk) => {
        if (opened) return;
        const text = chunk.toString();
        const match = text.match(/file:\/\/\/\S+\.html|https?:\/\/\S+/);
        if (!match) return;
        opened = true;
        const target = match[0].replace(/[),.;]+$/, '');
        spawn('cmd.exe', ['/c', 'start', '', target], { windowsHide: true, stdio: 'ignore' });
      };
      current.process.stdout.on('data', reveal);
      current.process.stderr.on('data', reveal);
      current.timer = setTimeout(() => {
        finish(current, 'timed_out', 'Browser sign-in timed out after five minutes. Start sign-in again.');
        current.process.kill();
      }, 300000);
      current.process.once('error', () => finish(current, 'failed', 'Higgsfield CLI could not start browser sign-in.'));
      current.process.once('close', code => finish(current,
        code === 0 ? 'completed' : 'failed', code === 0
          ? 'Browser sign-in finished. Check the account connection to confirm authentication.'
          : `Browser sign-in failed (CLI exit ${code ?? 'unknown'}). Retry sign-in or check provider availability.`, code));
      record({ operation: 'higgsfield_auth', session_id: current.id, outcome: 'awaiting_browser' });
      return publicSession();
    })().finally(() => { starting = null; });
    return starting;
  }
  function cancel(sessionId) {
    if (!session || sessionId !== session.id) throw new Error('This sign-in session is no longer active. Refresh its status.');
    if (session.state === 'awaiting_browser') {
      finish(session, 'cancelled', 'Sign-in cancelled. Existing CLI credentials were not removed.');
      session.process.kill();
    }
    return publicSession();
  }
  function dispose() {
    if (session?.state === 'awaiting_browser') cancel(session.id);
  }
  return { status, start, cancel, dispose };
}
module.exports = { createHiggsfieldAuth };
