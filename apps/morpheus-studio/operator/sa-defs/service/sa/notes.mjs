// NOTES - the free-text landing place of the organic graph. Nothing the model writes is refused: whatever does not fit
// a structured field is appended to the node's fields.notes as plain text lines `<field>: <value>`, so it is stored
// and can be read back (story_atom_node, story_atom_graph) and found (story_atom_find).

export const NOTES_DESCRIPTION = 'Free text: anything you understand about this node that has no field of its own.';

// value as text: strings as they are, everything else JSON
export const asText = value => {
  if (typeof value === 'string') return value;
  try { const j = JSON.stringify(value); return j === undefined ? String(value) : j; } catch { return String(value); }
};
export const noteLine = (field, value) => `${field}: ${asText(value)}`;

const linesOf = text => String(text ?? '').split(/\r?\n/).map(l => l.replace(/\s+$/, '')).filter(l => l.trim());

/**
 * Append lines to existing notes text (newline-joined), de-duplicated by exact line; existing text is never replaced.
 * returns {text, added}: the new notes text and the lines that were actually appended.
 */
export function mergeNotes(existing, newLines) {
  const have = linesOf(existing), seen = new Set(have), added = [];
  for (const l of (newLines || []).flatMap(linesOf)) if (!seen.has(l)) { seen.add(l); have.push(l); added.push(l); }
  return { text: have.join('\n'), added };
}

/**
 * Opt-in replace (change entries with replace_notes: true): the notes text becomes exactly `text`; an empty or blank text
 * removes the notes. Lines that did not fit a field of the same entry are still appended, because nothing is refused.
 */
export function replaceNotesText(text, newLines) {
  const head = String(text ?? ''), seen = new Set(linesOf(head)), extra = [];
  for (const l of (newLines || []).flatMap(linesOf)) if (!seen.has(l)) { seen.add(l); extra.push(l); }
  if (!extra.length) return head.trim() ? head : '';
  return [head.replace(/\s+$/, ''), ...extra].filter(l => l !== '').join('\n');
}

// `character_evan_mercer` -> `evan mercer` (kind prefix dropped when given)
export function humanize(id, prefix = null) {
  let s = String(id ?? '').trim();
  if (prefix && s.startsWith(prefix + '_') && s.length > prefix.length + 1) s = s.slice(prefix.length + 1);
  return s.replace(/[_\s]+/g, ' ').trim();
}
