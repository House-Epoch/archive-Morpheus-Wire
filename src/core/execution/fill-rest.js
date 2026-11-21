import { createHash } from 'node:crypto';
import { exploreImage } from '../compose/explore-generate.js';
import { importExplorationImage } from './exploration-import.js';
import { isHiddenLink } from '../board-policy.js';
import { itemGraph } from '../tools/execution.js';

// "Generate the rest", step 1 (the Studio's fill-rest.mjs, server side): every cast member and place the references wave names that has no
// identity picture yet gets ONE free first picture (the existing explore_image path: Z-Image with no input, Nano Banana 2.1 at 1K with the
// style reference as input), linked at once as the node's base exactly as the Studio's Approve press links it (import_exploration_image:
// role reference, slot exploration_base, rebase true). Only then is the references wave counted and frozen.
// Idempotent: a node that already has a picture is skipped, and the exploration key is stable per project, workspace and node, so a retry
// reads the same stored picture back instead of making a second one. A node that fails is reported, never hidden, and does not stop the rest.
const IDENTITY_ROLES = new Set(['icon', 'reference', 'sheet']);
const MEDIA_ID = /^media_[0-9a-f]{32}$/;
const KIND_OF = { cast: 'cast', location: 'location' };
const SIZE = { cast: '2:3', location: '3:2' };
const text = v => (typeof v === 'string' ? v.trim() : '');

// The nodes to picture: the cast and the (parent) places of the references items, once each. A room inside another place (route sublocation) is not
// pictured on its own, as in the Studio (allIdentitiesNeeds leaves rooms out); an age variant is an edit of its parent's sheet.
export function identityNodes(items) {
  const nodes = new Map();
  for (const it of items) {
    const kind = KIND_OF[it.kind] ?? (it.kind === 'reference' ? ((it.route === 'cast_turnaround' || it.slot === 'cast_turnaround' || String(it.node || '').startsWith('character_')) ? 'cast' : ((String(it.route || it.slot || '').startsWith('location_') || String(it.node || '').startsWith('location_')) ? 'location' : null)) : null);
    if (!kind || !it.node || it.parent || it.of_node || ['sublocation', 'identity_variant'].includes(it.route)) continue;
    if (!nodes.has(it.node)) nodes.set(it.node, { node: it.node, kind });
  }
  return [...nodes.values()];
}

const isPictured = links => links.some(l => IDENTITY_ROLES.has(l.role) && l.is_current !== false && !l.is_stale && l.variant !== 'tagged' && !isHiddenLink(l));

// What the picture shows, in words, from the node's own graph fields (the same fields the cast and place routes draw from).
export function identityPrompt(kind, g, style) {
  const look = style ? ' Look of the story: ' + style : '';
  if (kind === 'cast') {
    const bits = [text(g.age) && text(g.age) + ' years old', text(g.appearance), text(g.wardrobe) && 'wearing ' + text(g.wardrobe), text(g.mark) && 'notable mark: ' + text(g.mark)].filter(Boolean);
    return 'Single standalone full-length portrait of ' + text(g.name) + (bits.length ? ', ' + bits.join(', ') : '') + '. One subject only, plain background, never a collage, grid or character sheet, no text.' + look;
  }
  const slice = g.location_slice && typeof g.location_slice === 'object' ? text(g.location_slice.description) : '';
  const about = slice || text(g.look) || (Array.isArray(g.contents) ? g.contents.join(', ') : '');
  return 'Single standalone establishing frame of ' + text(g.name) + (about ? ': ' + about : '') + '. No people, never a collage or grid, no text.' + look;
}

const keyOf = (project_id, workspace_id, node) => 'fillrest_' + createHash('sha256').update(JSON.stringify([project_id, workspace_id, node])).digest('hex').slice(0, 40);
const codeOf = error => error?.details?.reason ?? error?.message ?? 'explore_failed';
// What the result may show about a failure: the same sanitized code, message and details the error handler returns, never raw provider text.
// app.js imports this module through the wave tools, so it is loaded on first failure, not at module load.
const errorDetailOf = async error => (await import('../app.js')).errorDetail(error);
const shownFailure = async error => { const d = await errorDetailOf(error); return { code: d.code, reason: d.message, ...(d.details ? { details: d.details } : {}) }; };

export async function fillRest(ctx, { project_id, workspace_id, items, style_ref }) {
  const explored = [], already_pictured = [], failed = [];
  for (const { node, kind } of identityNodes(items)) {
    try {
      const links = (await ctx.repo.media(ctx.owner, 'node_links', { project_id, node })).links ?? [];
      if (isPictured(links)) { already_pictured.push({ node, kind }); continue; }
      const graph = await itemGraph(ctx, { project_id }, { workspace_id, node });
      if (!text(graph.name)) { failed.push({ node, kind, code: 'preset_field_missing', reason: 'The graph gives no name for ' + node + ', so no first picture can be described.', details: { missing: ['name'] } }); continue; }
      const key = keyOf(project_id, workspace_id, node);
      const prompt = identityPrompt(kind, graph, text(graph.style_line));
      // The style reference is the picture input (Nano Banana 2.1); with none, or one that cannot be read, Z-Image draws from words and the result says so.
      let reference = MEDIA_ID.test(style_ref ?? '') ? [style_ref] : [];
      let made, dropped = null;
      try { made = await exploreImage(ctx, { project_id, workspace_id, prompt, size: SIZE[kind], reference_media_ids: reference, idempotency_key: key }); }
      catch (error) {
        // Made where exploreImage chooses (the account's Higgsfield or the Wallet); a missing route is not retried without the reference.
        if (!reference.length || ['replicate_not_configured', 'provider_not_connected'].includes(codeOf(error))) throw error;
        dropped = (await errorDetailOf(error)).code; reference = [];
        made = await exploreImage(ctx, { project_id, workspace_id, prompt, size: SIZE[kind], reference_media_ids: [], idempotency_key: key });
      }
      const linked = await importExplorationImage(ctx, { project_id, workspace_id, node, kind, media_id: made.data.media_id, selected_by_person: true, idempotency_key: key });
      explored.push({ node, kind, media_id: made.data.media_id, model: made.data.model, dispatched_on: made.data.dispatched_on ?? null, role: linked.data.role, slot: linked.data.slot, held: Boolean(linked.data.held),
        ...(dropped ? { style_reference_dropped: dropped } : {}) });
    } catch (error) {
      if (error.message === 'story_atom_unavailable') throw error;
      ctx.log?.({ event: 'fill_rest_failed', node, code: codeOf(error) });
      failed.push({ node, kind, ...(await shownFailure(error)) });
    }
  }
  return { explored, already_pictured, failed };
}
