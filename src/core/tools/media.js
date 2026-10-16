import { PROVIDERS } from '../providers.js';
import { z } from 'zod';
import { tagGraphReference, composeProjectSheet } from '../execution/reference-assets.js';

const strip = ({ _view, ...rest }) => rest;
const plural = (n, word) => n + ' ' + word + (n === 1 ? '' : 's');

export async function readyAsset(ctx, project_id, asset_id) {
  const asset = await ctx.ws.gateway('media_capability', { project_id, asset_id });
  if (asset.status !== 'ready') throw Object.assign(Error('media_not_ready'), { status: 409 });
  return asset;
}

export const mediaTools = [
  {
    name:'tag_reference_image',title:'Tag an approved reference',bucket:'media_drive',scope:['projects:write','media:read','media:write'],
    render:'receipt',mutation:true,ui:true,
    description:'Create and verify a deterministic graph-name identity label from an approved linked image. Preserves the canonical original. Also performed automatically when a reference is linked.',
    input:z.object({project_id:z.uuid(),cid:z.string().min(1).max(160),scope:z.string().nullable().optional(),source_asset_id:z.uuid()}).strict(),
    run:async(ctx,p)=>({data:await tagGraphReference(ctx,p),summary:'Tagged reference saved and linked.',view:{project_id:p.project_id,tab:'media'}}),
  },
  {
    name:'compose_ingredient_sheet',title:'Compose tagged reference sheet',bucket:'media_drive',scope:['projects:read','media:read','media:write'],
    render:'receipt',mutation:true,ui:true,
    description:'Combine verified tagged images for one graph-scoped cast, prop or location ingredient sheet. Saves a reusable private asset.',
    input:z.object({project_id:z.uuid(),kind:z.enum(['cast','props','locations']),
      rows:z.array(z.object({cid:z.string().min(1).max(160),asset_ids:z.array(z.uuid()).min(1).max(15)}).strict()).min(1).max(16)}).strict(),
    run:async(ctx,p)=>({data:await composeProjectSheet(ctx,p),summary:'Tagged reference sheet saved.',view:{project_id:p.project_id,tab:'media'}}),
  },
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
    description: 'Refresh five-minute private preview URLs for the inline workspace: one asset_id, or up to 60 asset_ids in one call.',
    run: async (ctx, p) => {
      if (p.asset_id) {
        const asset = await readyAsset(ctx, p.project_id, p.asset_id);
        const url = await ctx.repo.preview(asset.object_path);
        return { data: { project_id: p.project_id, asset_id: p.asset_id, mime_type: asset.mime_type, expires_in: 300 }, meta: { previewUrl: url, 'mw/previews': { [p.asset_id]: url } }, summary: 'Preview refreshed.' };
      }
      const assets = [];
      for (const id of [...new Set(p.asset_ids)]) assets.push({ ...(await readyAsset(ctx, p.project_id, id)), asset_id: id });
      const previews = {};
      for (const row of await ctx.repo.previews(assets.map(a => a.object_path))) {
        const asset = assets.find(a => a.object_path === row.path);
        if (asset && row.signedUrl) previews[asset.asset_id] = row.signedUrl;
      }
      return { data: { project_id: p.project_id, asset_ids: Object.keys(previews), expires_in: 300 }, meta: { 'mw/previews': previews, previews }, summary: 'Refreshed ' + Object.keys(previews).length + ' previews.' };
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
    name: 'link_node_media', title: 'Link media to a node', bucket: 'media_drive', scope: ['projects:write', 'media:read'], render: 'receipt', mutation: true, ui: true, widget: true,
    description: 'Link a finished asset to a story node with a role: thumbnail (the node\'s frame, the default), reference (a plate), style_guide (the moodboard), ' +
      'director_board or board_cell (a board for a block of moments), shot_render (a clip) or audio_track. The node itself never changes. Use targets to link one ' +
      'board or clip to every moment of its block, each with association_meta (board_id, clip_start_ms, clip_duration_ms). Pass asset_id null to remove that role. Then call verify_workspace.',
    run: async (ctx, p) => {
      const data = strip(await ctx.ws.gateway('node_link', p));
      const tagged = [];
      if (p.asset_id && p.role === 'reference' && p.association_meta?.plate !== 'tagged') {
        for (const target of p.targets || [{ cid:p.cid,scope:p.scope }])
          tagged.push(await tagGraphReference(ctx,{project_id:p.project_id,cid:target.cid,scope:target.scope,source_asset_id:p.asset_id}));
      }
      const names = (p.targets || [{ cid: p.cid }]).map(t => t.cid);
      const where = names.length > 3 ? names.slice(0, 3).join(', ') + ' and ' + (names.length - 3) + ' more' : names.join(', ');
      return {
        data: {...data,tagged_derivatives:tagged},
        summary: p.asset_id ? 'Linked the ' + (p.role === 'thumbnail' ? 'image' : p.role.replace(/_/g, ' ')) + ' to ' + where + '.' : 'Cleared the ' + (p.role === 'thumbnail' ? 'image' : p.role.replace(/_/g, ' ')) + ' on ' + where + '.',
        view: { project_id: p.project_id, tab: 'graph', focus: names[0] },
      };
    },
  },
];
