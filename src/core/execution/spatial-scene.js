// A board's scene: Luna stages the board's moments inside its location's stored world, sees one snapshot per moment,
// and revises until it says it is finished. The snapshots become the board's per-cell guide frames and the legend goes
// to the prompt as text. Whether the staging is right is Luna's call, never code's. Blind: story content comes from the graph.
import { bytesOf, storeDerived } from '../compose/service.js';
import { linkMedia } from './links.js';
import { ensureLocationWorld, legendLines, packJson, unpackJson, WORLD_SLOTS } from './spatial-world.js';
import sharp from 'sharp';

const SCENE = 'scene_1';
const SECONDS_PER_MOMENT = 4;
const STOP_AFTER_ROUNDS = 10;
const GUIDE_SLOT = 'grounding_frame';
export const SCENE_SLOT = 'spatial_scene';

const coded = (code, message) => Object.assign(new Error(message), { code });
const textPart = (text) => ({ type: 'input_text', text });
const imagePart = (bytes) => ({ type: 'input_image', detail: 'high', image_url: `data:image/jpeg;base64,${bytes.toString('base64')}` });
const lastJsx = (text) => [...text.matchAll(/```(?:jsx)?\s*\n([\s\S]*?)```/g)].at(-1)?.[1]?.trim() ?? null;
const saysDone = (text) => /^\s*DONE\s*$/m.test(text);

const instructionsFor = (scope, duration, guides) => `You stage one storyboard as a SpatialLang scene inside a place that is already built. It is shown as still snapshots, one per moment, taken from where everyone actually stands.
Write one <Scene id="${SCENE}" at="${scope}" duration={${duration}}> with a <Cast> holding each person's id, name and a descriptor of what they wear, and one <Beat t label> per moment, in order, evenly across the duration. The label is what happens in that moment.
Each beat has its own <Shot>. Pick the shot type and side that best tell that moment, stay close enough that people read clearly, and do not shoot two beats the same way. Name only poses from the guide, and read what a pose does: seated poses sit down. People must not stand inside furniture.
Answer with one \`\`\`jsx block holding the whole scene. You then get one snapshot per moment and a list of what each tag in it is.
Check each snapshot against its moment. Is the right person in the shot, standing where the moment needs them? Would someone reading the moment recognise it here? Is anyone hidden or inside furniture?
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

export async function runSceneLoop({ client, luna, bundle, scope, cast, moments, stopAfterRounds = STOP_AFTER_ROUNDS, log = () => {} }) {
  const jobId = await client.create(bundle);
  try {
    const guides = (await client.tool(jobId, 'spatial_guide', { topic: 'scenes' })).text;
    const place = (await client.tool(jobId, 'spatial_open', { target: scope })).text;
    const instructions = instructionsFor(scope, moments.length * SECONDS_PER_MOMENT, guides);
    const list = moments.map((m, i) => `${i + 1}. ${m.what}${m.dialogue ? `\n   Said: ${m.dialogue}` : ''}${m.staging ? `\n   Staging notes: ${m.staging}` : ''}`).join('\n');
    let content = [textPart(`THE BUILT PLACE\n${place}\n\nTHE CAST\n${JSON.stringify(cast, null, 1)}\n\nTHE MOMENTS, IN ORDER\n${list}`)];
    let previous, rounds = 0, looks = 0, finished = false, shots = null, jsxUsed = null;
    while (rounds < stopAfterRounds) {
      rounds++;
      const reply = await luna.write({ instructions, content, previous });
      previous = reply.id;
      const jsx = lastJsx(reply.text);
      if (!jsx && saysDone(reply.text) && shots) { finished = true; break; }
      if (!jsx) { content = [textPart('Answer with a jsx block, or DONE on its own line once you have seen the snapshots and each moment reads.')]; continue; }
      const applied = await client.tool(jobId, 'spatial_scene', { action: 'apply', jsx });
      if (applied.error) { content = [textPart(`The scene did not apply. Fix it and send it again.\n${applied.error}`)]; continue; }
      const shot = await client.tool(jobId, 'spatial_scene_snapshots', { scene: SCENE });
      if (shot.error) { content = [textPart(`The snapshots failed. Fix the scene and send it again.\n${shot.error}`)]; continue; }
      looks++;
      const panels = [];
      for (let i = 1; i <= moments.length; i++) {
        panels.push((await client.file(jobId, `storyboard_${SCENE}/panel_${String(i).padStart(2, '0')}.jpg`)).bytes);
      }
      const legend = (await client.file(jobId, `video_${SCENE}/legend.txt`)).bytes.toString();
      const tags = await client.file(jobId, `video_${SCENE}/tags.json`).then((f) => JSON.parse(f.bytes.toString())).catch(() => null);
      const frameLegends = panels.map((_, i) => (tags?.frames?.[i]?.codes ? frameLegend(legend, tags.frames[i].codes) : legend));
      shots = { panels, legend, frameLegends };
      jsxUsed = jsx;
      content = [textPart(`One snapshot per moment, in order. What is in each frame:\n${shot.text}`), ...panels.map(imagePart)];
    }
    log({ event: 'spatial_scene_loop', scope, rounds, looks, finished });
    if (!shots) throw coded('scene_not_made', `No staged scene after ${rounds} rounds.`);
    return { ...shots, jsx: jsxUsed, rounds, looks, finished };
  } finally {
    await client.remove(jobId).catch(() => {});
  }
}

export function momentsOf(bi) {
  return (bi.time_points ?? []).map((t) => ({
    what: String(t.action || t.source || '').trim(),
    staging: t.staging ?? null,
    dialogue: (Array.isArray(t.dialogue) ? t.dialogue : []).map((d) => `${d.speaker}: ${d.line}`).join(' ') || null,
  }));
}

const running = new Map();

// Before a board's picture: stage its scene once, store the snapshots, and link one as each time point's guide frame.
// Returns the legend as text for the prompt. Off, or for another project, it does nothing. A failure is flagged and stops the
// item, which stays retryable: no fallback to the text path. The place's world is built first when it has none yet.
export async function ensureBoardScene(ctx, { project_id, workspace_id, bi }) {
  if (!ctx.spatial || !ctx.worldWriter) return null;
  if (ctx.worldProjects && !ctx.worldProjects.has(project_id)) return null;
  const place = bi.location?.node ?? bi.time_points?.[0]?.sublocation ?? bi.time_points?.[0]?.location;
  if (!place || !bi.node) return null;
  const key = project_id + '|' + bi.node;
  if (running.has(key)) return running.get(key);
  const run = (async () => {
    const own = (await ctx.repo.media(ctx.owner, 'node_links', { project_id, node: bi.node })).links ?? [];
    const done = own.find((l) => l.slot === SCENE_SLOT && !l.is_stale);
    if (done) return legendLines(done.association_meta?.legend);
    await ensureLocationWorld(ctx, { project_id, workspace_id, node: place });
    const links = (await ctx.repo.media(ctx.owner, 'node_links', { project_id, node: place })).links ?? [];
    const world = links.find((l) => l.slot === WORLD_SLOTS.bundle && !l.is_stale);
    if (!world) throw coded('world_missing', `No stored world for ${place}.`);
    const bundle = await unpackJson(await bytesOf(ctx, project_id, world.media_id, { tagged: false }));
    const cast = (bi.cast ?? []).filter((c) => c.sheet !== 'skip').map((c) => ({ id: String(c.node).replace(/^character_/, ''), name: c.name ?? c.node, wearing: c.outfits?.[0]?.name ?? c.wardrobe ?? null }));
    const made = await runSceneLoop({ client: ctx.spatial, luna: ctx.worldWriter, bundle, scope: '/world/' + place, cast, moments: momentsOf(bi), log: (l) => ctx.log?.({ ...l, board: bi.node }) });
    const legend = legendLines(made.legend);
    for (const [i, t] of (bi.time_points ?? []).entries()) {
      const media_id = await storeDerived(ctx, project_id, { bytes: await sharp(made.panels[i]).png().toBuffer(), filename: `snapshot_${i + 1}.png`, mime_type: 'image/png', kind: 'morpheus.spatial_render/v1' });
      await linkMedia(ctx, project_id, { node: t.time_point, media_id, role: 'board', slot: GUIDE_SLOT, workspace_id: workspace_id ?? null, association_meta: { legend: legendLines(made.frameLegends?.[i] ?? legend) } }, { idempotency_key: ('scene-' + media_id).slice(0, 100) });
    }
    const stored = await storeDerived(ctx, project_id, { bytes: await packJson({ jsx: made.jsx, legend }), filename: 'scene_data.png', mime_type: 'image/png', kind: 'morpheus.spatial_scene/v1', internal: true });
    await linkMedia(ctx, project_id, { node: bi.node, media_id: stored, role: 'board', slot: SCENE_SLOT, workspace_id: workspace_id ?? null, association_meta: { legend } }, { idempotency_key: ('scene-' + stored).slice(0, 100) });
    ctx.log?.({ event: 'spatial_scene_made', board: bi.node, rounds: made.rounds, looks: made.looks, finished: made.finished });
    return legend;
  })().catch(async (error) => {
    ctx.log?.({ event: 'spatial_scene_failed', board: bi.node, code: error.code ?? error.message });
    await ctx.storyAtom.raiseFlag(ctx.owner, { project_id, kind: 'provider_failure', node: bi.node, message: 'The staged scene of this board could not be made (' + (error.code ?? 'failed') + '). Try again.' }).catch(() => {});
    throw error;
  }).finally(() => running.delete(key));
  running.set(key, run);
  return run;
}
