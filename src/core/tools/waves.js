import { z } from 'zod';
import { KINDS, WAVES, assertStyleConfirmed, buildOrder, estimate, requestImageEdit, selected, waveItems } from '../execution/waves.js';
import { WORKSPACE_RATIOS, withFinalPrompts } from '../execution/jobs.js';
import { approveStoryboard, reviewResults, submitReview } from '../execution/review.js';
import { mediaId, nodeId, projectId, waveId, workspaceId } from '../ids.js';
import { fillRest } from '../execution/fill-rest.js';
import { preflightItem } from './execution.js';
import { readWavePreparation } from '../execution/wave-preparation-status.js';

// required_media, scoped to one workspace (docs/samo 01 §3): count the media the workspace still needs (or the stale media
// to rebuild), freeze it for the APPROVE widget, and read it. There is no separate estimate tool (Rule-Clear-Authority detail 8):
// the amount spent is what each provider reports on its own jobs (provider_reported_amount). Conversation confirmation is a separate Story Atom operation; previews never approve.
const scope = { project_id: projectId, workspace_id: workspaceId };
const wave = z.enum(Object.keys(WAVES));
const keys = z.array(z.string().regex(/^[a-z0-9_]+(:[a-z0-9_*]*){0,4}$/).max(200)).max(200).default([]);
const kinds = z.array(z.enum(KINDS)).max(KINDS.length).default([]);
const shape = { ...scope, wave, kinds, include: keys, exclude: keys };
const plural = (n, word) => n + ' ' + word + (n === 1 ? '' : 's');
const fmt = n => (Math.round(n * 100) / 100).toString();
const promptIssuesOf = items => (items ?? [])
  .filter(i => Array.isArray(i.video_prompt?.issues) && i.video_prompt.issues.length > 0)
  .map(i => ({ item: i.key, node: i.node, issues: i.video_prompt.issues }));
const arrangementPreviewOf = items => (items ?? [])
  .filter(i => i.arrangement_preview)
  .map(i => i.arrangement_preview);
const boardWarningsOf = items => (items ?? [])
  .filter(i => i.board_warnings)
  .map(i => ({ item: i.key, node: i.node, ...i.board_warnings }));
// Advisory warnings of a wave: ready when none is open; codes name what is still open (the wave can be approved anyway).
const readinessOf = warnings => ({ ready: warnings.length === 0, codes: [...new Set(warnings.map(w => w.code))] });
// No price blocking (owner decision 2026-11-09): items with no table price are counted at 0 and named here; the cost is information only.
const unknownCostSentence = items => { const n = (items ?? []).filter(i => i.cost_info?.known === false).length; return n ? ' ' + plural(n, 'item') + ' with no known cost (not counted in the total; nothing is refused for it).' : ''; };
const warningSentence = warnings => (warnings.length ? ' Not ready yet: ' + readinessOf(warnings).codes.join(', ') + ', which the person should settle before the clips run.' : '');

async function count(ctx, p) {
  const { items: rawItems, unrouted, warnings } = await waveItems(ctx, p.project_id, p.workspace_id, p.wave, { kinds: p.kinds, include: p.include, exclude: p.exclude });
  const propGridNodes = new Set(rawItems.filter(it => it.route === 'prop_grid' || it.slot === 'prop_grid').map(it => it.node));
  const items = (p.wave === 'references' && !p.kinds?.includes('prop') && !p.include?.length)
    ? rawItems.filter(it => !(it.kind === 'reference' && (it.route === 'prop_base' || it.slot === 'prop_base') && !propGridNodes.has(it.node)))
    : rawItems;
  const chosen = selected(items, p);
  return { all: items.length, items: chosen, unrouted, warnings, ...estimate(chosen) };
}
// What the APPROVE widget needs to approve exactly this manifest (through Story Atom, which hands it to Morpheus Wire).
// The press's binding includes the project and workspace (press contract).
const approve = w => ({ project_id: w.project_id, workspace_id: w.workspace_id, wave_id: w.wave_id, manifest_hash: w.manifest_hash, expected_version: w.version, estimate_credits: Number(w.estimate_credits) });

// "Generate the rest" (the Studio's button) as ONE connector operation. Every wave the workspace still lacks is counted (references, storyboards, output),
// and ALL their items are frozen as ONE wave: one item list, one total price, one handle (the wave id) and one approval, checked by the same hash and
// version SQL as any wave (internal.js /internal/approve_wave). A wave the graph cannot count yet (storyboards before the cast has its sheets) is named in
// `later` and is picked up by the next generate_all. Items keep their own stage, so references run before storyboards and clips; a clip still waits for its
// storyboard to be approved. Nothing is submitted here.
// Before the references are frozen, the Studio's fill-rest step runs (execution/fill-rest.js): every cast member and place with no identity
// picture gets one free first picture, linked as its base; the result is `identities`. Each item is then checked against its preset's required
// graph fields (the check prepare makes); one that still cannot be prepared goes to `later` with its code, reason and missing fields, so the
// one price covers only items that will run.
const GENERATE_ALL_WAVES = ['references', 'storyboards', 'output'];
const LATER = new Set(['CAST_SHEET_MISSING', 'WARDROBE_SHEET_MISSING', 'LOCATION_SHEET_MISSING', 'STATE_SHEET_MISSING', 'STORYBOARD_MISSING']);
async function generateAll(ctx, p) {
  const items = [], unrouted = [], later = [], counts = {}, warnings = [];
  let identities = null;
  for (const wave of GENERATE_ALL_WAVES) {
    let found;
    try {
      if (wave === 'references') {
        found = await waveItems(ctx, p.project_id, p.workspace_id, wave);
        // Props are optional in auto-generation ("Generate the rest"): exclude unchosen Story Atom reference prop_base items unless a prop state grid is in the wave.
        const propGridNodes = new Set(found.items.filter(it => it.route === 'prop_grid' || it.slot === 'prop_grid').map(it => it.node));
        found = { ...found, items: found.items.filter(it => !(it.kind === 'reference' && (it.route === 'prop_base' || it.slot === 'prop_base') && !propGridNodes.has(it.node))) };
        if (found.items.length) {
          warnings.push(...await assertStyleConfirmed(ctx, p.project_id, p.workspace_id));
          const style_ref = (await ctx.storyAtom.graphFields(ctx.owner, { project_id: p.project_id, workspace_id: p.workspace_id, node: null }))?.style_ref;
          identities = await fillRest(ctx, { project_id: p.project_id, workspace_id: p.workspace_id, items: found.items, style_ref });
        }
      } else {
        found = await waveItems(ctx, p.project_id, p.workspace_id, wave);
        // A storyboards wave with a cast member who has no sheet is not counted yet: the whole wave goes to later, as its refusal did before.
        const castMissing = (found.warnings ?? []).find(w => w.code === 'CAST_SHEET_MISSING');
        if (castMissing) {
          later.push({ wave, reason: 'CAST_SHEET_MISSING', details: { reason: 'CAST_SHEET_MISSING', cast: castMissing.cast, board: castMissing.board } });
          continue;
        }
        if (wave === 'output' && found.items.length && later.some(l => l.wave === 'storyboards')) {
          later.push({ wave, reason: 'STORYBOARD_MISSING', details: { boards: found.items.map(i => i.node) } });
          continue;
        }
      }
    } catch (error) {
      if (!LATER.has(error.message)) throw error;
      later.push({ wave, reason: error.message, details: error.details ?? null });
      continue;
    }
    counts[wave] = found.items.length;
    items.push(...found.items.map(it => ({ ...it, wave_kind: wave })));
    unrouted.push(...found.unrouted);
    warnings.push(...(found.warnings ?? []));
  }
  const ordered = [...new Map(buildOrder(items).map(i => [i.key, i])).values()];
  const unique = [];
  for (const item of ordered) {
    const refusal = await preflightItem(ctx, p, item);
    if (!refusal) { unique.push(item); continue; }
    counts[item.wave_kind] = Math.max(0, (counts[item.wave_kind] ?? 1) - 1);
    later.push({ wave: item.wave_kind, item: item.key, node: item.node, route: item.route, ...refusal });
  }
  const laterText = later.map(l => l.item ? l.item + ' (' + l.code + ': ' + l.details.missing.join(', ') + ')' : l.wave + ' (' + l.reason + ')').join(', ');
  if (!unique.length) return { data: { project_id: p.project_id, workspace_id: p.workspace_id, state: 'nothing_to_make', items: [], later, unrouted, warnings, readiness: readinessOf(warnings), ...(identities ? { identities } : {}) },
    summary: (later.length ? 'Nothing can be priced yet. Not counted: ' + laterText + '.' : 'Nothing is missing.') + ' No approval is needed.' + warningSentence(warnings) };
  // The wave is labelled by what it holds: the one kind its items share, else the earliest kind among them (items keep their own stage).
  const kind = GENERATE_ALL_WAVES.find(k => unique.some(i => i.wave_kind === k));
  const frozen = unique.map(({ wave_kind: _kind, ...item }) => item);
  const w = await ctx.repo.wave(ctx.owner, 'request', { project_id: p.project_id, workspace_id: p.workspace_id, wave: kind, items: frozen, idempotency_key: p.idempotency_key });
  const e = estimate(w.items);
  const lines = w.items.map(i => '- ' + i.label + ': ' + fmt(i.credits) + ' credits');
  return { data: { ...w, handle: w.wave_id, unit: e.unit, total: { estimate_credits: Number(w.estimate_credits), unit: e.unit, items: w.items.length }, counts, later, unrouted, warnings, readiness: readinessOf(warnings), ...(identities ? { identities } : {}),
    price_source: e.price_source, list: lines, approve: approve(w) },
  summary: 'Generate the rest: ' + plural(w.items.length, 'item') + ', about ' + fmt(w.estimate_credits) + ' credits in total.' + unknownCostSentence(w.items) + String.fromCharCode(10) + lines.join(String.fromCharCode(10)) +
    (identities?.explored.length ? String.fromCharCode(10) + 'First pictures made and linked: ' + identities.explored.map(e => e.node).join(', ') + '.' : '') +
    (identities?.failed.length ? String.fromCharCode(10) + 'First picture not made: ' + identities.failed.map(f => f.node + ' (' + f.code + ')').join(', ') + '.' : '') +
    (later.length ? String.fromCharCode(10) + 'Not counted yet: ' + laterText + '.' : '') +
    String.fromCharCode(10) + 'Nothing runs until the whole list is approved (handle ' + w.wave_id + ').' + warningSentence(warnings) };
}

export const waveTools = [
  {
    name: 'request_image_edit', title: 'Regenerate an image', bucket: 'media_drive', scope: ['projects:write', 'media:write'], render: 'wave', mutation: true,
    description: 'Regenerate one existing image: the original goes into Nano Banana 2.1 with a prompt that opens with "Edit image" and says what to change and how to correct it. The result takes the original\'s place. Name a storyboard frame by time_point, or any linked image by node (and media_id). Returns one wave with its price; the person approves it like any wave. Recompose the director board afterwards.',
    input: z.object({ project_id: projectId, workspace_id: workspaceId, time_point: z.string().max(40).optional(), node: nodeId.optional(), media_id: mediaId.optional(),
      change: z.string().min(3).max(2000), aspect_ratio: z.enum(WORKSPACE_RATIOS).optional(), idempotency_key: z.string().min(8).max(100) }).strict(),
    run: async (ctx, p) => {
      const w = await requestImageEdit(ctx, p);
      return { data: { ...w, approve: approve(w) }, summary: 'Image edit: about ' + fmt(w.estimate_credits) + ' credits. Waiting for approval; nothing is spent until the person approves.' };
    },
  },
  {
    name: 'request_wave_approval', title: 'Request approval for required media', bucket: 'media_drive', scope: ['projects:write', 'media:write'], render: 'wave', mutation: true,
    description: 'Freeze one wave of a workspace (recounted and repriced by the service, never taken from the caller) and return its items and price; show both to the person. The person approves in chat (Story Atom story_atom_approval present, then confirm with their words). If the person told the agent in chat it may approve on their behalf, the agent may call story_atom_approval action approve itself; every approval returns the price and items, and the person can withdraw this any time in chat. ' +
      'After approval each item\'s jobs are admitted without another approval for 24 hours. A newer request for the same wave of the workspace replaces one still waiting.',
    input: z.object({ ...shape, idempotency_key: z.string().min(8).max(100) }).strict(),
    run: async (ctx, p) => {
      const warnings = p.wave === 'references' ? await assertStyleConfirmed(ctx, p.project_id, p.workspace_id) : [];
      const e = await count(ctx, p);
      warnings.push(...e.warnings);
      if (!e.items.length) return { data: { project_id: p.project_id, workspace_id: p.workspace_id, wave: p.wave, items: [], unrouted: e.unrouted, state: 'nothing_to_make', warnings, readiness: readinessOf(warnings) },
        summary: 'Nothing in this wave is missing; no approval is needed.' + warningSentence(warnings) };
      const w = await ctx.repo.wave(ctx.owner, 'request', { project_id: p.project_id, workspace_id: p.workspace_id, wave: p.wave, items: e.items, idempotency_key: p.idempotency_key });
      const issues = promptIssuesOf(w.items ?? e.items);
      const arrangement_preview = arrangementPreviewOf(w.items ?? e.items);
      const board_warnings = boardWarningsOf(w.items ?? e.items);
      return { data: { ...w, title: WAVES[p.wave].title, unit: e.unit, unrouted: e.unrouted, warnings, readiness: readinessOf(warnings), ...(issues.length ? { video_prompt_issues: issues } : {}), ...(arrangement_preview.length ? { arrangement_preview } : {}), ...(board_warnings.length ? { board_warnings } : {}), approve: approve(w) },
        summary: WAVES[p.wave].title + ': ' + plural(w.items.length, 'item') + ', about ' + fmt(w.estimate_credits) + ' credits.' + unknownCostSentence(w.items) + ' Waiting for approval: the person (button, or present then confirm via story_atom_approval) or the agent calling approve itself if the person delegated it in chat.' + warningSentence(warnings) };
    },
  },
  {
    name: 'generate_all', title: 'Generate the rest of the workspace', bucket: 'media_drive', scope: ['projects:write', 'media:write'], render: 'wave', mutation: true,
    description: 'The Studio "Generate the rest" as one call: automatically generates and links first identity pictures (via explore_image on Z-Image / Nano Banana 2.1) for all remaining unpictured cast members and locations, counts every wave the workspace still lacks (references for cast & locations, storyboards, output clips; props are optional and excluded from auto-generation unless chosen), and freezes them as ONE wave with ONE item list, ONE total price and ONE handle (wave_id). ' +
      'Show the list and the total to the person; one approval (handle + manifest_hash + expected_version from approve) approves the whole list. Text only. Repeat the same idempotency_key to read the same wave back. ' +
      'Waves that cannot be counted yet (storyboards before the cast sheets exist) are named in later; call again after the references are made. Clips are counted but wait, by design, for kept frames and an approved storyboard. Does not submit paid work.',
    input: z.object({ ...scope, idempotency_key: z.string().min(8).max(100) }).strict(), run: generateAll,
  },
  {
    name: 'read_wave', title: 'Read required media waves', bucket: 'media_drive', scope: ['projects:read', 'media:read'], render: 'wave', readOnly: true, widget: true,
    description: 'One wave\'s state (pending_approval, approved, expired, cancelled), its items and the jobs admitted into it; without wave_id, the workspace\'s waves. Each prepared item shows its final prompt; a clip item shows its video prompt. A conversation approval also shows process-local preparation progress; it is unknown after a service restart.',
    input: z.object({ project_id: projectId, workspace_id: workspaceId.optional(), wave_id: waveId.optional() }).strict(),
    run: async (ctx, p) => {
      if (!p.wave_id) {
        const { waves } = await ctx.repo.wave(ctx.owner, 'list', p);
        return { data: { project_id: p.project_id, workspace_id: p.workspace_id ?? null, waves }, summary: plural(waves.length, 'wave') + ': ' + (waves.map(w => w.workspace_id + ' ' + w.wave + ' ' + w.state).join(', ') || 'none yet') + '.' };
      }
      const w = await ctx.repo.wave(ctx.owner, 'read', p);
      // An item that was prepared shows the final prompt of its (latest) job, read from the job's stored spec.
      const jobs = await withFinalPrompts(ctx, w.project_id ?? p.project_id, w.jobs ?? []);
      const prompts = new Map(jobs.filter(j => j.final_prompt !== null).map(j => [j.item_key, j.final_prompt]));
      const items = (w.items ?? []).map(i => (prompts.has(i.key) ? { ...i, final_prompt: prompts.get(i.key) } : i));
      const issues = promptIssuesOf(items);
      const arrangement_preview = arrangementPreviewOf(items);
      const board_warnings = boardWarningsOf(items);
      return { data: { ...w, jobs, items, preparation: readWavePreparation({ owner: ctx.owner, project_id: w.project_id ?? p.project_id, workspace_id: w.workspace_id ?? p.workspace_id ?? null, wave_id: w.wave_id ?? p.wave_id }), ...(issues.length ? { video_prompt_issues: issues } : {}), ...(arrangement_preview.length ? { arrangement_preview } : {}), ...(board_warnings.length ? { board_warnings } : {}), ...(w.state === 'pending_approval' ? { approve: approve(w) } : {}) },
        summary: WAVES[w.wave].title + ' wave is ' + w.state.replace('_', ' ') + ': ' + plural(w.jobs.length, 'job') + ' admitted.' };
    },
  },
];

// Review of a finished wave (MEDIA_LOCKED §2 WALK ALL RESULTS, ONE APPROVAL; §7 storyboard approval). The logic is in
// execution/review.js; these tools only carry it. Nothing in them runs a job: a redo wave waits for its APPROVE press.
const reviewScope = { project_id: projectId, wave_id: waveId };
const decision = z.object({ item: z.string().min(1).max(200), decision: z.enum(['keep', 'redo']), note: z.string().trim().max(500).optional() }).strict();
export const reviewTools = [
  {
    name: 'review_results', title: 'Review results of a wave', bucket: 'media_drive', scope: ['projects:read', 'media:read'], render: 'wave', readOnly: true,
    description: 'One finished wave\'s results as one list: every output to review, with its checks, flags and decision so far. References show a preview; a storyboard row shows its four frames; the composed director board is a visible media item (list_media). ' +
      'One total: rows, passed, flagged, credits spent, and the credits of the redo already proposed for this wave. Writes nothing. REVIEW ASSIST: review each item against the time point verbatim text, the sheets and their states, the style reference, continuity and the final_prompt; tell the person per item what matches and what contradicts, and propose keep or redo with a note. Advisory: the person decides; never auto-keep or spend on your own.',
    input: z.object(reviewScope).strict(),
    run: async (ctx, p) => {
      const data = await reviewResults(ctx, p);
      return { data: { ...data, ...(data.redo ? { approve: approve(data.redo) } : {}) },
        summary: data.title + ': ' + plural(data.total.rows, 'row') + ', ' + data.total.flagged + ' flagged, about ' + fmt(data.total.credits_spent) + ' credits spent' +
          (data.total.redo_rows ? '; redo of ' + plural(data.total.redo_rows, 'row') + ', about ' + fmt(data.total.redo_credits) + ' credits, waiting for approval.' : '.') };
    },
  },
  {
    name: 'submit_review', title: 'Submit review of a wave', bucket: 'media_drive', scope: ['projects:write', 'media:write'], render: 'wave', mutation: true,
    description: 'Record keep or redo for every row of one finished wave, in one batch. The redo rows become ONE redo wave, each item priced from the route table and waiting for approval (story_atom_approval). ' +
      'Nothing runs before approval. A keep is only for a row whose checks passed. REVIEW ASSIST: review each item against the time point verbatim text, the sheets and their states, the style reference, continuity and the final_prompt; tell the person per item what matches and what contradicts, and propose keep or redo with a note. Advisory: the person decides; never auto-keep or spend on your own.',
    input: z.object({ ...reviewScope, decisions: z.array(decision).min(1).max(500).optional(), keep_all_clean: z.boolean().optional() }).strict(),
    run: async (ctx, p) => {
      const data = await submitReview(ctx, p);
      return { data: { ...data, ...(data.redo ? { approve: approve(data.redo) } : {}) },
        summary: 'Recorded ' + plural(data.decided, 'decision') + (data.redo ? '; redo of ' + plural(data.rejected, 'item') + ' waiting for approval.' : '; nothing to redo.') +
          (data.warnings.length ? ' Advisory: ' + data.warnings.map(w => w.code).join(', ') + '.' : '') };
    },
  },
  {
    name: 'approve_storyboard', title: 'Approve a storyboard', bucket: 'media_drive', scope: ['projects:write'], render: 'wave', mutation: true,
    description: 'Approve one storyboard board once every frame of it is kept in review. Records the approval only: it spends nothing, and a clip of the board can then start. The director board is then composed and formats the clip prompt. REVIEW ASSIST: review each item against the time point verbatim text, the sheets and their states, the style reference, continuity and the final_prompt; tell the person per item what matches and what contradicts, and propose keep or redo with a note. Advisory: the person decides; never auto-keep or spend on your own.',
    input: z.object({ project_id: projectId, workspace_id: workspaceId, board: nodeId }).strict(),
    run: async (ctx, p) => {
      const data = await approveStoryboard(ctx, p);
      return { data, summary: 'Storyboard ' + p.board + ' approved: ' + plural(data.frames, 'frame') + ' kept.' +
        (data.warnings.length ? ' Advisory: ' + data.warnings.flatMap(w => w.frames).join(', ') + ' not kept yet.' : '') };
    },
  },
];
