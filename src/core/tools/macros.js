import { bible, check, context } from '../graph.js';
import { writeNotes } from '../vault/write.js';

// Composite tools for hosts that make one call per turn (server_batched): the server runs every step
// and returns one receipt. Each step is the same gateway action the atomic tools use.
const plural = (n, word) => n + ' ' + word + (n === 1 ? '' : 's');
const strip = ({ _view, ...rest }) => rest;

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
    name: 'run_graph_batch', title: 'Graph batch', bucket: 'reasoning', scope: 'projects:write', render: 'receipt', mutation: true, macro: true, allHosts: true,
    batch: ['story_write (one transaction)', 'verify_workspace'],
    description: 'One call, one transaction: remove nodes, then upsert up to 100 notes. On a vault project pass one level\'s notes as envelopes in notes ' +
      '({ id, level, kind, title, body, at, during, depends_on, relates_to, fields }); the whole level is checked and written together. Older v1.5 projects ' +
      'pass nodes ({ cid, type, fields, body, edges }). One conflict, locked field or rule break rejects the whole batch.',
    run: async (ctx, p) => {
      const { project_id, idempotency_key, nodes, notes, remove_cids, remove, override_locks, approved_by_user } = p;
      if (notes.length > 1 && new Set(notes.map(n => n.level)).size > 1) throw Object.assign(Error('VAULT_RULE'), { status: 400, category: 'invalid_input', details: { reason: 'One batch confirms one level; split the notes by level.' } });
      const data = await writeNotes(ctx, project_id, [...notes, ...nodes], { idempotency_key, override_locks, approved_by_user, remove: [...remove_cids, ...remove] });
      const { graph } = await ctx.ws.readGraph(project_id);
      const created = data.nodes.filter(n => n.created).length;
      return {
        data: {
          project_id, upserted: data.nodes.map(n => n.cid), removed: data.removed.map(r => r.cid), created, nodes: data.totals.nodes, edges: data.totals.edges,
          issues: check(graph), project_revision: data.project_revision, document_revision: data.document_revision, story_revision: data.story_revision, stage: data.stage,
        },
        summary: 'Saved ' + plural(notes.length + nodes.length, 'node') + ' (' + created + ' new)' + (data.removed.length ? ' and removed ' + data.removed.length : '') + '.',
        view: { project_id, tab: 'graph' },
      };
    },
  },
  {
    name: 'run_link_media', title: 'Link media batch', bucket: 'media_drive', scope: ['projects:write', 'media:read'], render: 'receipt', mutation: true, macro: true,
    batch: ['link_node_media ×N'],
    description: 'One call: link finished assets to nodes with roles (thumbnail by default), each like link_node_media. asset_id null clears that role.',
    run: async (ctx, p) => {
      const results = [];
      for (const [i, link] of p.links.entries()) results.push(strip(await ctx.ws.gateway('node_link', { project_id: p.project_id, idempotency_key: p.idempotency_key + ':' + i, ...link })));
      return {
        data: { project_id: p.project_id, links: p.links, project_revision: results.at(-1)?.project_revision },
        summary: 'Updated ' + plural(p.links.length, 'media link') + '.',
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
