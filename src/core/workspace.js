import { GRAPH_PATH, assertSavable, categoryOf, emptyGraph, normalize, view } from './graph.js';

// Multi-step reads and writes composed from single gateway actions. Each step still goes through the
// SQL gateway, so ownership, scope and revision checks apply to every one of them.
export function workspace(repo, token, resource) {
  const g = (action, p) => repo.gateway(token, action, p, resource);

  async function readAll(project_id, path) {
    let offset = 0, content = '', doc;
    do {
      doc = await g('read_document', { project_id, path, offset, limit: 64 });
      content += doc.content;
      offset = content.length;
    } while (content.length < doc.total_characters && doc.content.length);
    return { ...doc, content };
  }

  async function readGraph(project_id) {
    try {
      const doc = await readAll(project_id, GRAPH_PATH);
      return { graph: normalize(JSON.parse(doc.content)), revision: doc.revision, project_revision: doc.project_revision };
    } catch (error) {
      if (error.status !== 404) throw error;
      const project = await g('open_project', { project_id });
      return { graph: emptyGraph(), revision: 0, project_revision: project.revision };
    }
  }

  // Read, change, save; on a revision conflict re-read once and apply the change to the newer graph.
  // The saved key includes the project revision, so a retried call after success saves again instead of failing.
  async function changeGraph(project_id, key, mutate) {
    for (let attempt = 0; ; attempt++) {
      const current = await readGraph(project_id);
      const next = mutate(structuredClone(current.graph));
      assertSavable(next);
      try {
        const saved = await g('save_graph', {
          project_id, graph: next, idempotency_key: key + ':' + current.project_revision,
          expected_project_revision: current.project_revision, expected_document_revision: current.revision,
        });
        return { ...saved, graph: next };
      } catch (error) {
        if (attempt === 0 && error.status === 409 && /revision_conflict/.test(error.message)) continue;
        throw error;
      }
    }
  }

  // Whole-document write at the current revisions, with one re-read on a revision conflict.
  async function writeDocument(project_id, path, content, mime_type, key) {
    for (let attempt = 0; ; attempt++) {
      let revision = 0, project_revision;
      try {
        const doc = await g('read_document', { project_id, path, limit: 1 });
        revision = doc.revision;
        project_revision = doc.project_revision;
      } catch (error) {
        if (error.status !== 404) throw error;
        project_revision = (await g('open_project', { project_id })).revision;
      }
      try {
        return await g('write_document', {
          project_id, path, content, mime_type, idempotency_key: key + ':' + project_revision,
          expected_project_revision: project_revision, expected_document_revision: revision,
        });
      } catch (error) {
        if (attempt === 0 && error.status === 409 && /revision_conflict/.test(error.message)) continue;
        throw error;
      }
    }
  }

  async function media(project_id, session_id = 'default') {
    const listed = await g('list_media', { project_id, session_id, limit: 100 });
    const ready = listed.media.filter(a => a.status === 'ready');
    const previews = {};
    let previewUnavailable = false;
    if (ready.length) {
      try {
        for (const row of await repo.previews(ready.map(a => a.object_path))) {
          const asset = ready.find(a => a.object_path === row.path);
          if (asset && row.signedUrl) previews[asset.asset_id] = row.signedUrl;
          else previewUnavailable = true;
        }
      } catch { previewUnavailable = true; }
    }
    return { ...listed, media: listed.media.map(({ object_path, ...a }) => a), previews, previewUnavailable };
  }

  // The first 10-CHR window (docs/contracts/chr-window.md), with categories; storage paths stay here.
  async function chrWindow(project_id, p = {}) {
    const { _view, ...window } = await g('chr_window', { project_id, ...p });
    if (window.not_modified) return window;
    for (const n of window.nodes) n.category = categoryOf(n.type);
    window.media = window.media.map(({ object_path, ...a }) => a);
    return window;
  }

  async function snapshot(project_id, session_id = 'default') {
    const data = await g('workspace_snapshot', { project_id, session_id });
    const ready = data.media.filter(asset => asset.status === 'ready');
    const previews = {};
    let previewUnavailable = false;
    if (ready.length) {
      try {
        for (const row of await repo.previews(ready.map(asset => asset.object_path))) {
          const asset = ready.find(item => item.object_path === row.path);
          if (asset && row.signedUrl) previews[asset.asset_id] = row.signedUrl;
          else previewUnavailable = true;
        }
      } catch { previewUnavailable = true; }
    }
    const { project, documents, graph: rawGraph, media: assets, selection, chr_window } = data;
    const graph = normalize(rawGraph);
    return {
      data: {
        project,
        documents,
        graph: { ...view(graph), revision: 0 },
        media: assets.map(({ object_path, ...asset }) => asset),
        selection,
        chr_window,
      },
      previews,
      previewUnavailable,
      graph,
    };
  }

  return { gateway: g, readAll, readGraph, changeGraph, writeDocument, media, snapshot, chrWindow };
}
