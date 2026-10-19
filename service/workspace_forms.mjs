// WORKSPACE form: 01 sections 1/4/5; 03 sections 4/5; 10 WORKSPACES/SEAMS/slot 7.
import { submissionHash } from './storage.mjs';

export const WORKSPACE_OUTPUTS = Object.freeze(['film', 'trailer', 'social', 'comic', 'music_video']);
const clone = value => structuredClone(value);
const plain = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const canonical = value => typeof value === 'string' && /^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$/.test(value);
const nameOf = value => value.normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
const lines = text => text.split(/\r?\n/).map(value => value.trim()).filter(Boolean);

export function issueWorkspaceForm({ form_id, workspace = null, graph, default_style = null, library = [], media = [] }) {
  if (!canonical(form_id) || !form_id.startsWith('form_workspace_')) throw new TypeError('A code-issued workspace form ID is required.');
  const styles = library.map(item => ({ media_style: item.media_style, style_ref: [...item.style_ref] }));
  for (const node of graph.nodes.filter(node => node.kind === 'media_style')) if (!styles.some(style => style.media_style === node.id)) styles.push({ media_style: node.id, style_ref: [] });
  const selected = workspace || default_style;
  if (selected?.media_style && !styles.some(style => style.media_style === selected.media_style && submissionHash(style.style_ref) === submissionHash(selected.style_ref))) {
    styles.push({ media_style: selected.media_style, style_ref: [...selected.style_ref] });
  }
  const choices = {
    output: [...WORKSPACE_OUTPUTS],
    time_points: graph.time_points.map((point, index) => ({ label: 'Moment ' + String(index + 1).padStart(4, '0') + ': ' + point.text.replace(/\s+/g, ' '), time_point_id: point.id })),
    media_style: styles.map((style, index) => ({ ...style, label: 'Media Style ' + String(index + 1).padStart(4, '0') + ': ' + (graph.nodes.find(node => node.id === style.media_style)?.fields?.name || style.media_style) })),
    style_ref: media.map((item, index) => ({ label: 'Image ' + String(index + 1).padStart(4, '0') + ': ' + item.id, media_id: item.id }))
  };
  const selectedStyle = choices.media_style.find(style => style.media_style === selected?.media_style && submissionHash(style.style_ref) === submissionHash(selected.style_ref || []));
  const fields = { name: workspace?.name || '', output: workspace?.output || '',
    time_points: (workspace?.time_points || []).map(id => choices.time_points.find(point => point.time_point_id === id)?.label || '').join('\n'),
    media_style: selectedStyle?.label || '',
    style_ref: (selected?.style_ref || []).map(id => choices.style_ref.find(item => item.media_id === id)?.label || '').filter(Boolean).join('\n') };
  return { form_id, target: 'workspace', workspace_id: workspace?.id || null, expected_version: workspace?.version || 0,
    fields, initial_fields: clone(fields), choices,
    glossary: { name: 'The full name of this output workspace.', output: 'Choose film, trailer, social, comic or music_video.',
      time_points: 'Choose preloaded moment labels, one per line, in this workspace running order. Repeated selections preserve repeated moments.',
      media_style: 'Choose a stored media style, including a previous project style and its reference images.',
      style_ref: 'Choose stored core image labels, one per line. These are pointers to images, never image URLs.' },
    control: { operation: 'save' }, control_enum: { operation: workspace ? ['save', 'delete'] : ['save'] },
    control_glossary: { operation: 'Save this output selection, or delete only this workspace while keeping all core story and media.' } };
}

export function compileWorkspaceForm(issued, filled) {
  const flags = [];
  const reject = code => ({ accepted: false, flags: [{ id: 'flag_workspace_' + issued.form_id + '_' + code,
    source: 'system', kind: 'workspace_form', target: issued.workspace_id || 'project', message: code, status: 'open' }] });
  if (!plain(filled) || !plain(filled.fields) || !plain(filled.control)) return reject('invalid_form');
  const candidate = clone(filled);
  if (Object.keys(filled.fields).length !== Object.keys(issued.fields).length || Object.keys(issued.fields).some(key => typeof filled.fields[key] !== 'string') || typeof filled.control.operation !== 'string') return reject('text_fields_only');
  candidate.fields = clone(issued.fields); candidate.control.operation = issued.control.operation;
  if (submissionHash(candidate) !== submissionHash(issued)) return reject('immutable_form_changed');
  if (!issued.control_enum.operation.includes(filled.control.operation)) return reject('invalid_operation');
  if (filled.control.operation === 'delete') return { accepted: true, workspace_id: issued.workspace_id, expected_version: issued.expected_version, remove: true, flags };
  const name = nameOf(filled.fields.name);
  if (!canonical(name)) return reject('invalid_workspace_name');
  if (!WORKSPACE_OUTPUTS.includes(filled.fields.output)) return reject('invalid_workspace_output');
  const resolve = (field, values, key) => values.map(value => issued.choices[field].find(choice => choice.label === value)?.[key]);
  const time_points = resolve('time_points', lines(filled.fields.time_points), 'time_point_id');
  if (!time_points.length || time_points.some(value => !value)) return reject('invalid_workspace_moments');
  const style = filled.fields.media_style ? issued.choices.media_style.find(choice => choice.label === filled.fields.media_style) : null;
  if (filled.fields.media_style && !style) return reject('invalid_media_style');
  let style_ref = resolve('style_ref', lines(filled.fields.style_ref), 'media_id');
  if (style_ref.some(value => !value)) return reject('invalid_style_reference');
  if (style && filled.fields.media_style !== issued.initial_fields.media_style && filled.fields.style_ref === issued.initial_fields.style_ref) style_ref = [...style.style_ref];
  if (!style && style_ref.length) return reject('style_reference_without_style');
  const workspace_id = issued.workspace_id || 'workspace_' + name;
  for (const missing of [...(!style ? ['media_style'] : []), ...(!style_ref.length ? ['style_ref'] : [])]) flags.push({
    id: 'flag_workspace_' + workspace_id + '_' + missing, source: 'system', kind: 'optional_field_empty', target: workspace_id,
    message: 'The workspace ' + missing + ' field is empty.', status: 'open' });
  return { accepted: true, workspace_id, expected_version: issued.expected_version, name, output: filled.fields.output,
    time_points, media_style: style?.media_style || null, style_ref: [...new Set(style_ref)], remove: false, flags };
}
