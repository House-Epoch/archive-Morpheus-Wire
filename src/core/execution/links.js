import { nameOf } from '../ids.js';
import { tagReference, tagStyleReference } from './image-preparation.js';

// Links carry media onto Story Atom nodes (01 §3 link_media). Every link is also handed to Story Atom; while it is
// unreachable the handoff is held and delivered when it returns (07).
//
// Tagged + clean copies (12 rule 18): both are stored and linked to the same node. The TAGGED copy (name label burned in;
// the style reference gets its STYLE REFERENCE ONLY band) is the only one fed to generation. The CLEAN copy is the only
// one shown in the UI and offered for download, and the one Story Atom is told about.
export const NAME_TAG_ROLES = new Set(['reference', 'icon', 'state', 'sheet']);
const tagRole = role => NAME_TAG_ROLES.has(role) || role === 'style_ref';

export async function ensureTaggedCopy(ctx, project_id, media_id, { node, role, label }) {
  const media = await ctx.repo.media(ctx.owner, 'media_capability', { project_id, media_id });
  if (media.variant !== 'clean' || media.status !== 'ready' || !/^image\/(png|jpeg|webp)$/.test(media.mime_type)) return null;
  if (media.tagged?.status === 'ready') return media.tagged.media_id;
  const bytes = await ctx.repo.download(media.object_path);
  const tag = role === 'style_ref' ? await tagStyleReference(bytes)
    : await tagReference(bytes, { label: label || nameOf(node), cid: node, sourceRevision: media.sha256 || media.media_id });
  const slot = await ctx.repo.media(ctx.owner, 'derive_reserve', { project_id, clean_media_id: media_id, size: tag.bytes.length,
    metadata: { kind: 'morpheus.tagged_copy/v1', label: tag.label, node, source_media_id: media_id, source_sha256: media.sha256 ?? null } });
  if (slot.status === 'pending') {
    await ctx.repo.store(slot.object_path, tag.bytes, 'image/png');
    await ctx.repo.media(ctx.owner, 'derive_finalize', { project_id, media_id: slot.media_id, sha256: tag.sha256 });
  }
  return slot.media_id;
}

const contract = (project_id, l) => ({ project_id, link_id: l.link_id, node: l.node, media_id: l.media_id, role: l.role,
  workspace_id: l.workspace_id ?? null, time_point: l.time_point ?? null, rebase: Boolean(l.rebase) });

// After clean links are written: make and link each tagged copy, then hand every clean link to Story Atom.
// A tagging failure is flagged, never silently skipped (01 rule 3); the clean link stands.
export async function afterLink(ctx, project_id, links, { label } = {}) {
  const tagged = [], handed = [];
  for (const l of links) {
    if (l.variant !== 'clean') continue;
    if (tagRole(l.role)) {
      try {
        const tagged_id = await ensureTaggedCopy(ctx, project_id, l.media_id, { node: l.node, role: l.role, label });
        if (tagged_id) {
          const t = await ctx.repo.media(ctx.owner, 'node_link', { project_id, idempotency_key: 'tag-' + l.link_id, media_id: tagged_id, node: l.node, role: l.role,
            slot: l.slot ?? null, workspace_id: l.workspace_id ?? null, time_point: l.time_point ?? null, rebase: Boolean(l.rebase), request_seq: l.request_seq });
          tagged.push(...t.links);
        }
      } catch (error) {
        await ctx.storyAtom.raiseFlag(ctx.owner, { project_id, kind: 'tagging_failed', node: l.node,
          message: 'The name label could not be added to ' + l.media_id + ' (' + (error.message || 'error') + '); it will not be used for generation until it is tagged.' });
      }
    }
    // A late result that landed in version history is not announced as the node's media.
    if (!l.is_current) continue;
    const sent = await ctx.storyAtom.linkMedia(ctx.owner, contract(project_id, l));
    if (sent.delivered) await ctx.repo.media(ctx.owner, 'synced', { project_id, link_ids: [l.link_id] });
    handed.push({ link_id: l.link_id, delivered: sent.delivered, held: sent.held });
  }
  return { tagged, handed, held: handed.some(h => h.held) };
}

export async function linkMedia(ctx, project_id, link, { idempotency_key, label } = {}) {
  const data = await ctx.repo.media(ctx.owner, 'node_link', { project_id, idempotency_key, ...link });
  const after = await afterLink(ctx, project_id, data.links, { label });
  return { ...data, tagged: after.tagged, handed: after.handed, held: after.held };
}

// The generation copy of a clean original, stamped in memory now and never stored (spec:11). Returns the bytes only: no
// derive slot, no media row, nothing for a list or a delivery to show. Used when a reference or the style reference is
// handed to the provider.
export async function generationCopy(ctx, project_id, media_id, { role, node, label }) {
  if (!tagRole(role)) throw Object.assign(Error('media_not_taggable'), { status: 409 });
  const media = await ctx.repo.media(ctx.owner, 'media_capability', { project_id, media_id });
  if (media.status !== 'ready' || media.variant !== 'clean' || !/^image\/(png|jpeg|webp)$/.test(media.mime_type)) {
    throw Object.assign(Error('media_not_taggable'), { status: 409 });
  }
  const bytes = await ctx.repo.download(media.object_path);
  const tag = role === 'style_ref' ? await tagStyleReference(bytes)
    : await tagReference(bytes, { label: label || nameOf(node), cid: node, sourceRevision: media.sha256 || media.media_id });
  return { bytes: tag.bytes, mime_type: tag.mime_type, label: tag.label, sha256: tag.sha256 };
}

// What generation receives for an input: the tagged copy when there is one. A clean reference that has no tagged copy
// yet (tagging failed or has not run) is refused, never sent in its place.
export async function generationInput(ctx, project_id, media_id) {
  const media = await ctx.repo.media(ctx.owner, 'media_capability', { project_id, media_id });
  if (media.status !== 'ready') throw Object.assign(Error('media_not_ready'), { status: 409 });
  if (media.variant === 'clean' && media.tagged?.status === 'ready') return media.tagged.media_id;
  if (media.variant === 'clean' && media.needs_tag) throw Object.assign(Error('media_not_tagged'), { status: 409 });
  return media.media_id;
}
