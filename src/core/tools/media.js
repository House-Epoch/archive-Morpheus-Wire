import { PROVIDERS } from '../providers.js';
import { linkMedia } from '../execution/links.js';
import { styleImportTool } from '../execution/host-style-import.js';
import { explorationImportTool, refuseSafetyMark } from '../execution/exploration-import.js';
import { checkImage } from '../execution/provider-output.js';
import { GROUNDING_SENTENCE } from '../execution/grounding.js';
import { GROUNDING_SLOT, boardInternal, isHiddenLink, isInternalMedia, SHEET_ROUTES } from '../board-policy.js';

const plural = (n, word) => n + ' ' + word + (n === 1 ? '' : 's');
const gate = (ctx, action, p) => ctx.repo.media(ctx.owner, action, p);

// The signed upload address (Supabase createSignedUploadUrl, upsert false) lives two hours and takes one object.
const UPLOAD_EXPIRES_IN = 7200;
// The Studio and the inline widget get the capability through _meta only. A host that holds bytes itself (Claude, ChatGPT, the native catalog)
// also gets it in data.upload, where its model can read it. An inline host counts as such only when hosts.js allows it the tool by name.
export const hostUpload = (profile, tool) => profile?.host !== 'studio' && (profile?.surface !== 'inline_app' || (profile?.allow_tools || []).includes(tool));

// A ready media item. Only clean copies are delivered or previewed to the person (12 rule 18); tagged copies feed generation.
// The composed director board and its working sheets are never delivered or previewed (board_internal).
export async function readyMedia(ctx, project_id, media_id) {
  const media = await gate(ctx, 'media_capability', { project_id, media_id });
  if (isInternalMedia(media)) throw boardInternal();
  // A whole cast sheet is never delivered as one image: the person gets its pieces (EJ 2026-10-26).
  if (media.job_id) {
    const job = await ctx.repo.execution(ctx.owner, 'read', { project_id, job_id: media.job_id }).catch(() => null);
    if (SHEET_ROUTES.has(job?.spec?.route)) throw boardInternal();
  }
  if (media.status !== 'ready') throw Object.assign(Error('media_not_ready'), { status: 409 });
  if (media.variant !== 'clean') throw Object.assign(Error('not_found'), { status: 404 });
  return media;
}
async function signed(ctx, all) {
  const list = all.filter(a => !isInternalMedia(a));
  const ready = list.filter(a => a.status === 'ready');
  const previews = {};
  let previewUnavailable = false;
  if (ready.length) {
    try {
      for (const row of await ctx.repo.previews(ready)) {
        const item = ready.find(a => a.object_path === row.path);
        if (item && row.signedUrl) previews[item.media_id] = row.signedUrl; else previewUnavailable = true;
      }
    } catch { previewUnavailable = true; }
  }
  return { media: list.map(({ object_path, ...a }) => a), previews, previewUnavailable };
}
const where = (p) => {
  const names = p.targets ? p.targets.map(t => t.node) : [p.node];
  return names.length > 3 ? names.slice(0, 3).join(', ') + ' and ' + (names.length - 3) + ' more' : names.join(', ');
};
const linkInput = ({ project_id, idempotency_key, label, ...link }) => link;
// A person or an MCP caller may not link the internal board or a working sheet, whatever role it names (board_internal).
const refuseInternal = async (ctx, project_id, media_ids) => {
  for (const media_id of new Set(media_ids)) if (isInternalMedia(await gate(ctx, 'media_capability', { project_id, media_id }))) throw boardInternal();
};

export const mediaTools = [
  styleImportTool,
  explorationImportTool,
  {
    name: 'list_media_providers', title: 'Media providers', bucket: 'media_drive', scope: 'media:read', render: 'providers', readOnly: true,
    description: 'Which media providers (Higgsfield, Runway) this account has connected on the Morpheus Wire Connectors page, and the tools each offers. People connect providers on the homepage, not here.',
    run: async ctx => {
      const { connections } = await ctx.providers.list(ctx.owner);
      const providers = [];
      for (const p of PROVIDERS) {
        const connected = connections.some(c => c.provider === p.id);
        let tools = null, error = null;
        if (connected) { try { tools = (await ctx.providers.check(p, ctx.owner)).tools; } catch (e) { error = e.message; } }
        providers.push({ provider: p.id, name: p.name, connected, tools, error });
      }
      const on = providers.filter(p => p.connected).map(p => p.name);
      return {
        data: { providers, connect_at: (ctx.config.homepage || ctx.config.issuer) + '/#/connectors?tab=media' },
        summary: on.length ? 'Connected: ' + on.join(', ') + '.' : 'No media providers connected yet. Connect them on the Morpheus Wire Connectors page.',
      };
    },
  },
  {
    name: 'list_media', title: 'List media', bucket: 'media_drive', scope: 'media:read', render: 'media', readOnly: true, ui: true,
    description: 'The Story Atom project\'s media in Morpheus Wire (clean copies, as the person sees them) and the session\'s current selection.',
    run: async (ctx, p) => {
      const listed = await gate(ctx, 'list_media', p);
      const { media, previews, previewUnavailable } = await signed(ctx, listed.media);
      return { data: { ...listed, media }, meta: { previews, previewUnavailable }, summary: plural(media.length, 'media item') + ' in this project.', view: { project_id: p.project_id, tab: 'media' } };
    },
  },
  {
    name: 'reserve_media_upload', title: 'Reserve upload', bucket: 'media_drive', scope: 'media:write', render: 'receipt', mutation: true, openWorld: true, widget: true,
    description: 'Reserve a private media item for a picture or file the host holds as bytes. A host that is not the inline widget gets data.upload: ' +
      '{ method: "PUT", url, headers: { "content-type" }, expires_in }, a short-lived address for this one object that refuses overwriting. ' +
      'PUT the exact bytes to it with those headers, then call finalize_media_upload with the same media_id; link_node_media attaches it to a node. ' +
      'size is the byte count and mime_type the content type of what will be sent. Hosts that can pass a file use import_exploration_image or import_style_reference instead.',
    run: async (ctx, p) => {
      const result = await gate(ctx, 'reserve_media_upload', p);
      const capability = await ctx.repo.upload(result.object_path);
      return {
        data: { media_id: result.media_id, project_id: result.project_id, status: result.status, mime_type: result.mime_type, size: result.size,
          ...(hostUpload(ctx.profile, 'reserve_media_upload') ? { upload: { method: 'PUT', url: capability.signedUrl, headers: { 'content-type': result.mime_type }, expires_in: UPLOAD_EXPIRES_IN } } : {}) },
        meta: { upload: capability },
        summary: 'Reserved an upload slot for ' + p.filename + '.',
      };
    },
  },
  {
    name: 'finalize_media_upload', title: 'Finish upload', bucket: 'media_drive', scope: 'media:write', render: 'receipt', mutation: true, widget: true,
    description: 'Mark an upload ready after the bytes were PUT to the address reserve_media_upload returned: the stored object has to match the reserved size and type. An image must decode and must not be blank; its width and height are read from the stored bytes. A refused upload stays pending and can be sent again.',
    run: async (ctx, p) => {
      // The storage size and type check runs in the finalize SQL. An image is read and checked first, so a refused upload stays pending.
      const media = await gate(ctx, 'media_capability', { project_id: p.project_id, media_id: p.media_id });
      let dims = {};
      if (media.mime_type.startsWith('image/')) {
        const check = await checkImage(await ctx.repo.download(media.object_path));
        if (!check.ok) throw Object.assign(Error('upload_check_failed'), { status: 422, problems: check.problems });
        dims = { width: check.width, height: check.height };
      }
      return { data: { project_id: p.project_id, ...(await gate(ctx, 'finalize_media_upload', { ...p, ...dims })), ...dims }, summary: 'Upload is ready.', view: { project_id: p.project_id, tab: 'media' } };
    },
  },
  {
    name: 'select_media', title: 'Select media', bucket: 'media_drive', scope: 'media:write', render: 'receipt', mutation: true, widget: true,
    description: 'Make a ready media item the session\'s current selection. expected_selection_revision 0 creates the selection.',
    run: async (ctx, p) => ({ data: await gate(ctx, 'select_media', p), summary: 'Selection updated.', view: { project_id: p.project_id, tab: 'media' } }),
  },
  {
    name: 'refresh_media_preview', title: 'Refresh preview', bucket: 'media_drive', scope: 'media:read', render: 'receipt', readOnly: true, widget: true,
    description: 'Refresh five-minute private preview URLs for the inline widget: one media_id, or up to 60 media_ids in one call.',
    run: async (ctx, p) => {
      const ids = p.media_id ? [p.media_id] : [...new Set(p.media_ids)];
      const items = [];
      for (const id of ids) items.push(await readyMedia(ctx, p.project_id, id));
      const { previews } = await signed(ctx, items);
      return { data: { project_id: p.project_id, media_ids: Object.keys(previews), expires_in: 300 }, meta: { 'mw/previews': previews, previews, ...(p.media_id ? { previewUrl: previews[p.media_id] } : {}) },
        summary: 'Refreshed ' + plural(Object.keys(previews).length, 'preview') + '.' };
    },
  },
  {
    name: 'get_media_delivery', title: 'Deliver media', bucket: 'media_drive', scope: 'media:read', render: 'delivery', readOnly: true,
    description: 'A five-minute private link to the full-resolution clean original of a finished media item, for download. Does not generate media.',
    run: async (ctx, p) => {
      const media = await readyMedia(ctx, p.project_id, p.media_id);
      return { data: { project_id: p.project_id, media_id: p.media_id, mime_type: media.mime_type, url: await ctx.repo.preview(media.object_path), expires_in: 300 }, summary: 'Here is a private link that works for five minutes.' };
    },
  },
  {
    name: 'link_node_media', title: 'Link media to a node', bucket: 'media_drive', scope: ['projects:write', 'media:read'], render: 'receipt', mutation: true, ui: true, widget: true,
    description: 'link_media: put a finished media item on a Story Atom node with a role (reference, icon, state, sheet, frame, board, clip, comic_page, cover, style_ref, audio_track, voiceover), ' +
      'optionally for a workspace and a time point, with rebase true when it becomes a new base. targets links one frame or clip to every time point it covers. ' +
      'The newest link for the same output becomes current; earlier ones stay as version history. A reference, icon, state, sheet or style reference keeps a private name-tagged copy for generation, never shown. ' +
      'The link is handed to Story Atom, or held until it is reachable. ' +
      'Grounding media (role board, the only board links accepted here): a location takes slots grounding_top_down, grounding_left, grounding_right; a storyboard time point node takes grounding_frame; a clip takes grounding_media on the board node. ' + GROUNDING_SENTENCE,
    run: async (ctx, p) => {
      if (p.role === 'board' && !GROUNDING_SLOT.test(p.slot ?? '')) throw boardInternal();
      refuseSafetyMark(ctx, p.association_meta, ...(p.targets || []).map(t => t.association_meta));
      await refuseInternal(ctx, p.project_id, [p.media_id]);
      const data = await linkMedia(ctx, p.project_id, linkInput(p), { idempotency_key: p.idempotency_key });
      return {
        data: { project_id: p.project_id, media_id: p.media_id, role: p.role, links: data.links, held: data.held },
        summary: 'Linked the ' + p.role.replace(/_/g, ' ') + ' to ' + where(p) + (data.held ? '; Story Atom will get the link when it is back.' : '.'),
        view: { project_id: p.project_id, tab: 'graph', focus: p.node || p.targets[0].node },
      };
    },
  },
  {
    name: 'list_node_media', title: 'Node media', bucket: 'media_drive', scope: ['projects:read', 'media:read'], render: 'links', readOnly: true, widget: true,
    description: 'The media on one Story Atom node: each link\'s role, slot, workspace, time point and whether it is current or stale; history true adds earlier versions.',
    run: async (ctx, p) => {
      // The board is never listed: asked for directly it is refused; otherwise its links and media are left out.
      if (p.role === 'board') throw boardInternal();
      const data = await gate(ctx, 'node_links', p);
      // Links to internal media are left out too, whatever role they carry.
      const internal = new Set(data.media.filter(isInternalMedia).map(m => m.media_id));
      const links = data.links.filter(l => !isHiddenLink(l) && !internal.has(l.media_id));
      const { media, previews } = await signed(ctx, data.media.filter(m => links.some(l => l.media_id === m.media_id)));
      return { data: { ...data, links, media }, meta: { 'mw/previews': previews, previews }, summary: plural(links.length, 'media link') + ' on ' + p.node + '.' };
    },
  },
  {
    name: 'unlink_node_media', title: 'Unlink media', bucket: 'media_drive', scope: 'projects:write', render: 'receipt', mutation: true,
    description: 'Stop one link being current (by link_id); the version before it becomes current again. Nothing is deleted: the media and the link stay in version history.',
    run: async (ctx, p) => ({ data: await gate(ctx, 'node_unlink', p), summary: 'The link is no longer current; it stays in version history.', view: { project_id: p.project_id, tab: 'media' } }),
  },
  {
    name: 'run_link_media', title: 'Link media batch', bucket: 'media_drive', scope: ['projects:write', 'media:read'], render: 'receipt', mutation: true, macro: true,
    batch: ['link_node_media ×N'],
    description: 'One call: several link_node_media links, each handed to Story Atom (or held until it is reachable).',
    run: async (ctx, p) => {
      if (p.links.some(l => l.role === 'board' && !GROUNDING_SLOT.test(l.slot ?? ''))) throw boardInternal();
      for (const l of p.links) refuseSafetyMark(ctx, l.association_meta, ...(l.targets || []).map(t => t.association_meta));
      await refuseInternal(ctx, p.project_id, p.links.map(l => l.media_id));
      const results = [];
      for (const [i, l] of p.links.entries()) results.push(await linkMedia(ctx, p.project_id, linkInput(l), { idempotency_key: p.idempotency_key + ':' + i }));
      return { data: { project_id: p.project_id, links: results.flatMap(r => r.links), held: results.some(r => r.held) }, summary: 'Updated ' + plural(p.links.length, 'media link') + '.',
        view: { project_id: p.project_id, tab: 'graph' } };
    },
  },
];
