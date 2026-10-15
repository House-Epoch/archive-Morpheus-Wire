import { linkMedia } from '../graph.js';
import { PROVIDERS } from '../providers.js';

const strip = ({ _view, ...rest }) => rest;
const plural = (n, word) => n + ' ' + word + (n === 1 ? '' : 's');

export async function readyAsset(ctx, project_id, asset_id) {
  const asset = await ctx.ws.gateway('media_capability', { project_id, asset_id });
  if (asset.status !== 'ready') throw Object.assign(Error('media_not_ready'), { status: 409 });
  return asset;
}

export const mediaTools = [
  {
    name: 'list_media_providers', title: 'Media providers', bucket: 'media_drive', scope: 'media:read', render: 'providers', readOnly: true,
    description: 'Which media providers (Higgsfield, Runway) this account has connected on the Morpheus Wire Connectors page, and the tools each offers. People connect providers on the homepage, not here.',
    run: async ctx => {
      const { connections } = await ctx.providers.list(ctx.identity.owner);
      const providers = [];
      for (const p of PROVIDERS) {
        const connected = connections.some(c => c.provider === p.id);
        let tools = null, error = null;
        if (connected) { try { tools = (await ctx.providers.check(p, ctx.identity.owner)).tools; } catch (e) { error = e.message; } }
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
    description: 'List the project\'s private media and the session\'s current selection.',
    run: async (ctx, p) => {
      const { previews, previewUnavailable, ...data } = await ctx.ws.media(p.project_id, p.session_id);
      return { data, meta: { previews, previewUnavailable }, summary: plural(data.media.length, 'media item') + ' in this project.', view: { project_id: p.project_id, tab: 'media' } };
    },
  },
  {
    name: 'reserve_media_upload', title: 'Reserve upload', bucket: 'media_drive', scope: 'media:write', render: 'receipt', mutation: true, openWorld: true, widget: true,
    description: 'Reserve a private asset. The signed upload capability goes only to the inline workspace, never into the chat.',
    run: async (ctx, p) => {
      const result = await ctx.ws.gateway('reserve_media_upload', p);
      return {
        data: { asset_id: result.asset_id, project_id: result.project_id, status: result.status, mime_type: result.mime_type, size: result.size },
        meta: { upload: await ctx.repo.upload(result.object_path) },
        summary: 'Reserved an upload slot for ' + p.filename + '.',
      };
    },
  },
  {
    name: 'finalize_media_upload', title: 'Finish upload', bucket: 'media_drive', scope: 'media:write', render: 'receipt', mutation: true, widget: true,
    description: 'Mark an upload ready once the stored object\'s size and type match the reservation.',
    run: async (ctx, p) => ({ data: strip(await ctx.ws.gateway('finalize_media_upload', p)), summary: 'Upload is ready.', view: { project_id: p.project_id, tab: 'media' } }),
  },
  {
    name: 'select_media', title: 'Select media', bucket: 'media_drive', scope: 'media:write', render: 'receipt', mutation: true, widget: true,
    description: 'Make a ready asset the session\'s current selection. expected_selection_revision 0 creates the selection.',
    run: async (ctx, p) => ({ data: strip(await ctx.ws.gateway('select_media', p)), summary: 'Selection updated.', view: { project_id: p.project_id, tab: 'media' } }),
  },
  {
    name: 'refresh_media_preview', title: 'Refresh preview', bucket: 'media_drive', scope: 'media:read', render: 'receipt', readOnly: true, widget: true,
    description: 'Refresh a five-minute private preview URL for the inline workspace.',
    run: async (ctx, p) => {
      const asset = await readyAsset(ctx, p.project_id, p.asset_id);
      return { data: { project_id: p.project_id, asset_id: p.asset_id, mime_type: asset.mime_type, expires_in: 300 }, meta: { previewUrl: await ctx.repo.preview(asset.object_path) }, summary: 'Preview refreshed.' };
    },
  },
  {
    name: 'get_media_delivery', title: 'Deliver media', bucket: 'media_drive', scope: 'media:read', render: 'delivery', readOnly: true,
    description: 'Return a five-minute private URL for a finished asset, for hosts without the inline workspace. Does not generate media.',
    run: async (ctx, p) => {
      const asset = await readyAsset(ctx, p.project_id, p.asset_id);
      return { data: { project_id: p.project_id, asset_id: p.asset_id, mime_type: asset.mime_type, url: await ctx.repo.preview(asset.object_path), expires_in: 300 }, summary: 'Here is a private link that works for five minutes.' };
    },
  },
  {
    name: 'link_node_media', title: 'Link image to node', bucket: 'media_drive', scope: ['projects:write', 'media:read'], render: 'receipt', mutation: true, ui: true, widget: true,
    description: 'Show a finished image or video in a graph node\'s frame (sets fields.media_id). Pass asset_id null to clear it. Then call verify_workspace.',
    run: async (ctx, p) => {
      if (p.asset_id) await readyAsset(ctx, p.project_id, p.asset_id);
      const saved = await ctx.ws.changeGraph(p.project_id, p.idempotency_key, graph => linkMedia(graph, p.cid, p.asset_id));
      return {
        data: { project_id: p.project_id, cid: p.cid, asset_id: p.asset_id, project_revision: saved.project_revision, document_revision: saved.document_revision },
        summary: p.asset_id ? 'Linked the image to ' + p.cid + '.' : 'Cleared the image on ' + p.cid + '.',
        view: { project_id: p.project_id, tab: 'graph', focus: p.cid },
      };
    },
  },
];
