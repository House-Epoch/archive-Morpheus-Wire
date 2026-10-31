import { createHash } from 'node:crypto';
import { nameOf } from '../ids.js';
import { tagReference, tagStyleReference } from './image-preparation.js';
import { isBoardLink, isHiddenLink } from '../board-policy.js';

// Links carry media onto Story Atom nodes (01 §3 link_media). Every link is also handed to Story Atom; while it is
// unreachable the handoff is held and delivered when it returns (07).
//
// Store both (EJ 2026-10-26, over MEDIA_LOCKED §1.3/1.5 and round 2's "stamp on the fly, never stored"): every clean picture
// linked in a tag role keeps a stored name-tagged copy beside it (label burned in; the style reference gets its STYLE REFERENCE
// ONLY band), stamped from the clean original under the node it is linked to. It is the media row's one tagged variant: never
// listed, previewed or delivered (list_media, readyMedia and chat previews take clean copies only). Generations read it. The
// CLEAN copy is the only one shown in the UI and offered for download, and the one Story Atom is told about.
export const NAME_TAG_ROLES = new Set(['reference', 'icon', 'state', 'sheet']);
const tagRole = role => NAME_TAG_ROLES.has(role) || role === 'style_ref';
const coded = (message, status = 409, details) => Object.assign(Error(message), { status, ...(details ? { details } : {}) });

// The slot goes with every link: Story Atom decides what is done by it and fills a cast member's sheet field from the front piece
// (loop 8: no slot was sent, so no character ever counted as done and every wave would bill a finished sheet again).
const contract = (project_id, l) => ({ project_id, link_id: l.link_id, node: l.node, media_id: l.media_id, role: l.role,
  workspace_id: l.workspace_id ?? null, time_point: l.time_point ?? null, rebase: Boolean(l.rebase), ...(l.slot ? { slot: l.slot } : {}) });

// After clean links are written: hand every current clean link to Story Atom, as a media intake form (assign by node id; the tagged
// copy's id when the picture has one, so Story Atom keeps the pair on one link; story-atom.js falls back to link_media).
export async function afterLink(ctx, project_id, links) {
  const handed = [];
  for (const l of links) {
    if (l.variant !== 'clean') continue;
    // A late result that landed in version history is not announced as the node's media.
    if (!l.is_current) continue;
    // The composed director board and a whole cast sheet are internal: Story Atom is never handed them (Morpheus Wire working links).
    if (isHiddenLink(l)) continue;
    const tagged = tagRole(l.role) ? (await ctx.repo.media(ctx.owner, 'media_capability', { project_id, media_id: l.media_id }).catch(() => null))?.tagged?.media_id ?? null : null;
    const sent = await ctx.storyAtom.linkMedia(ctx.owner, { ...contract(project_id, l), assign: { node: l.node }, ...(tagged ? { tagged_media_id: tagged } : {}) });
    if (sent.delivered) await ctx.repo.media(ctx.owner, 'synced', { project_id, link_ids: [l.link_id] });
    handed.push({ link_id: l.link_id, delivered: sent.delivered, held: sent.held });
  }
  return { handed, held: handed.some(h => h.held) };
}

export async function linkMedia(ctx, project_id, link, { idempotency_key } = {}) {
  const data = await ctx.repo.media(ctx.owner, 'node_link', { project_id, idempotency_key, ...link });
  // The tagged copy first, so its id goes to Story Atom with the link.
  await tagCopiesOf(ctx, project_id, data.links);
  const after = await afterLink(ctx, project_id, data.links);
  return { ...data, handed: after.handed, held: after.held };
}

// At link time: the stored tagged copy of each clean picture now linked in a tag role. A copy that cannot be made now is made
// when a generation first reads the picture (generationCopy), so a link never fails for it.
export async function tagCopiesOf(ctx, project_id, links = []) {
  for (const l of links) {
    if (l.variant !== 'clean' || !l.is_current || !tagRole(l.role) || isBoardLink(l)) continue;
    try { await generationCopy(ctx, project_id, l.media_id, { role: l.role, node: l.node, label: l.association_meta?.label ?? undefined }); }
    catch (error) { ctx.log?.({ level: 'warn', event: 'tag_copy_deferred', media_id: l.media_id, error: error.message }); }
  }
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

// What a stored tagged copy carries: the tag (style band, or the label under its node) and the clean original it was stamped from.
const tagKeyOf = (media, { role, node, label }) => createHash('sha256')
  .update(JSON.stringify(role === 'style_ref' ? ['style_ref', media.sha256 || media.media_id] : ['name', label || nameOf(node), node, media.sha256 || media.media_id])).digest('hex');
// The key each stored tagged copy holds now, when it was stamped again in place (a ready row's metadata keeps its first key).
const RETAGGED = new Map();

// The generation copy of a clean original: its stored tagged copy when that carries this tag, else stamped now from the clean
// original and stored (the row's one tagged variant, created, or replaced in place when the label changed). Returns the bytes.
// A copy that cannot be stored is still returned, so a generation never waits on storage. Used when a tag-role input is dispatched.
export async function generationCopy(ctx, project_id, media_id, { role, node, label }) {
  if (!tagRole(role)) throw coded('media_not_taggable');
  const media = await ctx.repo.media(ctx.owner, 'media_capability', { project_id, media_id });
  if (media.status !== 'ready' || media.variant !== 'clean' || !/^image\/(png|jpeg|webp)$/.test(media.mime_type)) {
    throw coded('media_not_taggable');
  }
  const key = tagKeyOf(media, { role, node, label });
  const stored = media.tagged?.status === 'ready' ? media.tagged : null;
  if (stored && (RETAGGED.get(stored.media_id) ?? stored.metadata?.tag_key) === key) {
    try {
      const bytes = await ctx.repo.download(stored.object_path);
      return { bytes, mime_type: stored.mime_type || 'image/png', label: stored.metadata?.label ?? null, sha256: createHash('sha256').update(bytes).digest('hex'), stored: true };
    } catch { /* the stored copy is unreadable: stamp it again below */ }
  }
  const bytes = await ctx.repo.download(media.object_path);
  const tag = role === 'style_ref' ? await tagStyleReference(bytes)
    : await tagReference(bytes, { label: label || nameOf(node), cid: node, sourceRevision: media.sha256 || media.media_id });
  const copy = { bytes: tag.bytes, mime_type: tag.mime_type, label: tag.label, sha256: tag.sha256 };
  try {
    if (stored) {
      // Replaced in place (EJ Q4: the copy is replaced with its original). The row records the tag it now carries (derive_retag,
      // v21); until that lands the key is also held here, so a copy is never served under the tag it had before.
      await ctx.repo.store(stored.object_path, tag.bytes, tag.mime_type);
      RETAGGED.set(stored.media_id, key);
      await ctx.repo.media(ctx.owner, 'derive_retag', { project_id, media_id: stored.media_id, sha256: tag.sha256, size: tag.bytes.length,
        metadata: { ...(stored.metadata ?? {}), kind: 'morpheus.tagged_copy/v1', internal: true, tag_key: key, role, node: node ?? null, label: tag.label ?? null } })
        .catch(error => ctx.log?.({ level: 'warn', event: 'tag_copy_retag_not_recorded', media_id: stored.media_id, error: error.message }));
    } else {
      const slot = await ctx.repo.media(ctx.owner, 'derive_reserve', { project_id, clean_media_id: media_id, size: tag.bytes.length,
        metadata: { kind: 'morpheus.tagged_copy/v1', internal: true, tag_key: key, role, node: node ?? null, label: tag.label ?? null } });
      await ctx.repo.store(slot.object_path, tag.bytes, tag.mime_type);
      await ctx.repo.media(ctx.owner, 'derive_finalize', { project_id, media_id: slot.media_id, sha256: tag.sha256 });
    }
    return { ...copy, stored: true };
  } catch (error) {
    ctx.log?.({ level: 'warn', event: 'tag_copy_not_stored', media_id, error: error.message });
    return { ...copy, stored: false };
  }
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

// A node's current links in one workspace: this workspace's first, then those of no workspace; another workspace's never.
export async function currentSlots(ctx, project_id, node, workspace_id = null) {
  const all = (await ctx.repo.media(ctx.owner, 'node_links', { project_id, node })).links ?? [];
  const mine = l => Boolean(workspace_id) && l.workspace_id === workspace_id;
  const links = all.filter(l => !l.workspace_id || !workspace_id || mine(l)).sort((a, b) => Number(mine(b)) - Number(mine(a)));
  const by = new Map();
  for (const l of links) if (!l.is_stale && l.slot && !by.has(l.slot)) by.set(l.slot, l);
  return { slot: s => by.get(s)?.media_id, links };
}
