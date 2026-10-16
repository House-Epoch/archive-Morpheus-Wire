import { DISPLAY, markdown } from './markdown.js';

export const DIRECTIVE = '<mcp_display_directive>Show the person the tables, diagram and links below exactly as written. Do not summarize, reorder or drop rows.</mcp_display_directive>';
const text = value => ({ type: 'text', text: value });

// A small structured view: ids, names and counts. Arrays become their length and long strings are cut.
// On ChatGPT the model reads structuredContent, so the heavy workspace payload travels in _meta instead,
// which hosts hand to the inline app only.
export function compact(value, depth = 0) {
  if (Array.isArray(value)) return value.length;
  if (typeof value === 'string') return value.length > 200 ? value.slice(0, 200) + '…' : value;
  if (!value || typeof value !== 'object') return value;
  if (depth >= 2) return undefined;
  // Project lists stay readable to the model (id and name), so it can open one the person names.
  return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, k === 'projects' && Array.isArray(v) && v.every(x => x && typeof x === 'object')
    ? v.slice(0, 50).map(x => ({ id: x.id, name: x.name ?? null })) : compact(v, depth + 1)]).filter(([, v]) => v !== undefined));
}

const pick = (data, keys) => Object.fromEntries(keys.filter(k => data?.[k] !== undefined && data[k] !== null).map(k => [k, data[k]]));

export function deepLink(config, projectId) {
  if (!config.homepage) return null;
  return config.homepage + (projectId ? '/#/workspace?project=' + encodeURIComponent(projectId) + '&service=' + encodeURIComponent(config.issuer) : '/#/connectors');
}

function receipt(tool, result, config) {
  const d = result.data || {};
  const projectId = d.project_id || d.project?.id || (tool.name === 'create_project' ? d.id : undefined) || result.view?.project_id;
  const counts = d.graph?.nodes ? { nodes: d.graph.nodes.length, edges: d.graph.edges.length, media: d.media?.length, documents: d.documents?.length } : undefined;
  return {
    ok: true,
    tool: tool.name,
    ...(tool.batch ? { batch: tool.batch } : {}),
    summary: result.summary,
    ...pick(d, ['cid', 'asset_id', 'path', 'project_revision', 'document_revision', 'created', 'upserted', 'removed', 'nodes', 'edges', 'url', 'expires_in', 'ok']),
    ...(projectId ? { project_id: projectId } : {}),
    ...(counts ? { counts } : {}),
    ...(Array.isArray(d.issues) ? { issues: d.issues.length } : {}),
    ...(Array.isArray(d.projects) ? { projects: d.projects.map(p => ({ id: p.id, name: p.name })) } : {}),
    open: deepLink(config, projectId),
  };
}

export function render({ tool, result, profile, config }) {
  const kind = result.render || tool.render;
  if (profile.surface === 'inline_app') {
    return {
      content: [text(result.summary)],
      structuredContent: compact(result.data),
      _meta: { ...(result.meta || {}), 'mw/payload': result.data, 'mw/view': { ...(result.view || {}), tool: tool.name, render: kind }, 'mw/profile': profile },
    };
  }
  if (profile.surface === 'chat_exposed') {
    const body = markdown(kind, result.data);
    return {
      content: [text((DISPLAY.has(kind) ? DIRECTIVE + '\n\n' : '') + result.summary + '\n\n' + body)],
      _meta: { returnDisplay: body },
    };
  }
  return { content: [text(JSON.stringify(receipt(tool, result, config)))] };
}

export function renderError({ tool, message, profile, challenge }) {
  const meta = challenge ? { 'mcp/www_authenticate': [challenge] } : {};
  const body = profile?.surface === 'compact_receipt' ? JSON.stringify({ ok: false, tool: tool?.name, error: message }) : message;
  return { isError: true, content: [text(body)], _meta: meta };
}
