// A board's scene: Luna stages the board's moments inside its location's stored world, sees one snapshot per moment,
// and revises until it says it is finished. The snapshots become the board's per-cell guide frames and the legend goes
// to the prompt as text. Whether the staging is right is Luna's call, never code's. Blind: story content comes from the graph.
import { bytesOf, storeDerived } from '../compose/service.js';
import { linkMedia } from './links.js';
import { ensureLocationWorld, legendLines, packJson, unpackJson, worldGraphCurrent, WORLD_SLOTS } from './spatial-world.js';
import sharp from 'sharp';

const SCENE = 'scene_1';
const SECONDS_PER_MOMENT = 4;
export const SCENE_ROUNDS = 10;
const GUIDE_SLOT = 'grounding_frame';
export const OUTLINE_SLOT = 'grounding_outline';
export const SCENE_SLOT = 'spatial_scene';

const coded = (code, message) => Object.assign(new Error(message), { code });
const textPart = (text) => ({ type: 'input_text', text });
const imagePart = (bytes) => ({ type: 'input_image', detail: 'high', image_url: `data:image/jpeg;base64,${bytes.toString('base64')}` });
const lastJsx = (text) => [...text.matchAll(/```(?:jsx)?\s*\n([\s\S]*?)```/g)].at(-1)?.[1]?.trim() ?? null;
const saysDone = (text) => /^\s*DONE\s*$/m.test(text);

const instructionsFor = (scope, duration, guides) => `You stage one storyboard as a SpatialLang scene inside a place that is already built. It is shown as still snapshots, one per moment, taken from where everyone actually stands.
Write one <Scene id="${SCENE}" at="${scope}" duration={${duration}}> with a <Cast> holding each person's id, name and a descriptor of what they wear, and one <Beat t label> per moment, in order, evenly across the duration. The label is what happens in that moment.
Each beat has its own <Shot>. Pick the shot type and side that best tell that moment, stay close enough that people read clearly, and do not shoot two beats the same way. Name only poses from the guide, and read what a pose does: seated poses sit down. People must not stand inside furniture. A moment that says where it plays happens in that room of the place: stage it there, with that room in the shot.
Answer with one \`\`\`jsx block holding the whole scene. You then get one snapshot per moment and a list of what each tag in it is.
Check each snapshot against its moment. Is the right person in the shot, standing where the moment needs them? Would someone reading the moment recognise it here? Is anyone hidden or inside furniture? Then look at each snapshot as a production designer would: would anyone walking into this moment see something that never happens in real life, a thing where nobody would put it or resting on nothing, a space that does not work the way people use it? Fix it for the scene with <Move> or <Set field="on">.
These are stand-in mannequins for placement only. Faces, clothes, hands and small gestures are painted later, so do not chase them. Fix only what would mislead the painter about who is where and what the camera sees. Most scenes need two or three rounds.
If something is wrong, answer with a new \`\`\`jsx block. When each moment reads, answer with the single word DONE on its own line.

GUIDES
${guides}`;

// The legend lines one frame shows, from the codes its tags list. A collapsed range stays when any of it is in view.
export function frameLegend(legend, codes) {
  const inView = (line) => {
    const m = /^([A-Z]\d{3})(?:–([A-Z]\d{3}))?\s*=/.exec(line);
    return m && codes.some((c) => c >= m[1] && c <= (m[2] ?? m[1]));
  };
  return String(legend).split('\n').filter(inView).join('\n');
}

// What the writer starts from, whoever the writer is: Luna here, or an outside agent (tools/custom-spatial.js).
export async function openScene(client, jobId, { scope, cast, moments }) {
  const guides = (await client.tool(jobId, 'spatial_guide', { topic: 'scenes' })).text;
  const place = (await client.tool(jobId, 'spatial_open', { target: scope })).text;
  const list = moments.map((m, i) => `${i + 1}. ${m.what}${m.where ? `\n   Where: ${m.where}` : ''}${m.dialogue ? `\n   Said: ${m.dialogue}` : ''}${m.staging ? `\n   Staging notes: ${m.staging}` : ''}`).join('\n');
  return { instructions: instructionsFor(scope, moments.length * SECONDS_PER_MOMENT, guides), content: [textPart(`THE BUILT PLACE\n${place}\n\nTHE CAST\n${JSON.stringify(cast, null, 1)}\n\nTHE MOMENTS, IN ORDER\n${list}`)] };
}

// The snapshots of the staged scene as they stand in the job, with the legend of each frame. The render's depth pass of
// each panel rides along when the engine wrote one: it is the frame's outline, the composition as shapes and edges.
export async function sceneShots(client, jobId, count) {
  const panels = [];
  const depths = [];
  for (let i = 1; i <= count; i++) {
    panels.push((await client.file(jobId, `storyboard_${SCENE}/panel_${String(i).padStart(2, '0')}.jpg`)).bytes);
    depths.push(await client.file(jobId, `storyboard_${SCENE}/panel_${String(i).padStart(2, '0')}_depth.png`).then((f) => f.bytes).catch(() => null));
  }
  const legend = (await client.file(jobId, `video_${SCENE}/legend.txt`)).bytes.toString();
  const tags = await client.file(jobId, `video_${SCENE}/tags.json`).then((f) => JSON.parse(f.bytes.toString())).catch(() => null);
  const frameLegends = panels.map((_, i) => (tags?.frames?.[i]?.codes ? frameLegend(legend, tags.frames[i].codes) : legend));
  const drivingVideo = await client.file(jobId, `video_${SCENE}/${SCENE}_clean.mp4`).catch(() => client.file(jobId, `video_${SCENE}/${SCENE}.mp4`)).then(f => (f?.bytes?.length > 64 && f.bytes.subarray(4, 8).toString() === 'ftyp' ? f.bytes : null)).catch(() => null);
  return { panels, legend, frameLegends, depths, ...(drivingVideo ? { drivingVideo } : {}) };
}

export const newSceneState = () => ({ looks: 0, looked: false, jsx: null });

// One turn: the writer's answer goes in, and what it is told next comes out, with the snapshots when it got a look. { finished: true } when it says DONE.
export async function sceneTurn({ client, jobId, count, state, text }) {
  const jsx = lastJsx(text);
  if (!jsx && saysDone(text) && state.looked) return { finished: true };
  if (!jsx) return { content: [textPart('Answer with a jsx block, or DONE on its own line once you have seen the snapshots and each moment reads.')] };
  const applied = await client.tool(jobId, 'spatial_scene', { action: 'apply', jsx });
  if (applied.error) return { content: [textPart(`The scene did not apply. Fix it and send it again.\n${applied.error}`)] };
  const shot = await client.tool(jobId, 'spatial_scene_snapshots', { scene: SCENE });
  if (shot.error) return { content: [textPart(`The snapshots failed. Fix the scene and send it again.\n${shot.error}`)] };
  state.looks++;
  const shots = await sceneShots(client, jobId, count);
  state.looked = true;
  state.jsx = jsx;
  return { shots, content: [textPart(`One snapshot per moment, in order. What is in each frame:\n${shot.text}`), ...shots.panels.map(imagePart)] };
}

export async function runSceneLoop({ client, luna, bundle, scope, cast, moments, stopAfterRounds = SCENE_ROUNDS, log = () => {} }) {
  const jobId = await client.create(bundle);
  try {
    const opened = await openScene(client, jobId, { scope, cast, moments });
    const state = newSceneState();
    let previous, rounds = 0, finished = false, shots = null, content = opened.content;
    while (rounds < stopAfterRounds) {
      rounds++;
      const reply = await luna.write({ instructions: opened.instructions, content, previous });
      previous = reply.id;
      const turn = await sceneTurn({ client, jobId, count: moments.length, state, text: reply.text });
      if (turn.finished) { finished = true; break; }
      if (turn.shots) shots = turn.shots;
      content = turn.content;
    }
    log({ event: 'spatial_scene_loop', scope, rounds, looks: state.looks, finished });
    if (!shots) throw coded('scene_not_made', `No staged scene after ${rounds} rounds.`);
    return { ...shots, jsx: state.jsx, rounds, looks: state.looks, finished };
  } finally {
    await client.remove(jobId).catch(() => {});
  }
}

// Who and what a moment shows, from Story Atom's frame manifest: each visible person with where they stand, face and what they do, the
// props in view and the camera. Live run 2026-11-11: the manifest said one person left, one right and the letter held out, but staging got
// only the action line and staged one figure in a close crop. Null when Story Atom sent no manifest for the moment.
export function manifestLineOf(bi, t) {
  const m = (t.frame_manifest && typeof t.frame_manifest === 'object' ? t.frame_manifest : null) ?? (bi.frame_manifests ?? []).find((x) => x?.time_point === t.time_point) ?? null;
  if (!m) return null;
  const nameOf = (node) => (bi.cast ?? []).find((c) => c.node === node)?.name ?? String(node ?? '').replace(/^character_/, '');
  const people = (m.visible ?? []).map((v) => {
    const node = typeof v === 'string' ? v : v?.node;
    if (!node) return null;
    const bits = [v?.screen_position, v?.depth, v?.facing ? `facing ${typeof v.facing === 'string' ? v.facing.replace(/^character_/, '') : v.facing}` : null, v?.posture, v?.action].filter((x) => typeof x === 'string' && x.trim());
    return `${nameOf(node)}${bits.length ? ` (${bits.join(', ')})` : ''}`;
  }).filter(Boolean);
  const props = (m.props_visible ?? []).map((p) => (typeof p === 'string' ? p : p?.name ?? p?.node)).filter(Boolean).map((p) => String(p).replace(/^prop_/, '').replace(/_/g, ' '));
  const cam = [m.camera?.shot, m.camera?.angle].filter(Boolean).join(', ');
  const parts = [people.length ? `In view: ${people.join('; ')}` : null, props.length ? `Props in view: ${props.join(', ')}` : null, cam ? `Camera: ${cam}` : null].filter(Boolean);
  return parts.length ? parts.join('. ') + '.' : null;
}

export function momentsOf(bi) {
  return (bi.time_points ?? []).map((t) => ({
    what: String(t.action || t.source || '').trim(),
    where: t.sublocation_name ?? null,
    staging: [t.staging, manifestLineOf(bi, t)].filter(Boolean).join(' ') || null,
    dialogue: (Array.isArray(t.dialogue) ? t.dialogue : []).map((d) => (d.speaker ? `${d.speaker}: ${d.line}` : d.line)).join(' ') || null,
  }));
}

export const runningScenes = new Map();

// A scene is staged in a world. One older than the place's current world was staged in a version that is gone.
// Raise this when a change to staging, such as a new stand-in, should reach scenes already staged: the next frame made there stages it again.
// 3: each look judges the space as a real, working place and fixes what no one would ever see (Nik 2026-11-05: food on the bar floor;
// "it needs to be functional, it needs to be rational", never a list of things).
// 4: each moment names the room it plays in, and is staged there (the bar's kitchen moments were staged among the tables).
// 5: each moment carries its frame manifest (who is in view, where they stand and face, the props in view, the camera).
export const SCENE_PROCESS = 5;
export const sceneIsCurrent = (scene, world) => (scene.association_meta?.made_with ?? 0) >= SCENE_PROCESS && (!scene.created_at || !world?.created_at || scene.created_at >= world.created_at);
export async function worldLinkOf(ctx, project_id, place) {
  const links = (await ctx.repo.media(ctx.owner, 'node_links', { project_id, node: place })).links ?? [];
  return links.find((l) => l.slot === WORLD_SLOTS.bundle && !l.is_stale) ?? null;
}

export const boardPlace = (bi) => bi.location?.node ?? bi.time_points?.[0]?.sublocation ?? bi.time_points?.[0]?.location;
export const castOf = (bi) => (bi.cast ?? []).filter((c) => c.sheet !== 'skip').map((c) => {
  const outfits = (c.outfits ?? []).map((o) => [o.name, o.appearance].filter(Boolean).join(': ') || o.name).filter(Boolean);
  return { id: String(c.node).replace(/^character_/, ''), name: c.name ?? c.node, wearing: outfits.length ? outfits.join(' / ') : (c.wardrobe ?? null), ...(c.outfits?.length > 1 ? { outfits_by_time_point: c.outfits.map((o) => ({ outfit: o.name, time_points: o.time_points })) } : {}) };
});

// The stored world of a place, ready to stage in. Null when it has none.
export async function storedWorldOf(ctx, project_id, place) {
  const links = (await ctx.repo.media(ctx.owner, 'node_links', { project_id, node: place })).links ?? [];
  const world = links.find((l) => l.slot === WORLD_SLOTS.bundle && !l.is_stale);
  return world ? unpackJson(await bytesOf(ctx, project_id, world.media_id, { tagged: false })) : null;
}

// Store a finished scene and link one snapshot as each time point's guide frame. The same for every writer.
export async function storeScene(ctx, { project_id, workspace_id, bi, made }) {
  const legend = legendLines(made.legend);
  for (const [i, t] of (bi.time_points ?? []).entries()) {
    const media_id = await storeDerived(ctx, project_id, { bytes: await sharp(made.panels[i]).png().toBuffer(), filename: `snapshot_${i + 1}.png`, mime_type: 'image/png', kind: 'morpheus.spatial_render/v1' });
    await linkMedia(ctx, project_id, { node: t.time_point, media_id, role: 'board', slot: GUIDE_SLOT, workspace_id: workspace_id ?? null, association_meta: { legend: legendLines(made.frameLegends?.[i] ?? legend) } }, { idempotency_key: ('scene-' + media_id).slice(0, 100) });
    // The depth pass of the same panel is the frame's outline reference (Phase 6): derived from the render itself, so the
    // composition it describes can never disagree with the staged shot.
    if (made.depths?.[i]) {
      const outline_id = await storeDerived(ctx, project_id, { bytes: made.depths[i], filename: `depth_${i + 1}.png`, mime_type: 'image/png', kind: 'morpheus.spatial_render/v1' });
      await linkMedia(ctx, project_id, { node: t.time_point, media_id: outline_id, role: 'board', slot: OUTLINE_SLOT, workspace_id: workspace_id ?? null, association_meta: { legend: legendLines(made.frameLegends?.[i] ?? legend) } }, { idempotency_key: ('scene-outline-' + outline_id).slice(0, 100) });
    }
  }
  const stored = await storeDerived(ctx, project_id, { bytes: await packJson({ jsx: made.jsx, legend }), filename: 'scene_data.png', mime_type: 'image/png', kind: 'morpheus.spatial_scene/v1', internal: true });
  await linkMedia(ctx, project_id, { node: bi.node, media_id: stored, role: 'board', slot: SCENE_SLOT, workspace_id: workspace_id ?? null, association_meta: { legend, made_with: SCENE_PROCESS } }, { idempotency_key: ('scene-' + stored).slice(0, 100) });
  if (made.drivingVideo) {
    const vidId = await storeDerived(ctx, project_id, { bytes: made.drivingVideo, filename: 'scene_driving.mp4', mime_type: 'video/mp4', kind: 'morpheus.spatial_video/v1' });
    await linkMedia(ctx, project_id, { node: bi.node, media_id: vidId, role: 'board', slot: 'grounding_media', workspace_id: workspace_id ?? null, association_meta: { legend } }, { idempotency_key: ('scene-vid-' + vidId).slice(0, 100) });
  }
  ctx.log?.({ event: 'spatial_scene_made', board: bi.node, rounds: made.rounds, looks: made.looks, finished: made.finished });
  return legend;
}

// Before a board's picture: stage its scene once, store the snapshots, and link one as each time point's guide frame.
// Returns the legend as text for the prompt. Off, or for another project, it does nothing. A failure is flagged and stops the
// item, which stays retryable: no fallback to the text path. The place's world is built first when it has none yet.
export async function ensureBoardScene(ctx, { project_id, workspace_id, bi }) {
  if (!ctx.spatial || !ctx.worldWriter) return null;
  if (ctx.worldProjects && !ctx.worldProjects.has(project_id)) return null;
  const place = boardPlace(bi);
  if (!place || !bi.node) return null;
  const key = project_id + '|' + bi.node;
  if (runningScenes.has(key)) return runningScenes.get(key);
  const run = (async () => {
    const own = (await ctx.repo.media(ctx.owner, 'node_links', { project_id, node: bi.node })).links ?? [];
    const done = own.find((l) => l.slot === SCENE_SLOT && !l.is_stale);
    // A standing scene is kept only while its world still matches the graph (Phase 6): the world is a derived cache of
    // the graph slice, so a graph change quietly retires the scene's world — and with it the scene — even though neither
    // link was touched. When the graph has moved, the world is rebuilt first below and the scene staged again in it.
    if (done && sceneIsCurrent(done, await worldLinkOf(ctx, project_id, place)) && await worldGraphCurrent(ctx, { project_id, workspace_id, node: place })) return legendLines(done.association_meta?.legend);
    await ensureLocationWorld(ctx, { project_id, workspace_id, node: place });
    const bundle = await storedWorldOf(ctx, project_id, place);
    if (!bundle) throw coded('world_missing', `No stored world for ${place}.`);
    const made = await runSceneLoop({ client: ctx.spatial, luna: ctx.worldWriter, bundle, scope: '/world/' + place, cast: castOf(bi), moments: momentsOf(bi), stopAfterRounds: ctx.sceneRounds ?? SCENE_ROUNDS, log: (l) => ctx.log?.({ ...l, board: bi.node }) });
    return storeScene(ctx, { project_id, workspace_id, bi, made });
  })().catch(async (error) => {
    ctx.log?.({ event: 'spatial_scene_failed', board: bi.node, code: error.code ?? error.message });
    await ctx.storyAtom.raiseFlag(ctx.owner, { project_id, kind: 'provider_failure', node: bi.node, message: 'The staged scene of this board could not be made (' + (error.code ?? 'failed') + '). Try again.' }).catch(() => {});
    throw error;
  }).finally(() => runningScenes.delete(key));
  runningScenes.set(key, run);
  return run;
}
