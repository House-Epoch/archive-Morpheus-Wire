import { bible, check, context, linkMedia, removeNodes, upsertNode } from '../graph.js';
import { readyAsset } from './media.js';

// Composite tools for hosts that make one call per turn (server_batched): the server runs every step
// and returns one receipt. Each step is the same gateway action the atomic tools use.
const plural = (n, word) => n + ' ' + word + (n === 1 ? '' : 's');

export const macroTools = [
  {
    name: 'run_workspace_snapshot', title: 'Workspace snapshot', bucket: 'reasoning', scope: 'projects:read', render: 'workspace', readOnly: true, macro: true,
    batch: ['open_project', 'list_documents', 'read_graph', 'list_media', 'verify_workspace'],
    description: 'One call: the project, its documents, story graph, media and any graph issues.',
    run: async (ctx, p) => {
      const snap = await ctx.ws.snapshot(p.project_id, p.session_id);
      const issues = check(snap.graph, snap.data.media);
      const { graph, media, documents, project } = snap.data;
      return {
        data: { ...snap.data, issues },
        summary: (project.name || 'Project') + ': ' + plural(graph.nodes.length, 'node') + ', ' + plural(media.length, 'media item') + ', ' + plural(documents.length, 'document') +
          (issues.length ? ', ' + plural(issues.length, 'issue') + '.' : ', no issues.'),
      };
    },
  },
  {
    name: 'run_graph_batch', title: 'Graph batch', bucket: 'reasoning', scope: 'projects:write', render: 'receipt', mutation: true, macro: true,
    batch: ['read_graph', 'graph_node ×N', 'save_graph', 'verify_workspace'],
    description: 'One call: remove nodes, then upsert up to 40 nodes with their edges (cid <prefix>_<slug>, Story Atom type), save once and verify.',
    run: async (ctx, p) => {
      let created = 0;
      const saved = await ctx.ws.changeGraph(p.project_id, p.idempotency_key, graph => {
        removeNodes(graph, p.remove_cids);
        for (const node of p.nodes) if (upsertNode(graph, node).created) created++;
        return graph;
      });
      return {
        data: {
          project_id: p.project_id, upserted: p.nodes.map(n => n.cid), removed: p.remove_cids, created, nodes: saved.graph.nodes.length, edges: saved.graph.edges.length,
          issues: check(saved.graph), project_revision: saved.project_revision, document_revision: saved.document_revision,
        },
        summary: 'Saved ' + plural(p.nodes.length, 'node') + ' (' + created + ' new)' + (p.remove_cids.length ? ' and removed ' + p.remove_cids.length : '') + '.',
        view: { project_id: p.project_id, tab: 'graph' },
      };
    },
  },
  {
    name: 'run_link_media', title: 'Link media batch', bucket: 'media_drive', scope: ['projects:write', 'media:read'], render: 'receipt', mutation: true, macro: true,
    batch: ['media_capability ×N', 'read_graph', 'link_node_media ×N', 'save_graph'],
    description: 'One call: check each asset is finished, then show each in its node\'s frame. asset_id null clears a frame.',
    run: async (ctx, p) => {
      for (const link of p.links) if (link.asset_id) await readyAsset(ctx, p.project_id, link.asset_id);
      const saved = await ctx.ws.changeGraph(p.project_id, p.idempotency_key, graph => {
        for (const link of p.links) linkMedia(graph, link.cid, link.asset_id);
        return graph;
      });
      return {
        data: { project_id: p.project_id, links: p.links, project_revision: saved.project_revision, document_revision: saved.document_revision },
        summary: 'Updated ' + plural(p.links.length, 'node image') + '.',
        view: { project_id: p.project_id, tab: 'graph' },
      };
    },
  },
  {
    name: 'run_story_bible', title: 'Story bible batch', bucket: 'reasoning', scope: 'projects:write', render: 'context', mutation: true, macro: true,
    batch: ['read_graph', 'get_project_context', 'generate_story_bible', 'verify_workspace'],
    description: 'One call: read the graph, write story/bible.json and return the project context with any graph issues.',
    run: async (ctx, p) => {
      const [{ graph }, media] = await Promise.all([ctx.ws.readGraph(p.project_id), ctx.ws.media(p.project_id)]);
      const doc = bible(graph);
      const saved = await ctx.ws.writeDocument(p.project_id, 'story/bible.json', JSON.stringify(doc), 'application/json', p.idempotency_key);
      const issues = check(graph, media.media);
      return {
        data: { project_id: p.project_id, ...context(graph), bible: { path: 'story/bible.json', document_revision: saved.document_revision }, issues },
        summary: 'Wrote the story bible (' + plural(doc.cast.length, 'cast member') + ', ' + plural(doc.locations.length, 'location') + ')' + (issues.length ? ' with ' + plural(issues.length, 'graph issue') + '.' : '.'),
      };
    },
  },
];
