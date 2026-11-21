// Custom world and custom scene: an outside agent takes the writer's seat in the same loops the service's own writer runs.
// Regular runs stay on that writer, in-process and async, and never come through here. A session lives between an agent's turns
// as a sealed token the agent carries, so nothing is stored until it says DONE, and a service restart loses nothing. The build
// itself waits in its SpatialLang job, which lapses an hour after its last turn. There is no lock: the first writer to finish wins.
// An edit opens the stored world or scene in a new session. Finishing a changed one replaces the old, and what was painted from
// the old goes stale through Story Atom, so a rebuild wave remakes it. An edit whose base changed meanwhile is refused.
import { createHmac, timingSafeEqual } from 'node:crypto';
import { gunzipSync, gzipSync } from 'node:zlib';
import { z } from 'zod';
import { nodeId, projectId, timePoint, workspaceId } from '../ids.js';
import { hasFreshWorld, newWorldState, openWorld, runningWorlds, storeWorld, unpackJson, WORLD_ROUNDS, WORLD_SLOTS, worldGraphBasis, worldInputs, worldLook, worldShots, worldTurn } from '../execution/spatial-world.js';
import { boardPlace, castOf, momentsOf, newSceneState, openScene, OUTLINE_SLOT, runningScenes, SCENE_ROUNDS, SCENE_SLOT, sceneIsCurrent, sceneShots, sceneTurn, storeScene, storedWorldOf, worldLinkOf } from '../execution/spatial-scene.js';
import { bytesOf } from '../compose/service.js';
import { composePreStoryboardInputs } from './execution.js';

const SESSION_MS = 60 * 60 * 1000;
// What is painted from a place's world. Its exploration pictures and the rest come from elsewhere and stay.
const PAINTED_FROM_WORLD = ['location_icon', 'location_topdown'];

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

// Old versions stop being current once the new one is stored.
const retire = (ctx, project_id, links, reason, key) => (links.length
  ? ctx.repo.media(ctx.owner, 'mark_stale', { project_id, idempotency_key: ('replaced-' + key).slice(0, 100), items: links.map((l) => ({ node: l.node, media_id: l.media_id, reason })) })
  : null);

// Story Atom holds what a rebuild wave remakes. If it cannot be told, the edit still stands and a flag says what to redo.
async function tellStale(ctx, { project_id, node, slots, time_points, reason }) {
  try {
    await ctx.storyAtom.mediaChanged(ctx.owner, { project_id, node, slots, time_points, reason });
    return true;
  } catch {
    await ctx.storyAtom.raiseFlag(ctx.owner, { project_id, kind: 'provider_failure', node: node ?? time_points?.[0], message: reason + ' What was made from the old version could not be marked stale. Rebuild it by hand.' }).catch(() => {});
    return false;
  }
}

const unchanged = async (ctx, session, what) => {
  await ctx.spatial.remove(session.job).catch(() => {});
  return { summary: `No change: the stored ${what} stands.`, data: { project_id: session.project_id, status: 'unchanged' } };
};

const needs = (what) => refuse('custom_input_missing', 400, `Send ${what}.`);
function structuredTurns({ reply: r, jsx, camera, commit }) {
  if (typeof r === 'string' && r.trim()) return [r];
  const out = [];
  if (typeof jsx === 'string' && jsx.trim()) out.push(jsx.includes('```') ? jsx : '```jsx\n' + jsx.trim() + '\n```');
  if (camera) {
    if (typeof camera === 'string') out.push(/^CAMERA\b/i.test(camera.trim()) ? camera.trim() : `CAMERA ${camera.trim()}`);
    else if (Array.isArray(camera.position)) out.push(`CAMERA ${camera.position.join(' ')}${Array.isArray(camera.target) ? ' | ' + camera.target.join(' ') : ''}${camera.fov ? ' | ' + camera.fov : ''}`);
  }
  if (commit === true) out.push('DONE');
  return out;
}

export async function customWorld(ctx, { project_id, workspace_id, node, edit, session: sealed, reply: rawReply, jsx, camera, commit, render_video, spatial_tool }) {
  const turns = structuredTurns({ reply: rawReply, jsx, camera, commit });
  const text = turns[0];
  if (!sealed && !node) throw needs('node to start, or session and reply to continue');
  if (sealed && !text && !spatial_tool) throw needs('reply with the session');
  assertOn(ctx, project_id);
  secret(ctx);
  const linksOf = async (of) => (await ctx.repo.media(ctx.owner, 'node_links', { project_id, node: of })).links ?? [];
  if (!sealed) {
    const links = await linksOf(node);
    if (edit && !hasFreshWorld(links)) throw refuse('world_missing', 404, 'This place has no world to edit. Start without edit to build one.');
    if (!edit && hasFreshWorld(links)) throw refuse('world_exists', 409, 'This place already has a world. Send edit: true to change it.');
    const { location, reference } = await worldInputs(ctx, { project_id, workspace_id, node, links });
    const scope = '/world/' + node;
    if (edit) {
      const job = await ctx.spatial.create(await storedWorldOf(ctx, project_id, node));
      const opened = await openWorld(ctx.spatial, job, { location, scope, reference });
      const place = (await ctx.spatial.tool(job, 'spatial_open', { target: scope })).text;
      const state = { ...newWorldState(), looked: true, lookRounds: 1 };
      const content = [...opened.content, { type: 'input_text', text: `THE PLACE AS IT STANDS\n${place}\n\nChange what is needed and send the whole place, move the camera, or answer DONE to leave it as it is.` }, ...worldLook(await worldShots(ctx.spatial, job, scope, null))];
      const session = { kind: 'world', owner: ctx.owner, project_id, workspace_id, node, scope, job, rounds: 0, limit: ctx.worldRounds ?? WORLD_ROUNDS, state, base: links.find((l) => l.slot === WORLD_SLOTS.bundle && !l.is_stale)?.media_id, startLooks: 1 };
      const { data, blocks } = reply(ctx, session, { content, shots: true }, { instructions: opened.instructions });
      if (spatial_tool && !turns.length) return customWorld(ctx, { project_id, workspace_id, session: data.session, spatial_tool });
      if (turns.length) { let last = { data }; for (const [idx, t] of turns.entries()) { if (!last.data?.session) break; last = await customWorld(ctx, { project_id, workspace_id, session: last.data.session, reply: t, ...(idx === 0 && spatial_tool ? { spatial_tool } : {}) }); } return last; }
      return { summary: 'Custom world opened for editing.', data, blocks };
    }
    const job = await ctx.spatial.create();
    const opened = await openWorld(ctx.spatial, job, { location, scope, reference });
    const session = { kind: 'world', owner: ctx.owner, project_id, workspace_id, node, scope, job, rounds: 0, limit: ctx.worldRounds ?? WORLD_ROUNDS, state: newWorldState() };
    const { data, blocks } = reply(ctx, session, { content: opened.content }, { instructions: opened.instructions });
    if (spatial_tool && !turns.length) return customWorld(ctx, { project_id, workspace_id, session: data.session, spatial_tool });
    if (turns.length) { let last = { data }; for (const [idx, t] of turns.entries()) { if (!last.data?.session) break; last = await customWorld(ctx, { project_id, workspace_id, session: last.data.session, reply: t, ...(idx === 0 && spatial_tool ? { spatial_tool } : {}) }); } return last; }
    return { summary: 'Custom world started. Answer with a jsx block.', data, blocks };
  }
  const session = openSession(ctx, sealed, { kind: 'world', project_id, workspace_id });
  await assertLive(ctx, session);
  const { state, job, scope } = session;
  let tool_result;
  if (spatial_tool) {
    const toolOut = await ctx.spatial.tool(job, spatial_tool.name, spatial_tool.args ?? {});
    tool_result = toolOut?.error ? `Error: ${toolOut.error}` : String(toolOut?.text ?? '');
    if (!text) {
      if (MUTATING_SPATIAL_TOOLS.has(spatial_tool.name) && !toolOut?.error) {
        session.rounds++;
        state.looked = true;
        state.lookRounds = (state.lookRounds ?? 0) + 1;
        const shots = await worldShots(ctx.spatial, job, scope, state.camera);
        return reply(ctx, session, { content: [{ type: 'input_text', text: tool_result }, ...worldLook(shots)], shots: true }, { tool_result });
      }
      return reply(ctx, session, { content: [{ type: 'input_text', text: tool_result }] }, { tool_result });
    }
  }
  session.rounds++;
  const turn = await worldTurn({ client: ctx.spatial, jobId: job, scope, state, text });
  const spent = session.rounds >= session.limit;
  if (!turn.finished && !spent) {
    const next = reply(ctx, session, turn, tool_result !== undefined ? { tool_result } : {});
    if (turns.length > 1 && next.data?.session) {
      let last = next;
      for (const t of turns.slice(1)) { if (!last.data?.session) break; last = session.kind === 'scene' ? await customScene(ctx, { project_id, workspace_id, session: last.data.session, reply: t, render_video }) : await customWorld(ctx, { project_id, workspace_id, session: last.data.session, reply: t }); }
      return last;
    }
    return next;
  }
  if (!state.looked) {
    await ctx.spatial.remove(job).catch(() => {});
    throw refuse('world_not_made', 422, `No clean world after ${session.rounds} rounds. Start again.`);
  }
  if (session.base && state.lookRounds === session.startLooks) return unchanged(ctx, session, 'world');
  const oldWorld = session.base ? (await linksOf(session.node)).filter((l) => Object.values(WORLD_SLOTS).includes(l.slot) && !l.is_stale) : [];
  // The stored world carries the fingerprint of the graph slice as it stands at this finish (Phase 6), so a later graph
  // change to the place marks this world stale at its next ensure, whoever built it.
  const worldSlice = await worldInputs(ctx, { project_id, workspace_id, node: session.node, links: await linksOf(session.node) });
  const graphBasis = worldGraphBasis({ project_id, workspace_id, location: worldSlice.location, reference: worldSlice.reference });
  const stored = await finish(ctx, session, {
    running: runningWorlds,
    key: project_id + '|' + session.node,
    exists: session.base
      ? { code: 'world_changed', message: 'This world changed while you worked. Start again from the new version.', now: async () => (await worldLinkOf(ctx, project_id, session.node))?.media_id !== session.base }
      : { code: 'world_exists', message: 'Another writer finished this place first.', now: async () => hasFreshWorld(await linksOf(session.node)) },
    store: async () => storeWorld(ctx, { project_id, workspace_id, node: session.node, made: { ...await worldShots(ctx.spatial, job, scope, state.camera), camera: state.camera, bundle: await ctx.spatial.bundle(job), ...(graphBasis ? { graph_basis: graphBasis } : {}), rounds: session.rounds, lintRounds: state.lintRounds, lookRounds: state.lookRounds, finished: Boolean(turn.finished) } }),
  });
  if (session.base) {
    const reason = `The 3D world of ${session.node} was edited.`;
    await retire(ctx, project_id, oldWorld.map((l) => ({ ...l, node: session.node })), reason, stored.bundle);
    const stale_marked = await tellStale(ctx, { project_id, node: session.node, slots: PAINTED_FROM_WORLD, reason });
    return { summary: 'The edited world replaced the old one. What was painted from the old world is stale: a rebuild wave remakes it.', data: { project_id, status: 'finished', finished: Boolean(turn.finished), node: session.node, stored, replaced: true, stale_marked } };
  }
  return { summary: 'Custom world stored as this place\'s world.', data: { project_id, status: 'finished', finished: Boolean(turn.finished), node: session.node, stored } };
}

export async function customScene(ctx, { project_id, workspace_id, time_point: rawTimePoint, node: rawNode, edit, session: sealed, reply: rawReply, jsx, commit, render_video, spatial_tool }) {
  const time_point = rawTimePoint ?? rawNode;
  const turns = structuredTurns({ reply: rawReply, jsx, commit });
  const text = turns[0];
  if (!sealed && !time_point) throw needs('time_point to start, or session and reply to continue');
  if (sealed && !text && !spatial_tool) throw needs('reply with the session');
  assertOn(ctx, project_id);
  secret(ctx);
  const boardOf = async (at) => composePreStoryboardInputs(await ctx.storyAtom.boardInputs(ctx.owner, { project_id, workspace_id, time_point: at }), null /* the slice auditor runs without a model: no paid auditor is wired */);
  const sceneLinkOf = async (board) => ((await ctx.repo.media(ctx.owner, 'node_links', { project_id, node: board })).links ?? []).find((l) => l.slot === SCENE_SLOT && !l.is_stale) ?? null;
  if (!sealed) {
    const bi = await boardOf(time_point);
    const place = boardPlace(bi);
    if (!place || !bi.node) throw refuse('board_missing', 404, 'No board with a place at this time point.');
    const stored = await sceneLinkOf(bi.node);
    if (edit && !stored) throw refuse('scene_missing', 404, 'This board has no scene to edit. Start without edit to stage one.');
    if (!edit && stored && sceneIsCurrent(stored, await worldLinkOf(ctx, project_id, place))) throw refuse('scene_exists', 409, 'This board already has a scene. Send edit: true to change it.');
    const bundle = await storedWorldOf(ctx, project_id, place);
    if (!bundle) throw refuse('world_missing', 409, 'This board\'s place has no world yet. Build it first with custom_world.');
    const scope = '/world/' + place;
    const job = await ctx.spatial.create(bundle);
    const moments = momentsOf(bi);
    const opened = await openScene(ctx.spatial, job, { scope, cast: castOf(bi), moments });
    if (edit) {
      const { jsx } = await unpackJson(await bytesOf(ctx, project_id, stored.media_id, { tagged: false }));
      const state = newSceneState();
      const shown = await sceneTurn({ client: ctx.spatial, jobId: job, count: moments.length, state, text: '```jsx\n' + jsx + '\n```' });
      const session = { kind: 'scene', owner: ctx.owner, project_id, workspace_id, time_point, board: bi.node, count: moments.length, job, rounds: 0, limit: ctx.sceneRounds ?? SCENE_ROUNDS, state, base: stored.media_id, startLooks: state.looks };
      const content = [...opened.content, { type: 'input_text', text: `THE SCENE AS IT STANDS\n${jsx}\n\nChange what is needed and send the whole scene, or answer DONE to leave it as it is.` }, ...shown.content];
      const { data, blocks } = reply(ctx, session, { content, shots: shown.shots }, { instructions: opened.instructions });
      if (spatial_tool && !turns.length) return customScene(ctx, { project_id, workspace_id, session: data.session, spatial_tool, render_video });
      if (turns.length) { let last = { data }; for (const [idx, t] of turns.entries()) { if (!last.data?.session) break; last = await customScene(ctx, { project_id, workspace_id, session: last.data.session, reply: t, render_video, ...(idx === 0 && spatial_tool ? { spatial_tool } : {}) }); } return last; }
      return { summary: 'Custom scene opened for editing.', data, blocks };
    }
    const session = { kind: 'scene', owner: ctx.owner, project_id, workspace_id, time_point, board: bi.node, count: moments.length, job, rounds: 0, limit: ctx.sceneRounds ?? SCENE_ROUNDS, state: newSceneState() };
    const { data, blocks } = reply(ctx, session, { content: opened.content }, { instructions: opened.instructions });
    if (spatial_tool && !turns.length) return customScene(ctx, { project_id, workspace_id, session: data.session, spatial_tool, render_video });
    if (turns.length) { let last = { data }; for (const [idx, t] of turns.entries()) { if (!last.data?.session) break; last = await customScene(ctx, { project_id, workspace_id, session: last.data.session, reply: t, render_video, ...(idx === 0 && spatial_tool ? { spatial_tool } : {}) }); } return last; }
    return { summary: 'Custom scene started. Answer with a jsx block.', data, blocks };
  }
  const session = openSession(ctx, sealed, { kind: 'scene', project_id, workspace_id });
  await assertLive(ctx, session);
  const { state, job, count } = session;
  let tool_result;
  if (spatial_tool) {
    const toolOut = await ctx.spatial.tool(job, spatial_tool.name, spatial_tool.args ?? {});
    tool_result = toolOut?.error ? `Error: ${toolOut.error}` : String(toolOut?.text ?? '');
    if (!text) return reply(ctx, session, { content: [{ type: 'input_text', text: tool_result }] }, { tool_result });
  }
  session.rounds++;
  const turn = await sceneTurn({ client: ctx.spatial, jobId: job, count, state, text });
  const spent = session.rounds >= session.limit;
  if (!turn.finished && !spent) {
    const next = reply(ctx, session, turn, tool_result !== undefined ? { tool_result } : {});
    if (turns.length > 1 && next.data?.session) {
      let last = next;
      for (const t of turns.slice(1)) { if (!last.data?.session) break; last = session.kind === 'scene' ? await customScene(ctx, { project_id, workspace_id, session: last.data.session, reply: t, render_video }) : await customWorld(ctx, { project_id, workspace_id, session: last.data.session, reply: t }); }
      return last;
    }
    return next;
  }
  if (!state.looked) {
    await ctx.spatial.remove(job).catch(() => {});
    throw refuse('scene_not_made', 422, `No staged scene after ${session.rounds} rounds. Start again.`);
  }
  if (session.base && state.looks === session.startLooks) return unchanged(ctx, session, 'scene');
  const bi = await boardOf(session.time_point);
  const points = (bi.time_points ?? []).map((t) => t.time_point);
  const linksOn = async (at) => ((await ctx.repo.media(ctx.owner, 'node_links', { project_id, node: at })).links ?? []).map((l) => ({ ...l, node: at }));
  const oldScene = session.base ? [...(await linksOn(session.board)).filter((l) => l.slot === SCENE_SLOT && !l.is_stale), ...(await Promise.all(points.map(linksOn))).flat().filter((l) => (l.slot === 'grounding_frame' || l.slot === OUTLINE_SLOT) && !l.is_stale)] : [];
  const legend = await finish(ctx, session, {
    running: runningScenes,
    key: project_id + '|' + session.board,
    exists: session.base
      ? { code: 'scene_changed', message: 'This scene changed while you worked. Start again from the new version.', now: async () => (await sceneLinkOf(session.board))?.media_id !== session.base }
      : { code: 'scene_exists', message: 'Another writer finished this board first.', now: async () => { const now = await sceneLinkOf(session.board); return Boolean(now) && sceneIsCurrent(now, await worldLinkOf(ctx, project_id, boardPlace(bi))); } },
    store: async () => {
      if (render_video) await ctx.spatial.tool(job, 'spatial_scene_video', { scene: 'scene_1' }).catch(() => null);
      return storeScene(ctx, { project_id, workspace_id, bi, made: { ...await sceneShots(ctx.spatial, job, count), jsx: state.jsx, rounds: session.rounds, looks: state.looks, finished: Boolean(turn.finished) } });
    },
  });
  if (session.base) {
    const reason = `The staged scene of ${session.board} was edited.`;
    await retire(ctx, project_id, oldScene, reason, session.job + '-' + session.rounds + '-' + session.board);
    const stale_marked = await tellStale(ctx, { project_id, time_points: points, reason });
    return { summary: 'The edited scene replaced the old one. The frames on its time points are stale: a rebuild wave remakes them.', data: { project_id, status: 'finished', finished: Boolean(turn.finished), board: session.board, legend, replaced: true, stale_marked } };
  }
  return { summary: 'Custom scene stored as this board\'s scene.', data: { project_id, status: 'finished', finished: Boolean(turn.finished), board: session.board, legend } };
}

const write = { bucket: 'media_drive', scope: ['projects:write', 'media:write'], mutation: true, render: 'json', openWorld: true };
export const SPATIAL_HELPER_TOOLS = Object.freeze([
  'spatial_scaffold',
  'spatial_prefab',
  'spatial_stamp',
  'spatial_pathing',
  'spatial_animation',
  'spatial_camera_rig',
  'spatial_guide',
  'spatial_open',
  'spatial_batch',
]);
const MUTATING_SPATIAL_TOOLS = new Set(['spatial_scaffold', 'spatial_prefab', 'spatial_stamp', 'spatial_camera_rig', 'spatial_batch']);
const spatialToolInput = z.object({
  name: z.enum(SPATIAL_HELPER_TOOLS),
  args: z.record(z.string(), z.unknown()).default({}),
}).strict().optional();
const cameraInput = z.union([z.string().min(1).max(200), z.object({ position: z.tuple([z.number(), z.number(), z.number()]), target: z.tuple([z.number(), z.number(), z.number()]).optional(), fov: z.number().min(10).max(150).optional() }).strict()]).optional();
const turn = { session: z.string().min(1).max(400000).optional(), reply: z.string().min(1).max(200000).optional(), jsx: z.string().min(1).max(200000).optional(), camera: cameraInput, commit: z.boolean().optional(), render_video: z.boolean().optional(), spatial_tool: spatialToolInput };
const where = { project_id: projectId, workspace_id: workspaceId };

export const CUSTOM_TOOLS = [
  { ...write, name: 'custom_world', title: 'Build a location\'s 3D world yourself',
    description: 'An outside agent builds a location\'s 3D world in the same loop the service\'s own writer runs. Called with node, it starts and returns instructions and the location. ' +
      'Called with session and reply, it takes the agent\'s answer (a jsx block, CAMERA x y, or DONE) and returns the lint report, or tagged pictures and their legend, with a new session for the next turn. ' +
      'DONE stores it as the place\'s world, and regular runs then use it. Free to make. A session lapses an hour after its last turn. A place with a fresh world needs edit: true, which opens the stored world and shows it; DONE after a change replaces it and marks what was painted from it stale for a rebuild wave, and DONE with no change stores nothing.',
    input: z.object({ ...where, node: nodeId.optional(), edit: z.boolean().optional(), ...turn }).strict(), run: customWorld },
  { ...write, name: 'custom_scene', title: 'Stage a board\'s scene yourself',
    description: 'An outside agent stages a storyboard\'s scene in its place\'s stored world, in the same loop the service\'s own writer runs. Called with a time point of the board, it starts and returns instructions, the built place, the cast and the moments. ' +
      'Called with session and reply, it takes the agent\'s answer (a jsx block or DONE) and returns one tagged snapshot per moment with what is in each, and a new session for the next turn. ' +
      'DONE stores the snapshots as the board\'s guide frames, and regular runs then use them. Free to make. A session lapses an hour after its last turn. Refused when its place has no world. A board with a fresh scene needs edit: true, which opens the stored scene and shows it; DONE after a change replaces it and marks the frames on its time points stale for a rebuild wave, and DONE with no change stores nothing.',
    input: z.object({ ...where, time_point: timePoint.optional(), node: nodeId.optional(), edit: z.boolean().optional(), ...turn }).strict(), run: customScene },
];
