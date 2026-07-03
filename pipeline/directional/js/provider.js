/**
 * Node I/O boundary for the directional engine.
 *
 * One-shot (default):   node provider.js   < request.json   > response.json
 *   reads a single JSON request from stdin, writes one JSON response.
 *
 * Sidecar:              node provider.js --serve
 *   reads newline-delimited JSON requests on stdin, writes one
 *   newline-delimited JSON response per request (for the persistent
 *   per-frame solve loop). A request may carry an "id" echoed in the reply.
 *
 * Request:  { "op": "solve_frame"|"build_location"|"render_svg"|"render_capture"|"ping",
 *             ...op-specific fields }
 * Response: { "ok": true, "result": <...> }  |  { "ok": false, "error": "<msg>", "code": "<?>" }
 */

'use strict';

const eng = require('./directional-engine');
const renderer = require('./directional-renderer');

async function handle(req) {
  const op = req && req.op;
  switch (op) {
    case 'ping':
      return { pong: true, ops: ['solve_frame', 'build_location', 'render_svg', 'render_capture'] };

    case 'solve_frame':
      return eng.solveFrame(req.env || {}, req.entities || [], req.camera || {});

    case 'build_location':
      return eng.deriveLocationViews(req.env || {});

    case 'render_svg': {
      const solve = req.solve || eng.solveFrame(req.env || {}, req.entities || [], req.camera || {});
      return { svg: renderer.renderSVG({ env: req.env, entities: req.entities, camera: req.camera, solve }, req.opts || {}), solve };
    }

    case 'render_capture': {
      if (!req.out_path) throw new Error('render_capture requires "out_path"');
      const solve = req.solve || eng.solveFrame(req.env || {}, req.entities || [], req.camera || {});
      const cap = await renderer.renderCapture(
        { env: req.env, entities: req.entities, camera: req.camera, solve }, req.out_path, req.opts || {});
      return { ...cap, solve };
    }

    default:
      throw new Error(`unknown op: ${JSON.stringify(op)}`);
  }
}

async function respond(req) {
  try {
    const result = await handle(req);
    return { ok: true, id: req && req.id, result };
  } catch (err) {
    return { ok: false, id: req && req.id, error: String(err && err.message || err), code: err && err.code };
  }
}

function readAll(stream) {
  return new Promise((resolve, reject) => {
    let buf = '';
    stream.setEncoding('utf8');
    stream.on('data', (d) => { buf += d; });
    stream.on('end', () => resolve(buf));
    stream.on('error', reject);
  });
}

async function main() {
  const serve = process.argv.includes('--serve');
  if (!serve) {
    const raw = await readAll(process.stdin);
    let req;
    try { req = JSON.parse(raw || '{}'); }
    catch (e) { process.stdout.write(JSON.stringify({ ok: false, error: `invalid JSON request: ${e.message}` }) + '\n'); process.exit(1); }
    const res = await respond(req);
    process.stdout.write(JSON.stringify(res) + '\n');
    process.exit(res.ok ? 0 : 1);
    return;
  }

  // Sidecar: line-delimited requests. Process sequentially to keep ordering.
  let buf = '';
  let chain = Promise.resolve();
  process.stdin.setEncoding('utf8');
  process.stdin.on('data', (chunk) => {
    buf += chunk;
    let nl;
    while ((nl = buf.indexOf('\n')) >= 0) {
      const line = buf.slice(0, nl).trim();
      buf = buf.slice(nl + 1);
      if (!line) continue;
      chain = chain.then(async () => {
        let req;
        try { req = JSON.parse(line); }
        catch (e) { process.stdout.write(JSON.stringify({ ok: false, error: `invalid JSON: ${e.message}` }) + '\n'); return; }
        const res = await respond(req);
        process.stdout.write(JSON.stringify(res) + '\n');
      });
    }
  });
  process.stdin.on('end', () => { chain.then(() => process.exit(0)); });
}

main();
