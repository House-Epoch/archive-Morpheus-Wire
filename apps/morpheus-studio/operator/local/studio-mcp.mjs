// Local Studio MCP bridge: the user's CLI (claude, codex, ...) runs the tool loop itself and calls the Studio chat tools here.
//   POST /studio-mcp/:turn   per-turn streamable-HTTP MCP for cli-route turns, JSON-RPC 2.0 (initialize, notifications/initialized, tools/list, tools/call).
//   POST /studio-mcp         persistent loopback MCP server for external CLI agents (shares modelTools, studioInstructionDocument, and executeExternalTool).
// Auth: per-turn routes require header X-Studio-Secret (timingSafeEqual) plus an unguessable per-turn token (:turn) that maps to the
// live turn. Both endpoints require a loopback socket and a loopback Host header.
import { createHmac, randomBytes, timingSafeEqual } from 'node:crypto';

const PROTOCOL = '2025-06-18';
const LOCAL_NAMES = ['localhost', '127.0.0.1', '[::1]'];
export const LOCAL_ADDRESSES = ['127.0.0.1', '::1', '::ffff:127.0.0.1'];

/** The Host header's hostname is this machine's (parsed from the header itself, never req.hostname, which may honour trust proxy). Fails closed. */
export function hostIsLocal(req) {
  try {
    const host = req.get ? req.get('host') : req.headers?.host;
    if (!host || typeof host !== 'string') return false;
    return LOCAL_NAMES.includes(new URL('http://' + host).hostname);
  } catch { return false; }
}
/** A loopback socket and a loopback Host: the check every local-only route shares. */
export const fromThisMachine = req => hostIsLocal(req) && LOCAL_ADDRESSES.includes(req.socket?.remoteAddress);

const same = (a, b) => {
  const x = Buffer.from(String(a ?? '')), y = Buffer.from(String(b ?? ''));
  return x.length === y.length && timingSafeEqual(x, y);
};
const rpcError = (id, code, message) => ({ jsonrpc: '2.0', id: id ?? null, error: { code, message } });

/**
 * createStudioMcp({ port, log, ttlMs, secret, onToolResult, instructions, directTools, executeDirect })
 *   -> { secret, open(turnApi) -> { mcp, close }, handle(req, res), handleDirect(req, res), size() }
 * onToolResult({ project, tool, args, structured, text }) runs after a successful call, fire and forget (local/media-mirror.mjs); its failure never reaches the turn.
 * turnApi = { project?, instructions?, tools: () => [{ type:'function', function:{ name, description, parameters } }], execute: async (name, argsJson) => { ok, text, structured } }
 */
export function createStudioMcp({
  port, log = line => console.log(line), ttlMs = 2 * 3600 * 1000, secret = randomBytes(32).toString('hex'),
  onToolResult = null, instructions = null, directTools = null, executeDirect = null,
} = {}) {
  const turns = new Map();
  const open = turnApi => {
    const token = randomBytes(16).toString('hex');
    turns.set(token, { ...turnApi, until: Date.now() + ttlMs });
    return {
      mcp: { url: `http://127.0.0.1:${port}/studio-mcp/${token}`, headers: { 'X-Studio-Secret': secret } },
      close: () => { turns.delete(token); },
    };
  };

  const formatTools = raw => (raw || []).map(t => {
    const f = t.function ?? t;
    return { name: f.name, description: f.description ?? '', inputSchema: f.parameters ?? f.params ?? { type: 'object', properties: {} } };
  });

  const toolList = turn => formatTools(turn.tools());

  async function call(turn, params) {
    const name = params?.name;
    if (typeof name !== 'string' || !toolList(turn).some(t => t.name === name)) return { error: [-32602, 'unknown_tool'] };
    const args = params.arguments && typeof params.arguments === 'object' ? params.arguments : {};
    const started = Date.now();
    let out;
    try { out = await turn.execute(name, JSON.stringify(args)); }
    catch (error) { out = { ok: false, text: String(error?.message ?? 'tool_error').slice(0, 500) }; }
    log(JSON.stringify({ studio_mcp: 'call', tool: name, ms: Date.now() - started, ok: Boolean(out?.ok) }));
    if (out?.ok && onToolResult) { try { Promise.resolve(onToolResult({ project: turn.project, tool: name, args, structured: out.structured ?? null, text: out.text })).catch(() => {}); } catch { /* the mirror never reaches the turn */ } }
    return { result: { content: [{ type: 'text', text: String(out?.text ?? '') }], ...(out?.structured ? { structuredContent: out.structured } : {}), isError: !out?.ok } };
  }

  async function handle(req, res) {
    if (!fromThisMachine(req)) return res.status(403).json({ error: 'forbidden' });
    if (!same(req.get('x-studio-secret'), secret)) return res.status(401).json({ error: 'unauthorized' });
    const turn = turns.get(String(req.params.turn));
    if (!turn || turn.until < Date.now()) { if (turn) turns.delete(String(req.params.turn)); return res.status(404).json({ error: 'unknown_turn' }); }
    const m = req.body;
    if (!m || typeof m !== 'object' || Array.isArray(m) || m.jsonrpc !== '2.0' || typeof m.method !== 'string') return res.status(400).json(rpcError(m?.id, -32600, 'invalid_request'));
    if (m.id === undefined) return res.status(202).end(); // a notification (notifications/initialized)
    const answer = result => res.json({ jsonrpc: '2.0', id: m.id, result });
    if (m.method === 'initialize') {
      const inst = turn.instructions ?? (typeof instructions === 'function' ? instructions() : instructions);
      return answer({ protocolVersion: PROTOCOL, capabilities: { tools: {} }, serverInfo: { name: 'morpheuswire-studio', version: '0.1.0' }, ...(inst ? { instructions: inst } : {}) });
    }
    if (m.method === 'ping') return answer({});
    if (m.method === 'tools/list') return answer({ tools: toolList(turn) });
    if (m.method === 'tools/call') {
      const r = await call(turn, m.params);
      return r.error ? res.json(rpcError(m.id, r.error[0], r.error[1])) : answer(r.result);
    }
    return res.json(rpcError(m.id, -32601, 'method_not_found'));
  }

  /**
   * Direct loopback MCP endpoint (POST /studio-mcp) so external CLI agents and in-app chat share the exact same
   * MCP tool definitions (modelTools), instructions (studioInstructionDocument), and tool execution pipeline (executeExternalTool).
   */
  async function handleDirect(req, res) {
    if (!fromThisMachine(req)) return res.status(403).json({ error: 'forbidden' });
    if (typeof directTools !== 'function' || typeof executeDirect !== 'function') return res.status(404).json({ error: 'direct_mcp_unavailable' });
    const m = req.body;
    if (!m || typeof m !== 'object' || Array.isArray(m) || m.jsonrpc !== '2.0' || typeof m.method !== 'string') return res.status(400).json(rpcError(m?.id, -32600, 'invalid_request'));
    if (m.id === undefined) return res.status(202).end();
    const answer = result => res.json({ jsonrpc: '2.0', id: m.id, result });
    const tools = formatTools(await directTools());
    if (m.method === 'initialize') {
      const inst = typeof instructions === 'function' ? instructions() : instructions;
      return answer({ protocolVersion: PROTOCOL, capabilities: { tools: {} }, serverInfo: { name: 'morpheuswire-studio', version: '0.1.0' }, ...(inst ? { instructions: inst } : {}) });
    }
    if (m.method === 'ping') return answer({});
    if (m.method === 'tools/list') return answer({ tools });
    if (m.method === 'tools/call') {
      const name = m.params?.name;
      if (typeof name !== 'string' || !tools.some(t => t.name === name)) return res.json(rpcError(m.id, -32602, 'unknown_tool'));
      const args = m.params?.arguments && typeof m.params.arguments === 'object' ? m.params.arguments : {};
      const project = (typeof req.query?.project === 'string' && req.query.project) || (typeof args.project_id === 'string' && args.project_id) || (typeof args.project === 'string' && args.project) || null;
      const conversation_id = (typeof req.query?.conversation_id === 'string' && req.query.conversation_id) || (typeof args.conversation_id === 'string' && args.conversation_id) || undefined;
      const started = Date.now();
      let out;
      try {
        out = await executeDirect({ name, arguments: args, project_id: project, conversation_id });
      } catch (error) {
        out = { ok: false, data: { error: String(error?.message ?? 'tool_error').slice(0, 500) } };
      }
      const ok = Boolean(out?.ok);
      const text = typeof out?.text === 'string' ? out.text : JSON.stringify(out?.data ?? out ?? null);
      const structured = out?.data && typeof out.data === 'object' ? out.data : null;
      log(JSON.stringify({ studio_mcp: 'direct_call', tool: name, ms: Date.now() - started, ok }));
      if (ok && onToolResult) { try { Promise.resolve(onToolResult({ project, tool: name, args, structured, text })).catch(() => {}); } catch {} }
      const content = Array.isArray(out?.content) && out.content.length ? out.content : [{ type: 'text', text }];
      return answer({ content, ...(structured ? { structuredContent: structured } : {}), isError: !ok });
    }
    return res.json(rpcError(m.id, -32601, 'method_not_found'));
  }

  return { secret, open, handle, handleDirect, size: () => turns.size };
}

/** The launch proof for GET /studio-api/health?nonce=<n>: HMAC-SHA256(secret, nonce) hex; omitted without a secret or for a nonce that is not 16-128 hex chars. */
export const launchMac = (secret, nonce) => (secret && typeof nonce === 'string' && /^[0-9a-fA-F]{16,128}$/.test(nonce) ? createHmac('sha256', secret).update(nonce).digest('hex') : undefined);

/** Express middleware for /studio-api: with a launch secret set, every route but /health must carry X-Studio-Launch === secret (403 otherwise). */
export const launchGate = secret => (req, res, next) => {
  if (!secret || req.path === '/health') return next();
  return same(req.get('x-studio-launch'), secret) ? next() : res.status(403).json({ error: 'forbidden' });
};
