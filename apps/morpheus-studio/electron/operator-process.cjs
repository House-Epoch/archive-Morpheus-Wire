// Starts the local Studio operator (operator/server.mjs, STUDIO_LOCAL=1) when nothing is listening on its port.
// Shared by the Vite dev server and the Electron main process; stops the child it started and nothing else.
const crypto = require('crypto');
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
 * Proves the listener is the child this launch spawned. Only a fresh nonce is sent (never the secret); the operator answers
 * mac = HMAC-SHA256(secret, nonce) as hex, and it is compared in constant time. A squatter cannot know the secret.
 */
async function verifyOperator({ port = operatorPort(), secret, fetchImpl = globalThis.fetch, timeoutMs = 1500 }) {
  const nonce = crypto.randomBytes(16).toString('hex');
  try {
    const res = await fetchImpl(`http://${OPERATOR_HOST}:${port}/studio-api/health?nonce=${nonce}`, { signal: AbortSignal.timeout(timeoutMs) });
    if (!res.ok) return false;
    const body = await res.json();
    if (typeof body?.mac !== 'string') return false;
    const expected = Buffer.from(crypto.createHmac('sha256', secret).update(nonce).digest('hex'), 'utf8');
    const given = Buffer.from(body.mac, 'utf8');
    return given.length === expected.length && crypto.timingSafeEqual(given, expected);
  } catch { return false; }
}

/** Fresh every launch, handed only to the spawned child. The proxy header stays off until the child has been verified. */
const launch = { secret: crypto.randomBytes(32).toString('hex'), verified: false, error: '' };

/** For a proxy's proxyReq hook: answer 503 until the operator is verified, then add the launch header. Returns false when blocked. */
function authorizeProxied(proxyReq, res) {
  if (launch.verified) { proxyReq.setHeader('X-Studio-Launch', launch.secret); return true; }
  res.statusCode = 503;
  res.setHeader('Content-Type', 'application/json');
  res.end(JSON.stringify({ error: launch.error || 'The Studio operator is not verified yet.' }));
  return false;
}

/**
 * @param {{ root: string, node?: string, env?: NodeJS.ProcessEnv, log?: (line: string) => void }} options
 * @returns {Promise<{ child: import('child_process').ChildProcess | null, stop: () => void }>} child is null when one was already listening.
 */
async function startOperator({ root, node = process.execPath, env = {}, log = () => {} }) {
  const port = operatorPort();
  const secret = launch.secret;
  if (await portListening(port)) {
    // This launch's secret is new, so nothing already listening can prove it is ours.
    launch.error = `port ${port} is held by another process; close it and restart`;
    console.error(`[operator] ${launch.error}`);
    log(launch.error);
    return { child: null, stop() {} };
  }
  const child = spawn(node, [path.join(root, 'operator', 'server.mjs')], {
    cwd: root,
    env: { ...process.env, ...env, STUDIO_LOCAL: '1', STUDIO_PORT: String(port), STUDIO_LAUNCH_SECRET: secret },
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
  // Trust is bound to this child's lifetime: once it is gone, stop sending the secret to whatever takes the port next.
  const untrust = (why) => { launch.verified = false; launch.error = `The Studio operator ${why}; restart the app`; };
  child.on('error', (err) => { untrust('failed to start'); log(`failed to start: ${err.message}`); });
  child.on('exit', (code, signal) => { untrust('exited'); log(`exited (${signal || code})`); });
  // Trust the child only once it answers the nonce check with our secret.
  void (async () => {
    for (let i = 0; i < 100 && child.exitCode === null; i += 1) {
      if (await verifyOperator({ port, secret })) {
        launch.verified = true;
        log(JSON.stringify({ launch: 'hmac verified', port, pid: child.pid }));
        try {
          const h = await (await fetch(`http://${OPERATOR_HOST}:${port}/studio-api/health`, { signal: AbortSignal.timeout(1500) })).json();
          log(JSON.stringify({ health: { ok: h.ok, local: h.local, store: h.store, chat: h.chat, tools: h.tools } }));
        } catch (err) { log(`health read failed: ${err.message}`); }
        return;
      }
      await new Promise((r) => setTimeout(r, 300));
    }
    launch.error = 'The Studio operator did not pass the launch check';
    log(launch.error);
  })();
  const stop = () => {
    if (child.exitCode !== null || child.killed) return;
    if (process.platform === 'win32' && child.pid) {
      try { spawn('taskkill', ['/pid', String(child.pid), '/t', '/f'], { stdio: 'ignore', windowsHide: true }); return; } catch { /* fall through */ }
    }
    child.kill();
  };
  return { child, stop };
}

module.exports = { startOperator, verifyOperator, authorizeProxied, launch, portListening, operatorPort, OPERATOR_HOST };
