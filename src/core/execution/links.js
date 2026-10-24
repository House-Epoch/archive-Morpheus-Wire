import { nameOf } from '../ids.js';
import { tagReference, tagStyleReference } from './image-preparation.js';
import { isBoardLink } from '../board-policy.js';

// Links carry media onto Story Atom nodes (01 §3 link_media). Every link is also handed to Story Atom; while it is
// unreachable the handoff is held and delivered when it returns (07).
//
// Clean copies only are stored and linked (spec:11). The name-tagged copy (label burned in; the style reference gets its
// STYLE REFERENCE ONLY band) is never stored: it is stamped in memory when a generation input is dispatched, from the clean
// original, under the node the caller named for that input (spec.inputs[].node). The CLEAN copy is the only one shown in
// the UI and offered for download, and the one Story Atom is told about. Legacy tagged rows stay readable.
export const NAME_TAG_ROLES = new Set(['reference', 'icon', 'state', 'sheet']);
const tagRole = role => NAME_TAG_ROLES.has(role) || role === 'style_ref';
const coded = (message, status = 409, details) => Object.assign(Error(message), { status, ...(details ? { details } : {}) });

const contract = (project_id, l) => ({ project_id, link_id: l.link_id, node: l.node, media_id: l.media_id, role: l.role,
  workspace_id: l.workspace_id ?? null, time_point: l.time_point ?? null, rebase: Boolean(l.rebase) });

// After clean links are written: hand every current clean link to Story Atom.
export async function afterLink(ctx, project_id, links) {
  const handed = [];
  for (const l of links) {
    if (l.variant !== 'clean') continue;
    // A late result that landed in version history is not announced as the node's media.
    if (!l.is_current) continue;
    // The composed director board is internal: Story Atom is never handed it (it stays a Morpheus Wire working link).
    if (isBoardLink(l)) continue;
    const sent = await ctx.storyAtom.linkMedia(ctx.owner, contract(project_id, l));
    if (sent.delivered) await ctx.repo.media(ctx.owner, 'synced', { project_id, link_ids: [l.link_id] });
    handed.push({ link_id: l.link_id, delivered: sent.delivered, held: sent.held });
  }
  return { handed, held: handed.some(h => h.held) };
}

export async function linkMedia(ctx, project_id, link, { idempotency_key } = {}) {
  const data = await ctx.repo.media(ctx.owner, 'node_link', { project_id, idempotency_key, ...link });
  const after = await afterLink(ctx, project_id, data.links);
  return { ...data, handed: after.handed, held: after.held };
}

// The tag role under which a clean media item is linked to one node (reference, icon, state, sheet or style_ref), or null
// when it is not linked to that node with a tag role. The node is named by the caller; a media item is never tagged with
// a name it is not linked to.
// The tag link of a clean media item under one node: { role, label }, or null. The label is the piece label the dissect gave
// it (association_meta.label, e.g. "Julie · FRONT"); a link without one is named from its node at dispatch.
export async function tagLinkFor(ctx, project_id, node, media_id) {
  if (!node) return null;
  const links = (await ctx.repo.media(ctx.owner, 'node_links', { project_id, node })).links;
  const link = links.find(l => l.media_id === media_id && tagRole(l.role));
  return link ? { role: link.role, label: link.association_meta?.label ?? null } : null;
}

export async function tagLinkOf(ctx, project_id, node, media_id) {
  return (await tagLinkFor(ctx, project_id, node, media_id))?.role ?? null;
}

// The generation copy of a clean original, stamped in memory now and never stored (spec:11). Returns the bytes only: no
// derive slot, no media row, nothing for a list or a delivery to show. Used when a tag-role input is dispatched.
export async function generationCopy(ctx, project_id, media_id, { role, node, label }) {
  if (!tagRole(role)) throw coded('media_not_taggable');
  const media = await ctx.repo.media(ctx.owner, 'media_capability', { project_id, media_id });
  if (media.status !== 'ready' || media.variant !== 'clean' || !/^image\/(png|jpeg|webp)$/.test(media.mime_type)) {
    throw coded('media_not_taggable');
  }
  const bytes = await ctx.repo.download(media.object_path);
  const tag = role === 'style_ref' ? await tagStyleReference(bytes)
    : await tagReference(bytes, { label: label || nameOf(node), cid: node, sourceRevision: media.sha256 || media.media_id });
  return { bytes: tag.bytes, mime_type: tag.mime_type, label: tag.label, sha256: tag.sha256 };
}

// What a generation input is frozen as: the clean id. A clean original that carries a tag role needs the node it is
// named under (input_node_required), and the node must hold it under a tag role (input_node_not_linked). The tagged copy
// is made at dispatch (provider-io.js bridgeInputs), never reused from an earlier provider job.
export async function generationInput(ctx, project_id, media_id, { node = null } = {}) {
  const media = await ctx.repo.media(ctx.owner, 'media_capability', { project_id, media_id });
  if (media.status !== 'ready') throw coded('media_not_ready');
  if (media.variant === 'clean' && media.needs_tag) {
    if (!node) throw coded('input_node_required', 400);
    if (!await tagLinkOf(ctx, project_id, node, media_id)) throw coded('input_node_not_linked', 409, { node });
  }
  return media.media_id;
}
