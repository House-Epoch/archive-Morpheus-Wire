// The hybrid reads the project's stored source and time points (the production slicer, ids unchanged), not a text file.
// Code only chooses and arranges the input: points in time-point order, the source marked `[tp0001] ` before each point
// (the same format as hybrid/src/lib.mjs markedSource, so the frozen prompts read it the same way).
const pad4 = n => String(n).padStart(4, '0');
const missing = () => Object.assign(new Error('HYBRID_SOURCE_MISSING'), { code: 'HYBRID_SOURCE_MISSING' });

const mark = (text, points) => {
  let out = '';
  for (const p of points) {
    const s = text.slice(p.start, p.end), lead = s.match(/^\s*/)[0];
    out += lead + `[tp${p.id}] ` + s.slice(lead.length);
  }
  return out;
};

export async function loadHybridInput(store, project_id) {
  const [sources, rows] = await Promise.all([
    store.list('sa_sources', { project_id }, { order: 'id.asc' }),
    store.list('sa_time_points', { project_id }, { order: 'order.asc' }),
  ]);
  if (!sources.length || !rows.length) throw missing();
  const tps = [...rows].sort((a, b) => a.order - b.order);
  const byId = new Map(sources.map(s => [s.id, s]));
  const body = s => String(s.text ?? '').replace(/\r\n?/g, '\n').trim();
  const ids = [...new Set(tps.map(t => t.source_span?.source_id).filter(Boolean))];
  const single = ids.length === 1 && byId.has(ids[0]) && tps.every(t => Number.isInteger(t.source_span?.char_start) && Number.isInteger(t.source_span?.char_end));

  let text, source_id, spans;
  if (single) {
    // one source: the points are exact slices of the stored text
    source_id = ids[0]; text = body(byId.get(source_id));
    spans = tps.map(t => ({ start: t.source_span.char_start, end: t.source_span.char_end }));
  } else {
    // several sources (an added source) or points without spans: the points' own text, in time-point order
    source_id = ids[0] ?? sources[0].id; text = ''; spans = [];
    for (const t of tps) {
      const piece = String(t.text ?? '').trim();
      if (text) text += '\n\n';
      spans.push({ start: text.length, end: text.length + piece.length }); text += piece;
    }
  }
  const points = tps.map((t, i) => ({ n: i + 1, id: pad4(i + 1), tp_id: t.id,
    text: text.slice(spans[i].start, spans[i].end).trim(), start: spans[i].start, end: spans[i].end }));
  if (!text.trim()) throw missing();
  return { source_id, text, points, marked: mark(text, points) };
}
