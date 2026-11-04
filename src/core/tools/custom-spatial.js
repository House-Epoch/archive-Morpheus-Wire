// Custom world and custom scene: an outside agent takes the writer's seat in the same loops the service's own writer runs.
// Regular runs stay on that writer, in-process and async, and never come through here. A session lives between an agent's turns
// as a sealed token the agent carries, so nothing is stored until it says DONE, and a service restart loses nothing. The build
// itself waits in its SpatialLang job, which lapses an hour after its last turn. There is no lock: the first writer to finish wins.
import { createHmac, timingSafeEqual } from 'node:crypto';
import { gunzipSync, gzipSync } from 'node:zlib';
import { z } from 'zod';
import { nodeId, projectId, timePoint, workspaceId } from '../ids.js';
import { hasFreshWorld, newWorldState, openWorld, runningWorlds, storeWorld, WORLD_ROUNDS, worldInputs, worldShots, worldTurn } from '../execution/spatial-world.js';
import { boardPlace, castOf, momentsOf, newSceneState, openScene, runningScenes, SCENE_ROUNDS, SCENE_SLOT, sceneShots, sceneTurn, storeScene, storedWorldOf } from '../execution/spatial-scene.js';
import { composePreStoryboardInputs } from './execution.js';

const SESSION_MS = 60 * 60 * 1000;

const refuse = (code, status, message) => Object.assign(new Error(`${code}: ${message}`), { code, status, public: true });

const secret = (ctx) => {
  if (!ctx.config?.serviceToken) throw refuse('custom_not_ready', 503, 'Custom sessions are not set up on this service.');
  return createHmac('sha256', ctx.config.serviceToken).update('custom-spatial-session').digest();
};
const markOf = (key, body) => createHmac('sha256', key).update(body).digest();

export function sealSession(ctx, session) {
  const body = gzipSync(JSON.stringify({ expires_at: Date.now() + SESSION_MS, ...session })).toString('base64url');
  return `${body}.${markOf(secret(ctx), body).toString('base64url')}`;
}

function openSession(ctx, sealed, { kind, project_id, workspace_id }) {
  const invalid = () => refuse('custom_session_invalid', 400, 'This session is not valid here. Start again.');
  const [body, mark, extra] = String(sealed).split('.');
  if (!body || !mark || extra !== undefined) throw invalid();
  const want = markOf(secret(ctx), body), given = Buffer.from(mark, 'base64url');
  if (given.length !== want.length || !timingSafeEqual(given, want)) throw invalid();
  const session = JSON.parse(gunzipSync(Buffer.from(body, 'base64url')).toString());
  if (session.kind !== kind || session.owner !== ctx.owner || session.project_id !== project_id || session.workspace_id !== workspace_id) throw invalid();
  if (session.expires_at <= Date.now()) throw refuse('custom_session_expired', 410, 'This session has expired. Start again.');
  return session;
}

const assertOn = (ctx, project_id) => {
  if (!ctx.spatial || (ctx.worldProjects && !ctx.worldProjects.has(project_id))) throw refuse('worlds_off', 409, 'Worlds are not on for this project.');
};

// The loops speak the writer's API; an agent reads the same words and pictures as text and image blocks.
const spoken = (content) => ({
  say: content.filter((c) => c.type === 'input_text').map((c) => c.text).join('\n\n'),
  blocks: content.filter((c) => c.type === 'input_image').map((c) => {
    const [, mimeType, data] = /^data:([^;]+);base64,(.*)$/s.exec(c.image_url);
    return { type: 'image', data, mimeType };
  }),
});

function reply(ctx, session, turn, extra = {}) {
  const { say, blocks } = spoken(turn.content);
  const sealed = sealSession(ctx, { ...session, expires_at: undefined });
  return {
    summary: turn.shots ? 'Here is the look. Answer with a new jsx block, or DONE.' : 'Waiting on your next answer.',
    data: { project_id: session.project_id, status: turn.shots ? 'look' : 'writing', session: sealed, expires_at: Date.now() + SESSION_MS, rounds_left: session.limit - session.rounds, say, ...extra },
    blocks,
  };
}

const assertLive = async (ctx, session) => {
  const bundle = await ctx.spatial.bundle(session.job).catch(() => null);
  if (!bundle) throw refuse('custom_session_lost', 410, 'This build is gone. Start again.');
};

// Finishing stores into the same slots as a regular run, unless someone else got there first. The job ends either way.
async function finish(ctx, session, { running, key, exists, store }) {
  try {
    if (running.has(key)) throw refuse(exists.code, 409, 'Another writer is building this right now.');
    const run = (async () => {
      if (await exists.now()) throw refuse(exists.code, 409, exists.message);
      return store();
    })().finally(() => running.delete(key));
    running.set(key, run);
    return await run;
  } finally {
    await ctx.spatial.remove(session.job).catch(() => {});
  }
}

const needs = (what) => refuse('custom_input_missing', 400, `Send ${what}.`);

export async function customWorld(ctx, { project_id, workspace_id, node, session: sealed, reply: text }) {
  if (!sealed && !node) throw needs('node to start, or session and reply to continue');
  if (sealed && !text) throw needs('reply with the session');
  assertOn(ctx, project_id);
  secret(ctx);
  const linksOf = async (of) => (await ctx.repo.media(ctx.owner, 'node_links', { project_id, node: of })).links ?? [];
  if (!sealed) {
    const links = await linksOf(node);
    if (hasFreshWorld(links)) throw refuse('world_exists', 409, 'This place already has a world. Unlink it first to replace it.');
    const { location, reference } = await worldInputs(ctx, { project_id, workspace_id, node, links });
    const scope = '/world/' + node;
    const job = await ctx.spatial.create();
    const opened = await openWorld(ctx.spatial, job, { location, scope, reference });
    const session = { kind: 'world', owner: ctx.owner, project_id, workspace_id, node, scope, job, rounds: 0, limit: WORLD_ROUNDS, state: newWorldState() };
    const { data, blocks } = reply(ctx, session, { content: opened.content }, { instructions: opened.instructions });
    return { summary: 'Custom world started. Answer with a jsx block.', data, blocks };
  }
  const session = openSession(ctx, sealed, { kind: 'world', project_id, workspace_id });
  await assertLive(ctx, session);
  session.rounds++;
  const { state, job, scope } = session;
  const turn = await worldTurn({ client: ctx.spatial, jobId: job, scope, state, text });
  const spent = session.rounds >= session.limit;
  if (!turn.finished && !spent) return reply(ctx, session, turn);
  if (!state.looked) {
    await ctx.spatial.remove(job).catch(() => {});
    throw refuse('world_not_made', 422, `No clean world after ${session.rounds} rounds. Start again.`);
  }
  const stored = await finish(ctx, session, {
    running: runningWorlds,
    key: project_id + '|' + session.node,
    exists: { code: 'world_exists', message: 'Another writer finished this place first.', now: async () => hasFreshWorld(await linksOf(session.node)) },
    store: async () => storeWorld(ctx, { project_id, workspace_id, node: session.node, made: { ...await worldShots(ctx.spatial, job, scope, state.camera), bundle: await ctx.spatial.bundle(job), rounds: session.rounds, lintRounds: state.lintRounds, lookRounds: state.lookRounds, finished: Boolean(turn.finished) } }),
  });
  return { summary: 'Custom world stored as this place\'s world.', data: { project_id, status: 'finished', finished: Boolean(turn.finished), node: session.node, stored } };
}

export async function customScene(ctx, { project_id, workspace_id, time_point, session: sealed, reply: text }) {
  if (!sealed && !time_point) throw needs('time_point to start, or session and reply to continue');
  if (sealed && !text) throw needs('reply with the session');
  assertOn(ctx, project_id);
  secret(ctx);
  const boardOf = async (at) => composePreStoryboardInputs(await ctx.storyAtom.boardInputs(ctx.owner, { project_id, workspace_id, time_point: at }), ctx.videoSliceAuditor ?? null);
  const hasScene = async (board) => ((await ctx.repo.media(ctx.owner, 'node_links', { project_id, node: board })).links ?? []).some((l) => l.slot === SCENE_SLOT && !l.is_stale);
  if (!sealed) {
    const bi = await boardOf(time_point);
    const place = boardPlace(bi);
    if (!place || !bi.node) throw refuse('board_missing', 404, 'No board with a place at this time point.');
    if (await hasScene(bi.node)) throw refuse('scene_exists', 409, 'This board already has a scene. Unlink it first to replace it.');
    const bundle = await storedWorldOf(ctx, project_id, place);
    if (!bundle) throw refuse('world_missing', 409, 'This board\'s place has no world yet. Build it first with custom_world.');
    const scope = '/world/' + place;
    const job = await ctx.spatial.create(bundle);
    const moments = momentsOf(bi);
    const opened = await openScene(ctx.spatial, job, { scope, cast: castOf(bi), moments });
    const session = { kind: 'scene', owner: ctx.owner, project_id, workspace_id, time_point, board: bi.node, count: moments.length, job, rounds: 0, limit: SCENE_ROUNDS, state: newSceneState() };
    const { data, blocks } = reply(ctx, session, { content: opened.content }, { instructions: opened.instructions });
    return { summary: 'Custom scene started. Answer with a jsx block.', data, blocks };
  }
  const session = openSession(ctx, sealed, { kind: 'scene', project_id, workspace_id });
  await assertLive(ctx, session);
  session.rounds++;
  const { state, job, count } = session;
  const turn = await sceneTurn({ client: ctx.spatial, jobId: job, count, state, text });
  const spent = session.rounds >= session.limit;
  if (!turn.finished && !spent) return reply(ctx, session, turn);
  if (!state.looked) {
    await ctx.spatial.remove(job).catch(() => {});
    throw refuse('scene_not_made', 422, `No staged scene after ${session.rounds} rounds. Start again.`);
  }
  const bi = await boardOf(session.time_point);
  const legend = await finish(ctx, session, {
    running: runningScenes,
    key: project_id + '|' + session.board,
    exists: { code: 'scene_exists', message: 'Another writer finished this board first.', now: () => hasScene(session.board) },
    store: async () => storeScene(ctx, { project_id, workspace_id, bi, made: { ...await sceneShots(ctx.spatial, job, count), jsx: state.jsx, rounds: session.rounds, looks: state.looks, finished: Boolean(turn.finished) } }),
  });
  return { summary: 'Custom scene stored as this board\'s scene.', data: { project_id, status: 'finished', finished: Boolean(turn.finished), board: session.board, legend } };
}

const write = { bucket: 'media_drive', scope: ['projects:write', 'media:write'], mutation: true, render: 'json', openWorld: true };
const turn = { session: z.string().min(1).max(400000).optional(), reply: z.string().min(1).max(200000).optional() };
const where = { project_id: projectId, workspace_id: workspaceId };

export const CUSTOM_TOOLS = [
  { ...write, name: 'custom_world', title: 'Build a location\'s 3D world yourself',
    description: 'An outside agent builds a location\'s 3D world in the same loop the service\'s own writer runs. Called with node, it starts and returns instructions and the location. ' +
      'Called with session and reply, it takes the agent\'s answer (a jsx block, CAMERA x y, or DONE) and returns the lint report, or tagged pictures and their legend, with a new session for the next turn. ' +
      'DONE stores it as the place\'s world, and regular runs then use it. Free to make. A session lapses an hour after its last turn. Refused when the place already has a fresh world.',
    input: z.object({ ...where, node: nodeId.optional(), ...turn }).strict(), run: customWorld },
  { ...write, name: 'custom_scene', title: 'Stage a board\'s scene yourself',
    description: 'An outside agent stages a storyboard\'s scene in its place\'s stored world, in the same loop the service\'s own writer runs. Called with a time point of the board, it starts and returns instructions, the built place, the cast and the moments. ' +
      'Called with session and reply, it takes the agent\'s answer (a jsx block or DONE) and returns one tagged snapshot per moment with what is in each, and a new session for the next turn. ' +
      'DONE stores the snapshots as the board\'s guide frames, and regular runs then use them. Free to make. A session lapses an hour after its last turn. Refused when the board already has a fresh scene or its place has no world.',
    input: z.object({ ...where, time_point: timePoint.optional(), ...turn }).strict(), run: customScene },
];
