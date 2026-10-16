import { CATEGORIES } from './graph.js';

// Tier 2 output: results written as Markdown so hosts without an inline app still show the data in chat.
const cell = v => (v === null || v === undefined || v === '' ? '—' : String(v).replace(/\|/g, '\\|').replace(/\r?\n/g, ' '));
export const table = (headers, rows) => !rows.length ? '_None._' :
  ['| ' + headers.join(' | ') + ' |', '|' + headers.map(() => ' --- ').join('|') + '|', ...rows.map(r => '| ' + r.map(cell).join(' | ') + ' |')].join('\n');
const fence = (text, lang = '') => {
  const ticks = '`'.repeat(Math.max(3, ...[...String(text).matchAll(/`+/g)].map(m => m[0].length + 1)));
  return ticks + lang + '\n' + text + '\n' + ticks;
};
const short = id => (id ? String(id).slice(0, 8) : '—');
const kb = n => (n >= 1024 * 1024 ? (n / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(n / 1024)) + ' KB');

const COLORS = { Characters: '#c4a6ff', Places: '#8df0ff', Props: '#f3bf74', World: '#9aa8cf', Story: '#b9c6ff', Dialogue: '#ffa6d2' };

// A small circular layout of the graph. Nodes with a linked image get a double ring.
export function graphSvg(graph, max = 30) {
  const nodes = graph.nodes.slice(0, max);
  const W = 640, H = 360, cx = W / 2, cy = H / 2, r = Math.min(cx, cy) - 48;
  const at = new Map(nodes.map((n, i) => {
    const a = (i / Math.max(1, nodes.length)) * Math.PI * 2 - Math.PI / 2;
    return [n.cid, [cx + r * Math.cos(a), cy + r * Math.sin(a)]];
  }));
  const esc = s => String(s).replace(/[<>&"]/g, c => ({ '<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;' })[c]);
  const lines = graph.edges.filter(e => at.has(e.from_cid) && at.has(e.to_cid))
    .map(e => { const [x1, y1] = at.get(e.from_cid), [x2, y2] = at.get(e.to_cid); return `<line x1="${x1.toFixed(1)}" y1="${y1.toFixed(1)}" x2="${x2.toFixed(1)}" y2="${y2.toFixed(1)}" stroke="#4a5675" stroke-width="1.5"/>`; });
  const dots = nodes.map(n => {
    const [x, y] = at.get(n.cid), color = COLORS[n.category] || COLORS.World;
    const ring = n.media_id ? `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="13" fill="none" stroke="${color}" stroke-width="1.5"/>` : '';
    return `${ring}<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="8" fill="${color}"/><text x="${x.toFixed(1)}" y="${(y + 24).toFixed(1)}" fill="#e3e8f4" font-size="11" font-family="sans-serif" text-anchor="middle">${esc(n.label).slice(0, 18)}</text>`;
  });
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}"><rect width="${W}" height="${H}" rx="12" fill="#0a0f1a"/>${lines.join('')}${dots.join('')}</svg>`;
}
const svgImage = (svg, alt) => `![${alt}](data:image/svg+xml;base64,${Buffer.from(svg).toString('base64')})`;

const renderers = {
  projects: d => table(['Project', 'Revision', 'Updated', 'ID'], d.projects.map(p => [p.name, p.revision, p.updated_at?.slice(0, 10), p.id])),
  project: d => table(['Field', 'Value'], [['Name', d.manifest?.name], ['Project ID', d.id], ['Revision', d.revision], ['Scope', d.manifest?.scope], ['Style', d.manifest?.mediaStyle], ['Aspect ratio', d.manifest?.aspectRatio]]),
  documents: d => table(['Path', 'Revision', 'Type', 'Size'], d.documents.map(x => [x.path, x.revision, x.mime_type, kb(x.bytes)])),
  document: d => `**${d.path}** · revision ${d.revision ?? '—'} · characters ${d.offset ?? 0}–${(d.offset ?? 0) + (d.content?.length ?? 0)} of ${d.total_characters ?? d.content?.length ?? 0}\n\n` + fence(d.content ?? d.text ?? '', d.mime_type === 'application/json' ? 'json' : ''),
  graph_rows: d => d.edges
    ? table(['From', 'To', 'Type'], d.edges.map(e => [e.data?.from_cid, e.data?.to_cid, e.data?.type || 'related_to']))
    : table(['Node', 'Scope', 'Type', 'Name', 'Version'], d.nodes.map(n => [n.cid, n.scope || 'shared', n.data?.type, n.data?.fields?.name || n.data?.fields?.title, n.version != null ? 'v' + n.version + (n.is_stale ? ' (stale)' : '') : null])),
  media: d => table(['Type', 'Status', 'Size', 'Asset ID'], d.media.map(a => [a.mime_type, a.status, kb(a.size), a.asset_id])) +
    '\n\nAsk for **get_media_delivery** with an asset ID to get a private link.',
  providers: d => table(['Provider', 'Connected', 'Tools'], d.providers.map(p => [p.name, p.connected ? 'yes' : 'no', p.tools ? p.tools.length + ' (' + p.tools.slice(0, 6).join(', ') + (p.tools.length > 6 ? ', …' : '') + ')' : p.error || '—'])) +
    `\n\nConnect or manage providers at ${d.connect_at}.`,
  delivery: d => `[Open the ${d.mime_type.split('/')[0]}](${d.url}) — private link, works for ${Math.round(d.expires_in / 60)} minutes.`,
  issues: d => d.ok ? '✅ No issues: every edge resolves and every linked image is ready.' :
    table(['Issue', 'Node', 'Detail'], d.issues.map(i => [i.kind.replace(/_/g, ' '), i.cid || i.from_cid, i.media_id || i.to_cid])),
  context: d => ['cast', 'locations', 'props', 'scenes', 'beats', 'themes'].filter(k => d[k]?.length)
    .map(k => `**${k[0].toUpperCase() + k.slice(1)}**\n\n` + table(['Name', 'cid', 'Image'], d[k].map(n => [n.label, n.cid, n.media_id ? 'linked' : '—']))).join('\n\n') +
    (d.issues?.length ? '\n\n**Graph issues**\n\n' + renderers.issues({ ok: false, issues: d.issues }) : ''),
  stages: d => (d.stages || []).map((s, i) => `${i + 1}. **${s.name}**${s.state ? ' — ' + s.state : ''}`).join('\n'),
  doctrine: d => d.files.map(f => `### ${f.path}\n\n` + fence(f.text)).join('\n\n') + (d.next_offset === null ? '' : `\n\nMore files: call get_stage_doctrine with offset ${d.next_offset}.`),
  files: d => table(['Path', 'Bytes', 'SHA-256'], d.files.map(f => [f.path, f.bytes, short(f.sha256)])),
  receipt: d => table(['Field', 'Value'], Object.entries(d).filter(([, v]) => typeof v !== 'object' || v === null || Array.isArray(v)).map(([k, v]) => [k.replace(/_/g, ' '), Array.isArray(v) ? v.join(', ') : v])),
  json: d => fence(JSON.stringify(d, null, 2), 'json'),
  // Vault reads: notes as a table with their time bindings, then the edges.
  vault: d => {
    const notes = d.notes || (d.node ? [d.node] : []);
    const parts = [];
    if (d.communities) parts.push(table(['Group', 'Span', 'Members', 'Narratives'], d.communities.map(g => [g.title, g.span || '—', g.members.length, g.narratives.map(n => n.title).join(', ')])));
    if (notes.length) parts.push(table(['Note', 'Kind', 'Level', 'Title', 'At / during', 'Depends on'], notes.map(n => [n.id, n.kind, n.level, n.title, [...(n.at || []), ...(n.during || [])].join(', '), (n.depends_on || []).join(', ')])));
    if (d.node?.body) parts.push(fence(d.node.body));
    if (d.edges?.length) parts.push(table(['From', 'Edge', 'To', 'Provenance'], d.edges.slice(0, 60).map(e => [e.from, e.type, e.to, e.provenance])));
    if (d.viewer) parts.push('**Viewer ' + d.viewer.viewer + '** at ' + (d.viewer.step || '—') + ': withheld ' + (d.viewer.withheld.join(', ') || 'nothing'));
    return parts.join('\n\n') || '_Nothing found._';
  },
  levels: d => table(['Level', 'Status', 'Notes', 'Version'], d.levels.map(l => [l.level, l.status, l.notes, l.version])) + (d.stage ? '\n\n' + renderers.stage(d.stage) : ''),
  pack: d => ['## Level ' + d.level + ' — ' + d.level_name, 'Allowed kinds: ' + d.allowed_kinds.join(', '),
    table(['Level', 'Status', 'Notes'], d.levels.map(l => [l.level, l.status, l.notes])), fence(d.prompt, 'markdown'),
    '**Notes this level may depend on**', renderers.vault({ notes: d.dependable })].join('\n\n'),
  export: d => d.files.map(f => '### ' + f.path + '\n\n' + fence(f.content, f.path.endsWith('.json') ? 'json' : 'markdown')).join('\n\n') +
    (d.next_offset === null ? '' : '\n\nMore files: call vault_export with offset ' + d.next_offset + '.'),
  plan: d => ['**' + (d.job || 'media plan') + '** · ' + (d.route?.model || '') + (d.route?.fallback ? ' (fallback ' + d.route.fallback + ')' : ''),
    d.prompt ? fence(d.prompt) : '', d.inputs?.length ? table(['Input', 'Asset', 'Plate'], d.inputs.map(i => [i.role, i.asset_id, [i.plate, i.slug].filter(Boolean).join(' ')])) : '',
    d.samples ? table(['#', 'Subject'], d.samples.map(s => [s.sample, s.subject])) : ''].filter(Boolean).join('\n\n'),
  window: d => {
    if (d.not_modified) return '_No change since revision ' + d.project_revision + '._';
    const w = d.window;
    if (!w.total_chr) return '_No CHR events yet._';
    const ver = x => 'v' + x.version + (x.is_stale ? ' (stale)' : '');
    return ['**CHR ' + (w.start_chr_index + 1) + '–' + (w.start_chr_index + d.chr_events.length) + ' of ' + w.total_chr + '** · scope ' + d.scope + (w.has_next ? ' · more after' : ''),
      table(['#', 'CHR', 'Moment', 'Media', 'Version'], d.chr_events.map(e => [e.seq, e.cid, e.label, e.media_state, ver(e)])),
      '**In this window**',
      table(['Node', 'cid', 'Scope', 'Type', 'Why', 'Version'], d.nodes.map(n => [n.label, n.cid, n.scope || 'shared', n.type, n.in_window.replace('_', ' '), ver(n)]))].join('\n\n');
  },
  state: d => d.not_modified ? '_No change since revision ' + d.project_revision + '._' : [
    '## ' + (d.project.name || 'Project') + ' · revision ' + d.project.revision,
    renderers.stage(d.stage),
    table(['Nodes', 'Edges', 'CHR events', 'Stale', 'Media links', 'Media'], [[d.counts.nodes, d.counts.edges, d.counts.chr, d.counts.stale_nodes, d.counts.associations, d.counts.media]]),
    d.stale.length ? '**Stale**\n\n' + table(['cid', 'Scope', 'Why'], d.stale.map(x => [x.cid, x.scope || 'shared', x.stale_reason])) : '',
  ].filter(Boolean).join('\n\n'),
  stage: s => !s ? '' : table(['Stage', 'Status', 'Version'], s.stages.map(x => [x.name, x.status.replace('_', ' '), x.version])) +
    '\n\nNext: ' + (s.next_allowed_stages.join(', ') || '—') + (s.recommended_next_stage ? ' · recommended: ' + s.recommended_next_stage : ''),
  node: d => [
    '**' + d.cid + '** (' + (d.scope || 'shared') + ') · ' + d.type + ' · version ' + d.version + (d.is_stale ? ' · stale: ' + d.stale_reason : '') + (d.locked?.length ? ' · locked: ' + d.locked.join(', ') : ''),
    table(['Field', 'Value'], Object.entries(d.fields || {}).map(([k, v]) => [k, typeof v === 'string' ? v : JSON.stringify(v)])),
    d.body ? fence(d.body) : '',
    table(['Direction', 'Type', 'Node'], [...d.edges_out.map(e => ['→', e.type, e.to.cid]), ...d.edges_in.map(e => ['←', e.type, e.from.cid])]),
    d.associations.length ? renderers.links(d) : '',
  ].filter(Boolean).join('\n\n'),
  links: d => table(['Role', 'Asset ID', 'Primary', 'Stale'], d.associations.map(a => [a.role, a.asset_id, a.is_primary_thumbnail ? 'yes' : '', a.is_stale ? 'stale' : ''])),
  cut: d => '**' + d.cut.moments.length + ' moments · ' + d.cut.duration_seconds + ' s**\n\n' +
    table(['Board', 'Moments', 'Place', 'Lane', 'Starts', 'Length'], d.cut.blocks.map(b => [b.board_id, b.cids.join(', '), b.place, b.lane, (b.start_ms / 1000) + ' s', (b.duration_ms / 1000) + ' s'])) +
    (d.stage ? '\n\n' + renderers.stage(d.stage) : ''),
  workspace: d => {
    if (d.projects) return renderers.projects(d);
    const g = d.graph, linked = new Map(g.nodes.filter(n => n.media_id).map(n => [n.media_id, n.label]));
    const parts = [
      `## ${d.project.name || 'Project'}`,
      `Revision ${d.project.revision} · ${g.nodes.length} nodes · ${g.edges.length} links · ${d.media.length} media · ${d.documents.length} documents`,
      '### Story graph',
      table(['Node', 'Type', 'Category', 'Links', 'Image'], g.nodes.slice(0, 40).map(n => [n.label, n.type, n.category, n.links, n.media_id ? 'linked' : '—'])) +
        (g.nodes.length > 40 ? `\n\n_${g.nodes.length - 40} more nodes: use query_graph._` : ''),
      g.nodes.length ? svgImage(graphSvg(g), 'Story graph preview') : '',
      '### Counts by category',
      table(CATEGORIES, [CATEGORIES.map(c => g.counts[c] ?? 0)]),
      '### Media',
      table(['Type', 'Status', 'Shown on', 'Asset ID'], d.media.map(a => [a.mime_type, a.status, linked.get(a.asset_id), a.asset_id])),
      '### Documents',
      renderers.documents(d),
    ];
    if (d.issues?.length) parts.push('### Issues', renderers.issues({ ok: false, issues: d.issues }));
    return parts.filter(Boolean).join('\n\n');
  },
};

// Renders that are meant to be shown to the person as-is get a display directive; long text for the model does not.
export const DISPLAY = new Set(['projects', 'project', 'documents', 'graph_rows', 'media', 'delivery', 'providers', 'issues', 'context', 'stages', 'workspace', 'receipt',
  'window', 'state', 'node', 'links', 'cut']);

export function markdown(render, data) {
  return (renderers[render] || renderers.json)(data);
}
