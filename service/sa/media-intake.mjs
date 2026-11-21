// MEDIA INTAKE (PLAN-009 B5, Rule-Clear-Authority detail 9): Morpheus Wire routes submitted media to Story Atom with a
// form; Story Atom tags it, keeps its storage split and assigns it to the graph. MW → SA POST /internal/media_intake.
//   form v1: {project_id, media_id, tagged_media_id?, role, slot?, rebase?, link_id?, workspace_id?, time_point?,
//             assign: {node} | {kind, name}, tags?: [{label, node? | kind + name}], request_id?}
// Storage split (EJ Q4): media_id is the clean original, tagged_media_id the tagged copy. Both sit on ONE link, so when
// the original is replaced (rebase) or made stale, the tagged copy goes with it.
// Assignment: the form names the node by id, or by kind + exact name (Story Atom's own resolveRef); the link itself is
// link_media's. Tags are kept as the form gives them, each with the node it names when that node exists.
import { linkMedia } from './media.mjs';
import { MEDIA_ID_RE } from './workspaces.mjs';
import { resolveRef } from './forms.mjs';
import { loadGraph } from './validator.mjs';
import { isKind } from './level_dag.mjs';
import { isTimePoint } from './ids.mjs';

export const MEDIA_INTAKE_VERSION = 1;
const fail = (code, extra = {}) => { throw Object.assign(new Error(code), extra); };

function resolveNode(graph, { node, kind, name } = {}) {
  if (typeof node === 'string' && node) return node;
  if (!isKind(kind) || typeof name !== 'string' || !name.trim()) fail('ASSIGN_REQUIRED');
  const r = resolveRef(name, [kind], graph);
  if (r.ambiguous) fail('AMBIGUOUS_NODE', { problems: [`${kind} "${name}" matches ${r.ambiguous.join(', ')}; send assign.node`] });
  if (!r.resolved) fail('NO_SUCH_NODE', { problems: [`no ${kind} named "${name}"`] });
  return r.id;
}

const tableOf = (node, project_id) => (isTimePoint(node) ? 'sa_time_points' : node === project_id || String(node).startsWith('workspace_') ? null : 'sa_nodes');

export async function mediaIntake(store, form) {
  const { project_id, media_id, tagged_media_id = null, role, slot = null, rebase = false, link_id = null, workspace_id = null, time_point = null,
    assign, tags = [], request_id = null } = form ?? {};
  if (tagged_media_id !== null && !MEDIA_ID_RE.test(String(tagged_media_id))) fail('INVALID_TAGGED_MEDIA_ID');
  if (!Array.isArray(tags)) fail('INVALID_TAGS');
  const graph = await loadGraph(store, project_id);
  const node = resolveNode(graph, assign);
  const linked = await linkMedia(store, { project_id, link_id, node, media_id, role, workspace_id, time_point, rebase, slot });

  const tagged = tags.map(t => {
    const label = typeof t === 'string' ? t : String(t?.label ?? t?.name ?? '');
    let tagNode = typeof t?.node === 'string' ? t.node : null;
    if (!tagNode && isKind(t?.kind) && typeof t?.name === 'string') { const r = resolveRef(t.name, [t.kind], graph); if (r.resolved) tagNode = r.id; }
    return { label, node: tagNode && graph.nodes.has(tagNode) ? tagNode : null, ...(t?.kind ? { kind: t.kind } : {}) };
  });

  // the intake fields ride on the link link_media just wrote (or handed again): one record, original + tagged copy together
  const table = tableOf(node, project_id);
  if (table) {
    const key = { project_id, id: node };
    const row = await store.get(table, key);
    const media = row.media || [];
    let at = -1;
    for (let i = media.length - 1; i >= 0; i--) if (media[i].media_id === media_id && (link_id ? media[i].link_id === link_id : true)) { at = i; break; }
    if (at >= 0) {
      const link = { ...media[at], intake: MEDIA_INTAKE_VERSION, ...(tagged_media_id ? { tagged_media_id } : {}), tags: tagged, ...(request_id ? { request_id } : {}) };
      await store.update(table, key, { media: media.map((l, i) => (i === at ? link : l)) });
    }
  }
  return { ...linked, intake: MEDIA_INTAKE_VERSION, node, resolved_node: linked.node, tagged_media_id, tags: tagged, request_id };
}
