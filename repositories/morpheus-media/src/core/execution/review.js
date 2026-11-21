import { createHash } from 'node:crypto';
import { canonicalJson } from '../press.js';
import { notReadyOf, routeNotReady, routeOf } from './routes.js';
import { isBoardLink, isBoardMedia } from '../board-policy.js';
import { unitOf, WAVES, assertStyleConfirmed, coded, priceSlot, freezeBoardContext, boardContextMatchesProvided } from './waves.js';

// Review of a finished wave (MEDIA_LOCKED §2 WALK ALL RESULTS and ONE APPROVAL; §7 storyboard review and approval).
//   1. The person sees one list of everything the wave made, and one total (count, credits spent, credits of the redo).
//   2. The person decides keep or redo for every row. The rejected rows are redone TOGETHER in ONE redo wave, each item
//      priced from the route table, each with its own references (bound when its job is prepared). The redo wave waits for
//      the APPROVE press like any wave; nothing runs here.
//   3. A storyboard is reviewed frame by frame. Its composed board is a generation input (board-policy.js), not a review row.
//      Approving the storyboard records an approval per board; the clip route refuses to start for a board not approved.
//
// Decisions and storyboard approvals are kept by the wave gateway's review actions (review_record, review_read,
// storyboard_approve, storyboard_read), migration v19 (mwcp_review_decisions, mwcp_storyboard_approvals). A board never
// approved reads approved:false, so the storyboard gate still refuses its clips.

const TERMINAL = new Set(['ingested', 'provider_failed', 'cancelled']);
const FRAME_ROUTE = 'frame_regenerate';
// Routes that produce a new clip (provider tool generate_video, routes.js): the board must be approved before one starts.
// clip_extend is the automatic dialogue extension of a clip; it is gated like the clip itself. Pinned by a test that walks ROUTES.
export const STORYBOARD_GATED_ROUTES = new Set(['clip', 'clip_extend', 'music_video_clip']);
const round2 = n => Math.round(n * 100) / 100;
const byItem = (a, b) => (a.item < b.item ? -1 : a.item > b.item ? 1 : 0);

// The wave kind a redo runs in: the rows' own wave when they share one, else a rebuild (its stages keep the build order).
const waveOfRoute = route => (route.startsWith('frame_') ? 'storyboards' : routeOf(route)?.wave ?? null);
export const redoWaveOf = routes => {
  const kinds = [...new Set(routes.map(waveOfRoute))];
  return kinds.length === 1 && kinds[0] ? kinds[0] : 'rebuild';
};

// A job that was cancelled, or closed because its retry replaced it (jobs.js: ingest_fail superseded_by_retry), produced no
// output the person can judge. It is not a row: no decision is asked for it, and a keep or redo of it would only buy a duplicate.
export const isRetired = job => job.state === 'cancelled' || job.superseded_by != null || job.error_code === 'superseded_by_retry';

const checkOf = job => {
  if (job.state === 'ingested') return 'passed';
  if (job.state === 'cancelled') return 'cancelled';
  if (job.error_code === 'auto_check_failed' || job.state === 'provider_failed') return 'failed';
  return 'pending';
};

// A frame is the storyboard's own output on its time point (compose/service.js: role frame, slot storyboard_frame).
// The current one for this board wins; a stale or another board's frame is not the frame of this row.
async function frameOf(ctx, project_id, time_point, board) {
  const { links } = await ctx.repo.media(ctx.owner, 'node_links', { project_id, node: time_point, role: 'frame' });
  return links.find(l => !l.is_stale && (l.association_meta?.board_node ?? board) === board) ?? null;
}

// Rows of a wave, one per output the person reviews. A FRAME row's item is board:time_point, the same item in every wave,
// so a redo of that frame is decided against the same item. Any other row's item is its job id. The composed board is
// never a row: a storyboard that finished gives its frames, and one that did not gives a single row with no preview.
export async function reviewRows(ctx, project_id, wave) {
  const rows = [];
  for (const { job_id } of wave.jobs) {
    const job = await ctx.repo.execution(ctx.owner, 'read', { project_id, job_id });
    if (isRetired(job)) continue;
    const route = job.spec?.route, node = job.spec?.association?.node ?? null;
    const association = job.spec?.association || {};
    const blocked = wave.blocked?.get(job_id) ?? null;
    const base = { job_id, item_key: job.item_key ?? null, node, route, state: blocked ? 'blocked' : job.state, checks: blocked ? 'blocked' : checkOf(job),
      flags: blocked ? [blocked.reason] : job.error_code ? [job.error_code] : [], ...(blocked ? { blocked_by: { ...blocked, message: blockedSentence(blocked) } } : {}) };
    const time_points = (job.spec?.dissect?.board?.time_points ?? []).map(t => t.time_point);
    if (route === 'board_frame') {
      const time_point = job.spec.dissect.time_point;
      const redo = { node, route, time_point, time_points: [time_point] };
      Object.defineProperty(redo, '_board_context_source', { value: job.spec?.dissect?.board?.time_points, enumerable: false });
      if (job.state !== 'ingested') { rows.push({ ...base, item: job_id, role: 'storyboard', preview: null, redo }); continue; }
      const frame = await frameOf(ctx, project_id, time_point, node);
      const problems = frame?.association_meta?.problems ?? [];
      rows.push({ ...base, item: node + ':' + time_point, role: 'frame', time_point, checks: !frame ? 'missing' : problems.length ? 'failed' : 'passed', flags: problems,
        preview: frame ? { media_id: frame.media_id } : null, redo });
    } else if (route === 'storyboard' && job.state === 'ingested') {
      for (const time_point of time_points) {
        const frame = await frameOf(ctx, project_id, time_point, node);
        // The problems the frame's check found (compose/service.js writes them on the link): a failed frame is flagged and cannot be kept.
        const problems = frame?.association_meta?.problems ?? [];
        rows.push({ ...base, item: node + ':' + time_point, role: 'frame', time_point, checks: !frame ? 'missing' : problems.length ? 'failed' : 'passed', flags: problems,
          preview: frame ? { media_id: frame.media_id } : null, redo: { node, route: FRAME_ROUTE, time_point } });
      }
    } else if (route === 'storyboard') {
      rows.push({ ...base, item: job_id, role: 'storyboard', preview: null, redo: { node, route, time_points } });
    } else {
      const ready = (job.outputs || []).find(o => o.status === 'ready');
      const time_point = association.time_point ?? null;
      rows.push({ ...base, item: job_id, role: association.role ?? route, time_point,
        preview: ['references', 'outputs', 'cover'].includes(routeOf(route)?.wave) && ready ? { media_id: ready.media_id } : null,
        redo: { node, route, time_point, time_points: association.time_points } });
    }
  }
  return rows;
}
const publicRow = ({ redo, ...row }) => row;
const BOARD_CONTEXT_KEYS = ['board_context', 'current_time_point', 'board_context_version', 'board_context_sha256', 'board_source_sha256', 'board_basis_sha256', 'board_context_origin'];
const withoutBoardContext = entry => Object.fromEntries(Object.entries(entry).filter(([key]) => !BOARD_CONTEXT_KEYS.includes(key)));
// The board's current canonical source for a frame redo. Null when Story Atom cannot give it: the redo then goes on the legacy prompt path.
async function currentBoardSource(ctx, project_id, workspace_id, time_point) {
  if (typeof ctx.storyAtom?.boardInputs !== 'function') return null;
  try {
    const current = await ctx.storyAtom.boardInputs(ctx.owner, { project_id, workspace_id, time_point });
    return freezeBoardContext(current?.time_points, time_point);
  } catch (error) {
    if (error.message === 'story_atom_unavailable' || error.message === 'story_atom_not_configured') throw error;
    return null;
  }
}
// The redo item of a row. The decision's note travels with the item on every route; a frame redo also freezes its board context
// (a context that cannot be frozen falls back to the plain entry).
const entryOf = (row, decision) => {
  const source = row.redo?._board_context_source;
  const { _board_context_source, ...entry } = row.redo;
  const note = typeof decision?.note === 'string' && decision.note.length ? decision.note : undefined;
  const priced = { ...entry, slot: entry.route, route: entry.route, ...(note ? { redo_note: note } : {}) };
  if (entry.route !== 'board_frame') return priced;
  try {
    return { ...priced, ...freezeBoardContext(source, entry.time_point, { origin: 'redo_original', redo_note: note }) };
  } catch (error) {
    if (error.message !== 'board_context_unavailable') throw error;
    return priced;
  }
};

// A job that waits for a parent picture which this wave will not make: the parent's own job in the wave ended without a result
// (provider_failed, cancelled), or no job of the wave makes it at all. Such a job can never run on its own, so it is SETTLED: it is a
// review row (checks 'blocked', with the reason) that can be redone, never an open job that holds the wave forever (live run
// 2026-11-11: two wardrobe jobs waited on failed cast sheets and review_results answered wave_not_finished for good).
// Returns null while the parent may still come (its job is running or stored), else { node, slot, step, reason, parent_job_id, parent_error }.
const PARENT_SLOT_ROUTES = Object.freeze({ location_topdown: 'location_final' });
export async function blockedBy(ctx, project_id, wave, job, readJob = id => ctx.repo.execution(ctx.owner, 'read', { project_id, job_id: id })) {
  const missing = job?.spec?.waiting_parent?.missing ?? [];
  if (!missing.length || TERMINAL.has(job.state)) return null;
  for (const w of missing) {
    // A frame waiting on another item of this wave (frame 1, or the frame before it).
    if (w.item) {
      const last = (wave.jobs ?? []).filter(j => j.item_key === w.item).at(-1);
      if (!last) return { ...w, reason: 'parent_not_in_wave' };
      if (last.state === 'ingested' || !TERMINAL.has(last.state)) continue;
      return { ...w, reason: 'parent_failed', parent_job_id: last.job_id, parent_error: (await readJob(last.job_id).catch(() => null))?.error_code ?? last.state };
    }
    // A graph parent (a sheet, a draft): the jobs of this wave that make that slot of that node.
    const route = PARENT_SLOT_ROUTES[w.slot] ?? w.slot;
    const makers = [];
    for (const j of wave.jobs ?? []) {
      if (j.job_id === job.job_id) continue;
      const full = await readJob(j.job_id).catch(() => null);
      if (!full || full.superseded_by) continue;
      const a = full.spec?.association ?? {};
      if (a.node === w.node && (a.slot === w.slot || full.spec?.route === route)) makers.push(full);
    }
    if (!makers.length) {
      // Already linked (another wave made it): it is coming, the queue re-prepares this job.
      const links = (await ctx.repo.media(ctx.owner, 'node_links', { project_id, node: w.node }).catch(() => null))?.links ?? [];
      if (links.some(l => l.slot === w.slot && !l.is_stale)) continue;
      return { ...w, reason: 'parent_not_in_wave' };
    }
    if (makers.some(m => !TERMINAL.has(m.state) || m.state === 'ingested')) continue;
    const last = makers.at(-1);
    return { ...w, reason: 'parent_failed', parent_job_id: last.job_id, parent_error: last.error_code ?? last.state };
  }
  return null;
}
export const blockedSentence = b => 'Waits for ' + (b.step ?? 'its parent') + ' of ' + (b.node ?? 'its parent') + ', which '
  + (b.reason === 'parent_failed' ? 'failed (' + (b.parent_error ?? 'failed') + ', job ' + b.parent_job_id + ')' : 'this wave does not make')
  + '. Redo it together with its parent; it never runs on its own.';

// A finished wave: approved (or its approval expired) with every job at a final state or settled as blocked by its parent.
// The same rule answers every call: rows only when nothing can still change, else wave_not_finished naming the open jobs.
async function finishedWave(ctx, project_id, wave_id) {
  const wave = await ctx.repo.wave(ctx.owner, 'read', { project_id, wave_id });
  if (!['approved', 'expired'].includes(wave.state)) throw coded('wave_not_approved', 409, { state: wave.state });
  const blocked = new Map();
  const open = [];
  for (const j of wave.jobs.filter(x => !TERMINAL.has(x.state))) {
    const full = await ctx.repo.execution(ctx.owner, 'read', { project_id, job_id: j.job_id }).catch(() => null);
    const b = full ? await blockedBy(ctx, project_id, wave, full) : null;
    if (b) blocked.set(j.job_id, b); else open.push(j.job_id);
  }
  if (!wave.jobs.length || open.length) throw coded('wave_not_finished', 409, { jobs: wave.jobs.length, open_jobs: open.length, open: open.slice(0, 20) });
  return Object.assign(wave, { blocked });
}

// The latest decision for each item of the workspace (keep or redo), as recorded by submitReview.
async function decisionsOf(ctx, project_id, workspace_id) {
  const { decisions } = await ctx.repo.wave(ctx.owner, 'review_read', { project_id, workspace_id });
  return new Map((decisions ?? []).map(d => [d.item, d]));
}

// WALK ALL RESULTS: one list and one total for a finished wave. Read only.
export async function reviewResults(ctx, { project_id, wave_id }) {
  const wave = await finishedWave(ctx, project_id, wave_id);
  const rows = await reviewRows(ctx, project_id, wave);
  const decided = await decisionsOf(ctx, project_id, wave.workspace_id);
  // Credits spent: the item of every job that was stored, once per item (a storyboard is one item for all its frames).
  const prices = new Map(wave.items.map(i => [i.key, Number(i.credits)]));
  const stored = new Set(wave.jobs.filter(j => j.state === 'ingested').map(j => j.item_key));
  const credits_spent = round2([...stored].reduce((sum, key) => sum + (prices.get(key) ?? 0), 0));
  // The redo this review proposed (its decisions carry the redo wave's id).
  const redoId = [...decided.values()].find(d => d.wave_id === wave_id && d.redo_wave_id)?.redo_wave_id ?? null;
  const redo = redoId ? await ctx.repo.wave(ctx.owner, 'read', { project_id, wave_id: redoId }) : null;
  const flagged = rows.filter(r => r.checks !== 'passed' || r.flags.length > 0).length;
  return {
    project_id, workspace_id: wave.workspace_id, wave_id, wave: wave.wave, title: WAVES[wave.wave].title, unit: unitOf(wave.items),
    rows: rows.map(r => ({ ...publicRow(r), decision: decided.get(r.item)?.decision ?? null })),
    total: { rows: rows.length, passed: rows.length - flagged, flagged, credits_spent, redo_rows: redo ? redo.items.length : 0,
      redo_credits: redo ? round2(Number(redo.estimate_credits)) : 0, unit: unitOf(wave.items) },
    redo,
  };
}

// ONE APPROVAL of the edit batch. Every row needs a decision; a keep is only for a row whose checks passed. The rejected
// rows become ONE redo wave (request, not approved): priced from the route table, each item alone.
export async function submitReview(ctx, { project_id, wave_id, decisions: rawDecisions, keep_all_clean = false }) {
  const wave = await finishedWave(ctx, project_id, wave_id);
  const warnings = [];
  const rows = await reviewRows(ctx, project_id, wave);
  const explicit = Array.isArray(rawDecisions) ? rawDecisions : [];
  const explicitItems = new Set(explicit.map(d => d.item));
  const decisions = keep_all_clean
    ? [...explicit, ...rows.filter(r => !explicitItems.has(r.item) && r.checks === 'passed').map(r => ({ item: r.item, decision: 'keep' }))]
    : explicit;
  const rowOf = new Map(rows.map(r => [r.item, r]));
  const given = new Set();
  for (const d of decisions) {
    if (!rowOf.has(d.item)) throw coded('unknown_item', 400, { item: d.item });
    if (given.has(d.item)) throw coded('duplicate_item', 400, { item: d.item });
    given.add(d.item);
    if (d.decision === 'keep' && rowOf.get(d.item).checks !== 'passed') throw coded('not_keepable', 409, { item: d.item, checks: rowOf.get(d.item).checks });
  }
  const missing = rows.map(r => r.item).filter(item => !given.has(item));
  if (missing.length) warnings.push({ code: 'review_incomplete', missing });

  const rejected = decisions.filter(d => d.decision === 'redo').map(d => rowOf.get(d.item));
  let redo = null;
  if (rejected.length) {
    // A frame redo runs on frame_regenerate, which is not ready yet (routes.js): refused plainly, nothing is recorded.
    const notReady = rejected.find(r => notReadyOf(ctx).has(r.redo.route));
    if (notReady) throw routeNotReady(notReady.redo.route);
    const decisionOf = new Map(decisions.map(d => [d.item, d]));
    const priced = [];
    for (const row of rejected) {
      let entry = entryOf(row, decisionOf.get(row.item));
      if (entry.route === 'board_frame') {
        const source = entry.board_context ? await currentBoardSource(ctx, project_id, wave.workspace_id, entry.time_point) : null;
        if (!source) {
          // The board's source cannot be read now: the redo keeps its note and goes on the legacy prompt path, named as a warning.
          entry = withoutBoardContext(entry);
          warnings.push({ code: 'board_context_unavailable', item: row.item });
        } else {
          if (!boardContextMatchesProvided(entry.board_context, source.board_context)) {
            throw coded('board_context_changed', 409, { board: entry.node, time_point: entry.time_point });
          }
          // Preserve the exact original prompt snapshot, but bind preparation to the complete current canonical basis.
          entry.board_context_version = source.board_context_version;
          entry.board_source_sha256 = source.board_source_sha256;
          entry.board_basis_sha256 = source.board_basis_sha256;
        }
      }
      priced.push(priceSlot(wave.workspace_id, entry));
    }
    if (priced.includes(null)) throw coded('no_route', 409, { items: rejected.filter((_, i) => priced[i] === null).map(r => r.item) });
    // A job retried in the same wave (one cancelled, one ingested) is two rows of ONE item: redone once (a wave's item keys are unique).
    const items = [...new Map(priced.map(i => [i.key, i])).values()];
    const wave_kind = redoWaveOf(items.map(i => i.route));
    if (wave_kind === 'references') warnings.push(...await assertStyleConfirmed(ctx, project_id, wave.workspace_id));
    const sorted = [...decisions].sort(byItem);
    const idempotency_key = 'review-' + createHash('sha256').update(canonicalJson({ wave_id, decisions: sorted })).digest('hex').slice(0, 40);
    redo = await ctx.repo.wave(ctx.owner, 'request', { project_id, workspace_id: wave.workspace_id, wave: wave_kind, items, idempotency_key });
  }
  await ctx.repo.wave(ctx.owner, 'review_record', { project_id, workspace_id: wave.workspace_id, wave_id, redo_wave_id: redo?.wave_id ?? null,
    decisions: decisions.map(d => ({ item: d.item, decision: d.decision, note: d.note ?? null })) });
  // A job blocked by its failed parent never ran and never will: once the review is recorded it is cancelled (nothing was spent), so
  // the queue stops waiting on it; a redo of it, decided above, runs in the redo wave with its parent.
  for (const job_id of wave.blocked?.keys() ?? []) {
    const job = await ctx.repo.execution(ctx.owner, 'read', { project_id, job_id }).catch(() => null);
    if (job && !TERMINAL.has(job.state)) await ctx.repo.execution(ctx.owner, 'cancel', { project_id, job_id, expected_version: job.version }).catch(() => null);
  }
  // A board with a frame or the board itself sent back is approved again only after its redo is reviewed.
  for (const board of new Set(rejected.filter(r => r.role === 'frame' || r.role === 'storyboard').map(r => r.node)))
    await ctx.repo.wave(ctx.owner, 'storyboard_approve', { project_id, workspace_id: wave.workspace_id, board, approved: false });
  return { project_id, workspace_id: wave.workspace_id, wave_id, decided: decisions.length, rejected: rejected.length, redo, warnings };
}

// STORYBOARD APPROVAL: the person approves a board once every frame of it is kept. Records approval only; spends nothing.
// The frames' decisions are the latest decisions of the workspace for items board:time_point.
// Shared Media Pool: if a board's frames were already generated and linked cleanly in the shared pool (e.g. from a trailer
// or film workspace), approveStoryboard verifies all board time_points have non-stale frame links with zero open problems
// and records storyboard_approve for this workspace without requiring a redundant storyboard wave.
export async function approveStoryboard(ctx, { project_id, workspace_id, board }) {
  const frames = [...(await decisionsOf(ctx, project_id, workspace_id)).values()].filter(d => d.item.startsWith(board + ':'));
  if (!frames.length) {
    let boardTps = [board];
    if (ctx.storyAtom?.boardInputs) {
      try {
        const bi = await ctx.storyAtom.boardInputs(ctx.owner, { project_id, workspace_id, time_point: board });
        if (Array.isArray(bi?.time_points) && bi.time_points.length) {
          boardTps = bi.time_points.map(t => t.time_point ?? t.id).filter(Boolean);
        }
      } catch {
        boardTps = [board];
      }
    }
    const foundFrames = [];
    for (const tp of boardTps) {
      const f = await frameOf(ctx, project_id, tp, board);
      if (f) foundFrames.push({ tp, frame: f });
    }
    if (foundFrames.length < boardTps.length) throw coded('storyboard_not_found', 404, { board });
    const badFrames = foundFrames
      .filter(({ frame }) => Array.isArray(frame?.association_meta?.problems) && frame.association_meta.problems.length > 0)
      .map(({ tp }) => `${board}:${tp}`);
    const warnings = badFrames.length ? [{ code: 'frames_not_approved', frames: badFrames }] : [];
    await ctx.repo.wave(ctx.owner, 'storyboard_approve', { project_id, workspace_id, board, approved: true });
    return { project_id, workspace_id, board, approved: true, frames: boardTps.length, shared_pool: true, warnings };
  }
  const open = frames.filter(d => d.decision !== 'keep').map(d => d.item).sort();
  const warnings = open.length ? [{ code: 'frames_not_approved', frames: open }] : [];
  await ctx.repo.wave(ctx.owner, 'storyboard_approve', { project_id, workspace_id, board, approved: true });
  return { project_id, workspace_id, board, approved: true, frames: frames.length, warnings };
}

// THE GATE (MEDIA_LOCKED §7): a clip of a board starts only when the board is approved. jobs.js calls it in prepare, before
// anything is stored or submitted. Routes not in STORYBOARD_GATED_ROUTES are not affected.
// Returns the advisory warnings ([] when clear). With strict, an unapproved board throws storyboard_not_approved instead.
export async function assertStoryboardApproved(ctx, p, { strict = false } = {}) {
  if (!STORYBOARD_GATED_ROUTES.has(p.route)) return [];
  const refuse = (reason) => coded('storyboard_not_approved', 409, { board: p.node ?? null, route: p.route, reason });
  // One key on both sides: an approval is stored under (workspace_id, board) and read under the same pair. The clip is linked
  // under its association, so an association that names another workspace or board is refused before anything is read.
  const workspace_id = p.workspace_id ?? null, board = p.node ?? null;
  if (!workspace_id || !board) throw refuse('not_approved');
  if (p.association?.workspace_id != null && p.association.workspace_id !== workspace_id) throw refuse('workspace_mismatch');
  if (p.association?.node != null && p.association.node !== board) throw refuse('board_mismatch');
  const state = await ctx.repo.wave(ctx.owner, 'storyboard_read', { project_id: p.project_id, workspace_id, board });
  const warnings = [];
  if (state?.approved !== true) {
    if (strict) throw refuse('not_approved');
    warnings.push({ code: 'storyboard_not_approved', message: 'This board is not approved yet; the clip is prepared anyway and still needs its price approved.', board, route: p.route });
  }
  // The approval covers this board only: every internal board input must be linked under the approved node as its board
  // (a board approved here cannot feed a clip of another board).
  const boardInputs = [];
  for (const input of p.inputs ?? []) {
    const media = await ctx.repo.media(ctx.owner, 'media_capability', { project_id: p.project_id, media_id: input.media_id });
    if (isBoardMedia(media)) boardInputs.push(input.media_id);
  }
  if (!boardInputs.length) return warnings;
  const links = (await ctx.repo.media(ctx.owner, 'node_links', { project_id: p.project_id, node: p.node })).links;
  for (const media_id of boardInputs) {
    if (!links.some(l => l.media_id === media_id && isBoardLink(l))) throw refuse('board_input_not_of_board');
  }
  return warnings;
}
