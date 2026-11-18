// Studio operator: the web Studio's chat and project calls, run as the signed-in person against the live cloud services.
//   node --env-file=.env studio/server.mjs   (port STUDIO_PORT, default 3106; Vite proxies /studio-api here)
// The person's homepage session is verified with Supabase, exchanged at the homepage's /oauth/session for a Story Atom
// token, and used on both cloud MCPs (Story Atom and Morpheus Wire). Luna (OpenAI gpt-6-luna) is the chat operator; it uses the Studio's
// own tool registry (studio/tools.mjs) and a compact prompt, and loads the services' skills on demand (read_skill).
// Every model call and tool call is appended to the job cost log (FILE_DIR/studio-costs.jsonl).
//
// Session renewal (long pregraph runs outlive the ~1 h Supabase JWT and the 900 s Story Atom token):
//  - personFor() keeps the freshest JWT per person (latest exp); every page request (chat, /stream, calls) refreshes it,
//    and a run reads it through a live handle, so it always uses the newest one.
//  - cloudToken() re-exchanges that JWT at HOMEPAGE/oauth/session (same terms gate as the homepage) when under 120 s
//    remain on the Story Atom token. Tokens are never minted server-side, so a sign-out or ban stops renewal. A 401
//    from a service drops that person's cached token and MCP session and retries the call once.
//  - With no valid token a run does not die: its client emits {type:'waiting_for_session'} once and retries every 15 s
//    until a fresher JWT arrives or STUDIO_SESSION_WAIT_MS (default 6 h) passes, then throws 'session_expired'.
import express from 'express';
import {verifyInstalledRelease, checkOwnerSchema} from './installed-release.mjs';
import { deleteStudioProject } from './project-deletion.mjs';
import fs from 'node:fs';
import { readFile, readdir } from 'node:fs/promises';
import path from 'node:path';
import { createHash, randomUUID } from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { SPA_ROUTE } from '../studio-guard.mjs';
import { connectLocalPostgres, loadSiblingAdapters, resolveVaultMasterKeyHex, STUDIO_ROOT, toDeterministicUuid } from './v2-adapters.mjs';
import { createWorkspaceViews, rememberVerifiedPrincipal, studioRequestScope, currentVerifiedPrincipal } from './workspace-views.mjs';
import { createInstalledStoryPort } from './installed-story-port.mjs';
import { createV2CompositionStore } from './v2-store.mjs';
import { createMediaHost } from './v2-media-host.mjs';
import { createMediaRuntimePort } from './v2-media-runtime-port.mjs';
import { createSpatialHostPort } from './v2-spatial-host.mjs';
import { createSpatialOwnerHost } from './v2-spatial-owner.mjs';
import { createProjectJoin } from './project-join.mjs';
import { createV2Router } from './v2-routes.mjs';
import { activeBuildOf, buildsOf, sourceHashOf } from './build-facts.mjs';
import { createClient } from '@supabase/supabase-js';
import { CONFIG, callModel, providerReady, stage1Windows, statusOf, shouldAutostartEnrichment, graphEdit } from './graph-edit-mcp.mjs';

import { createSkillOps, projectParam, skillToolCtx } from './skill-ops.mjs';

import { castLine, placeLine } from './story-look.mjs';
import { createStudioStore } from './store.mjs';
import { LEGACY_CONVERSATION_ID, conversationStore, conversationInfrastructure, createConversationService } from './conversation-runtime.mjs';
import { buildExplorePromptsFromContext, buildHubAndSpokePrompt, routeTurnWorkspace } from './socratic-workspace-chat.mjs';
import { TOOLS, SKILLS, modelTools, findMergedProject, listMerged, runTool, unwrap } from './tools.mjs';
import { mountStudioInstructionRoutes } from './chat-instructions.mjs';
import { EXTERNAL_PERSON, EXTERNAL_BEARER, createExternalIdentity, mountExternalAgent, executeExternalTool } from './external-agent.mjs';
import { SKILL_NAMES as STUDIO_SKILL_NAMES } from './chat-tools/skill.mjs';
import { approveOnCard, rejectStamp } from './card-decision.mjs';
import { fillRest } from './fill-rest.mjs';
import { pictureOnNode } from './node-picture.mjs';
import { renameNode } from './node-rename.mjs';
import { mergeNodes, unmergeNodes } from './node-merge.mjs';

import { admitTurn, createLateToolNoticeScheduler, noticeOf, runChatTurn, studioToolResult, streamWriter, transcript, turnGate, openaiCaller, NOTICE_WAIT_MS } from './chat.mjs';
import { DISPATCH_EFFORT } from './chat-dispatch.mjs';
import { createDrain } from './shutdown.mjs';
import { turnLog } from './turn-log.mjs';
import { ATTACHMENT_ID, storeAttachmentMedia, transcribeAudio } from './attachments.mjs';
import { describeAttachmentImage, lookDescriber, pictureDescriber } from './chat.mjs';
import { deliveryLink, mediaTools, uploadMedia } from './media.mjs';
import { registerComic } from './comic.mjs';
import { registerEditor } from './editor/routes.mjs';
import { createMoney } from './money.mjs';
import { createRest, studioBackend, studioClient } from './db/client.mjs';
import { higgsfieldAccount, higgsfieldClient, PAYERS, providerBalance } from './higgsfield.mjs';
import { resolveProvider } from './provider-choice.mjs';
import { CAST_EDIT, createImages, jobRouteFrom, makeJobPress, sendImageFile } from './images.mjs';
import { exploreFile, keepExploreImage, makeExploreImages } from './explore-images.mjs';
import { createBearerVerifier, mountLocalServe, supabaseConnectionFor } from './local-serve.mjs';
import { deliveryUrlOf, fetchImageCapped } from './fetch-image.mjs';
import { extractStoryWorldSummary } from './chat-tools/fill-fields.mjs';
import { foldCharacters, parentPlaces } from './tool-helpers.mjs';
import { createWaveApprovals, prepareWaveItems as prepareItems } from './waves.mjs';
import { callAllowed } from './allow.mjs';
import { errorBody, logLine, safeText } from './toollog.mjs';
import { recordEvent, seenList } from './pregraph-record.mjs';
import { offersBuild, runStoryAtomBuild } from './story-atom-build.mjs';
import { RESUMABLE, canResume, createRunJournal, findRun, throttle } from './run-journal.mjs';
import { approveRun, holdsBuild, resumeBlock, resumeDecision, resumeState, runView, stagedSourceBuild, startedFields } from './pregraph-resume.mjs';
import { createSupabaseRunJournal } from './state-supabase.mjs';

const env = process.env;
const PRODUCTION = env.NODE_ENV === 'production' || Boolean(env.RAILWAY_ENVIRONMENT);
const PORT = Number(env.STUDIO_PORT) || 3106;
const HOMEPAGE = (env.STUDIO_HOMEPAGE_ORIGIN || 'https://morpheuswire.io').replace(/\/+$/, '');
// The chat agent (Nik 2026-10-25): Luna on OpenAI, gpt-6-luna at medium reasoning effort. The question dispatch and the opening message
// use the same model at a low effort (TASK-215), so they come back in seconds.
const OPENAI_URL = (env.OPENAI_BASE_URL || 'https://api.openai.com/v1').replace(/\/+$/, '');
const CHAT_MODEL = env.CHAT_MODEL || 'gpt-6-luna';
const CHAT_EFFORT = env.CHAT_EFFORT || 'low';
const CHAT_DISPATCH_EFFORT = env.CHAT_DISPATCH_EFFORT || DISPATCH_EFFORT;
// Relative FILE_DIR is the homepage repo's, wherever the operator is started from.
const COSTS = path.resolve(fileURLToPath(new URL('..', import.meta.url)), env.FILE_DIR || '.data-loop', 'studio-costs.jsonl');
const COLD_LOCAL = !PRODUCTION && (env.STUDIO_COLD_LOCAL === '1' || !env.MORPHEUS_CLOUD_ORIGIN || !env.SUPABASE_URL);
// sa: Story Atom (story, graph, projects); mw: Morpheus Wire (media, jobs, assembly); sdk: the inline workspace service
// whose open_workspace carries the Graph Navigator's data (Story Atom's SDK; MORPHEUS_SDK_ORIGIN is the older name of its setting). The chat uses sa and mw; the views read sdk too.
const SERVICES = {
  sa: env.STORY_ATOM_ORIGIN || 'http://localhost:3216',
  mw: env.MORPHEUS_CLOUD_ORIGIN || (COLD_LOCAL ? 'http://localhost:3217' : ''),
  sdk: (env.STUDIO_SA_DEV_TOKENLESS === '1' || COLD_LOCAL)
    ? (env.STORY_ATOM_ORIGIN || 'http://localhost:3216')
    : (env.STORY_ATOM_SDK_ORIGIN || env.MORPHEUS_SDK_ORIGIN),
};
if (!COLD_LOCAL) {
  for (const [key, name] of Object.entries({ sa: 'STORY_ATOM_ORIGIN', mw: 'MORPHEUS_CLOUD_ORIGIN', sdk: 'STORY_ATOM_SDK_ORIGIN' })) if (!SERVICES[key]) throw new Error('Set ' + name + '.');
}
// Dev only: a local Story Atom (its SA_DEV_USER mode) takes token-less calls, so the cloud token exchange is skipped for 'sa'.
const SA_TOKENLESS = env.STUDIO_SA_DEV_TOKENLESS === '1' || COLD_LOCAL;
if (SA_TOKENLESS) {
  let host = '';
  try { host = new URL(SERVICES.sa).hostname; } catch { /* not a URL: refused below */ }
  if (!['localhost', '127.0.0.1', '[::1]', '::1'].includes(host)) throw new Error('STUDIO_SA_DEV_TOKENLESS needs a local STORY_ATOM_ORIGIN');
  console.log(JSON.stringify({ studio_sa: COLD_LOCAL ? 'cold-composition' : 'dev-tokenless' }));
}
// sdk follows the same dev path only when its origin is local too; the local Story Atom serves its MCP at /internal/sdk/mcp.
const LOCAL_HOSTS = ['localhost', '127.0.0.1', '[::1]', '::1'];
const isLocalOrigin = origin => { try { return LOCAL_HOSTS.includes(new URL(origin).hostname); } catch { return false; } };
const SDK_TOKENLESS = SA_TOKENLESS && isLocalOrigin(SERVICES.sdk);
if (SDK_TOKENLESS) console.log(JSON.stringify({ studio_sdk: COLD_LOCAL ? 'cold-composition' : 'dev-tokenless' }));
// Local dev only (temporary, EJ 2026-10-25): STUDIO_DEV_NO_AUTH=1 answers requests from this machine with no sign-in, as one
// dev person, and only beside a local token-less Story Atom. A local Morpheus Wire (its scripts/dev-local.mjs) is token-less too;
// a cloud one still needs a real sign-in and fails here.
const DEV_NO_AUTH = !PRODUCTION && (env.STUDIO_DEV_NO_AUTH === '1' || (COLD_LOCAL && env.STUDIO_DEV_NO_AUTH !== '0'));
if (COLD_LOCAL && !DEV_NO_AUTH) throw new Error('Authenticated Studio requires configured Story Atom and Supabase services');
if (DEV_NO_AUTH && !SA_TOKENLESS) throw new Error('STUDIO_DEV_NO_AUTH needs STUDIO_SA_DEV_TOKENLESS=1 and a local STORY_ATOM_ORIGIN');
const MW_TOKENLESS = DEV_NO_AUTH && isLocalOrigin(SERVICES.mw);
if (DEV_NO_AUTH) console.log(JSON.stringify({ studio_auth: 'dev-no-auth', mw: MW_TOKENLESS ? 'local' : 'cloud', cold_local: COLD_LOCAL }));
const tokenless = service => SA_TOKENLESS && (service === 'sa' || (service === 'sdk' && SDK_TOKENLESS) || (service === 'mw' && MW_TOKENLESS));
const DEV_PERSON = Object.freeze({ id: 'dev-no-auth', email: 'dev@localhost', name: 'Dev', jwt: '' });
const LOCAL_ADDRESSES = ['127.0.0.1', '::1', '::ffff:127.0.0.1'];
if (!COLD_LOCAL && (!env.SUPABASE_URL || !env.SUPABASE_PUBLISHABLE_KEY)) throw new Error('Set SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY.');

const supabase = (env.SUPABASE_URL && env.SUPABASE_PUBLISHABLE_KEY)
  ? createClient(env.SUPABASE_URL, env.SUPABASE_PUBLISHABLE_KEY, { auth: { persistSession: false, autoRefreshToken: false } })
  : null;
// The Studio's one service-role Supabase client (db/client.mjs): set when the backend is supabase, null for the FILE_DIR files.
const studioDb = studioClient(env);
const fail = (status, message) => Object.assign(new Error(message), { status });

// Studio money and records (wallet, prefs, cost and answer logs, explore and image records): Supabase when
// SUPABASE_URL and SUPABASE_SECRET_KEY are set, the files under FILE_DIR otherwise (STUDIO_STORE=file forces files).
const STORE = studioBackend(env);
const money = createMoney({
  backend: STORE, dir: path.dirname(COSTS),
  rest: STORE === 'supabase' ? createRest({ client: studioDb }) : null,
});

/** Appends one job or transaction to the cost log: what ran, for whom, and its reported usage. */
async function recordCost(entry) {
  await money.costs.record(entry);
}

// Directive 72b (correction.wadd.5): every model answer, raw and whole, beside the cost log. Logging only; no call changes.
CONFIG.onAnswer = entry => {
  money.answers.record(entry).catch(() => {});
};

// Freshest Supabase JWT per person (latest exp wins); the exp is read from the payload, the signature was already
// verified by supabase.auth.getUser.
const jwtExp = jwt => { try { return Number(JSON.parse(Buffer.from(String(jwt).split('.')[1], 'base64url').toString('utf8')).exp) * 1000 || 0; } catch { return 0; } };
const latestJwt = new Map();
function noteJwt(id, jwt) {
  const exp = jwtExp(jwt), held = latestJwt.get(id);
  if (!held || exp > held.exp) latestJwt.set(id, { jwt, exp });
}
const freshJwt = (id, fallback) => latestJwt.get(id)?.jwt || fallback;

// The person: a confirmed homepage session.
async function personFor(req) {
  const person = await resolveStudioPerson(req);
  rememberVerifiedPrincipal(toDeterministicUuid(person.id));
  return person;
}
async function resolveStudioPerson(req) {
  if (req[EXTERNAL_PERSON]) return req[EXTERNAL_PERSON];
  if (DEV_NO_AUTH) {
    if (!LOCAL_HOSTS.includes(req.hostname) || !LOCAL_ADDRESSES.includes(req.socket?.remoteAddress)) throw fail(401, 'unauthorized');
    // A page on another site can still reach this machine from the person's browser: a request that names an origin must come from a
    // page served on this machine (security review: a cross-site POST could plant an attachment in a project).
    const origin = req.get('origin');
    if (origin !== undefined && !isLocalOrigin(origin)) throw fail(403, 'forbidden');
    return { ...DEV_PERSON };
  }
  const jwt = (req.get('authorization') || '').replace(/^Bearer\s+/i, '');
  if (!jwt || jwt.length > 4096) throw fail(401, 'unauthorized');
  const { data, error } = await supabase.auth.getUser(jwt);
  if (error || !data?.user?.email_confirmed_at) throw fail(401, 'unauthorized');
  noteJwt(data.user.id, jwt);
  return { id: data.user.id, email: data.user.email, name: data.user.user_metadata?.name, jwt: freshJwt(data.user.id, jwt) };
}
// A run's person: same identity, but jwt always reads the freshest one seen since the run began.
const livePerson = person => ({ id: person.id, email: person.email, name: person.name, get jwt() { return freshJwt(person.id, person.jwt); }, ...(person[EXTERNAL_BEARER] ? { [EXTERNAL_BEARER]: person[EXTERNAL_BEARER] } : {}) });

// The person's cloud token, reused until 120 s before it lapses.
const cloudTokens = new Map();
async function cloudToken(person) {
  if (person[EXTERNAL_BEARER]) return person[EXTERNAL_BEARER];
  const held = cloudTokens.get(person.id);
  if (held && held.until > Date.now()) return held.token;
  const jwt = person.jwt, exp = jwtExp(jwt);
  // A lapsed sign-in is never renewed server-side: the run waits for the person's next verified JWT (see header).
  if (exp && exp - Date.now() < 30000) throw fail(401, 'session_expired');
  const r = await fetch(HOMEPAGE + '/oauth/session', { method: 'POST', headers: { Authorization: 'Bearer ' + jwt }, signal: AbortSignal.timeout(15000) });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw fail([401, 403].includes(r.status) ? r.status : 502, data.error || 'cloud_session_unavailable');
  const token = data.access_token, ttl = Number(data.expires_in) || 900;
  cloudTokens.set(person.id, { token, until: Date.now() + (ttl - 120) * 1000 });
  return token;
}

/** One MCP session per person and service over streamable HTTP; answers come as JSON or as an SSE stream. */
const sessions = new Map();
let rpcSeq = 0;
async function rpc(service, token, method, params, sessionId) {
  const mcpPath = service === 'sdk' && tokenless(service) ? '/internal/sdk/mcp' : '/mcp';
  const r = await fetch(SERVICES[service].replace(/\/+$/, '') + mcpPath, {
    method: 'POST', signal: AbortSignal.timeout(120000),
    headers: {
      ...(tokenless(service) ? {} : { Authorization: 'Bearer ' + token }), 'Content-Type': 'application/json', Accept: 'application/json, text/event-stream',
      'MCP-Protocol-Version': '2025-06-18', ...(sessionId ? { 'Mcp-Session-Id': sessionId } : {}),
    },
    body: JSON.stringify({ jsonrpc: '2.0', id: ++rpcSeq, method, params }),
  });
  const text = await r.text();
  // The upstream answer rides on the error as a short body, so a failed chat tool's log line shows it (never the token).
  if (!r.ok) throw Object.assign(fail(r.status === 401 ? 401 : 502, service + ': ' + (text.slice(0, 300) || r.status)), { body: text.slice(0, 300) });
  const json = (r.headers.get('content-type') || '').includes('text/event-stream')
    ? text.split('\n').filter(l => l.startsWith('data:')).map(l => JSON.parse(l.slice(5))).find(m => 'result' in m || 'error' in m)
    : JSON.parse(text);
  if (json?.error) throw Object.assign(fail(502, service + ': ' + (json.error.message || 'tool_error')), { body: json.error.message, rpcError: true });
  return { result: json?.result, sessionId: r.headers.get('mcp-session-id') || sessionId };
}
async function mcp(person, service, retried = false) {
  const token = tokenless(service) ? 'dev-tokenless' : await cloudToken(person);
  const key = person.id + ':' + service;
  let s = sessions.get(key);
  if (!s || s.token !== token) {
    const init = await rpc(service, token, 'initialize', { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'morpheuswire-studio', version: '0.1.0' } });
    await rpc(service, token, 'notifications/initialized', {}, init.sessionId).catch(() => undefined);
    const tools = (await rpc(service, token, 'tools/list', {}, init.sessionId)).result?.tools || [];
    s = { token, sessionId: init.sessionId, instructions: init.result?.instructions || '', tools };
    sessions.set(key, s);
  }
  // A 401 means the token is stale: drop it and the MCP session, then retry the call once on fresh ones.
  const call = async (name, args) => {
    try { return (await rpc(service, token, 'tools/call', { name, arguments: args }, s.sessionId)).result; }
    catch (error) {
      if (error.status !== 401 || retried) throw error;
      cloudTokens.delete(person.id); sessions.delete(key);
      return (await mcp(person, service, true)).call(name, args);
    }
  };
  return { ...s, call };
}

const resultText = result => (result?.content || []).map(c => c.type === 'text' ? c.text : '[' + c.type + ']').join('\n')
  || JSON.stringify(result?.structuredContent ?? result ?? null);

const app = express();
app.use(studioRequestScope);
// Service-authenticated generic instructions only; the fixed load action cannot execute a skill or obtain account context.
const instructionReadOnly = () => { throw fail(403, 'instruction_read_only'); };
mountStudioInstructionRoutes(app, { tools: modelTools(), skillNames: Object.keys(SKILLS), studioSkillNames: STUDIO_SKILL_NAMES,
  sourceCommit: env.RAILWAY_GIT_COMMIT_SHA || null, serviceToken: env.SERVICE_TOKEN,
  loadSkill: name => runTool({ sa: instructionReadOnly, morpheus: instructionReadOnly }, 'skill', { action: 'load', name }) });
// External OAuth sessions use the existing connection owner, never an identity supplied in tool arguments.
const externalIdentity = createExternalIdentity({
  profileFor: async token => {
    const r = await rpc('sdk', token, 'tools/call', { name: 'get_profile', arguments: {} });
    if (r.result?.isError) throw fail(401, 'invalid_token');
    return r.result?.structuredContent;
  },
  connectionFor: studioDb ? supabaseConnectionFor(studioDb) : null,
  userFor: studioDb ? async id => { const { data, error } = await studioDb.auth.admin.getUserById(id); if (error) throw fail(401, 'invalid_account'); return data?.user; } : null,
  audiences: new Set([...Object.values(SERVICES).map(url => url.replace(/\/+$/, '') + '/mcp'), ...(env.STUDIO_EXTERNAL_AUDIENCES || '').split(',').map(s => s.trim()).filter(Boolean)]),
});
mountExternalAgent(app, {
  json: express.json({ limit: '36mb' }), serviceToken: env.SERVICE_TOKEN, verifyPerson: externalIdentity,
  modelTools, publicOrigin: HOMEPAGE, loopbackOrigin: 'http://127.0.0.1:' + PORT, sourceCommit: env.RAILWAY_GIT_COMMIT_SHA || null,
  executeTool: async (person, body) => {
    const isDelete = body.name === 'projects' && String(body.arguments?.action).startsWith('delete');
    const resolvedProject = body.project_id ? await canonicalProjectId(person, body.project_id) : null;
    const project = isDelete ? null : resolvedProject;
    if (body.name !== 'projects' && body.name !== 'read_skill' && body.name !== 'skill' && body.name !== 'build_graph' && !project) throw fail(400, 'project_required');
    const conversation = project ? await conversations.resolve(person, project, body.conversation_id) : null;
    const runtime = conversation ? runtimeFor(person, project, conversation) : null;
    const args = isDelete && resolvedProject && body.arguments && typeof body.arguments === 'object'
      ? {
          ...body.arguments,
          project_id: body.arguments.project_id || resolvedProject,
          confirm_project_id: body.arguments.confirm_project_id || resolvedProject,
        }
      : body.arguments;
    return executeExternalTool({ person, project, ctx: chatCtx(person, project, runtime), name: body.name, args, message: body.message, runTool, formatResult: studioToolResult });
  },
});
// Room for a 600k-character attached script. Attachment uploads are raw bytes (their own route below), never JSON.
app.use(express.json({ limit: '25mb', type: req => req.path !== '/studio-api/attachments' && !req.path.startsWith('/studio-api/serve/') && req.is('application/json') }));
const route = handler => async (req, res) => {
  try { await handler(req, res); }
  catch (error) { if (!res.headersSent) res.status(error.status || 500).json({ error: error.message }); else res.end(); }
};

app.get('/studio-api/health', (_req, res) => res.json({ ok: true, homepage: HOMEPAGE, model: CHAT_MODEL, effort: CHAT_EFFORT, openai: Boolean(env.OPENAI_API_KEY),
  cold_local: COLD_LOCAL,
  pregraph: { provider: CONFIG.provider, stage1_model: CONFIG.stage1Model, repair_model: CONFIG.repairModel, stage1_effort: CONFIG.stage1Effort, repair_effort: CONFIG.repairEffort, ready: providerReady().ok }, chat: { tools: TOOLS.length, store: STORE } }));

const ownerNames = ['story', 'studio', 'runtime', 'media', 'spatial'];
const declaredOwnerUrls = ownerNames.map(owner => [owner, env['MORPHEUS_' + owner.toUpperCase() + '_DB_URL']])
  .filter(([, url]) => Boolean(url));
if (declaredOwnerUrls.length) await verifyInstalledRelease();
const v2Adapters = await loadSiblingAdapters();
function configuredDb(url) {
  if (!url) return null;
  if (!v2Adapters.pg) throw new Error('The installed PostgreSQL adapter is required');
  return v2Adapters.pg(url, { max: 3, connect_timeout: 5, idle_timeout: 15 });
}
for (const [owner, url] of declaredOwnerUrls) {
  const connection = configuredDb(url);
  try { await checkOwnerSchema(owner, connection); }
  finally { await connection.end(); }
}
const localPgSql = COLD_LOCAL ? await connectLocalPostgres(v2Adapters, env) : null;
const studioPgSql = configuredDb(env.MORPHEUS_STUDIO_DB_URL) ?? localPgSql;
const storyPgSql = configuredDb(env.MORPHEUS_STORY_DB_URL);
const spatialPgSql = configuredDb(env.MORPHEUS_SPATIAL_DB_URL);
const runtimePgSql = configuredDb(env.MORPHEUS_RUNTIME_DB_URL) ?? localPgSql;
const storyOwner = storyPgSql && v2Adapters.storyStore?.createStoryV2Store
  ? v2Adapters.storyStore.createStoryV2Store({ sql: storyPgSql,
    readAudioObservation: query => mediaHost.mediaAssets?.readAudioObservation(
      { projectId: query.projectId, ownerAuthId: query.ownerAuthId }, query) ?? null,
  })
  : null;
if (storyPgSql && !storyOwner) throw new Error('The installed Story Atom v2 owner is required');
const storyReadPort = storyOwner?.createStoryReadPort();
const sourceStorage = storyOwner && env.MORPHEUS_SOURCE_STORAGE_KEY
  ? v2Adapters.mediaV2?.createSupabaseStorageAssetStore({
    supabaseUrl: env.SUPABASE_URL, serviceKey: env.MORPHEUS_SOURCE_STORAGE_KEY,
  })
  : storyOwner && COLD_LOCAL ? v2Adapters.mediaV2.createAssetStore({
    backend:'local-parity-fs',rootDir:env.MORPHEUS_SOURCE_ASSET_DIR ?? path.join(path.dirname(COSTS),'source-assets'),
  }) : null;
const mediaPgSql = configuredDb(env.MORPHEUS_MEDIA_DB_URL);
const publicStoryPort = createInstalledStoryPort({
  mediaSql: mediaPgSql ?? (COLD_LOCAL ? localPgSql : null),
  adapters: v2Adapters, store: storyOwner, storage: sourceStorage, sql: runtimePgSql,
  withCredential: (...args) => v2Store.withResolvedSecret(...args),
});
const mediaHost = createMediaHost({ mediaApi: v2Adapters.mediaV2, runtimeApi: v2Adapters.runtime, runtimeSql: runtimePgSql, sql: mediaPgSql, env,
  dataDir: path.dirname(COSTS), resolveProjectAccess: storyReadPort?.resolveProjectAccess,
  withCredential: (...args) => v2Store.withResolvedSecret(...args),
});
const spatialHost = createSpatialOwnerHost({
  spatialNode: v2Adapters.spatialNode, sql: spatialPgSql,
  resolveProjectAccess: storyReadPort?.resolveProjectAccess,
  verifiedPrincipal: (userId) => userId ? toDeterministicUuid(userId) : currentVerifiedPrincipal(),
  callerImpl: env.MORPHEUS_SPATIAL_IMPLEMENTATION ?? 'candidate',
});
const workspaceViews = studioPgSql && storyOwner ? createWorkspaceViews(studioPgSql) : null;
// Project join (PLAN-022 owner scoping): Media route + fence with the owner's provider grants, and the Spatial fence. Existing
// projects join lazily on their first owner write; a new project joins when it is created.
const runtimePolicy = await import('@morpheus/runtime/policy').catch(() => null);
let v2StoreRef = null;
const projectJoin = createProjectJoin({
  policy: runtimePolicy, runtimeSql: runtimePgSql, mediaSql: mediaPgSql, spatialSql: spatialPgSql,
  mediaImplementation: env.MORPHEUS_MEDIA_IMPLEMENTATION ?? 'candidate',
  spatialImplementation: env.MORPHEUS_SPATIAL_IMPLEMENTATION ?? 'candidate',
  providerGrantsFor: async ({ userId }) => {
    if (!userId || !v2StoreRef) return [];
    const list = await v2StoreRef.listConnections(userId).catch(() => null);
    const rows = Array.isArray(list) ? list : list?.connections ?? [];
    return rows.some((c) => /^higgsfield/.test(c.provider) && c.connected) ? ['higgsfield'] : [];
  },
});
// Join only after Story confirms this person owns the project, so no route or fence is ever written for someone else's id.
const joined = (contextFn) => contextFn ? async (projectId, userId, opts = {}) => {
  if ((opts.access ?? 'write') !== 'read' && userId && storyReadPort?.resolveProjectAccess) {
    const ownerAuthId = toDeterministicUuid(userId);
    const granted = await storyReadPort.resolveProjectAccess({ projectId, verifiedAuthId: ownerAuthId });
    if (granted?.accessRole === 'owner' && granted.projectId === projectId) await projectJoin.join({ projectId, ownerAuthId, userId });
  }
  return contextFn(projectId, userId, opts);
} : contextFn;
const v2Store = createV2CompositionStore({
  workspaceViews,
  spatialOwner: spatialHost.spatialOwner, spatialContext: joined(spatialHost.spatialContext), projectJoin,
  publicStoryPort,
  dataDir: path.dirname(COSTS), pgSql: studioPgSql, env, localVault: COLD_LOCAL, storyOwner, sourceStorage,
  mediaAssets: mediaHost.mediaAssets, mediaContext: joined(mediaHost.mediaContext), mediaEffectGateway: mediaHost.runProviderEffect, mediaExecution: mediaHost.mediaExecution,
});
v2StoreRef = v2Store;
const v2CanonicalProjectId = async (person, id) => {
  if (storyReadPort) {
    const access = await storyReadPort.resolveProjectAccess({ projectId: id, verifiedAuthId: toDeterministicUuid(person.id) });
    if (access?.accessRole !== 'owner') throw fail(404, 'not_found');
    return access.projectId;
  }
  const project = await findProject(person, id, { fresh: true });
  return project.project_id;
};
const v2Router = createV2Router({
  v2Store,
  personFor,
  canonicalProjectId: v2CanonicalProjectId,
  assetSigningKey: env.DOWNLOAD_LINK_SECRET || undefined,
});
app.use('/studio-api/v2', v2Router);
app.use('/v2', v2Router);

if (COLD_LOCAL) {
  app.get('/studio-api/outputs/:project/workspaces', route(async (req, res) => {
    await personFor(req);
    const proj = await v2Store.loadProject(req.params.project);
    if (!proj) throw fail(404, 'not_found');
    res.json({ workspaces: (proj.outputs || []).map(({ id, name, output }) => ({ id, name, output })) });
  }));
}
// Local Studio provider proxy: bearer-authorized, cloud-held keys, stateless (studio/local-serve.mjs).
mountLocalServe(app, {
  verify: createBearerVerifier({
    internalUrl: (env.STORY_ATOM_INTERNAL_URL || '').replace(/\/+$/, ''), serviceToken: env.SERVICE_TOKEN || '',
    audience: new Set((env.LOCAL_SERVE_AUDIENCE || SERVICES.sa.replace(/\/+$/, '') + '/mcp').split(',').map(s => s.trim().replace(/\/+$/, '')).filter(Boolean)),
    connectionFor: studioDb ? supabaseConnectionFor(studioDb) : null,
  }),
  keys: { openai: env.OPENAI_API_KEY || '', replicate: env.REPLICATE_API_TOKEN || '', higgsfield: env.HIGGSFIELD_API_KEY || '' },
  env,
  log: entry => console.log(JSON.stringify(entry)),
});

// The services' own tools, as the person sees them.
app.get('/studio-api/tools', route(async (req, res) => {
  const person = await personFor(req);
  const out = {};
  const full = req.query.full === '1';
  for (const service of Object.keys(SERVICES)) {
    out[service] = (await mcp(person, service)).tools.map(t => full ? { name: t.name, description: t.description, inputSchema: t.inputSchema, annotations: t.annotations } : t.name);
  }
  res.json(out);
}));

// One read-only tool on one service, called as the person. Only the allowlist in studio/allow.mjs passes; approvals,
// presses and anything that writes or spends answer 404 here (spend approval has its own routes below).
app.post('/studio-api/call', route(async (req, res) => {
  const person = await personFor(req);
  const { service, name, args } = req.body || {};
  if (!SERVICES[service] || typeof name !== 'string') throw fail(400, 'invalid_request');
  if (!callAllowed(service, name)) throw fail(404, 'unknown_tool');
  const client = await mcp(person, service);
  if (!client.tools.some(t => t.name === name)) throw fail(404, 'unknown_tool');
  const started = Date.now();
  const result = await client.call(name, args && typeof args === 'object' ? args : {});
  await recordCost({ kind: 'tool', user: person.id, service, tool: name, ms: Date.now() - started });
  res.json(result);
}));

// The Graph Navigator's live feed: open_workspace issues a short-lived stream ticket; its snapshot and revision-checked
// patches are relayed to the page as they come. The page reconnects (and so renews the ticket) when it ends.
// One op-log line per failed stream, so the cause shows without the browser. A token never reaches the log.
function logStreamFailed(project, step, status, detail, token) {
  const text = String(detail ?? '').split(token || '\u0000').join('[redacted]').slice(0, 200);
  console.log(JSON.stringify({ event: 'stream_failed', project, step, status: status ?? null, detail: text }));
}
app.get('/studio-api/stream', route(async (req, res) => {
  const person = await personFor(req);
  const project = await v2CanonicalProjectId(person, String(req.query.project || ''));
  if (!/^project_[a-z0-9_]{1,160}$/.test(project)) throw fail(400, 'invalid_request');
  if (COLD_LOCAL || workspaceViews) {
    let revision = null;
    let reading = false;
    const send = async () => {
      if (reading || res.destroyed) return;
      reading = true;
      try {
        const proj = await v2Store.loadProject(project);
        if (!proj) throw fail(404, 'not_found');
        const graph = v2Store.buildGraphSnapshot(proj);
        const digest = createHash('sha256').update(JSON.stringify(graph)).digest('hex');
        if (revision !== digest) {
          if (!res.headersSent) res.set({ 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-store', Connection: 'keep-alive' });
          revision = digest;
          res.write('event: snapshot\ndata: '+JSON.stringify({revision:digest,graph})+'\n\n');
        }
      } finally { reading = false; }
    };
    await send();
    const poll = setInterval(() => { void send().catch(() => res.end()); }, 2500);
    const keepAlive = setInterval(() => { if (!res.writableEnded) res.write(': ping\n\n'); }, 15000);
    res.on('close', () => { clearInterval(poll); clearInterval(keepAlive); });
    return;
  }
  let opened;
  try { opened = await (await mcp(person, 'sdk')).call('open_workspace', { project_id: project }); }
  catch (error) { logStreamFailed(project, 'open_workspace', error.status, error.message); throw error; }
  const spec = opened?._meta?.stream;
  if (opened?.isError || !spec?.url || !spec.token) { logStreamFailed(project, 'open_workspace', null, resultText(opened) || 'no stream ticket'); throw fail(502, 'stream_unavailable'); }
  const upstream = await fetch(spec.url, { headers: { Authorization: 'Bearer ' + spec.token }, cache: 'no-store' });
  if (!upstream.ok || !upstream.body) {
    logStreamFailed(project, 'upstream', upstream.status, (await upstream.text().catch(() => '')) || upstream.statusText, spec.token);
    throw fail(502, 'stream_failed');
  }
  res.set({ 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-store', Connection: 'keep-alive' });
  res.flushHeaders();
  const reader = upstream.body.getReader();
  req.on('close', () => { void reader.cancel().catch(() => undefined); });
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    res.write(Buffer.from(value));
  }
  res.end();
}));

// The Story Atom Graph Navigator module and stylesheet (src/studio/navigator.ts imports them): Story Atom's /sdk/navigator/ files,
// passed through from this origin (the page's CSP takes scripts from 'self' only), so the page shows exactly the navigator Story
// Atom ships. Public: the files hold no account data. Story Atom's ETag passes both ways, so an unchanged build is not re-sent.
const NAVIGATOR_FILES = new Set(['graph-navigator.js', 'graph-navigator.css']);
app.get('/studio-api/navigator/:file', route(async (req, res) => {
  const file = req.params.file;
  if (!NAVIGATOR_FILES.has(file)) throw fail(404, 'not_found');
  if (v2Adapters.navDistDir) {
    const localFile = path.join(v2Adapters.navDistDir, file);
    if (fs.existsSync(localFile)) {
      res.set({ 'Cache-Control': 'no-cache' });
      res.type(file.endsWith('.js') ? 'application/javascript; charset=utf-8' : 'text/css; charset=utf-8');
      return void res.send(await readFile(localFile));
    }
  }
  const seen = req.get('if-none-match');
  const upstream = await fetch(SERVICES.sa.replace(/\/+$/, '') + '/sdk/navigator/' + file, { headers: seen ? { 'If-None-Match': seen } : {}, signal: AbortSignal.timeout(15000) });
  const etag = upstream.headers.get('etag');
  res.set({ 'Cache-Control': 'no-cache', ...(etag ? { ETag: etag } : {}) });
  if (upstream.status === 304) return void res.status(304).end();
  if (!upstream.ok) {
    console.log(JSON.stringify({ event: 'navigator_failed', file, status: upstream.status }));
    throw fail(502, 'navigator_unavailable');
  }
  res.type(upstream.headers.get('content-type') || 'application/octet-stream').send(Buffer.from(await upstream.arrayBuffer()));
}));

// The verbatim source lines for some time points (the graph details panel's evidence). Read-only.
app.get('/studio-api/source', route(async (req, res) => {
  const person = await personFor(req);
  const project_id = await v2CanonicalProjectId(person, String(req.query.project || ''));
  if (!/^project_[a-z0-9_]{1,160}$/.test(project_id)) throw fail(400, 'invalid_request');
  const ids = [...new Set(String(req.query.tps || '').split(',').filter(Boolean))];
  if (!ids.length || ids.length > 120 || !ids.every(id => /^[a-z0-9_]{1,200}$/i.test(id))) throw fail(400, 'invalid_request');
  if (COLD_LOCAL) {
    const proj = await v2Store.loadProject(project_id);
    const tps = proj?.story?.timePoints ?? [];
    const slices = ids.map((id) => {
      const tp = tps.find((t) => t.tp_id === id);
      return tp ? { id, order: tp.ordinal ?? 0, text: tp.action_summary || tp.label || '' } : null;
    }).filter(Boolean);
    return void res.json({ slices });
  }
  const result = await (await mcp(person, 'sa')).call('story_atom_source', { project_id, time_points: ids });
  if (result?.isError) throw fail(502, 'source_unavailable');
  let body = result?.structuredContent;
  if (!body) { try { body = JSON.parse(resultText(result)); } catch { body = null; } }
  const slices = (Array.isArray(body?.source) ? body.source : []).map(s => ({ id: String(s.time_point ?? ''), order: Number(s.order) || 0, text: String(s.text ?? '') })).filter(s => s.id);
  res.json({ slices });
}));

// The fast pregraph, in the background: a new project from text, its pregraph filled by the configured provider (studio/pregraph.mjs).
// Validation sources live in STUDIO_SAMPLES_DIR (local runs only); every run starts a fresh, separately named project.
const SAMPLES = env.STUDIO_SAMPLES_DIR ? path.resolve(env.STUDIO_SAMPLES_DIR) : null;
const pregraphs = new Map();
// Runs spend the operator's provider budget: only allowlisted people (STUDIO_PREGRAPH_USERS, emails), one active run
// each, sources up to STUDIO_PREGRAPH_MAX_WORDS; any run can be cancelled; finished runs are dropped after an hour.
const DEFAULT_PREGRAPH_USERS = [
  'nikoles@houseepoch.com',
  'nikoles@housepoch.com',
  'thrivingnik@gmail.com',
  'earljarred@gmail.com',
  'ashleyrico333@gmail.com',
  'tester@houseepoch.com',
  'mw-studio-dev-test@example.com',
];
const PREGRAPH_USERS = new Set([
  ...DEFAULT_PREGRAPH_USERS,
  ...String(env.STUDIO_PREGRAPH_USERS || '').split(',').map(e => e.trim().toLowerCase()).filter(Boolean),
]);
if (DEV_NO_AUTH) PREGRAPH_USERS.add(DEV_PERSON.email);
const PREGRAPH_MAX_WORDS = Number(env.STUDIO_PREGRAPH_MAX_WORDS) || 60000;
// Cost follows tokens, so characters are capped too (a word count alone can be dodged with few spaces).
const PREGRAPH_MAX_CHARS = Number(env.STUDIO_PREGRAPH_MAX_CHARS) || 600000;
// People with a run starting or running: reserved before any await, so two quick requests can't both start one.
const pregraphActive = new Set();
const samplesActive = new Set();
// Run journal (studio/run-journal.mjs): a run is saved on create and on every status change, and on events at most once a
// second per run. On start, the journals load back: a run that was running is 'interrupted' and can resume under its id.
const journal = studioDb ? createSupabaseRunJournal({ client: studioDb }) : createRunJournal({ dir: path.join(path.dirname(COSTS), 'pregraph-runs') });
const persistRun = state => journal.save(state).catch(error => logLine({ kind: 'pregraph_journal_failed', run: state.id, error: safeText(error.message) }));
const eventSaves = new Map();
function persistEventsSoon(state) {
  if (!eventSaves.has(state.id)) eventSaves.set(state.id, throttle(() => persistRun(state), 1000));
  eventSaves.get(state.id)();
}
// Every route that reads a run by id goes through this: memory first, then the journal (a run swept from memory one hour after it finished).
const runOf = id => findRun(pregraphs, journal, id);
const restored = await Promise.resolve().then(() => journal.load()).catch(error => { logLine({ kind: 'pregraph_journal_load_failed', error: safeText(error.message) }); return []; });
for (const state of restored) { pregraphs.set(state.id, state); persistRun(state); }
setInterval(() => {
  for (const [id, st] of pregraphs) {
    // An unapproved run lapses after 30 minutes and frees the person's slot.
    if (st.status === 'awaiting_approval' && Date.now() - Date.parse(st.requested) > 1800000) { st.status = 'expired'; st.finished = new Date().toISOString(); delete st.launch; pregraphActive.delete(st.user); persistRun(st); }
    if (st.finished && Date.now() - Date.parse(st.finished) > 3600000) { pregraphs.delete(id); eventSaves.delete(id); }
  }
  skillOps.sweep();
}, 60000).unref();
app.get('/studio-api/samples', route(async (req, res) => {
  await personFor(req);
  if (!SAMPLES) return res.json({ samples: [] });
  res.json({ samples: (await readdir(SAMPLES)).filter(f => /^[a-z0-9-]+\.txt$/.test(f)).map(f => f.slice(0, -4)) });
}));
/**
 * Starts a pregraph in the background and answers at once: a new project from a name and source text (or a local
 * sample), or an existing project by id (its pregraph continues from Story Atom's current job). Shared by the endpoint
 * and the Morpheus agent's studio_build_graph tool, with the same allowlist and limits.
 */
async function startPregraph(person, { name, text, sample, project_id, stage1_only, retry_task_key }, { approved = true } = {}) {
  // Given with project_id, text builds into that (empty) project; without it, a new project is started from name and text.
  // Checked before anything is created (a new project is started in Story Atom below).
  const ready = providerReady();
  if (!ready.ok) throw fail(503, (ready.missing_key_name || 'provider key') + ' is not set.');
  if (!PREGRAPH_USERS.has(String(person.email || '').toLowerCase())) throw fail(403, 'pregraph_not_allowed');
  if (retry_task_key !== undefined && (!project_id || !/^[0-9a-f]{64}$/.test(retry_task_key) || text !== undefined || name !== undefined || sample !== undefined)) throw fail(400, 'invalid_retry_task');
  if (pregraphActive.has(person.id) || skillOps.addSourceBusy(person.id)) throw fail(409, 'pregraph_already_running');
  pregraphActive.add(person.id);
  // The step a failure is logged under (see the catch below); project is set once Story Atom has one.
  // Staging-first (audit #5): a source build ingests and builds in a staging project; state.project stays the
  // canonical address of the run and state.build_project is where Story Atom actually builds.
  let step = 'overview', project = null, buildProject = null, stagingProject = null;
  try {
    let words = null, source = null;
    if (project_id !== undefined) {
      if (typeof project_id !== 'string' || !/^project_[a-z0-9_]{1,160}$/.test(project_id)) throw fail(400, 'invalid_project');
      // An existing project is held to the same cap, counted from Story Atom's overview (about 25 words per time point).
      const overview = (await (await mcp(person, 'sa')).call('story_atom_projects', { action: 'open', project_id }))?.structuredContent ?? {};
      if (!overview.project_id) throw fail(404, 'not_found');
      // Try again on a project whose story never got in (no time points): the script it was started with goes in again.
      if (text === undefined && retry_task_key === undefined && Number(overview.time_points) === 0) {
        const held = await store.getSource(person.id, project_id).catch(() => null);
        if (typeof held?.text === 'string' && held.text.trim()) { text = held.text; name ??= held.name ?? undefined; }
      }
      if (text === undefined) {
        const heldSource = !(Number(overview.words) > 0) ? await store.getSource(person.id, project_id).catch(() => null) : null;
        const heldWords = typeof heldSource?.text === 'string' && heldSource.text.trim() ? heldSource.text.trim().split(/\s+/).length : 0;
        words = Number(overview.words) > 0 ? Number(overview.words) : heldWords > 0 ? heldWords : (Number(overview.time_points) || 0) * 25;
        if (words > PREGRAPH_MAX_WORDS) throw fail(413, 'source_too_long');
        project = project_id;
        buildProject = project_id;
      } else {
        // A script builds into a project with no story yet; a project with time points takes new pages by add_source.
        if ((Number(overview.time_points) || 0) > 0) throw fail(409, 'project_has_story');
        if (name !== undefined && (typeof name !== 'string' || name.length > 160)) throw fail(400, 'invalid_name');
        source = typeof text === 'string' ? text : '';
        step = 'validate';
        words = checkSource(source);
        const title = (typeof name === 'string' && name.trim()) || overview.name || 'Untitled project';
        for (const st of pregraphs.values()) {
          if (st.user === person.id && st.project === project_id && st.status === 'awaiting_review') throw fail(409, 'staging_awaiting_review');
        }
        step = 'story_atom_pregraph_stage';
        const staged = await (await mcp(person, 'sa')).call('story_atom_pregraph_stage', { canonical_project_id: project_id });
        stagingProject = staged?.structuredContent?.staging_project_id;
        if (!stagingProject || staged?.structuredContent?.canonical_project_id !== project_id) throw fail(502, 'story_atom_pregraph_stage: ' + resultText(staged).slice(0, 300));
        step = 'story_atom_start';
        const started = await (await mcp(person, 'sa')).call('story_atom_start', { text: source, name: title, project_id: stagingProject });
        if (started?.structuredContent?.project_id !== stagingProject) throw fail(502, 'story_atom_start: ' + resultText(started).slice(0, 300));
        project = project_id;
        buildProject = stagingProject;
        await store.putSource(person.id, project, { name: title, text: source }).catch(() => {});
      }
    } else {
      if (typeof name !== 'string' || !name.trim() || name.length > 160) throw fail(400, 'invalid_name');
      source = typeof text === 'string' ? text : '';
      if (!source && typeof sample === 'string' && SAMPLES && /^[a-z0-9-]+$/.test(sample)) source = await readFile(path.join(SAMPLES, sample + '.txt'), 'utf8');
      step = 'validate';
      words = checkSource(source);
      if (!stagedSourceBuild({ text: source, sample, retry_task_key })) throw fail(400, 'text_required');
      step = 'story_atom_pregraph_stage';
      const staged = await (await mcp(person, 'sa')).call('story_atom_pregraph_stage', { name: name.trim() });
      project = staged?.structuredContent?.canonical_project_id;
      stagingProject = staged?.structuredContent?.staging_project_id;
      if (!project || !stagingProject) throw fail(502, 'story_atom_pregraph_stage: ' + resultText(staged).slice(0, 300));
      step = 'story_atom_start';
      const started = await (await mcp(person, 'sa')).call('story_atom_start', { text: source, name: name.trim(), project_id: stagingProject });
      if (started?.structuredContent?.project_id !== stagingProject) throw fail(502, 'story_atom_start: ' + resultText(started).slice(0, 300));
      buildProject = stagingProject;
      await store.putSource(person.id, project, { name: name.trim(), text: source }).catch(() => {});
    }
    const id = 'pg_' + randomUUID();
    // source: the original text for a new project (held for the run, never shown), null for an existing one.
    const state = { id, user: person.id, project, ...(stagingProject ? { staging_project: stagingProject, build_project: buildProject } : {}), source, source_hash: sourceHashOf(source), stage1_only: Boolean(stage1_only),
      ...(retry_task_key ? { retry_task_key } : {}), name: name?.trim() ?? null, sample: sample ?? null, words, status: approved ? 'running' : 'awaiting_approval', requested: new Date().toISOString(), started: null, events: [], seen: {}, eventCount: 0, result: null, stage1: null };
    pregraphs.set(id, state);
    // A held run (approved: false, a Studio notice turn) starts only from the person's Approve press.
    state.launch = () => launchPregraph(person, state);
    persistRun(state);
    if (approved) state.launch();
    return { id, project, ...(stagingProject ? { staging_project_id: stagingProject } : {}), status: state.status };
  } catch (error) {
    pregraphActive.delete(person.id);
    logLine({ kind: 'pregraph_start_failed', step, status: error.status, error: safeText(error.message), body: errorBody(error), project: project ?? project_id ?? null, user: person.id });
    throw error;
  }
}
/** The same limits for every script a run takes (new project or an empty one); returns its word count. */
function checkSource(source) {
  if (!source.trim()) throw fail(400, 'text_required');
  const words = source.split(/\s+/).filter(Boolean).length;
  if (source.length > PREGRAPH_MAX_CHARS || words > PREGRAPH_MAX_WORDS) throw fail(413, 'source_too_long');
  return words;
}
const SESSION_WAIT_MS = Number(env.STUDIO_SESSION_WAIT_MS) || 21600000;
const isAuthError = e => e?.status === 401 || e?.message === 'session_expired';
const abortableSleep = (ms, signal) => new Promise(resolve => { const t = setTimeout(resolve, ms); signal?.addEventListener('abort', () => { clearTimeout(t); resolve(); }, { once: true }); });
/**
 * Runs one call; on an auth failure waits (one report event, retry every retryMs) for a fresher session instead of failing,
 * until waitMs passes, then throws 'session_expired'. Keeps pregraph.mjs free of auth knowledge.
 */
async function callWithSession(fn, { report, signal, waitMs = SESSION_WAIT_MS, retryMs = 15000, sleep = abortableSleep, now = Date.now }) {
  let since = null;
  for (;;) {
    try { return await fn(); }
    catch (error) {
      if (!isAuthError(error) || signal?.aborted) throw error;
      if (since === null) { since = now(); report({ type: 'waiting_for_session' }); }
      if (now() - since >= waitMs) throw new Error('session_expired');
      await sleep(retryMs, signal);
      if (signal?.aborted) throw error;
    }
  }
}
/** Starts an approved run: the pregraph in the background, its progress and outcome kept on its state. */
/**
 * Starts graph enrichment once the build is done (Story Atom's own tool does the work; studio/skills/graph-enrichment). Fire and
 * forget: it never throws into the build path or the chat, and a failure is logged. Unlike Graph Note it also runs on the cloud
 * build (state.remote). The per-project gate in skill-ops makes a repeated call return the live run.
 */
function autostartEnrichment(person, state) {
  try {
    if (!shouldAutostartEnrichment({ status: state.status, env })) return;
    skillOps.enrichment(person, state.project).start().catch(e => logLine({ kind: 'enrichment_autostart_failed', project: state.project, status: e?.status, error: safeText(e?.message) }));
  } catch (e) {
    logLine({ kind: 'enrichment_autostart_failed', project: state?.project, status: e?.status, error: safeText(e?.message) });
  }
}
/** A background step's chat notice (the late-tool-result path): the person's first conversation gets one notice turn. */
function noticeChat(person, project, result) {
  conversations.resolve(person, project, undefined)
    .then(conversation => runtimeFor(person, project, conversation).lateToolNotices.enqueue(person, project, result))
    .catch(e => logLine({ kind: 'enrichment_notice_failed', project, error: safeText(e?.message) }));
}
function launchPregraph(person, state) {
  Object.assign(state, startedFields()); delete state.launch;
  persistRun(state);
  const stop = new AbortController();
  state.stop = stop;
  const live = livePerson(person);
  const record = entry => recordCost({ user: person.id, ...entry });
  // Stage 1 is over once it finished or was skipped (a resumed run), and Stage 2 starts only after it.
  const report = e => {
    // A Story Atom build reports its stage on build_job (stage1 -> binding_1 -> binding_2 -> complete): leaving stage1 is the same.
    if (e?.type === 'stage1_skipped' || e?.type === 'stage1_done' || e?.type === 'stage2_mode' || (e?.type === 'build_job' && e.stage && e.stage !== 'stage1')) {
      state.stage1_done = true;
      invalidateStoryCache(state.project);
    }
    recordEvent(state, e);
    persistEventsSoon(state);
  };
  const client = { call: (n, a) => callWithSession(() => mcp(live, 'sa').then(c => c.call(n, a)), { report, signal: stop.signal }) };
  // Cloud graph generation must go through Story Atom's durable task ledger. Never fall back to
  // the legacy Studio engine, which cannot share the owner-scoped attempt budget or task cache.
  const build = async () => {
    state.remote = await mcp(live, 'sa').then(c => offersBuild(c.tools)).catch(() => false);
    if (state.remote) return runStoryAtomBuild({ call: (n, a) => client.call(n, a).then(unwrap), project: state.build_project ?? state.project,
      retryTaskKey: state.retry_task_key ?? null, signal: stop.signal, report });
    const stage = 'story_atom_build_unavailable';
    report({ type: 'blocked', stage, reason: 'Story Atom does not expose the durable graph-build tool.' });
    return { result: { done: false, blocked: true, stage, graph_status: 'unavailable' } };
  };
  build()
    .then(({ result: r }) => {
      state.result = r; state.stage1 = r.stage1 ?? null;
      // A staged build that saved is a draft for review, not the story yet: it waits for promotion, and
      // enrichment (which reads the canonical project) does not start until the whole graph is promoted.
      const stagedDone = Boolean(state.staging_project) && r.graph_status === 'satisfied' && !r.blocked;
      state.status = stagedDone ? 'awaiting_review' : statusOf(r);
      state.finished = stagedDone ? null : new Date().toISOString();
      invalidateStoryCache(state.project);
      if (state.build_project) invalidateStoryCache(state.build_project);
      persistRun(state);
      // The minimum viable graph is built (Binding reported 'mvg'): the Graph Note loop grows the rest, level by level.
      if (state.mvg && !state.remote && env.GRAPH_NOTE_AUTOSTART !== '0') {
        skillOps.graphNoteLoop(person, state.project).then(l => l.start()).catch(e => report({ type: 'graph_note_autostart_failed', error: String(e?.message ?? e).slice(0, 300) }));
      }
      if (!stagedDone) autostartEnrichment(person, state);
    })
    .catch(e => { state.status = 'failed'; state.result = { error: e.message }; state.finished = new Date().toISOString(); persistRun(state); })
    .finally(() => { delete state.source; pregraphActive.delete(person.id); });
}
/**
 * Holds a run for the person's Approve press (the chat's offer to resume): nothing launches here, the approve route runs `launch`.
 * The press is the only start, so the hold is stamped as a new request (the 30-minute lapse counts from the offer).
 */
function holdForApproval(state, launch) {
  Object.assign(state, { status: 'awaiting_approval', finished: null, requested: new Date().toISOString(), awaiting_resume: true });
  state.launch = () => { delete state.awaiting_resume; launch(); };
  persistRun(state);
}
/**
 * Resumes a run that did not finish, under the same id: the same state and checkpoint, no new project (the run's project
 * exists). The person's one active run is checked as for a new run; the status must be resumable (studio/run-journal.mjs).
 * approved: false (the chat) holds the run for the card's press instead of launching it at once.
 */
async function resumePregraph(person, id, { approved = true } = {}) {
  try {
    if (!PREGRAPH_USERS.has(String(person.email || '').toLowerCase())) throw fail(403, 'pregraph_not_allowed');
    const state = await runOf(id);
    if (!state || state.user !== person.id) throw fail(404, 'not_found');
    if (state.status === 'graph_missing' || state.status === 'graph_recovering') {
      if (state.status === 'graph_missing') await startGraphRecovery(person, state);
      else await pollGraphRecovery(person, state);
      return runView(state);
    }
    const ready = providerReady();
    if (!ready.ok) throw fail(503, (ready.missing_key_name || 'provider key') + ' is not set.');
    const blocked = canResume(state, person, pregraphActive.has(person.id) || skillOps.addSourceBusy(person.id));
    if (blocked === 'not_found') throw fail(404, 'not_found');
    if (blocked) throw fail(409, blocked);
    pregraphActive.add(person.id);
    const from_status = state.status;
    const steps_done = Object.keys(state.checkpoint ?? {});
    const launch = () => {
      state.resumed_at = [...(state.resumed_at ?? []), new Date().toISOString()];
      recordEvent(state, { type: 'resumed', from_status, steps_done });
      launchPregraph(person, state);
    };
    if (approved) launch(); else holdForApproval(state, launch);
    logLine({ kind: 'pregraph_resume', by: 'run', project: state.project, user: person.id, run_id: id, from_status, steps_done, approved });
    return { id: state.id, project: state.project, status: state.status };
  } catch (error) {
    logLine({ kind: 'pregraph_resume_failed', by: 'run', status: error.status, error: safeText(error.message), body: errorBody(error), run_id: id, user: person.id });
    throw error;
  }
}

function savedGraph(readback) {
  const counts = readback?.counts ?? {};
  return readback?.status === 'saved' && Number(counts.nodes) > 0 && Number(counts.edges) > 0
    && Number(counts.sources) > 0 && Number(counts.time_points) > 0;
}

async function completedGraph(client, project) {
  const [readbackResult, nextResult] = await Promise.all([
    client.call('story_atom_graph_readback', { project_id: project }),
    client.call('story_atom_next', { project_id: project }),
  ]);
  const readback = readbackResult?.structuredContent ?? {};
  const next = nextResult?.structuredContent ?? {};
  return savedGraph(readback) && (next.done === true || next.graph_done === true) ? readback : null;
}

async function finishGraphRecovery(person, state, readback) {
  state.status = 'done';
  state.finished = new Date().toISOString();
  state.recovery_status = 'done';
  state.result = { ...(state.result ?? {}), done: true, workflow_done: true, graph_status: 'satisfied',
    graph_readback: readback, recovery: { status: 'recovered', run_id: state.recovery_run_id } };
  recordEvent(state, { type: 'mvg' });
  await persistRun(state);
  autostartEnrichment(person, state);
}

async function failGraphRecovery(state, status, reason) {
  state.status = 'graph_missing';
  state.recovery_status = 'failed';
  state.result = { ...(state.result ?? {}), graph_status: status,
    recovery: { status: 'failed', run_id: state.recovery_run_id ?? null, reason } };
  await persistRun(state);
}

async function pollGraphRecovery(person, state) {
  if (state.recovery_status !== 'running' || !state.recovery_run_id) return;
  const client = await mcp(person, 'sa');
  const run = client.call('story_atom_run', { run: state.recovery_run_id }).then(x => x?.structuredContent ?? {});
  const current = await run;
  if (!current.done && current.status !== 'failed') return;
  if (current.status === 'done' && current.graph_status === 'satisfied') {
    const readback = await completedGraph(client, state.project);
    if (readback) return finishGraphRecovery(person, state, readback);
  }
  await failGraphRecovery(state, current.graph_status ?? 'recovery_failed', current.error ?? 'saved graph readback was not confirmed');
}

async function startGraphRecovery(person, state) {
  if (state.recovery_status === 'failed') throw fail(409, 'graph_recovery_not_available');
  if (state.recovery_status === 'running') return pollGraphRecovery(person, state);
  const client = await mcp(person, 'sa');
  const readback = (await client.call('story_atom_graph_readback', { project_id: state.project }))?.structuredContent ?? {};
  if (savedGraph(readback)) {
    const verified = await completedGraph(client, state.project);
    if (verified) return finishGraphRecovery(person, state, verified);
  }
  if (readback.status !== 'empty') throw fail(409, 'graph_recovery_readback_unavailable');
  const source = await store.getSource(person.id, state.project);
  if (!source || typeof source.text !== 'string' || !source.text.trim()) throw fail(409, 'graph_recovery_source_unavailable');
  checkSource(source.text);
  const started = (await client.call('story_atom_pregraph_recover', {
    project_id: state.project, source_run_id: state.id, source_text: source.text,
    ...(typeof source.name === 'string' && source.name ? { source_name: source.name } : {}),
  }))?.structuredContent ?? {};
  if (started.recovered === true && savedGraph(started.graph_readback)) return finishGraphRecovery(person, state, started.graph_readback);
  if (typeof started.run !== 'string') throw fail(409, 'graph_recovery_not_available');
  state.recovery_run_id = started.run;
  state.recovery_status = 'running';
  state.status = 'graph_recovering';
  state.recovery_started = new Date().toISOString();
  recordEvent(state, { type: 'graph_recovery_started', recovery_run_id: started.run });
  await persistRun(state);
}
/**
 * A run as its owner sees it (runView in studio/pregraph-resume.mjs): status, counts, the latest events, and every ticker key
 * the run has produced (`seen`, not capped). A run with no process behind it reads as interrupted, never running.
 */
async function pregraphView(person, id) {
  const state = await runOf(id);
  if (!state || state.user !== person.id) throw fail(404, 'not_found');
  if (state.status === 'graph_recovering') await pollGraphRecovery(person, state);
  // Only an unconfirmed readback (lag) may be confirmed from the project's story. graph_missing means the readback was empty;
  // facts from an earlier build must not turn it into done (run pg_5cf584cf, 2026-10-29).
  if (state.status === 'graph_unverified') {
    const cached = projectStoryCache.get(`${person.id}:${state.project}`)?.data
      ?? await getProjectStoryContext(person, state.project).catch(() => null);
    if (cached && (cached.characters?.length > 0 || cached.locations?.length > 0 || Number(cached.timePoints) > 0)) {
      state.status = 'done';
      recordEvent(state, { type: 'mvg' });
      persistRun(state);
      autostartEnrichment(person, state);
    }
  }
  const enrichment = skillOps.enrichmentSnapshot(person, state.project);
  return enrichment ? { ...runView(state), enrichment } : runView(state);
}
/**
 * Promotes a staged run's reviewed draft into its canonical project (audit #5): the whole staging graph, or only
 * the named nodes with their closure when nodes are given. Story Atom owns the copy; this only routes the call for
 * a run this person owns and keeps the run's state truthful: a partial promote leaves the run awaiting review, a
 * whole promote finishes it and starts enrichment on the canonical graph.
 */
async function promotePregraphRun(person, id, nodes = null) {
  const state = await runOf(id);
  if (!state || state.user !== person.id) throw fail(404, 'not_found');
  if (!state.staging_project) throw fail(400, 'not_a_staged_build');
  if (state.status !== 'awaiting_review') throw fail(409, 'not_awaiting_review');
  const called = await (await mcp(person, 'sa')).call('story_atom_pregraph_promote', { project_id: state.staging_project, ...(nodes ? { nodes } : {}) });
  const promotion = called?.structuredContent;
  if (!promotion?.canonical_project_id) throw fail(502, 'story_atom_pregraph_promote: ' + resultText(called).slice(0, 300));
  state.promoted_nodes = [...new Set([...(state.promoted_nodes ?? []), ...(promotion.promoted_nodes ?? [])])];
  state.result = { ...(state.result ?? {}), last_promotion: promotion };
  if (!promotion.partial) {
    state.status = 'done';
    state.finished = new Date().toISOString();
  }
  persistRun(state);
  invalidateStoryCache(state.project);
  if (!promotion.partial) autostartEnrichment(person, state);
  return { ...runView(state), promotion };
}
app.post('/studio-api/pregraph', route(async (req, res) => {
  const person = await personFor(req);
  res.json(await startPregraph(person, req.body || {}));
}));
// Stage 1 measurement, written nowhere: 25-token windows extracted in parallel on text alone (a source or a STUDIO_SAMPLES_DIR name, 2,000 words at most).
app.post('/studio-api/pregraph/sample', route(async (req, res) => {
  const person = await personFor(req);
  // Measurements spend provider budget too: the same allowlist as runs, one at a time per person.
  const ready = providerReady();
  if (!ready.ok) throw fail(503, (ready.missing_key_name || 'provider key') + ' is not set.');
  if (!PREGRAPH_USERS.has(String(person.email || '').toLowerCase())) throw fail(403, 'pregraph_not_allowed');
  if (samplesActive.has(person.id)) throw fail(409, 'sample_already_running');
  const { text, sample } = req.body || {};
  samplesActive.add(person.id);
  try {
    let source = typeof text === 'string' ? text : '';
    if (!source && typeof sample === 'string' && SAMPLES && /^[a-z0-9-]+$/.test(sample)) source = await readFile(path.join(SAMPLES, sample + '.txt'), 'utf8');
    if (!source.trim()) throw fail(400, 'text_required');
    if (source.length > 20000 || source.split(/\s+/).filter(Boolean).length > 2000) throw fail(413, 'source_too_long');
    const stop = new AbortController();
    res.on('close', () => { if (!res.writableEnded) stop.abort(); });
    res.json(await stage1Windows({ text: source, report: () => undefined, record: entry => recordCost({ user: person.id, ...entry }), signal: stop.signal }));
  } finally { samplesActive.delete(person.id); }
}));
app.get('/studio-api/pregraph/:id', route(async (req, res) => {
  res.json(await pregraphView(await personFor(req), req.params.id));
}));
// Try again on a failed or interrupted build, and build_graph on an unfinished project: the same project's pregraph continues from
// Story Atom's current job, with no new project and no add-scene offer. Answers 409 with the live run's id when this project already has one.
// approved: false (the chat) holds the new run for the card's Continue building press; Try again (the default) launches it.
async function resumeRun(person, project, { approved = true } = {}) {
  // reserved: this call holds the person's slot (released on a failure here; a launched run releases it when it ends).
  let reserved = false;
  try {
    const ready = providerReady();
    if (!ready.ok) throw fail(503, (ready.missing_key_name || 'provider key') + ' is not set.');
    if (!PREGRAPH_USERS.has(String(person.email || '').toLowerCase())) throw fail(403, 'pregraph_not_allowed');
    if (typeof project !== 'string' || !/^project_[a-z0-9_]{1,160}$/.test(project)) throw fail(400, 'invalid_project');
    // A held run restored from the journal (no launch function) cannot be approved, so it does not count as the person's build.
    const active = activeBuildOf(pregraphs, person.id);
    const blocked = resumeBlock({ busy: pregraphActive.has(person.id) || skillOps.addSourceBusy(person.id), active: active && holdsBuild(pregraphs.get(active.run_id)) ? active : null, project });
    if (blocked) {
      logLine({ kind: 'pregraph_resume_failed', by: 'project', error: blocked.error, run_id: blocked.id ?? null, project, user: person.id });
      return { blocked };
    }
    // Reserved before any await, as startPregraph does: two quick Try agains cannot both start a run.
    pregraphActive.add(person.id); reserved = true;
    const overview = (await (await mcp(person, 'sa')).call('story_atom_projects', { action: 'open', project_id: project }))?.structuredContent ?? {};
    if (!overview.project_id) throw fail(404, 'not_found');
    const heldSource = !(Number(overview.words) > 0) ? await store.getSource(person.id, project).catch(() => null) : null;
    const heldWords = typeof heldSource?.text === 'string' && heldSource.text.trim() ? heldSource.text.trim().split(/\s+/).length : undefined;
    const actualWords = Number(overview.words) > 0 ? Number(overview.words) : heldWords;
    const decision = resumeDecision({ timePoints: overview.time_points, words: actualWords, maxWords: PREGRAPH_MAX_WORDS });
    if (decision.error) throw fail(decision.error === 'source_too_long' ? 413 : 409, decision.error);
    const id = 'pg_' + randomUUID();
    const state = resumeState({ id, user: person.id, project, name: overview.name, timePoints: overview.time_points, words: actualWords, approved });
    pregraphs.set(id, state);
    logLine({ kind: 'pregraph_resume', by: 'project', project, user: person.id, run_id: id, seeded: Object.keys(state.seen) });
    const launch = () => launchPregraph(person, state);
    if (approved) launch(); else holdForApproval(state, launch);
    return { run: { id, project, status: state.status } };
  } catch (error) {
    if (reserved) pregraphActive.delete(person.id);
    logLine({ kind: 'pregraph_resume_failed', by: 'project', status: error.status, error: safeText(error.message), body: errorBody(error), project, user: person.id });
    throw error;
  }
}
app.post('/studio-api/pregraph/resume', route(async (req, res) => {
  const r = await resumeRun(await personFor(req), req.body?.project);
  if (r.blocked) return res.status(409).json(r.blocked);
  res.json(r.run);
}));
/**
 * Launches a build held as awaiting_approval: the card's optional press (POST .../approve) and the person's yes in words (the chat's
 * build_graph on their own turn, ctx.approvePregraph) both land here. Resolves { id, project, status }.
 */
async function approveHeldPregraph(person, id) {
  const state = await runOf(id);
  if (!state || state.user !== person.id) throw fail(404, 'not_found');
  // A waiting run restored after a restart lost its launch (never stored): the person's press re-arms it. The build reads the story
  // from Story Atom (story_atom_start took the text when the card was made), so no source text is needed here (EJ loop: a restart
  // left the Approve card on the page with nothing behind it).
  if (state.status === 'awaiting_approval' && typeof state.launch !== 'function' && state.project) {
    // The same gates a resume passes: allowlisted person, provider key ready, not lapsed (30 min, as the sweep), one build at a time.
    if (!PREGRAPH_USERS.has(String(person.email || '').toLowerCase())) throw fail(403, 'pregraph_not_allowed');
    const ready = providerReady();
    if (!ready.ok) throw fail(503, (ready.missing_key_name || 'provider key') + ' is not set.');
    if (Date.now() - Date.parse(state.requested) > 1800000) throw fail(409, 'not_awaiting_approval');
    if (pregraphActive.has(person.id) || skillOps.addSourceBusy(person.id) || activeBuildOf(pregraphs, person.id)) throw fail(409, 'already_building');
    pregraphActive.add(person.id);
    state.launch = () => launchPregraph(person, state);
  }
  const decision = approveRun(state);
  if (decision.error) throw fail(409, decision.error);
  return { id: state.id, project: state.project, status: state.status };
}
app.post('/studio-api/pregraph/:id/approve', route(async (req, res) => {
  res.json(await approveHeldPregraph(await personFor(req), req.params.id));
}));
app.post('/studio-api/pregraph/:id/resume', route(async (req, res) => {
  res.json(await resumePregraph(await personFor(req), req.params.id));
}));
// The optional UI press for a reviewed draft: the same promotion the chat performs conversationally.
app.post('/studio-api/pregraph/:id/promote', route(async (req, res) => {
  res.json(await promotePregraphRun(await personFor(req), req.params.id, req.body?.nodes ?? null));
}));
app.delete('/studio-api/pregraph/:id', route(async (req, res) => {
  const person = await personFor(req);
  const state = await runOf(req.params.id);
  if (!state || state.user !== person.id) throw fail(404, 'not_found');
  if (state.status === 'awaiting_approval') { state.status = 'declined'; state.finished = new Date().toISOString(); delete state.launch; pregraphActive.delete(person.id); persistRun(state); }
  state.stop?.abort();
  res.json({ id: state.id, cancelling: state.status === 'running' });
}));

// Graph Note (directive 55) and Add Source (directive 62): the operations are in studio/skill-ops.mjs, shared with the chat's
// tools (chatCtx); these routes only read the person and the request and call them. Gates, caps and ownership live there.
const skillOps = createSkillOps({ env, dataDir: path.dirname(COSTS), users: PREGRAPH_USERS, maxWords: PREGRAPH_MAX_WORDS, maxChars: PREGRAPH_MAX_CHARS,
  pregraphActive, mcp, livePerson, callWithSession, recordCost, providerReady, callModel, config: CONFIG, db: studioDb,
  notify: noticeChat, invalidateStoryCache, log: logLine });
app.post('/studio-api/graph-note/:project/start', route(async (req, res) => {
  res.json(await skillOps.graphNoteStart(await personFor(req), req.params.project));
}));
app.get('/studio-api/graph-note/:project', route(async (req, res) => {
  res.json(await skillOps.graphNoteStatus(await personFor(req), req.params.project));
}));
app.post('/studio-api/graph-note/:project/inbox', route(async (req, res) => {
  const person = await personFor(req);
  const out = await skillOps.graphNoteInbox(person, req.params.project, req.body);
  invalidateStoryCache(req.params.project);
  res.json(out);
}));
app.get('/studio-api/graph-note/:project/receipt/:id', route(async (req, res) => {
  res.json(await skillOps.graphNoteReceipt(await personFor(req), req.params.project, req.params.id));
}));
app.get('/studio-api/story-context/:project', route(async (req, res) => {
  const person = await personFor(req);
  res.json(await getProjectStoryContext(person, req.params.project, { force: req.query.refresh === '1' }));
}));

// Add Source (directive 62): new source on an existing project. The pre-graph runs on the new time points only, then the result
// goes to the project's Graph Note inbox as a source. One run per person (shared with the pregraph); answers at once and runs in
// the background, GET shows its state.
app.post('/studio-api/add-source/:project', route(async (req, res) => {
  res.json(await skillOps.addSourceSuggest(await personFor(req), req.params.project, req.body));
}));
// Step 2 (directive 70b): the person confirms the placement; see skill-ops.mjs.
app.post('/studio-api/add-source/:project/submit', route(async (req, res) => {
  res.json(await skillOps.addSourceSubmit(await personFor(req), req.params.project, req.body));
}));
app.get('/studio-api/add-source/:project', route(async (req, res) => {
  res.json(skillOps.addSourceView(await personFor(req), req.params.project));
}));
app.delete('/studio-api/add-source/:project', route(async (req, res) => {
  res.json(skillOps.addSourceCancel(await personFor(req), req.params.project));
}));

// The chat: Luna (gpt-6-luna) with the Studio's own tool registry (studio/tools.mjs). The conversation is kept per person and project
// (studio/store.mjs), so every turn continues the stored one; the page streams it as server-sent events.
const store = createStudioStore({ dir: path.dirname(COSTS), env });
const chatBusy = new Map();
const gate = turnGate();
const drain = createDrain({ turns: chatBusy, log: turnLog });
const STOP_OR_PAUSE_RE = /^\s*(?:please\s+)?(?:stop|pause|hold)(?:\s+(?:now|here|for now|this|that|it|the task|the job))?(?:\s*,?\s*please)?[.!]?\s*$/i;

// Per-project Story Knowledge Cache & Recache Registry (D-20261025-017):
// Ensures the chat model and fill_fields(explore) always have grounded Era, Setting, Cast, Places, Style, and Source excerpt context,
// and immediately recaches whenever a pregraph build step, graph_note, fill_fields(write), or source upload occurs.
const projectStoryCache = new Map();
const projectRecacheCounts = new Map();

function invalidateStoryCache(project) {
  if (!project) return;
  for (const k of projectStoryCache.keys()) {
    if (k.endsWith(':' + project)) projectStoryCache.delete(k);
  }
  projectRecacheCounts.set(project, (projectRecacheCounts.get(project) || 0) + 1);
}

async function getProjectStoryContext(person, project, { force = false } = {}) {
  if (!project) return null;
  const key = `${person.id}:${project}`;
  const active = activeBuildOf(pregraphs, person.id);
  const isBuilding = Boolean(active && active.project === project && active.status === 'running');
  const ttlMs = isBuilding ? 12000 : 45000;
  const cached = projectStoryCache.get(key);
  if (!force && cached && Date.now() - cached.cachedAtMs < ttlMs) return cached.data;

  let sourceText = '';
  let sourceName = null;
  try {
    const held = await store.getSource(person.id, project);
    if (held?.text) {
      sourceText = String(held.text);
      sourceName = held.name ?? null;
    }
  } catch {}
  if (!sourceText) {
    // Only this person's own runs: a project id alone never reads another person's story (security review).
    for (const st of pregraphs.values()) {
      if (st.user === person.id && st.project === project && st.source) {
        sourceText = String(st.source);
        sourceName = st.name ?? null;
        break;
      }
    }
  }

  let characters = [], locations = [], props = [], styles = [], overview = null, workspaceSummary = '', readinessSummary = '';
  let activeStepNote = '';
  let styleSheetLocked = false, placeLocked = true, coverLocked = false;
  let missingCastIdentities = [], missingLocIdentities = [], nextUnsetCharName = null;
  try {
    const saClient = await mcp(person, 'sa');
    const [ovRes, charRes, locRes, propRes, styleRes, graphRes, heldNotes] = await Promise.all([
      saClient.call('story_atom_projects', { action: 'open', project_id: project }).catch(() => null),
      saClient.call('story_atom_find', { project_id: project, query: '', kind: 'characters' }).catch(() => null),
      saClient.call('story_atom_find', { project_id: project, query: '', kind: 'locations' }).catch(() => null),
      saClient.call('story_atom_find', { project_id: project, query: '', kind: 'props' }).catch(() => null),
      saClient.call('story_atom_find', { project_id: project, query: '', kind: 'media_style' }).catch(() => null),
      saClient.call('story_atom_graph', { project_id: project }).catch(() => null),
      store.readHeld(person.id, project).catch(() => []),
    ]);
    overview = ovRes?.structuredContent ?? null;
    try { const rd = (await saClient.call('story_atom_projects', { action: 'readiness', project_id: project }).catch(() => null))?.structuredContent; if (rd) { const noLookChars = (rd.characters || []).filter(c => !c.has_look && !c.is_extra).map(c => c.name); const noLookLocs = (rd.locations || []).filter(l => !l.has_look).map(l => l.name); if (noLookChars.length || noLookLocs.length) readinessSummary = `Missing look descriptions (ask about these): Characters=[${noLookChars.slice(0, 6).join(', ') || 'none'}], Locations=[${noLookLocs.slice(0, 6).join(', ') || 'none'}]`; } } catch {}
    let activeWs = null, wsReadback = [];
    try {
      const wsList = await saClient.call('story_atom_workspace', { action: 'list', project_id: project }).then(r => r?.structuredContent?.workspaces ?? []).catch(() => []);
      activeWs = wsList.find(w => (w.id || w.workspace_id) === overview?.current_workspace_id) ?? wsList[0] ?? null;
      const wsId = activeWs?.id || activeWs?.workspace_id;
      if (wsId && Array.isArray(activeWs?.time_points) && activeWs.time_points.length > 0) {
        const wsFull = await saClient.call('story_atom_workspace', { action: 'read', project_id: project, workspace_id: wsId }).then(r => r?.structuredContent ?? null).catch(() => null);
        if (Array.isArray(wsFull?.time_point_readback)) wsReadback = wsFull.time_point_readback;
        else if (Array.isArray(wsFull?.readback?.first_moments)) wsReadback = wsFull.readback.first_moments;
      }
      const enrichSnap = await skillOps.enrichmentSnapshot(person, project).catch(() => null);
      const wsBits = [activeWs ? `workspace=${activeWs.name || activeWs.workspace_id || activeWs.id} (output=${activeWs.output || 'video'}, aspect=${activeWs.aspect_ratio || '16:9'})` : 'workspace=none yet', enrichSnap?.status ? `enrichment=${enrichSnap.status}` : ''].filter(Boolean);
      workspaceSummary = wsBits.join(', ');
    } catch {}
    // One entry per identity: aliases folded into their canonical character (parents from the same graph read). Without the graph's
    // parents map the list stays unfolded, as before.
    const storyChars = Array.isArray(charRes?.structuredContent?.nodes) ? charRes.structuredContent.nodes : [];
    const parentsMap = graphRes?.structuredContent?.parents ?? null;
    characters = parentsMap ? foldCharacters(storyChars, parentsMap) : storyChars;
    locations = Array.isArray(locRes?.structuredContent?.nodes) ? locRes.structuredContent.nodes : [];
    props = Array.isArray(propRes?.structuredContent?.nodes) ? propRes.structuredContent.nodes : [];
    styles = Array.isArray(styleRes?.structuredContent?.nodes) ? styleRes.structuredContent.nodes : [];

    const scopedCastIds = new Set();
    const scopedLocIds = new Set();
    for (const r of wsReadback) {
      if (r?.location) {
        let cur = r.location;
        for (let depth = 0; cur && depth < 8; depth++) {
          scopedLocIds.add(cur);
          cur = parentsMap?.[cur] ?? null;
        }
      }
      for (const c of r?.cast || []) {
        scopedCastIds.add(c);
        if (parentsMap?.[c]) scopedCastIds.add(parentsMap[c]);
      }
    }
    const scopedCharacters = scopedCastIds.size > 0 ? characters.filter(c => scopedCastIds.has(c?.node ?? c?.id)) : characters;
    const scopedLocations = scopedLocIds.size > 0 ? locations.filter(l => scopedLocIds.has(l?.node ?? l?.id)) : locations;

    const rankOf = n => Number(n?.count ?? n?.time_points ?? 0);
    const topChars = [...scopedCharacters].sort((a, b) => rankOf(b) - rankOf(a)).slice(0, 3);
    const topPlace = [...scopedLocations].sort((a, b) => rankOf(b) - rankOf(a))[0] ?? null;
    const styleNode = styles[0] ?? null;
    const readNode = id => id ? saClient.call('story_atom_node', { project_id: project, node: id }).then(r => r?.structuredContent ?? null).catch(() => null) : Promise.resolve(null);
    const [styleFull, placeFull, allCharFulls, allLocFulls] = await Promise.all([
      readNode(styleNode?.node ?? styleNode?.id),
      readNode(topPlace?.node ?? topPlace?.id),
      Promise.all(characters.map(c => readNode(c?.node ?? c?.id))),
      Promise.all(locations.map(l => readNode(l?.node ?? l?.id))),
    ]);
    const mediaOf = full => Array.isArray(full?.media) ? full.media : Array.isArray(full?.node?.media) ? full.node.media : [];
    const hasRole = (full, roles) => mediaOf(full).some(m => !m?.superseded && roles.includes(m?.role) && m?.media_id);
    const heldList = Array.isArray(heldNotes) ? heldNotes : [];
    styleSheetLocked = hasRole(styleFull, ['style_ref']) || heldList.some(h => Boolean(h?.style_ref));
    const charById = new Map(characters.map((c, idx) => [c?.node ?? c?.id, allCharFulls[idx]]));
    const castStatus = topChars.map(c => {
      const full = charById.get(c?.node ?? c?.id);
      const heldPic = heldList.some(h => String(h?.name ?? '').toLowerCase() === String(c.name ?? '').toLowerCase() && Array.isArray(h?.pictures) && h.pictures.length > 0);
      return { name: c.name, pictured: hasRole(full, ['icon', 'reference', 'sheet']) || heldPic };
    });
    const allCastStatus = scopedCharacters.map(c => {
      const full = charById.get(c?.node ?? c?.id);
      const heldPic = heldList.some(h => String(h?.name ?? '').toLowerCase() === String(c.name ?? '').toLowerCase() && Array.isArray(h?.pictures) && h.pictures.length > 0);
      return { name: c.name, pictured: hasRole(full, ['icon', 'reference', 'sheet']) || heldPic };
    });
    // Only the places the graph shows on their own: a room inside another place is drawn under it and needs no picture of its own.
    const locFullOf = new Map(locations.map((l, idx) => [l, allLocFulls[idx]]));
    const locFullById = new Map(locations.map((l, idx) => [l?.node ?? l?.id, allLocFulls[idx]]));
    for (const locId of [...scopedLocIds]) {
      let cur = locId;
      for (let depth = 0; cur && depth < 8; depth++) {
        scopedLocIds.add(cur);
        const f = locFullById.get(cur);
        const p = (f?.node ?? f)?.parent ?? (f?.node ?? f)?.fields?.parent_location ?? null;
        cur = typeof p === 'string' && p ? p : null;
      }
    }
    const topLevelLocs = parentPlaces(locations, l => locFullOf.get(l)?.node ?? locFullOf.get(l));
    const scopedTopLevelLocs = scopedLocIds.size > 0 ? topLevelLocs.filter(l => scopedLocIds.has(l?.node ?? l?.id)) : topLevelLocs;
    const allLocStatus = scopedTopLevelLocs.map(l => {
      const full = locFullOf.get(l);
      const heldPic = heldList.some(h => String(h?.name ?? '').toLowerCase() === String(l.name ?? '').toLowerCase() && Array.isArray(h?.pictures) && h.pictures.length > 0);
      return { name: l.name, pictured: hasRole(full, ['icon', 'reference', 'sheet']) || heldPic };
    });
    const placeNodeObj = placeFull?.node ?? placeFull ?? topPlace;
    placeLocked = !topPlace || hasRole(placeFull, ['icon', 'reference', 'sheet']) || Boolean((placeNodeObj?.description || placeNodeObj?.fields?.appearance || placeNodeObj?.fields?.lighting || '').trim());
    const nextUnsetChar = castStatus.find(c => !c.pictured);
    nextUnsetCharName = nextUnsetChar?.name ?? null;
    missingCastIdentities = allCastStatus.filter(c => !c.pictured).map(c => c.name);
    missingLocIdentities = allLocStatus.filter(l => !l.pictured).map(l => l.name);
    coverLocked = Boolean(overview?.cover?.media_id || overview?.cover_media_id) || hasRole(styleFull, ['cover']) || (scopedCastIds.size > 0 && missingCastIdentities.length === 0 && missingLocIdentities.length === 0);
    const projectTitle = overview?.name || overview?.title || project;

    if (!styleSheetLocked) {
      activeStepNote = 'Step 1 (Style Reference Bootstrap — First Gate): If the person gave an image, ask if they want to reuse that styling; if so, analyze the image into a core aesthetic prompt (animation type & detail, or film camera/lens/lighting/color grading aesthetic) and practice replicating it first with fill_fields(action: "explore", node: "the story look", candidate_style: "<aesthetic prompt>") on Z-Image, applying that aesthetic prompt to all images generated afterwards. If the prompt replication fails to get close enough, redo it with the given sample(s) as input (Nano Banana 2.1) via fill_fields(action: "explore", node: "the story look", candidate_style: "<aesthetic prompt>", use_sample_input: true). When the person rejects a set or asks for more or other styles, call fill_fields(action: "explore", node: "the story look", fresh: true, candidate_style: "<a clearly different aesthetic prompt>") in that same turn so a new set is drawn and shown; never answer with words alone. To build on one look they liked, pass its explore_id instead. Lock the one chosen look picture as the Style Reference with cover(action: "style_ref"). Do NOT move to characters or cover until the Style Reference is locked.';
    } else if (nextUnsetChar) {
      const summary = castStatus.map(c => `${c.name} [${c.pictured ? 'LOCKED' : 'NEEDS IDENTITY IMAGE'}]`).join(', ');
      activeStepNote = `Step 2 (Main Character Identity — ${nextUnsetChar.name}): Cast status: ${summary}. Focus ONLY on ${nextUnsetChar.name} right now: confirm/save ${nextUnsetChar.name}'s appearance, age, outfit & marks with fill_fields(action: "write"), show concept images with fill_fields(action: "explore", node: "${nextUnsetChar.name}") (applying the core aesthetic prompt; first & fresh uses Z-Image; pass explore_id or use_sample_input: true to edit/iterate via Nano Banana 2.1 with image input, or fresh: true if rejected), and lock ${nextUnsetChar.name}'s identity picture with media(action: "link", name: "${nextUnsetChar.name}", explore_id: "<id>", role: "icon"). Do NOT move to another character or the cover until ${nextUnsetChar.name}'s identity picture is locked, unless the person names another character or place: then make that one's picture first (fill_fields explore with that node) and come back to ${nextUnsetChar.name} after.`;
    } else if (!placeLocked && topPlace?.name) {
      activeStepNote = `Step 3 (Main Place — ${topPlace.name}): Confirm how ${topPlace.name} looks, save with fill_fields(action: "write"), show concept images with fill_fields(action: "explore", node: "${topPlace.name}"), and lock its identity picture before making the cover.`;
    } else if (!coverLocked && castStatus.length > 0) {
      activeStepNote = `Step 4 (Movie Cover With Project Title): Style Reference and all main character identities (${castStatus.map(c => c.name).join(', ')}) are locked! Call cover(action: "sketch") to generate portrait movie cover options with the project title "${projectTitle}" written on the cover, iterate if requested, and lock the chosen cover with cover(action: "set") (which populates the project selection page).`;
    } else if (missingCastIdentities.length > 0 || missingLocIdentities.length > 0) {
      const nextTarget = missingCastIdentities[0] ?? missingLocIdentities[0];
      activeStepNote = `Step 5 (All Cast & Location Identities Gate — Next: ${nextTarget}): Still missing identity pictures for Cast: [${missingCastIdentities.join(', ') || 'none'}], Locations: [${missingLocIdentities.join(', ') || 'none'}]. Focus on ${nextTarget} now (fill_fields write -> fill_fields explore -> media link, role: "icon"), unless the person names another character or place: then that one first. HARD RULE: You are FORBIDDEN from talking about final output, movement, camera motion, storyboard frames, shots, or video until EVERY cast node and EVERY location node has a locked identity picture!`;
    } else if (coverLocked) {
      activeStepNote = 'Step 6 (Bootstrap Complete — Ready for Final Output Movement & Waves): Style Reference, Movie Cover, and 100% of Cast and Location identities are locked! You may now discuss final output movement and run Morpheus Wire waves (references -> storyboards -> output).';
    }
  } catch {}

  const styleLine = styles.map(s => s.description || s.fields?.style_line || s.name).filter(Boolean).join('; ');
  const worldSummary = extractStoryWorldSummary({ text: sourceText, locations, styleLine });
  const charSummary = characters.slice(0, 8).map(castLine).join('; ');
  const locSummary = locations.slice(0, 6).map(placeLine).join('; ');
  const excerpt = sourceText ? sourceText.replace(/\s+/g, ' ').trim().slice(0, 550) : '';

  const noteLines = [];
  if (worldSummary) noteLines.push(`- World / Era / Setting: ${worldSummary}`);
  if (charSummary) noteLines.push(`- Characters in story: ${charSummary}`);
  if (locSummary) noteLines.push(`- Places in story: ${locSummary}`);
  if (excerpt) noteLines.push(`- Story source opening: "${excerpt}${sourceText.length > 550 ? '...' : ''}"`);
  if (workspaceSummary) noteLines.push(`- Active Workspace & Enrichment: ${workspaceSummary}`);
  if (readinessSummary) noteLines.push(`- Readiness: ${readinessSummary}`);
  if (activeStepNote) noteLines.push(`- Active Step Gate (strict order — finish this step 100% before moving forward): ${activeStepNote}`);

  const data = {
    project,
    cachedAt: new Date().toISOString(),
    recacheCount: projectRecacheCounts.get(project) || 0,
    hasSource: Boolean(sourceText),
    sourceName,
    sourceWords: sourceText ? sourceText.split(/\s+/).filter(Boolean).length : 0,
    timePoints: overview?.time_points ?? 0,
    characterCount: characters.length,
    locationCount: locations.length,
    propCount: props.length,
    styleCount: styles.length,
    characters: characters.map(c => c.name).filter(Boolean),
    locations: locations.map(l => l.name).filter(Boolean),
    props: props.map(p => p.name).filter(Boolean),
    styleLine: styleLine || null,
    worldSummary: worldSummary || null,
    promptContext: worldSummary,
    graphGate: {
      styleSheetLocked,
      placeLocked,
      coverLocked,
      missingCastIdentities,
      missingLocIdentities,
      nextUnsetChar: nextUnsetCharName,
      activeStepNote,
    },
    systemNote: noteLines.length ? `Story context on file for this project (use only these facts; keep all sketches and questions faithful to this era and setting):\n${noteLines.join('\n')}` : '',
  };
  projectStoryCache.set(key, { cachedAtMs: Date.now(), data });
  return data;
}
const conversations = createConversationService({
  store,
  // Off until the conversation migration (20261025230525) is applied to the database: set STUDIO_CONVERSATIONS_ENABLED=true then.
  enabled: env.STUDIO_CONVERSATIONS_ENABLED === 'true',
  assertProject: (person, project) => findProject(person, project),
  workspace: async (person, args) => unwrap(await (await mcp(person, 'sa')).call('story_atom_workspace', args)),
  // The first conversation's header reads the project's current workspace (and the story's time point count for its scope).
  currentWorkspace: async (person, project_id) => {
    const sa = await mcp(person, 'sa');
    const overview = unwrap(await sa.call('story_atom_projects', { action: 'open', project_id })) ?? {};
    if (!overview.current_workspace_id) return null;
    const workspace = unwrap(await sa.call('story_atom_workspace', { action: 'read', project_id, workspace_id: overview.current_workspace_id }));
    return { workspace, time_points: overview.time_points };
  },
});
const conversationRuntimes = new Map();
function runtimeFor(person, project, conversation) {
  const infrastructure = conversationInfrastructure({ gate, busy: chatBusy, user: person.id, project, id: conversation.id });
  let runtime = conversationRuntimes.get(infrastructure.key);
  if (!runtime) {
    runtime = { ...infrastructure, conversation, store: conversationStore(store, conversation.id) };
    runtime.lateToolNotices = makeLateToolNotices(runtime);
    conversationRuntimes.set(infrastructure.key, runtime);
  }
  runtime.conversation = conversation;
  return runtime;
}
function makeLateToolNotices(runtime) {
  return createLateToolNotices(runtime);
}
function createLateToolNotices(runtime) {
  return createLateToolNoticeScheduler({
    store: runtime.store, busy: runtime.busy, gate: runtime.gate, admit: options => admitTurn(options), stopPattern: STOP_OR_PAUSE_RE,
    run: (item, notice, admission) => runChatTurn({
      person: item.person, project: item.project, text: '', attachment: null, files: [], notice, store: runtime.store, ctx: chatCtx(item.person, item.project, runtime),
      send: () => undefined, signal: admission.stop.signal, model: CHAT_MODEL,
      dispatch: { call: openaiCaller({ url: OPENAI_URL, key: env.OPENAI_API_KEY, model: CHAT_MODEL, effort: CHAT_DISPATCH_EFFORT }), model: CHAT_MODEL },
      arrivedAt: Date.now(), takeFoldedNotices: () => runtime.gate.takeFoldedNotices(item.person.id + ':' + item.project),
      callModel: openaiCaller({ url: OPENAI_URL, key: env.OPENAI_API_KEY, model: CHAT_MODEL, effort: CHAT_EFFORT }),
      record: entry => recordCost({ user: item.person.id, ...entry }),
    }),
    onError: (_error, item) => logLine({ kind: 'chat_late_followup_failed', project: item.project }),
  });
}
/** What the chat's tools run against: this person's services only. A start or resume from the person's own turn - or an
 * external agent's explicit tool call (no noticeTurn) - launches at once: a yes in words is the press and the card
 * stays as optional UI. Only a turn the Studio started itself (noticeTurn, set by runChatTurn) holds the run for it. */
function chatCtx(person, project, runtime = null, sendEvent = null) {
  const turnStore = runtime?.store ?? store;
  const media = mediaTools(person, mcp);
  const context = {
    person, project, store: turnStore,
    ...(runtime && runtime.conversation.id !== LEGACY_CONVERSATION_ID ? { conversationId: runtime.conversation.id, workspaceId: runtime.conversation.workspace_id } : {}),
    operationReceipts: turnStore.operationReceipts,
    onLateToolResult: result => runtime?.lateToolNotices?.enqueue(person, project, result),
    ...skillToolCtx(skillOps, person),
    sa: (name, args) => mcp(person, 'sa').then(c => c.call(name, args)),
    // The names of the tools Story Atom offers (a deployed tool's presence picks its path, e.g. graph_note direct or inbox).
    saTools: () => mcp(person, 'sa').then(c => c.tools.map(t => t.name)),
    morpheus: (native, args) => media.call(native, args),
    ...(env.OPENAI_API_KEY ? (() => {
      const call = openaiCaller({ url: OPENAI_URL, key: env.OPENAI_API_KEY, model: CHAT_MODEL, effort: CHAT_DISPATCH_EFFORT });
      const describePicture = pictureDescriber({ call, morpheus: (native, args) => media.call(native, args), project });
      return { describePicture, describeLook: media_id => describePicture(media_id, 'look') };
    })() : {}),
    deleteProject: (id, confirmation, dryRun = false) => deleteStudioProject({db:studioDb,person,project:id,confirmation,dryRun,
      sa:(name,args)=>mcp(person,'sa').then(c=>c.call(name,args)),media:(name,args)=>media.call(name,args)}),
    // The project's workspace or its look changed (a chat turn, or a card's Approve press): the first conversation's header reads it
    // again, and a turn the page is streaming shows it at once (conversation_updated, as a bound conversation's change does).
    workspaceChanged: async () => {
      invalidateStoryCache(project);
      conversations.forgetWorkspace(person, project);
      if (sendEvent && !context.conversationId) sendEvent('conversation_updated', { conversation: await conversations.firstConversation(person, project) });
    },
    startPregraph: async args => {
      const input = args.retry_task_key !== undefined ? { project_id: args.project_id, retry_task_key: args.retry_task_key }
        : args.project_id === undefined ? { name: args.name, text: args.text }
        : args.text === undefined ? { project_id: args.project_id } : { project_id: args.project_id, name: args.name, text: args.text };
      const r = await startPregraph(person, input, { approved: context.noticeTurn !== true });
      return { run_id: r.id, project_id: r.project, ...(r.staging_project_id ? { staging_project_id: r.staging_project_id } : {}), status: r.status };
    },
    promotePregraph: (id, nodes) => promotePregraphRun(person, id, nodes),
    pregraphView: id => pregraphView(person, id),
    resumePregraph: id => resumePregraph(person, id, { approved: context.noticeTurn !== true }),
    resumeProject: project => resumeRun(person, project, { approved: context.noticeTurn !== true }),
    activeBuild: () => activeBuildOf(pregraphs, person.id),
    // The person's yes in words launches a held build, as the card's press does. A turn the Studio started itself launches nothing.
    approvePregraph: id => (context.noticeTurn === true ? Promise.resolve(null) : approveHeldPregraph(person, id)),
    builds: project => buildsOf(pregraphs, person.id, project),
    triedBuild: project => journal.triedBuild(person.id, project),
    idempotencyKey: () => 'studio_' + randomUUID(),
    explore: prompts => makeExploreImages({ person: person.id, project, prompts, replicateToken: env.REPLICATE_API_TOKEN, store: money.explore }),
    // A sketch the person picked, stored in Morpheus Wire so it can be linked (the story's style reference): { media_id }.
    exploreMedia: async id => {
      const file = await exploreFile({ person: person.id, id, store: money.explore });
      if (!file) throw fail(404, 'explore_not_found');
      const bytes = new Uint8Array(file.bytes ?? await readFile(file.path));
      return uploadMedia(mediaTools(person, mcp), project, { bytes, mime_type: file.contentType || 'image/png', filename: id + '.png', idempotency_key: 'explore-media-' + id });
    },
    // A cast picture edit on the person's own Higgsfield account (images.mjs CAST_EDIT, Morpheus Wire's cast_edit route). The card is
    // frozen and pressed at once because the person's "Make this change" press on the picture card is the paid approval
    // (fill-fields castEditApproval); the result is kept as an exploration image so it shows and is approved like any sketch.
    castEdit: async ({ prompt, label, reference_media_ids }) => {
      const who = livePerson(person);
      const card = await images.request(person.id, { project_id: project, prompt, aspect_ratio: CAST_EDIT.aspect_ratio, reference_media_ids, route: CAST_EDIT.route }, { person: who });
      await images.approve(person.id, card.image_id, { person: who, manifest_hash: card.manifest_hash });
      await images.jobOf(card.image_id);
      const done = await images.get(person.id, card.image_id);
      if (done.status !== 'done' || !done.has_file) throw Object.assign(new Error(done.error || 'The edit could not be made.'), { code: 'explore_failed' });
      const file = await images.filePath(person.id, card.image_id);
      const bytes = file.bytes ? Buffer.from(file.bytes) : await readFile(file.path);
      return [await keepExploreImage({ person: person.id, project, label, prompt, bytes, store: money.explore })];
    },
    // The style reference sheet (create-cover styleRef, composed by Morpheus Wire): a picked sketch's bytes.
    exploreBytes: async id => {
      const file = await exploreFile({ person: person.id, id, store: money.explore });
      return file ? Buffer.from(file.bytes ?? await readFile(file.path)) : null;
    },
    mediaBytes: async media_id => {
      const result = await mediaTools(person, mcp).call('get_media_delivery', { project_id: project, media_id });
      return (await fetchImageCapped(deliveryUrlOf(result) || firstHttps(result?.structuredContent)))?.bytes ?? null;
    },
    checkIdentities: true,
    // A wave runs at once: no price approval (the cost is information, cost_info). The chat's wave request and review redo call this.
    // provider: the one the person named for this wave; left out, the account's selection (provider-choice.mjs).
    runWave: async ({ project_id, workspace_id, wave_id, provider }) => {
      const started = Date.now();
      const body = { project_id: project_id ?? project, workspace_id, wave_id, ...(provider ? { provider } : {}) };
      const out = await waves.run(person, body);
      // The chat waits for the first item's prepare, so a provider refusal comes back to it with the fix in words.
      const first = await afterWaveApproved(person, body, out, started);
      return first?.fix ? { ...out, outcome: 'failed', error: first.code, fix: first.fix } : out;
    },
    approveStoryboard: ({ project_id, workspace_id, storyboard_id, ...rest }) => media.call('approve_storyboard', { project_id: project_id ?? project, workspace_id, ['bo' + 'ard']: storyboard_id ?? rest['bo' + 'ard'] }).then(r => r?.structuredContent ?? r),
    storyContext: () => getProjectStoryContext(person, project),
    invalidateStoryCache: () => invalidateStoryCache(project),
    socraticPrompt: spoke => buildHubAndSpokePrompt(spoke),
    exploreFromContext: opts => buildExplorePromptsFromContext({ ...opts, workspace: runtime?.conversation ?? null }),
  };
  if (context.conversationId) {
    context.configureWorkspace = async args => {
      const result = await conversations.deferOrConfigure(person, project, context.conversationId, args);
      runtime.conversation = result.conversation;
      context.conversationId = result.conversation.id;
      context.workspaceId = result.conversation.workspace_id;
      if (result.deferred) {
        runtime.store = conversationStore(store, result.conversation.id);
        context.store = runtime.store;
        sendEvent?.('conversation_switched', {
          conversation: result.conversation,
          previous_conversation_id: result.previous_conversation_id,
          changed_pillars: result.changed_pillars,
        });
      } else {
        sendEvent?.('conversation_updated', { conversation: result.conversation });
      }
      return {
        ...result.workspace,
        ...(result.deferred ? { deferred: true, conversation_id: result.conversation.id, previous_conversation_id: result.previous_conversation_id, changed_pillars: result.changed_pillars } : {}),
      };
    };
    context.refreshWorkspace = async () => {
      runtime.conversation = await conversations.refresh(person, project, context.conversationId);
      context.workspaceId = runtime.conversation.workspace_id;
      sendEvent?.('conversation_updated', { conversation: runtime.conversation });
    };
  }
  return context;
}

// Chat attachments (studio/attachments.mjs): one raw file per request. Auth runs before any body byte is read.
const attachmentBody = express.raw({ type: () => true, limit: '25mb' });
app.post('/studio-api/attachments',
  async (req, res, next) => { try { req.person = await personFor(req); next(); } catch (error) { res.status(error.status || 500).json({ error: error.message }); } },
  (req, res, next) => attachmentBody(req, res, error => {
    if (!error) return next();
    if (error.type === 'entity.too.large') return res.status(413).json({ error: 'attachment_too_large' });
    res.status(400).json({ error: 'invalid_attachment' });
  }),
  route(async (req, res) => {
    const project = await canonicalProjectId(req.person, String(req.query.project || ''));
    const type = String(req.get('content-type') || '').split(';')[0].trim().toLowerCase();
    const bytes = Buffer.isBuffer(req.body) ? req.body : Buffer.alloc(0);
    const saved = await store.putAttachment(req.person.id, project, { name: req.query.name, type, bytes });
    // Audio (Nik D-20261028-022/023): transcribed once at upload, so the chat can sync a story to its words, and stored in Morpheus Wire
    // so it can become the workspace song (A1) that every music video clip is cut from.
    if (saved.kind === 'audio') {
      const AUDIO_EXT = { 'audio/mpeg': '.mp3', 'audio/wav': '.wav', 'audio/x-wav': '.wav', 'audio/ogg': '.ogg' };
      const [words, stored] = await Promise.all([
        env.OPENAI_API_KEY ? transcribeAudio({ key: env.OPENAI_API_KEY, bytes, type, name: saved.name }) : '',
        AUDIO_EXT[type] ? uploadMedia(mediaTools(req.person, mcp), project, { bytes, mime_type: type === 'audio/x-wav' ? 'audio/wav' : type, filename: saved.id + AUDIO_EXT[type],
          idempotency_key: 'attachment-upload-' + saved.id }).catch(() => null) : null,
      ]);
      const meta = { ...(stored?.media_id ? { media_id: stored.media_id } : {}), ...(words ? { vision_summary: 'Transcript: ' + words } : {}) };
      if (Object.keys(meta).length) await store.attachMedia(req.person.id, project, saved.id, meta).catch(() => {});
      return res.json({ ...saved, ...meta });
    }
    // An image also goes into Morpheus Wire for linking; a refusal is recorded on the attachment, which stays usable.
    if (saved.kind !== 'image') return res.json(saved);
    res.json(await storeAttachmentMedia({ store, user: req.person.id, project, attachment: saved, bytes, type,
      upload: file => uploadMedia(mediaTools(req.person, mcp), project, file),
      describeImage: env.OPENAI_API_KEY ? ({ bytes: b, type: t }) => describeAttachmentImage({ call: openaiCaller({ url: OPENAI_URL, key: env.OPENAI_API_KEY, model: CHAT_MODEL, effort: CHAT_DISPATCH_EFFORT }), bytes: b, type: t }) : undefined }));
  }));
app.get('/studio-api/attachments/:id', route(async (req, res) => {
  const person = await personFor(req);
  const project = await canonicalProjectId(person, String(req.query.project || ''));
  const file = ATTACHMENT_ID.test(req.params.id) ? await store.getAttachment(person.id, project, req.params.id) : null;
  if (!file) throw fail(404, 'attachment_not_found');
  res.set({ 'Content-Type': file.type, 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff' });
  res.send(file.bytes);
}));

app.post('/studio-api/chat', route(async (req, res) => {
  if (drain.draining) throw fail(503, 'studio_draining');
  const person = await personFor(req);
  if (COLD_LOCAL && !env.OPENAI_API_KEY) {
    res.set({ 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-store', Connection: 'keep-alive' });
    res.flushHeaders();
    const msg = 'Studio running in local cold composition mode ($0 API spend).';
    res.write(`event: delta\ndata: ${JSON.stringify({ text: msg })}\n\n`);
    res.write('event: done\ndata: {}\n\n');
    res.end();
    return;
  }
  if (!env.OPENAI_API_KEY) throw fail(503, 'OPENAI_API_KEY is not set.');
  const body = req.body || {};
  // The legacy {messages} shape is accepted: the stored conversation is the history, so only the last user message counts.
  let text = body.text;
  if (typeof text !== 'string' && Array.isArray(body.messages)) text = [...body.messages].reverse().find(m => m?.role === 'user')?.content;
  if (body.source !== undefined && typeof text !== 'string') text = '';
  // Optional files: ids from POST /studio-api/attachments, each checked for this person and project below.
  const fileIds = body.files ?? [];
  if (!Array.isArray(fileIds) || fileIds.length > 8 || fileIds.some(id => typeof id !== 'string')) throw fail(400, 'invalid_request');
  // A build notice (the card's Approve or a ticker step) carries no words and no files: the model text is written by the server.
  const notice = body.notice === undefined ? null : noticeOf(body.notice);
  if (body.notice !== undefined && (!notice || body.source !== undefined || fileIds.length)) throw fail(400, 'invalid_request');
  if (notice) text = '';
  if (typeof text !== 'string' || (!text.trim() && body.source === undefined && !fileIds.length && !notice)) throw fail(400, 'invalid_request');
  if (text.length > 200000) throw fail(413, 'message_too_long');
  const project = await canonicalProjectId(person, body.project);
  const conversation = await conversations.resolve(person, project, body.conversation_id);
  const runtime = runtimeFor(person, project, conversation);
  const key = runtime.key;
  // Not this on a card: the person's words go to the chat as usual, carrying the card's stamp (checked against this chat first).
  if (body.card_reject !== undefined && (notice || !text.trim())) throw fail(400, 'invalid_request');
  const cardDecision = body.card_reject === undefined ? null : rejectStamp(await runtime.store.readChat(person.id, project), body.card_reject);
  // Admission is synchronous after ownership resolution, so concurrent requests see its claim (N31). A build step that
  // finishes while a turn runs is folded into it (N25); a person message waits for a running notice turn (N19).
  // The arrival time starts the reply's deadline (N36): a message that waits behind a notice turn has less time left for its reply.
  const arrivedAt = Date.now();
  let admission = admitTurn({ gate, busy: chatBusy, key, notice });
  if (admission.state === 'wait') {
    await gate.waitForNotice(key, NOTICE_WAIT_MS);
    admission = admitTurn({ gate, busy: chatBusy, key, notice, waited: true });
  }
  if (admission.state === 'fold') {
    res.set({ 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-store', Connection: 'keep-alive' });
    res.write('event: folded\ndata: {}\n\n');
    res.end();
    return;
  }
  if (admission.state === 'busy') throw fail(409, 'chat_busy');
  const stop = admission.stop;
  try {
    const files = [];
    for (const id of new Set(fileIds)) {
      let file = ATTACHMENT_ID.test(id) ? await store.getAttachment(person.id, project, id) : null;
      if (!file) throw fail(400, 'attachment_missing');
      if (file.kind === 'image' && !file.media_id && file.media_error !== 'media_type_unsupported') {
        const retried = await storeAttachmentMedia({ store, user: person.id, project, attachment: { id, ...file }, bytes: file.bytes, type: file.type,
          upload: f => uploadMedia(mediaTools(person, mcp), project, f) });
        file = { ...file, ...retried, bytes: file.bytes };
      }
      files.push({ id, ...file });
    }
    // An attached script (a file or a long paste) is stored exactly as sent; the chat gets a note, the tools get the text.
    const attachment = body.source !== undefined ? await store.putSource(person.id, project, body.source) : null;
    if (attachment) invalidateStoryCache(project);
    text = text.trim() || (attachment ? 'Here is my script.' : files.length ? 'Here are my files.' : text);
    res.set({ 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-store', Connection: 'keep-alive' });
    res.flushHeaders();
    // The page leaving does not end the turn (N44): the reply is stored, and the page reads it from the chat when it comes back (N38).
    // Only the writes stop once the response has closed; the Studio drain still aborts the turn.
    const { send, end } = streamWriter(res, stop.signal);
    const turnCtx = chatCtx(person, project, runtime, send);
    if (!notice && turnCtx.conversationId) {
      try {
        const routed = await routeTurnWorkspace({ conversations, person, project, conversation: runtime.conversation, text });
        if (routed?.conversation) {
          runtime.conversation = routed.conversation;
          turnCtx.conversationId = routed.conversation.id;
          turnCtx.workspaceId = routed.conversation.workspace_id;
          if (routed.deferred) {
            runtime.store = conversationStore(store, routed.conversation.id);
            turnCtx.store = runtime.store;
            send('conversation_switched', {
              conversation: routed.conversation,
              previous_conversation_id: routed.previous_conversation_id,
              changed_pillars: routed.changed_pillars,
            });
          } else {
            send('conversation_updated', { conversation: routed.conversation });
          }
        }
      } catch { /* non-blocking pillar routing */ }
    }
    await runChatTurn({
      person, project, text, attachment, files, notice, cardDecision,
      store: new Proxy(runtime.store, {
        get(target, prop) {
          const currentStore = runtime.store ?? target;
          const val = currentStore[prop];
          return typeof val === 'function' ? val.bind(currentStore) : val;
        },
      }),
      ctx: turnCtx, send, signal: stop.signal, model: CHAT_MODEL,
      dispatch: { call: openaiCaller({ url: OPENAI_URL, key: env.OPENAI_API_KEY, model: CHAT_MODEL, effort: CHAT_DISPATCH_EFFORT }), model: CHAT_MODEL },
      arrivedAt, takeFoldedNotices: () => gate.takeFoldedNotices(key),
      callModel: openaiCaller({ url: OPENAI_URL, key: env.OPENAI_API_KEY, model: CHAT_MODEL, effort: CHAT_EFFORT }),
      record: entry => recordCost({ user: person.id, ...entry }),
    });
    send('done', {});
    end();
  } finally { chatBusy.delete(key); gate.finish(key); void runtime.lateToolNotices.drain(person.id + ':' + project); }
}));
app.get('/studio-api/chat', route(async (req, res) => {
  const person = await personFor(req);
  const project = await v2CanonicalProjectId(person, String(req.query.project || ''));
  if (COLD_LOCAL) {
    const entries = await store.readChat(person.id, project).catch(() => []);
    return void res.json({ messages: transcript(entries, { runStatus: id => pregraphs.get(id)?.user === person.id ? pregraphs.get(id).status : null }) });
  }
  const conversation = await conversations.resolve(person, project, req.query.conversation_id);
  const entries = await runtimeFor(person, project, conversation).store.readChat(person.id, project);
  res.json({ messages: transcript(entries, { runStatus: id => pregraphs.get(id)?.user === person.id ? pregraphs.get(id).status : null }) });
}));
app.delete('/studio-api/chat', route(async (req, res) => {
  const person = await personFor(req);
  const project = await v2CanonicalProjectId(person, String(req.query.project || ''));
  if (COLD_LOCAL) {
    await store.clearChat(person.id, project).catch(() => undefined);
    return void res.json({ ok: true });
  }
  const conversation = await conversations.resolve(person, project, req.query.conversation_id);
  const runtime = runtimeFor(person, project, conversation);
  if (chatBusy.has(runtime.key)) throw fail(409, 'chat_busy');
  await runtime.store.clearChat(person.id, project);
  res.json({ ok: true });
}));

// Projects: Story Atom's list merged with the Studio's display names and archive flags.
const projectListCache = new Map();
const projectListInflight = new Map();
const canonicalIdCache = new Map();
const invalidateProjectList = personId => {
  projectListCache.delete(personId);
  projectListInflight.delete(personId);
};
const listProjects = async (person, { fresh = false } = {}) => {
  if (COLD_LOCAL || workspaceViews) return v2Store.listProjects();
  const key = person.id;
  if (!fresh) {
    const cached = projectListCache.get(key);
    if (cached && cached.until > Date.now()) return cached.projects;
    const inflight = projectListInflight.get(key);
    if (inflight) return inflight;
  }
  const promise = listMerged(chatCtx(person, null)).then(projects => {
    projectListCache.set(key, { projects, until: Date.now() + 15_000 });
    for (const p of projects || []) {
      if (p?.project_id) canonicalIdCache.set(`${key}:${p.project_id}`, p.project_id);
      if (p?.identity_id && p?.project_id) canonicalIdCache.set(`${key}:${p.identity_id}`, p.project_id);
    }
    return projects;
  }).finally(() => {
    projectListInflight.delete(key);
  });
  projectListInflight.set(key, promise);
  return promise;
};
const findProject = async (person, id, opts) => {
  const wanted = projectParam(id);
  if (COLD_LOCAL || workspaceViews) {
    const proj = await v2Store.loadProject(wanted);
    if (!proj) throw fail(404, 'not_found');
    return {
      project_id: proj.project_id,
      name: proj.name,
      source_name: proj.story?.source_name ?? '',
      cover_media_id: proj.cover_media_id ?? null,
      archived: Boolean(proj.archived),
      created_at: proj.created_at,
      opened_at: proj.opened_at,
    };
  }
  let found = findMergedProject(await listProjects(person, opts), wanted);
  if (!found && !opts?.fresh) found = findMergedProject(await listProjects(person, { fresh: true }), wanted);
  if (!found) throw fail(404, 'not_found');
  return found;
};
const canonicalProjectId = async (person, id) => {
  const wanted = projectParam(id);
  if (COLD_LOCAL) return wanted;
  if (!/^project_[a-f0-9]{32}$/.test(wanted)) return wanted;
  const cacheKey = `${person.id}:${wanted}`;
  const cached = canonicalIdCache.get(cacheKey);
  if (cached) return cached;
  const project = await findProject(person, wanted);
  canonicalIdCache.set(cacheKey, project.project_id);
  return project.project_id;
};
app.get('/studio-api/conversations', route(async (req, res) => {
  const person = await personFor(req);
  const project = await canonicalProjectId(person, String(req.query.project || ''));
  if (COLD_LOCAL) {
    const proj = await v2Store.loadProject(project);
    const list = proj?.conversations ?? [{ id: 'conv_main', title: 'Main cut', workspace_id: 'ws_film_1', output: 'film', aspect_ratio: '16:9' }];
    return void res.json({ available: true, default_conversation_id: list[0]?.id ?? 'conv_main', conversations: list });
  }
  res.json(await conversations.list(person, project));
}));
app.post('/studio-api/conversations', route(async (req, res) => {
  const person = await personFor(req);
  const project = await canonicalProjectId(person, req.body?.project);
  if (COLD_LOCAL) {
    const proj = await v2Store.loadProject(project);
    const created = { id: 'conv_' + randomUUID().slice(0, 8), title: String(req.body?.title || 'Cut'), workspace_id: req.body?.workspace_id || 'ws_film_1', output: req.body?.output || 'film', aspect_ratio: req.body?.aspect_ratio || '16:9' };
    if (proj) {
      proj.conversations = [...(proj.conversations || []), created];
      await v2Store.updateProjectMeta(project, {});
    }
    return void res.json({ conversation: created });
  }
  if (req.body?.from_conversation_id) {
    res.json(await conversations.deferOrConfigure(person, project, req.body.from_conversation_id, req.body));
    return;
  }
  res.json(await conversations.create(person, project, req.body || {}));
}));
app.get('/studio-api/projects', route(async (req, res) => {
  res.json({ projects: await listProjects(await personFor(req)) });
}));
app.post('/studio-api/projects', route(async (req, res) => {
  const person = await personFor(req);
  const name = typeof req.body?.name === 'string' ? req.body.name.trim() : '';
  if (!name || name.length > 120) throw fail(400, 'invalid_name');
  if (COLD_LOCAL || workspaceViews) {
    const made = await v2Store.createProject(name, toDeterministicUuid(person.id), person.id);
    return void res.json({ project_id: made.project_id, name: made.name });
  }
  const made = unwrap(await chatCtx(person, null).sa('story_atom_projects', { action: 'create', name }));
  if (!made?.project_id) throw fail(502, 'create_failed');
  await store.setProject(person.id, made.project_id, { created_at: new Date().toISOString() }).catch(() => {});
  invalidateProjectList(person.id);
  canonicalIdCache.set(`${person.id}:${made.project_id}`, made.project_id);
  res.json({ project_id: made.project_id, name: made.name ?? name });
}));
app.get('/studio-api/projects/:id', route(async (req, res) => {
  res.json(await findProject(await personFor(req), req.params.id));
}));
app.delete('/studio-api/projects/:id', route(async (req,res)=>{
  const person=await personFor(req);
  const project=await findProject(person,req.params.id);
  const rawConfirm=req.body?.confirm_project_id ?? project.project_id;
  const confirm=[project.project_id,project.identity_id,req.params.id].includes(rawConfirm)?project.project_id:rawConfirm;
  const out = await chatCtx(person,null).deleteProject(project.project_id,confirm);
  invalidateProjectList(person.id);
  res.json(out);
}));
app.patch('/studio-api/projects/:id', route(async (req, res) => {
  const person = await personFor(req);
  const project = await findProject(person, req.params.id);
  const patch = {};
  if (req.body && 'name' in req.body) patch.name = req.body.name;
  if (req.body && 'archived' in req.body) patch.archived = req.body.archived;
  if (COLD_LOCAL || workspaceViews) {
    await v2Store.updateProjectMeta(project.project_id, patch);
    return void res.json(await findProject(person, project.project_id));
  }
  await store.setProject(person.id, project.project_id, patch);
  invalidateProjectList(person.id);
  res.json(await findProject(person, project.project_id));
}));
app.post('/studio-api/projects/:id/opened', route(async (req, res) => {
  const person = await personFor(req);
  const project = await findProject(person, req.params.id);
  const opened_at = new Date().toISOString();
  if (COLD_LOCAL || workspaceViews) {
    await v2Store.updateProjectMeta(project.project_id, { opened_at });
    return void res.json({ opened_at });
  }
  await store.setProject(person.id, project.project_id, { opened_at });
  invalidateProjectList(person.id);
  res.json({ opened_at });
}));
// A project's cover as a short-lived link: the first https url in the media delivery answer, kept 240 s per person and media.
const coverCache = new Map();
const firstHttps = value => {
  if (typeof value === 'string') return /^https:\/\//.test(value) ? value : null;
  if (value && typeof value === 'object') for (const v of Object.values(value)) { const hit = firstHttps(v); if (hit) return hit; }
  return null;
};
app.get('/studio-api/projects/:id/cover', route(async (req, res) => {
  const person = await personFor(req);
  try {
    const project = await findProject(person, req.params.id);
    let coverId = project.cover_media_id;
    if (!coverId) {
      const opened = unwrap(await chatCtx(person, project.project_id).sa('story_atom_projects', { action: 'open', project_id: project.project_id }).catch(() => null));
      coverId = opened?.cover_media_id ?? opened?.cover?.media_id ?? null;
    }
    if (!coverId) return res.json({ url: null });
    const key = person.id + ':' + coverId;
    const held = coverCache.get(key);
    if (held && held.until > Date.now()) return res.json({ url: held.url });
    const result = await mediaTools(person, mcp).call('get_media_delivery', { project_id: project.project_id, media_id: coverId });
    const url = deliveryUrlOf(result) || firstHttps(result?.structuredContent) || firstHttps(result?._meta);
    if (url) coverCache.set(key, { url, until: Date.now() + 240000 });
    res.json({ url: url || null });
  } catch { if (!res.headersSent) res.json({ url: null }); }
}));
// The style reference sheet behind the header's Style pillar (conversations.styleReference), as a short-lived link delivered as the person.
app.get('/studio-api/projects/:id/style-reference', route(async (req, res) => {
  const person = await personFor(req);
  const project = await canonicalProjectId(person, req.params.id);
  const { media_id, style_line } = await conversations.styleReference(person, project, req.query.conversation_id ? String(req.query.conversation_id) : undefined);
  if (!media_id) return res.json({ url: null, style_line });
  const { url } = await deliveryLink(mediaTools(person, mcp), project, media_id);
  res.json({ url, style_line });
}));

registerComic(app, { personFor, mcp, recordCost, route, fail, env, store, db: studioDb });
// Phase 6 video editor: /studio-api/editor/* (studio/editor/routes.mjs; contract logs/p6-editor-contract.md). Data under .data/editor.
// In the cold local profile there is no Story Atom service: the editor lists the project's output workspaces from the Studio
// projection, as /studio-api/outputs/:project/workspaces does, instead of failing the request.
registerEditor(app, {
  personFor, mcp, recordCost, route, fail, env, dataDir: path.dirname(COSTS),
  deps: COLD_LOCAL ? {
    listWorkspaces: async (_tools, project) => {
      const proj = await v2Store.loadProject(project);
      if (!proj) throw fail(404, 'not_found');
      return (proj.outputs || []).map(({ id, name, output }) => ({ id, name, output, time_points: [] }));
    },
  } : {},
});

// ---------------------------------------------------------------- Phase 5: wallet, Higgsfield, spend approval, images
// Dev wallet: an append-only ledger per person (studio/wallet.mjs, .data/wallet). Test credits only; no payment provider.
const DATA = path.dirname(COSTS);
const wallet = money.wallet;
const prefs = money.prefs;
app.get('/studio-api/wallet', route(async (req, res) => {
  const person = await personFor(req);
  const s = await wallet.summary(person.id);
  res.json({ balance: s.balance, available: s.available, held: s.held, entries: s.entries.map(({ seq, at, type, label, amount, hold_id }) => ({ seq, at, type, label, amount, ...(hold_id ? { hold_id } : {}) })), requested_at: await wallet.lastRequest(person.id) });
}));
app.post('/studio-api/wallet/request', route(async (req, res) => {
  const person = await personFor(req);
  res.json(await wallet.requestCredits(person.id));
}));

// Higgsfield connection: Morpheus Wire owns the person's OAuth connection (/providers/*); the Studio only reads its
// status and starts its sign-in, as the person (their cloud token), from the homepage origin Morpheus allows.
async function providersCall(person, method, pathname) {
  const r = await fetch(SERVICES.mw.replace(/\/+$/, '') + '/providers' + pathname, {
    method, signal: AbortSignal.timeout(20000),
    headers: { Authorization: 'Bearer ' + await cloudToken(person), Origin: HOMEPAGE, ...(method === 'POST' ? { 'Content-Type': 'application/json' } : {}) },
    ...(method === 'POST' ? { body: '{}' } : {}),
  });
  const data = await r.json().catch(() => ({}));
  // Morpheus's own failure is reported as unavailable (502), never as the person's session ending (401).
  if (!r.ok) throw fail(502, 'providers_unavailable');
  return data;
}
// The person's own Higgsfield account, called by Morpheus Wire with their grant (higgsfieldAccount in studio/higgsfield.mjs).
// Not connected -> 409 payer_not_connected, which never reaches Higgsfield. Morpheus failures -> 502 providers_unavailable,
// retryable for 5xx, 408 and 429 so an image submit can retry with its idempotency key.
async function higgsfieldAccountCall(person, method, pathname, { body = null, idempotencyKey = null } = {}) {
  const r = await fetch(SERVICES.mw.replace(/\/+$/, '') + '/providers' + pathname, {
    method, signal: AbortSignal.timeout(60000),
    headers: {
      Authorization: 'Bearer ' + await cloudToken(person), Origin: HOMEPAGE,
      ...(body ? { 'Content-Type': 'application/json' } : {}), ...(idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : {}),
    },
    ...(body ? { body: JSON.stringify(body) } : {}),
  });
  const data = await r.json().catch(() => ({}));
  if (r.status === 404 && data?.error === 'provider_not_connected') throw Object.assign(fail(409, 'payer_not_connected'), { code: 'payer_not_connected' });
  if (!r.ok) throw Object.assign(fail(502, 'providers_unavailable'), { retryable: r.status >= 500 || r.status === 408 || r.status === 429 });
  return data;
}
const higgsfieldAccountClient = higgsfieldAccount({ call: higgsfieldAccountCall });
const higgsfieldStatus = async person => {
  const [list, pref] = await Promise.all([providersCall(person, 'GET', '/connections'), prefs.get(person.id)]);
  const hf = (list.providers || []).find(p => p.id === 'higgsfield');
  return { configured: Boolean(list.configured && hf), connected: Boolean(hf?.connection), available: true, use_subscription: pref.use_subscription };
};
// Status reads degrade to "unavailable" (200) when Morpheus /providers is down, so the page load logs no 502.
const higgsfieldStatusSafe = async person => {
  try { return await higgsfieldStatus(person); } catch (e) {
    if (e?.status !== 502 || e?.message !== 'providers_unavailable') throw e;
    const pref = await prefs.get(person.id);
    return { configured: false, connected: false, available: false, use_subscription: pref.use_subscription };
  }
};
app.get('/studio-api/higgsfield', route(async (req, res) => { res.json(await higgsfieldStatusSafe(await personFor(req))); }));
app.post('/studio-api/higgsfield/connect', route(async (req, res) => {
  const person = await personFor(req);
  const { url } = await providersCall(person, 'POST', '/higgsfield/start');
  if (typeof url !== 'string' || !/^https:\/\//.test(url)) throw fail(502, 'connect_unavailable');
  res.json({ url });
}));
app.post('/studio-api/higgsfield/preference', route(async (req, res) => {
  const person = await personFor(req);
  await prefs.set(person.id, { use_subscription: req.body?.use_subscription, ...(req.body?.use_subscription === false ? { payer: 'wallet' } : req.body?.use_subscription === true ? { payer: 'higgsfield' } : {}) });
  res.json(await higgsfieldStatusSafe(person));
}));

// Provider picker: who pays for generation. The wallet is always there; Higgsfield and Runway are the person's own
// accounts, connected through the same Morpheus /providers sign-in the homepage Connectors page uses. Credits stay
// null until Morpheus reports a provider's remaining balance.
const MEDIA = [{ id: 'higgsfield', name: 'Higgsfield' }, { id: 'runway', name: 'Runway' }];
app.get('/studio-api/providers', route(async (req, res) => {
  const person = await personFor(req);
  const pref = await prefs.get(person.id);
  let list = null;
  try { list = await providersCall(person, 'GET', '/connections'); } catch (e) { if (e?.status !== 502) throw e; }
  res.json({
    payer: pref.payer,
    available: Boolean(list),
    providers: MEDIA.map(m => {
      const p = (list?.providers || []).find(x => x.id === m.id);
      return { id: m.id, name: m.name, configured: Boolean(list?.configured && p), connected: Boolean(p?.connection), credits: null };
    }),
  });
}));
app.post('/studio-api/providers/:id/connect', route(async (req, res) => {
  const person = await personFor(req);
  if (!MEDIA.some(m => m.id === req.params.id)) throw fail(400, 'invalid_provider');
  const { url } = await providersCall(person, 'POST', '/' + req.params.id + '/start');
  if (typeof url !== 'string' || !/^https:\/\//.test(url)) throw fail(502, 'connect_unavailable');
  res.json({ url });
}));
app.post('/studio-api/providers/payer', route(async (req, res) => {
  const person = await personFor(req);
  const payer = req.body?.payer;
  if (!PAYERS.includes(payer)) throw fail(400, 'invalid_payer');
  res.json(await prefs.set(person.id, { payer }));
}));
// Credits for one provider, { credits, reason? }. Higgsfield's live credits come through Morpheus Wire with the person's own
// grant; null with a reason when they are not connected or Morpheus is unavailable. Runway has no balance endpoint.
app.get('/studio-api/providers/:id/balance', route(async (req, res) => {
  const person = await personFor(req);
  if (!MEDIA.some(m => m.id === req.params.id)) throw fail(400, 'invalid_provider');
  const status = req.params.id === 'higgsfield' ? await higgsfieldStatusSafe(person) : null;
  try {
    res.json(await providerBalance(req.params.id, {
      connected: Boolean(status?.connected), available: status ? status.available : true, account: higgsfieldAccountClient, person,
    }));
  } catch (e) {
    if (e?.status === 502) return res.json({ credits: null, reason: 'providers_unavailable' });
    throw e;
  }
}));

// Wave approval (studio/waves.mjs): the press ticket is minted and kept here, keyed by person + wave. It can be
// pressed from the person's click on the chat card (these routes, optional UI) or conversationally by the chat / an
// external agent through ctx.runWave. Payment does not gate or track waves (Nik, audit B2): no payer check runs
// before a preview or a press, and no wallet hold is made when one lands - generation runs on the person's own
// connected services through Morpheus Wire, and the estimate stays information only (cost_info).
// The provider every item runs on: the one named on the request, else the person's selection in the provider picker (studio_prefs.payer).
const waves = createWaveApprovals({
  call: (person, name, args) => mcp(person, 'sdk').then(c => c.call(name, args)),
  providerOf: async (person, named) => resolveProvider(named, (await prefs.get(person.id)).payer),
});
app.post('/studio-api/waves/preview', route(async (req, res) => {
  res.json(await waves.preview(await personFor(req), req.body || {}));
}));
/** Prepares an approved wave's items on its provider (waves.mjs prepareWaveItems). */
function prepareWaveItems(person, project_id, wave_id, { provider = 'wallet' } = {}) {
  return prepareItems({ tools: mediaTools(person, mcp), project_id, wave_id, provider });
}
/** After a wave is approved (or run): its items are prepared. No cost record and no wallet hold: payment is not
 * tracked on waves (Nik, audit B2) - it returns only once the whole flow works end to end. */
async function afterWaveApproved(person, body, out) {
  // An approved wave runs only once each item is prepared (Morpheus Wire prepare_wave_item); the queue then submits them. Loop 8: an
  // approved references wave admitted no jobs because nothing prepared its items. Done here, in the background, item by item.
  if (/approved/i.test(String(out.outcome ?? out.state ?? '')) && out.wave_id) {
    return prepareWaveItems(person, body?.project_id ?? out.project_id, out.wave_id, { provider: out.provider }).catch(() => null);
  }
  return null;
}
app.post('/studio-api/waves/approve', route(async (req, res) => {
  const person = await personFor(req);
  const started = Date.now();
  const out = await waves.approve(person, req.body || {});
  const first = await afterWaveApproved(person, req.body || {}, out, started);
  res.json(first?.fix ? { ...out, outcome: 'failed', error: first.code, fix: first.fix } : out);
}));

// Chat images (studio/images.mjs): GPT Image 2.5 Flare. The saved payer decides the billing and the account: the wallet is
// held and settled on the Studio's business key, or the person's own Higgsfield account is charged through Morpheus Wire with
// no wallet debit and no business key. The chat only creates a pending
// request; the payer is read again, and any hold made, on the person's Approve press.
const resolveRefs = async (person, project, ids) => Promise.all(ids.map(async media_id => {
  const result = await mediaTools(person, mcp).call('get_media_delivery', { project_id: project, media_id });
  const url = result?._meta?.delivery_url || firstHttps(result?.structuredContent) || firstHttps(result?._meta);
  if (!url) throw fail(502, 'reference_unavailable');
  return url;
}));
// The saved payer and whether it can serve this person now. Wallet: the business key is set. Higgsfield: the person has
// connected Higgsfield through Morpheus Wire. The business key never stands in for a person's own account.
// Every card, the cast edit included, runs on the provider selected in the account (chat-13, D2).
const imagePayer = async (user, person) => {
  const { payer } = await prefs.get(user);
  if (payer !== 'higgsfield') return { payer, usable: Boolean(env.HIGGSFIELD_API_KEY || env.REPLICATE_API_TOKEN) };
  return { payer, usable: Boolean(person) && (await higgsfieldStatus(person)).connected };
};
const images = createImages({
  dir: DATA, wallet, resolveRefs, record: entry => recordCost(entry), store: money.images,
  upload: (person, project, file) => uploadMedia(mediaTools(person, mcp), project, file),
  higgsfield: env.HIGGSFIELD_API_KEY ? higgsfieldClient({ key: env.HIGGSFIELD_API_KEY }) : null, reserve: Number(env.STUDIO_IMAGE_RESERVE) || 5,
  // The Higgsfield payer runs as a Morpheus Wire provider job on the person's own grant (images.mjs runJob).
  mw: (person, name, args) => mediaTools(person, mcp).call(name, args),
  jobRoute: jobRouteFrom(env),
  // The person's Approve press on Morpheus Wire (server env SERVICE_TOKEN). Without it the Higgsfield payer is refused before any card.
  // tokenOf: the person's cloud token (the one their Morpheus Wire calls carry), from which Morpheus Wire reads the press owner.
  press: env.SERVICE_TOKEN ? makeJobPress({ origin: SERVICES.mw, serviceToken: env.SERVICE_TOKEN, tokenOf: cloudToken }) : null,
  payerOf: imagePayer,
});
app.get('/studio-api/images/:id', route(async (req, res) => {
  res.json(await images.get((await personFor(req)).id, req.params.id));
}));
app.post('/studio-api/images/:id/approve', route(async (req, res) => {
  const person = await personFor(req);
  res.json(await images.approve(person.id, req.params.id, { person: livePerson(person), manifest_hash: req.body?.manifest_hash }));
}));
app.post('/studio-api/images/:id/decline', route(async (req, res) => {
  const person = await personFor(req);
  res.json(await images.decline(person.id, req.params.id, { person: livePerson(person) }));
}));
app.get('/studio-api/images/:id/file', route(async (req, res) => {
  const file = await images.filePath((await personFor(req)).id, req.params.id);
  await sendImageFile(res, file);
}));
app.get('/studio-api/explore/:id', route(async (req, res) => {
  const file = await exploreFile({ person: (await personFor(req)).id, id: req.params.id, store: money.explore });
  if (!file) throw fail(404, 'not_found');
  await sendImageFile(res, file);
}));
app.post('/studio-api/explore/:id/presented', route(async (req, res) => {
  const person = await personFor(req);
  const file = await exploreFile({ person: person.id, id: req.params.id, store: money.explore });
  if (!file) throw fail(404, 'not_found');
  res.json({ ok: true, presentation_id: 'pres_' + randomUUID().replace(/-/g, '').slice(0, 16) });
}));
// The person's Approve press on a reviewable card (studio/card-decision.mjs): written to the story here, with no chat turn.
// It runs beside a reply that is still going; the chat's next turn reads the decision from the conversation. (Not this is the
// person's own chat message with the card's stamp: card_reject on POST /studio-api/chat.)
app.post('/studio-api/cards/approve', route(async (req, res) => {
  const person = await personFor(req);
  const body = req.body || {};
  const project = await canonicalProjectId(person, String(body.project || ''));
  const conversation = await conversations.resolve(person, project, body.conversation_id);
  const runtime = runtimeFor(person, project, conversation);
  try {
    const out = await approveOnCard({ ctx: chatCtx(person, project, runtime), store: runtime.store, user: person.id, project, body, runTool });
    invalidateStoryCache(project);
    logLine({ kind: 'card_decision', project, decision: out.decision, card: out.card, already: Boolean(out.already) });
    res.json(out);
  } catch (error) {
    logLine({ kind: 'card_decision_failed', project, error: error.message, detail: error.detail ?? null });
    throw error;
  }
}));
// Graph enrichment (studio/skills/graph-enrichment): the build starts it by itself; this reruns it (force) or reads where it is.
app.post('/studio-api/enrich', route(async (req, res) => {
  const person = await personFor(req);
  const body = req.body || {};
  const project = await canonicalProjectId(person, String(body.project || ''));
  res.status(202).json(await skillOps.enrichment(person, project).start({ force: body.force === true }));
}));
app.get('/studio-api/enrich', route(async (req, res) => {
  const person = await personFor(req);
  const project = await canonicalProjectId(person, String(req.query.project || ''));
  res.json(skillOps.enrichment(person, project).status());
}));
// "Generate the rest" (studio/fill-rest.mjs): first picture cards for every parent cast member and place still missing one, then
// the references wave's approval card. It runs in the background (every remaining picture outlasts a request); one run per person and
// project at a time, and GET reports whether it is still going so the page refreshes the chat until it ends.
const fillRestRuns = new Map();
app.post('/studio-api/fill-rest', route(async (req, res) => {
  const person = await personFor(req);
  const body = req.body || {};
  const project = await canonicalProjectId(person, String(body.project || ''));
  const conversation = await conversations.resolve(person, project, body.conversation_id);
  const key = person.id + ':' + project;
  if (fillRestRuns.has(key)) return res.status(409).json({ error: 'fill_rest_running' });
  const runtime = runtimeFor(person, project, conversation);
  const run = fillRest({ ctx: chatCtx(person, project, runtime), store: runtime.store, user: person.id, project, runTool })
    .then(out => logLine({ kind: 'fill_rest', project, made: out.made.length, failed: out.made.filter(m => !m.ok).length, remaining: out.remaining, wave: out.wave?.ok ?? null }))
    .catch(error => logLine({ kind: 'fill_rest_failed', project, error: error.message }))
    .finally(() => fillRestRuns.delete(key));
  fillRestRuns.set(key, run);
  res.status(202).json({ started: true });
}));
app.get('/studio-api/fill-rest', route(async (req, res) => {
  const person = await personFor(req);
  const project = await canonicalProjectId(person, String(req.query.project || ''));
  res.json({ running: fillRestRuns.has(person.id + ':' + project) });
}));
// A picture the person dropped on a character, place or prop in the graph (studio/node-picture.mjs): uploaded first through
// POST /studio-api/attachments, then made that node's identity picture here, with no chat turn.
app.post('/studio-api/nodes/picture', route(async (req, res) => {
  const person = await personFor(req);
  const body = req.body || {};
  const project = await canonicalProjectId(person, String(body.project || ''));
  const conversation = await conversations.resolve(person, project, body.conversation_id);
  const runtime = runtimeFor(person, project, conversation);
  try {
    const out = await pictureOnNode({ ctx: chatCtx(person, project, runtime), store: runtime.store, files: store, user: person.id, project, body, runTool });
    logLine({ kind: 'node_picture', project, node: out.node, node_kind: out.kind, media_id: out.media_id });
    res.json(out);
  } catch (error) {
    logLine({ kind: 'node_picture_failed', project, error: error.message, detail: error.detail ?? null });
    if (!res.headersSent && error.status) return res.status(error.status).json({ error: error.message, ...(error.detail ? { detail: error.detail } : {}) });
    throw error;
  }
}));
// A node renamed with the pencil in the graph's details panel (studio/node-rename.mjs): the graph edit's rename, run here as the person
// with no chat turn; the story context the chat reads is dropped so its next turn sees the new name.
app.post('/studio-api/nodes/rename', route(async (req, res) => {
  const person = await personFor(req);
  const body = req.body || {};
  const project = await canonicalProjectId(person, String(body.project || ''));
  const conversation = await conversations.resolve(person, project, body.conversation_id);
  const runtime = runtimeFor(person, project, conversation);
  try {
    const out = await renameNode({ ctx: chatCtx(person, project, runtime), store: runtime.store, user: person.id, project, body, graphEdit });
    invalidateStoryCache(project);
    logLine({ kind: 'node_rename', project, node: out.node });
    res.json(out);
  } catch (error) {
    logLine({ kind: 'node_rename_failed', project, error: error.message, detail: error.detail ?? null });
    if (!res.headersSent && error.status) return res.status(error.status).json({ error: error.message, ...(error.detail ? { detail: error.detail } : {}) });
    throw error;
  }
}));
// Two characters marked as one person by dragging one onto the other in the graph, and one unlinked again from the details panel
// (studio/node-merge.mjs): the graph edit's alias and unalias, run here as the person with no chat turn; the story context the chat
// reads is dropped so its next turn sees who is who.
//   POST /studio-api/nodes/merge   { project, conversation_id, node, into } -> { merged: true, node, into, tell }
//   POST /studio-api/nodes/unmerge { project, conversation_id, node }       -> { unmerged: true, node, tell }
for (const [path, run, kind] of [['/studio-api/nodes/merge', mergeNodes, 'node_merge'], ['/studio-api/nodes/unmerge', unmergeNodes, 'node_unmerge']]) {
  app.post(path, route(async (req, res) => {
    const person = await personFor(req);
    const body = req.body || {};
    const project = await canonicalProjectId(person, String(body.project || ''));
    const conversation = await conversations.resolve(person, project, body.conversation_id);
    const runtime = runtimeFor(person, project, conversation);
    try {
      const out = await run({ ctx: chatCtx(person, project, runtime), store: runtime.store, user: person.id, project, body, graphEdit });
      invalidateStoryCache(project);
      logLine({ kind, project, node: out.node, ...(out.into ? { into: out.into } : {}) });
      res.json(out);
    } catch (error) {
      logLine({ kind: `${kind}_failed`, project, error: error.message, detail: error.detail ?? null });
      if (!res.headersSent && error.status) return res.status(error.status).json({ error: error.message, ...(error.detail ? { detail: error.detail } : {}) });
      throw error;
    }
  }));
}

if ((COLD_LOCAL || runtimePgSql) && v2Adapters.runtimeDispatcher?.createRuntimeDispatcher && v2Adapters.runtimeHttp?.createHttpHandler) {
  const vaultMasterKey = resolveVaultMasterKeyHex(env);
  const runtimeV2Ports = { story: publicStoryPort,
    skills: v2Adapters.skills?.createFoundryRegistry && v2Adapters.runtimeDispatcher?.createSkillsFoundryPort
      ? v2Adapters.runtimeDispatcher.createSkillsFoundryPort({foundry:v2Adapters.skills.createFoundryRegistry(),
          ...(v2Adapters.runtimeDispatcher.createSkillsProjectResolver?.({storyReadPort,sql:runtimePgSql}) ?? {})}) : null,
    spatial: createSpatialHostPort({ store: v2Store, mediaContext: mediaHost.mediaContext }) };
  const {CallMeshAgentHostAdapter} = await import('@morpheus/runtime/agent-host/callmesh');
  runtimeV2Ports.callmesh = new CallMeshAgentHostAdapter({
    stateDir: path.join(path.dirname(COSTS), 'callmesh-sessions'),
    probeDaemon: async () => {
      const port = Number(env.MORPHEUS_CALLMESH_LOOPBACK_PORT);
      if (!Number.isInteger(port) || port < 1 || port > 65535) return false;
      const result = await fetch('http://127.0.0.1:' + port + '/health',
        {redirect: 'error', signal: AbortSignal.timeout(1200)});
      if (!result.ok) return false;
      const health = await result.json();
      return health.status === 'ok' && Number.isInteger(health.registeredActions) && Number.isInteger(health.activeSessions);
    },
  });
  runtimeV2Ports.media = createMediaRuntimePort({ store: v2Store, enabled: Boolean(mediaHost.mediaExecution) });
  const runtimeDispatcher = v2Adapters.runtimeDispatcher.createRuntimeDispatcher({
    sql: runtimePgSql,
    masterKey: vaultMasterKey,
    v2Ports: runtimeV2Ports,
  });
  const runtimeHttpHandler = v2Adapters.runtimeHttp.createHttpHandler({
    dispatcher: runtimeDispatcher,
    v2Ports: runtimeV2Ports,
    authenticateRequest: async (req) => {
      const person = await personFor(req).catch(() => null);
      if (!person) return null;
      const uuid = toDeterministicUuid(person.id);
      return {
        ownerAuthId: uuid,
        principalId: uuid,
        authorizeProject: async (id) => {
          try {
            return await v2CanonicalProjectId(person, id) === id;
          } catch (error) {
            if (error?.status === 403 || error?.status === 404) return false;
            throw error;
          }
        },
      };
    },
  });
  app.use('/v1', (req, res) => {
    const origUrl = req.url;
    req.url = '/v1' + origUrl;
    void runtimeHttpHandler(req, res).catch(() => {
      if (!res.headersSent) res.status(500).json({ error: 'runtime_error' });
    });
  });
}

if (COLD_LOCAL) {
  // STUDIO_DIST_DIR lets a branch build be served and tested without replacing the dist/ a running Studio serves.
  const distDir = env.STUDIO_DIST_DIR ? path.resolve(env.STUDIO_DIST_DIR) : path.join(STUDIO_ROOT, 'dist');
  const coldCsp = [
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "media-src 'self' data: blob:",
    "connect-src 'self' http://127.0.0.1:* http://localhost:*",
    "frame-ancestors 'none'",
  ].join('; ');

  app.use((_req, res, next) => {
    res.setHeader('Content-Security-Policy', coldCsp);
    next();
  });

  app.get('/api/config', (req, res) => {
    const origin = `http://${req.get('host') || `127.0.0.1:${PORT}`}`;
    res.json({
      supabaseUrl: origin,
      supabaseKey: 'sb_publishable_local_cold',
      termsVersion: '1',
      termsAgreement: 'I agree',
      teamDomain: 'morpheuswire.io',
      devNoAuth: DEV_NO_AUTH,
      release: {
        version: '0.5.0',
        fileName: 'MorpheusWire.exe',
        sizeBytes: null,
        sha256: null,
        platform: 'windows',
        available: false,
      },
    });
  });

  app.get('/api/me', (_req, res) => {
    res.json({
      email: DEV_PERSON.email,
      createdAt: '2026-11-01T00:00:00Z',
      lastSignInAt: new Date().toISOString(),
      team: false,
      accepted: true,
      acceptances: [{ version: '1', sha256: 'local', acceptedAt: '2026-11-01T00:00:00Z', ip: null }],
      downloads: [],
    });
  });

  app.get('/api/terms/:version', (req, res) => {
    res.json({
      version: req.params.version || '1',
      title: 'Beta terms',
      lines: ['Internal preview access'],
      sha256: 'local',
      publishedAt: '2026-11-01T00:00:00Z',
    });
  });

  app.post('/oauth/session', (_req, res) => {
    res.json({ access_token: 'local_cold_session_token', expires_in: 3600 });
  });

  app.get('/auth/v1/user', (_req, res) => {
    res.json({ id: DEV_PERSON.id, email: DEV_PERSON.email, aud: 'authenticated', email_confirmed_at: '2026-11-01T00:00:00Z' });
  });

  if (fs.existsSync(path.join(distDir, 'index.html'))) {
    app.use(express.static(distDir, { index: false }));
    app.get(/^(?!\/api\/|\/studio-api(?:\/|$)|\/v1(?:\/|$)|\/v2(?:\/|$)).*/, (_req, res) => {
      res.sendFile(path.join(distDir, 'index.html'));
    });
  }
}

// With no sign-in (local dev) the API listens on this machine's loopback only, never on the network (security review: it listened on
// every interface); signed-in it listens as before.
const listening = () => console.log(JSON.stringify({ studio: 'listening', port: PORT, homepage: HOMEPAGE, model: CHAT_MODEL, effort: CHAT_EFFORT, ...(DEV_NO_AUTH ? { host: 'loopback' } : {}), ...(COLD_LOCAL ? { cold_local: true, pg: Boolean(localPgSql) } : {}) }));
const server = DEV_NO_AUTH ? app.listen(PORT, '127.0.0.1', listening) : app.listen(PORT, listening);
server.requestTimeout = 0;
server.headersTimeout = 60_000;
// The IPv6 loopback too, so "localhost" works whichever address it resolves to; a machine without IPv6 keeps the IPv4 one.
const server6 = DEV_NO_AUTH ? app.listen(PORT, '::1').on('error', () => undefined) : null;
if (server6) {
  server6.requestTimeout = 0;
  server6.headersTimeout = 60_000;
}

// A deploy swap sends SIGTERM: no new chat turn starts, running turns get 25 s, then the rest are cut (each keeps its partial answer).
let shuttingDown = false;
process.on('SIGTERM', () => {
  if (shuttingDown) return;
  shuttingDown = true;
  drain.drain().finally(() => { server.close(); server6?.close(); process.exit(0); });
});

