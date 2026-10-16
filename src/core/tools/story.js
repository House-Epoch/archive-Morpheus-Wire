import { categoryOf } from '../graph.js';

// Scoped Story Atom reads, the 10-CHR window and stage gates (docs/contracts/). Every call is one SQL gateway action.
const strip = ({ _view, ...rest }) => rest;
const plural = (n, word) => n + ' ' + word + (n === 1 ? '' : 's');
const at = (cid, scope) => cid + (scope ? ' (' + scope + ')' : '');

// Signed previews (5 minutes) for ready assets, primary thumbnails first; only for connections that may read media.
// Storage paths never leave the service.
export async function signPreviews(ctx, media, first = []) {
  const clean = media.map(({ object_path, ...a }) => a);
  if (!ctx.identity.scopes.includes('media:read')) return { media: clean, previews: {}, previewUnavailable: true };
  const order = new Map(first.map((id, i) => [id, i]));
  const ready = media.filter(a => a.status === 'ready' && a.object_path)
    .sort((a, b) => (order.get(a.asset_id) ?? 1e9) - (order.get(b.asset_id) ?? 1e9)).slice(0, 60);
  const previews = {};
  let previewUnavailable = false;
  if (ready.length) {
    try {
      for (const row of await ctx.repo.previews(ready.map(a => a.object_path))) {
        const asset = ready.find(a => a.object_path === row.path);
        if (asset && row.signedUrl) previews[asset.asset_id] = row.signedUrl;
      }
    } catch { previewUnavailable = true; }
  }
  return { media: clean, previews, previewUnavailable };
}

const stageLine = s => s ? ' Stage: ' + s.current_stage + (s.next_allowed_stages?.length ? ' (allowed: ' + s.next_allowed_stages.join(', ') + ')' : '') + '.' : '';

export const storyTools = [
  {
    name: 'get_chr_window_graph', title: 'CHR window', bucket: 'reasoning', scope: 'projects:read', render: 'window', readOnly: true, widget: true,
    description: 'The story around at most 10 CHR events (story moments, chr_0001…) in story order: the events, every node tied to them ' +
      '(including dialogue speakers and their owners), the links between them and their media. Use start_chr_index to slide, or anchor_cid to bring a moment into view. ' +
      'Pass known_revision to skip an unchanged read.',
    run: async (ctx, p) => {
      const data = strip(await ctx.ws.gateway('chr_window', p));
      if (data.not_modified) return { data, summary: 'No change since revision ' + data.project_revision + '.' };
      for (const n of data.nodes) n.category = categoryOf(n.type);
      const first = data.associations.filter(a => a.is_primary_thumbnail).map(a => a.asset_id);
      const signed = p.include_media === false ? { media: data.media.map(({ object_path, ...a }) => a), previews: {}, previewUnavailable: false } : await signPreviews(ctx, data.media, first);
      data.media = signed.media;
      const w = data.window;
      return {
        data,
        meta: { 'mw/previews': signed.previews, previews: signed.previews, previewUnavailable: signed.previewUnavailable },
        summary: w.total_chr ? 'CHR ' + (w.start_chr_index + 1) + '–' + (w.start_chr_index + data.chr_events.length) + ' of ' + w.total_chr + ': ' +
          plural(data.nodes.length, 'node') + ', ' + plural(data.edges.length, 'link') + ', ' + plural(data.associations.length, 'media link') + '.' :
          'This project has no CHR events yet.',
        view: { project_id: p.project_id, tab: 'project', window: { start_chr_index: w.start_chr_index, limit: w.limit } },
      };
    },
  },
  {
    name: 'get_project_state', title: 'Project state', bucket: 'reasoning', scope: 'projects:read', render: 'state', readOnly: true, widget: true,
    description: 'Resume a project in a new chat: the production stage (what is done, what may run next and what is missing), graph and media counts, ' +
      'stale nodes, the cut and recent actions. Call it first when picking a project back up.',
    run: async (ctx, p) => {
      const data = strip(await ctx.ws.gateway('project_state', p));
      if (data.not_modified) return { data, summary: 'No change since revision ' + data.project_revision + '.' };
      return {
        data,
        summary: (data.project.name || 'Project') + ': ' + plural(data.counts.nodes, 'node') + ', ' + plural(data.counts.chr, 'CHR event') +
          (data.counts.stale_nodes ? ', ' + data.counts.stale_nodes + ' stale' : '') + '.' + stageLine(data.stage),
        view: { project_id: p.project_id, tab: 'project' },
      };
    },
  },
  {
    name: 'get_story_node', title: 'Story node', bucket: 'reasoning', scope: 'projects:read', render: 'node', readOnly: true, widget: true,
    description: 'One story node by cid and scope (scope is null for shared nodes such as cast, places and chr events), optionally at a past version, ' +
      'with its version, links, locks and media. Read it before editing: pass its version as expected_version.',
    run: async (ctx, p) => {
      const data = strip(await ctx.ws.gateway('story_get', p));
      const signed = await signPreviews(ctx, data.media, data.associations.filter(a => a.is_primary_thumbnail).map(a => a.asset_id));
      data.media = signed.media;
      return {
        data, meta: { 'mw/previews': signed.previews, previews: signed.previews },
        summary: at(data.cid, data.scope) + ' is a ' + data.type + ' at version ' + data.version + (data.current_version ? ' (current ' + data.current_version + ')' : '') +
          (data.is_stale ? ', stale: ' + data.stale_reason : '') + '.',
        view: { project_id: p.project_id, tab: 'project', focus: data.cid },
      };
    },
  },
  {
    name: 'complete_stage', title: 'Complete stage', bucket: 'reasoning', scope: 'projects:write', render: 'state', mutation: true,
    description: 'Mark a production stage done once the person approves (approved_by_user: true). The service checks the stage gate and its upstream stages ' +
      'and says exactly what is missing if it cannot. Pass the stage version from get_project_state as expected_stage_version.',
    run: async (ctx, p) => {
      const data = strip(await ctx.ws.gateway('stage_complete', p));
      return { data, summary: 'Completed ' + p.stage + '.' + stageLine(data.stage), view: { project_id: p.project_id, tab: 'project' } };
    },
  },
  {
    name: 'reopen_stage', title: 'Reopen stage', bucket: 'reasoning', scope: 'projects:write', render: 'state', mutation: true, destructive: true,
    description: 'Move a completed stage back to in progress. Later stages that depended on it become stale until they are completed again.',
    run: async (ctx, p) => {
      const data = strip(await ctx.ws.gateway('stage_reopen', p));
      return { data, summary: 'Reopened ' + p.stage + '.' + stageLine(data.stage), view: { project_id: p.project_id, tab: 'project' } };
    },
  },
  {
    name: 'set_cut', title: 'Set the cut', bucket: 'reasoning', scope: 'projects:write', render: 'cut', mutation: true,
    description: 'Save the cut: the chosen CHR moments (kept in story order) and the agreed duration (default 5 s a moment). Returns its Director Board blocks: ' +
      'consecutive moments sharing a place and lane, up to 30 s each, with each moment\'s slice of the clip. Needs the story stage completed.',
    run: async (ctx, p) => {
      const data = strip(await ctx.ws.gateway('cut_set', p));
      return {
        data,
        summary: 'Saved a cut of ' + plural(data.cut.moments.length, 'moment') + ' (' + data.cut.duration_seconds + ' s) in ' + plural(data.cut.blocks.length, 'board block') + '.' + stageLine(data.stage),
        view: { project_id: p.project_id, tab: 'video' },
      };
    },
  },
  {
    name: 'list_node_media', title: 'Node media', bucket: 'media_drive', scope: ['projects:read', 'media:read'], render: 'links', readOnly: true, widget: true,
    description: 'The media linked to one node (references, thumbnails, boards, clips, style guides, audio), with each link\'s role, order, board slice and whether it is stale.',
    run: async (ctx, p) => {
      const data = strip(await ctx.ws.gateway('node_links', p));
      const signed = await signPreviews(ctx, data.media, data.associations.filter(a => a.is_primary_thumbnail).map(a => a.asset_id));
      data.media = signed.media;
      return { data, meta: { 'mw/previews': signed.previews, previews: signed.previews }, summary: plural(data.associations.length, 'media link') + ' on ' + at(data.cid, data.scope) + '.' };
    },
  },
  {
    name: 'unlink_node_media', title: 'Unlink media', bucket: 'media_drive', scope: 'projects:write', render: 'receipt', mutation: true,
    description: 'Remove one media link by association_id. The asset itself stays in the project.',
    run: async (ctx, p) => {
      const data = strip(await ctx.ws.gateway('node_unlink', p));
      return { data, summary: 'Removed the media link.', view: { project_id: p.project_id, tab: 'media' } };
    },
  },
];
