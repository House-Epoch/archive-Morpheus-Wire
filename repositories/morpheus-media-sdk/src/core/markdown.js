// Tier 2 output: results written as Markdown so hosts without an inline app still show the data in chat.
import { linkWindow } from './chat-preview.js';
const cell = v => (v === null || v === undefined || v === '' ? '—' : String(v).replace(/\|/g, '\\|').replace(/\r?\n/g, ' '));
export const table = (headers, rows) => !rows.length ? '_None._' :
  ['| ' + headers.join(' | ') + ' |', '|' + headers.map(() => ' --- ').join('|') + '|', ...rows.map(r => '| ' + r.map(cell).join(' | ') + ' |')].join('\n');
const fence = (text, lang = '') => {
  const ticks = '`'.repeat(Math.max(3, ...[...String(text).matchAll(/`+/g)].map(m => m[0].length + 1)));
  return ticks + lang + '\n' + text + '\n' + ticks;
};
const short = id => (id ? String(id).slice(0, 8) : '—');
const kb = n => (n >= 1024 * 1024 ? (n / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(n / 1024)) + ' KB');

const renderers = {
  document: d => `**${d.path}** · characters ${d.offset ?? 0}–${(d.offset ?? 0) + (d.content?.length ?? 0)} of ${d.total_characters ?? d.content?.length ?? 0}\n\n` + fence(d.content ?? ''),
  media: d => table(['Type', 'Status', 'Size', 'Media ID'], d.media.map(a => [a.mime_type, a.status, kb(a.size), a.media_id])) +
    '\n\nAsk for **get_media_delivery** with a media ID to get a private link.',
  providers: d => table(['Provider', 'Connected', 'Tools'], d.providers.map(p => [p.name, p.connected ? 'yes' : 'no', p.tools ? p.tools.length + ' (' + p.tools.slice(0, 6).join(', ') + (p.tools.length > 6 ? ', …' : '') + ')' : '—'])) +
    `\n\nConnect or manage providers at ${d.connect_at}.`,
  delivery: d => `[Open the ${d.mime_type.split('/')[0]}](${d.url}) — private link, works for ${linkWindow(d.expires_in)}.`,
  stages: d => (d.stages || []).map((s, i) => `${i + 1}. **${s.name}**${s.state ? ' — ' + s.state : ''}`).join('\n'),
  doctrine: d => d.files.map(f => `### ${f.path}\n\n` + fence(f.text)).join('\n\n') + (d.next_offset === null ? '' : `\n\nMore files: call get_stage_doctrine with offset ${d.next_offset}.`),
  files: d => table(['Path', 'Bytes', 'SHA-256'], d.files.map(f => [f.path, f.bytes, short(f.sha256)])),
  receipt: d => table(['Field', 'Value'], Object.entries(d).filter(([, v]) => typeof v !== 'object' || v === null || Array.isArray(v)).map(([k, v]) => [k.replace(/_/g, ' '), Array.isArray(v) ? v.join(', ') : v])) +
    (d.upload?.url ? `

Upload: ${d.upload.method} the bytes to ${d.upload.url} with ${Object.entries(d.upload.headers || {}).map(([k, v]) => `${k}: ${v}`).join(', ')} (valid ${d.upload.expires_in} seconds; one object, no overwrite).` : ''),
  json: d => fence(JSON.stringify(d, null, 2), 'json'),
  links: d => table(['Node', 'Role', 'Slot', 'Workspace', 'Time point', 'Media ID', 'Current', 'Stale'], d.links.map(a => [a.node, a.role, a.slot, a.workspace_id, a.time_point, a.media_id, a.is_current ? 'yes' : '', a.is_stale ? 'stale' : ''])),
  wave: d => (d.items ? table(['Item', 'Route', 'Model', 'Credits'], d.items.map(i => [i.label || i.key, i.route, i.model, i.credits])) : '') +
    (d.estimate_credits != null ? '\n\nEstimate: about ' + d.estimate_credits + ' credits.' : ''),
};

// Renders that are meant to be shown to the person as-is get a display directive; long text for the model does not.
export const DISPLAY = new Set(['media', 'delivery', 'providers', 'stages', 'receipt', 'links', 'wave']);

export function markdown(render, data) {
  return (renderers[render] || renderers.json)(data);
}
