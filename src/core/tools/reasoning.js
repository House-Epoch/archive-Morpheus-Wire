import { bible, check, context, view } from '../graph.js';
import { onboarding } from './data.js';
import { writeNotes } from '../vault/write.js';

const strip = ({ _view, ...rest }) => rest;
const plural = (n, word) => n + ' ' + word + (n === 1 ? '' : 's');
const VERIFY = ' verify_workspace reports anything this change left inconsistent.';

// What the model reads when the library is shown: every project by name and id, and how to handle a new idea, in the
// same reply (an inspector's model context only arrives on the next turn).
const librarySummary = projects => {
  const names = projects.slice(0, 50).map(x => '"' + (x.name || 'Untitled') + '" (project_id ' + x.id + ')').join(', ');
  return plural(projects.length, 'project') + ' in your library' + (names ? ': ' + names : '') + '. If the person brought a new idea, ask whether ' +
    'to start a new project for it or continue one of these before saving anything; for a new one call create_project with a short name drawn ' +
    'from the idea, then open_workspace with its project_id. Once a project is picked, keep using its project_id for this conversation.';
};

export const reasoningTools = [
  {
    name: 'service_status', title: 'Service status', bucket: 'system', scope: null, render: 'json', readOnly: true,
    description: 'Public service status. Returns no account data and needs no sign-in.',
    run: async ctx => ({
      data: { status: 'online', service: ctx.config.name, version: ctx.config.version, role: ctx.config.role, surface: ctx.profile.surface, host: ctx.profile.host },
      summary: ctx.config.name + ' is online.',
    }),
  },
  {
    name: 'get_profile', title: 'Account', bucket: 'system', scope: null, render: 'json', readOnly: true,
    description: 'The signed-in account\'s opaque ID and the access this connection holds. No display identity is inferred.',
    run: async ctx => ({
      data: { id: ctx.identity.owner, client: ctx.identity.client_name, scopes: ctx.identity.scopes, buckets: ctx.profile },
      summary: 'Signed in with ' + ctx.identity.scopes.length + ' scopes.',
    }),
  },
  {
    name: 'list_projects', title: 'List projects', bucket: 'reasoning', scope: 'projects:read', render: 'projects', readOnly: true,
    description: 'List your project library, paginated.',
    run: async (ctx, p) => {
      const data = strip(await ctx.ws.gateway('list_projects', p));
      return { data, summary: librarySummary(data.projects) };
    },
  },
  {
    name: 'create_project', title: 'Create project', bucket: 'reasoning', scope: 'projects:write', render: 'project', mutation: true,
    description: 'Create a private project with the desktop app\'s onboarding config. Needs an idempotency key.',
    run: async (ctx, p) => {
      const tier = onboarding.contracts[p.creativeFreedom];
      const config = {
        ...onboarding.template, projectScope: p.scope, scope: p.scope, mediaStyle: p.mediaStyle, aspectRatio: p.aspectRatio, creativeFreedom: p.creativeFreedom,
        creativeFreedomPermission: tier.permission, creativeFreedomFailureModes: tier.failure_modes, dialoguePolicy: tier.dialogue_policy,
      };
      const manifest = { name: p.name, scope: p.scope, mediaStyle: p.mediaStyle, aspectRatio: p.aspectRatio, creativeFreedom: p.creativeFreedom };
      const data = strip(await ctx.ws.gateway('create_project', { idempotency_key: p.idempotency_key, manifest, onboarding: config }));
      return { data, summary: 'Created project ' + p.name + '.', view: { project_id: data.id } };
    },
  },
  {
    name: 'open_project', title: 'Open project manifest', bucket: 'reasoning', scope: 'projects:read', render: 'project', readOnly: true,
    description: 'Read a project\'s manifest and revision. To show the whole workspace use open_workspace.',
    run: async (ctx, p) => {
      const data = strip(await ctx.ws.gateway('open_project', p));
      return { data, summary: 'Opened ' + (data.manifest?.name || 'the project') + ' at revision ' + data.revision + '.' };
    },
  },
  {
    name: 'open_workspace', title: 'Morpheus Wire', bucket: 'reasoning', scope: 'projects:read', render: 'workspace', readOnly: true, ui: true, entrypoints: ['thread', 'global'],
    description: 'Show a project\'s workspace in the chat, with an inspector for the story graph (nodes show their linked images), media, the scene timeline and video. Without project_id it shows the project library.',
    run: async (ctx, p) => {
      if (!p.project_id) {
        const data = strip(await ctx.ws.gateway('list_projects', { limit: 100, offset: 0 }));
        return { data, render: 'projects', summary: librarySummary(data.projects), view: { tab: 'library' } };
      }
      const snap = await ctx.ws.snapshot(p.project_id, p.session_id);
      const { graph, media, documents, project } = snap.data;
      return {
        data: snap.data,
        meta: { previews: snap.previews, previewUnavailable: snap.previewUnavailable },
        view: { project_id: project.id, tab: p.tab },
        summary: 'Opened ' + (project.name || 'the project') + ': ' + plural(graph.nodes.length, 'node') + ', ' + plural(graph.edges.length, 'link') + ', ' +
          plural(media.length, 'media item') + ' and ' + plural(documents.length, 'document') + '.',
      };
    },
  },
  {
    name: 'list_documents', title: 'List documents', bucket: 'reasoning', scope: 'projects:read', render: 'documents', readOnly: true,
    description: 'List document paths, revisions and sizes without loading their content.',
    run: async (ctx, p) => {
      const data = strip(await ctx.ws.gateway('list_documents', p));
      return { data, summary: plural(data.documents.length, 'document') + ' listed.' };
    },
  },
  {
    name: 'read_document', title: 'Read document', bucket: 'reasoning', scope: 'projects:read', render: 'document', readOnly: true,
    description: 'Read a range of a document (limit is in KiB pages). project.json returns the manifest. Pass revision to read history.',
    run: async (ctx, p) => {
      const data = strip(await ctx.ws.gateway('read_document', p));
      const more = p.offset + data.content.length < data.total_characters;
      return { data, summary: 'Read ' + data.path + ' revision ' + data.revision + (more ? '; more text follows at offset ' + (p.offset + data.content.length) + '.' : '.') };
    },
  },
  {
    name: 'write_document', title: 'Write document', bucket: 'reasoning', scope: 'projects:write', render: 'receipt', mutation: true, destructive: true,
    description: 'Write a whole document, checking project and document revisions. Every revision is kept in history.',
    run: async (ctx, p) => {
      const data = strip(await ctx.ws.gateway('write_document', p));
      return { data, summary: 'Saved ' + data.path + ' as revision ' + data.document_revision + '.', view: { project_id: p.project_id, tab: 'documents' } };
    },
  },
  {
    name: 'read_graph', title: 'Read graph document', bucket: 'reasoning', scope: 'projects:read', render: 'document', readOnly: true,
    description: 'Read a range of the raw graph JSON (graph/project_graph.json).',
    run: async (ctx, p) => {
      const data = strip(await ctx.ws.gateway('read_graph', p));
      return { data, summary: 'Read graph revision ' + data.revision + '.' };
    },
  },
  {
    name: 'query_graph', title: 'Query graph', bucket: 'reasoning', scope: 'projects:read', render: 'graph_rows', readOnly: true, widget: true,
    description: 'Page through graph nodes (filter by cid prefix such as cast_, or by scope) or edges (filter by from_cid or to_cid). Rows carry scope, version and staleness.',
    run: async (ctx, p) => {
      const data = strip(await ctx.ws.gateway('query_graph', p));
      const rows = data.nodes || data.edges;
      return { data, summary: plural(rows.length, p.kind === 'edges' ? 'edge' : 'node') + ' returned.' };
    },
  },
  {
    name: 'save_graph', title: 'Save whole graph', bucket: 'reasoning', scope: 'projects:write', render: 'receipt', mutation: true, destructive: true,
    description: 'Replace the whole graph document with revision checks. Rejects duplicate identities, type changes, locked-field changes and dangling edges. Prefer graph_node or run_graph_batch.' + VERIFY,
    run: async (ctx, p) => {
      const data = strip(await ctx.ws.gateway('save_graph', p));
      return { data, summary: 'Saved the graph as revision ' + data.document_revision + '.', view: { project_id: p.project_id, tab: 'graph' } };
    },
  },
  {
    name: 'get_project_context', title: 'Project context', bucket: 'reasoning', scope: 'projects:read', render: 'context', readOnly: true,
    description: 'Cast, locations, props, scenes, beats and themes from the story graph, like the desktop\'s project context.',
    run: async (ctx, p) => {
      const { graph } = await ctx.ws.readGraph(p.project_id);
      const data = { project_id: p.project_id, ...context(graph) };
      return { data, summary: plural(data.cast.length, 'cast member') + ', ' + plural(data.locations.length, 'location') + ', ' + plural(data.scenes.length, 'scene') + '.' };
    },
  },
  {
    name: 'graph_node', title: 'Add or update a node', bucket: 'reasoning', scope: 'projects:write', render: 'receipt', mutation: true, ui: true,
    description: 'Upsert one story note in one transaction. On a vault project (every new project) a note is the envelope { id, level, kind, title, body, at, during, ' +
      'depends_on, relates_to, fields }: id is {kind}_{slug} (character_ren, point_0007, span_main); kind is one of the six levels\' kinds; at lists points and during ' +
      'lists spans (every kind except genre and theme is bound to time, or stored as unresolved); depends_on names notes at the same or an earlier level. ' +
      'Older v1.5 projects take { cid, type, fields, body, edges } with Story Atom types (cast, loc, chr, ...). Pass expected_version (0 to create) from your last read. ' +
      'A field set to null is removed. Locked fields and principles revisions need the person\'s approval (approved_by_user).' + VERIFY,
    run: async (ctx, p) => {
      const { project_id, idempotency_key, override_locks, approved_by_user, ...node } = p;
      const data = await writeNotes(ctx, project_id, [node], { idempotency_key, override_locks, approved_by_user });
      const n = data.nodes[0];
      return {
        data: { project_id, cid: n.cid, scope: n.scope, node_id: n.node_id, version: n.version, revision_id: n.revision_id, created: n.created, changed: n.changed,
          project_revision: data.project_revision, story_revision: data.story_revision, stage: data.stage },
        summary: (n.created ? 'Added ' : n.changed ? 'Updated ' : 'No change to ') + n.cid + (n.scope ? ' (' + n.scope + ')' : '') + ' at version ' + n.version + '.',
        view: { project_id, tab: 'graph', focus: n.cid },
      };
    },
  },
  {
    name: 'update_story_node', title: 'Update node fields', bucket: 'reasoning', scope: 'projects:write', render: 'receipt', mutation: true,
    description: 'Change fields on an existing node, like the desktop\'s morpheus_update_story_node. Pass scope for scoped nodes and expected_version from your last read. ' +
      'A field set to null is removed.' + VERIFY,
    run: async (ctx, p) => {
      const { project_id, idempotency_key, override_locks, approved_by_user, reason, ...node } = p;
      const data = await writeNotes(ctx, project_id, [node], { idempotency_key, override_locks, approved_by_user, require_existing: true });
      const n = data.nodes[0];
      return {
        data: { project_id, cid: n.cid, scope: n.scope, version: n.version, changed: n.changed, fields: Object.keys(p.fields), project_revision: data.project_revision, story_revision: data.story_revision, stage: data.stage },
        summary: 'Updated ' + Object.keys(p.fields).length + ' field' + (Object.keys(p.fields).length === 1 ? '' : 's') + ' on ' + n.cid + ' (version ' + n.version + ').',
        view: { project_id, tab: 'graph', focus: n.cid },
      };
    },
  },
  {
    name: 'generate_story_bible', title: 'Generate story bible', bucket: 'reasoning', scope: 'projects:write', render: 'receipt', mutation: true,
    description: 'Write story/bible.json (cast, locations, props and a summary) from the current graph, like the desktop\'s story bible.',
    run: async (ctx, p) => {
      const { graph } = await ctx.ws.readGraph(p.project_id);
      const doc = bible(graph);
      const saved = await ctx.ws.writeDocument(p.project_id, 'story/bible.json', JSON.stringify(doc), 'application/json', p.idempotency_key);
      return {
        data: { ...strip(saved), cast: doc.cast.length, locations: doc.locations.length, props: doc.props.length },
        summary: 'Wrote the story bible: ' + plural(doc.cast.length, 'cast member') + ', ' + plural(doc.locations.length, 'location') + ', ' + plural(doc.props.length, 'prop') + '.',
        view: { project_id: p.project_id, tab: 'world' },
      };
    },
  },
  {
    name: 'questionnaire', title: 'Project brief', bucket: 'reasoning', scope: 'projects:read', render: 'json',
    description: 'Read the project brief, or update it when you pass any field (needs projects:write and an idempotency key). Mirrors the desktop questionnaire.',
    run: async (ctx, p) => {
      const path = 'story/questionnaire.json';
      let brief;
      try { brief = JSON.parse((await ctx.ws.readAll(p.project_id, path)).content); }
      catch (error) { if (error.status !== 404) throw error; brief = {}; }
      const { project_id, idempotency_key, ...changes } = p;
      if (!Object.keys(changes).length) return { data: { project_id, brief }, summary: Object.keys(brief).length ? 'Read the brief.' : 'This project has no brief yet.' };
      if (!idempotency_key) throw Object.assign(Error('invalid_idempotency_key'), { status: 400 });
      brief = { ...brief, ...changes, updated_at: new Date().toISOString() };
      const saved = await ctx.ws.writeDocument(project_id, path, JSON.stringify(brief), 'application/json', idempotency_key);
      return { data: { project_id, brief, document_revision: saved.document_revision }, summary: 'Updated the brief.' };
    },
  },
  {
    name: 'verify_workspace', title: 'Verify workspace', bucket: 'reasoning', scope: 'projects:read', render: 'issues', readOnly: true,
    description: 'Check the graph and media for dangling edges, duplicate cids and image links to missing or unfinished uploads. Call it after every change.',
    run: async (ctx, p) => {
      const [{ graph, revision }, media] = await Promise.all([ctx.ws.readGraph(p.project_id), ctx.ws.media(p.project_id, p.session_id)]);
      const issues = check(graph, media.media);
      return {
        data: { project_id: p.project_id, ok: !issues.length, issues, graph_revision: revision, counts: view(graph).counts },
        summary: issues.length ? plural(issues.length, 'issue') + ' to fix: ' + [...new Set(issues.map(i => i.kind))].join(', ') + '.' : 'No issues: every edge resolves and every linked image is ready.',
      };
    },
  },
];
