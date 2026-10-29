// Starts the local Studio operator (operator/server.mjs, STUDIO_LOCAL=1) when nothing is listening on its port.
// Shared by the Vite dev server and the Electron main process; stops the child it started and nothing else.
const net = require('net');
const path = require('path');
const { spawn } = require('child_process');

const OPERATOR_HOST = '127.0.0.1';
const operatorPort = () => Number(process.env.STUDIO_PORT_OPERATOR || 3106);

function portListening(port, host = OPERATOR_HOST, timeoutMs = 800) {
  return new Promise((resolve) => {
    const socket = net.connect({ port, host });
    const done = (up) => { socket.destroy(); resolve(up); };
    socket.setTimeout(timeoutMs, () => done(false));
    socket.once('connect', () => done(true));
    socket.once('error', () => done(false));
  });
}

/**
 * @param {{ root: string, node?: string, env?: NodeJS.ProcessEnv, log?: (line: string) => void }} options
 * @returns {Promise<{ child: import('child_process').ChildProcess | null, stop: () => void }>} child is null when one was already listening.
 */
async function startOperator({ root, node = process.execPath, env = {}, log = () => {} }) {
  const port = operatorPort();
  if (await portListening(port)) {
    log(`already listening on ${OPERATOR_HOST}:${port}; not starting another`);
    return { child: null, stop() {} };
  }
  const child = spawn(node, [path.join(root, 'operator', 'server.mjs')], {
    cwd: root,
    env: { ...process.env, ...env, STUDIO_LOCAL: '1', STUDIO_PORT: String(port) },
    stdio: ['ignore', 'pipe', 'pipe'],
    windowsHide: true,
  });
  for (const stream of [child.stdout, child.stderr]) {
    let pending = '';
    stream.setEncoding('utf8');
    stream.on('data', (chunk) => {
      pending += chunk;
      const lines = pending.split(/\r?\n/);
      pending = lines.pop() ?? '';
      for (const line of lines) if (line.trim()) log(line);
    });
    stream.on('end', () => { if (pending.trim()) log(pending); });
  }
  child.on('error', (err) => log(`failed to start: ${err.message}`));
  child.on('exit', (code, signal) => log(`exited (${signal || code})`));
  const stop = () => {
    if (child.exitCode !== null || child.killed) return;
    if (process.platform === 'win32' && child.pid) {
      try { spawn('taskkill', ['/pid', String(child.pid), '/t', '/f'], { stdio: 'ignore', windowsHide: true }); return; } catch { /* fall through */ }
    }
    child.kill();
  };
  return { child, stop };
}

module.exports = { startOperator, portListening, operatorPort, OPERATOR_HOST };
