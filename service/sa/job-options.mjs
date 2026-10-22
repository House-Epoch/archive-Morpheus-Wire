// Share repeated large reference lists within one job. No options are truncated,
// no writes change, and small jobs retain their existing form shape.
export function compactJobOptions(job) {
  if (!job.forms) return job;
  const counts = new Map();
  const signature = (key, value) => (key === 'options' || key === 'time_points') &&
    Array.isArray(value) && value.length >= 32 && value.every(x => typeof x === 'string')
      ? JSON.stringify(value) : null;
  function count(value) {
    if (!value || typeof value !== 'object') return;
    for (const [key, child] of Object.entries(value)) {
      const sig = signature(key, child);
      if (sig) counts.set(sig, (counts.get(sig) || 0) + 1);
      else count(child);
    }
  }
  count(job.forms);
  const shared = new Map(), option_lists = {};
  for (const [sig, n] of counts) if (n > 1) {
    const name = 'list_' + (shared.size + 1);
    shared.set(sig, name);
    option_lists[name] = JSON.parse(sig);
  }
  if (!shared.size) return job;
  function pack(value) {
    if (Array.isArray(value)) return value.map(pack);
    if (!value || typeof value !== 'object') return value;
    const out = {};
    for (const [key, child] of Object.entries(value)) {
      const name = shared.get(signature(key, child));
      if (name) out[key + '_ref'] = name;
      else out[key] = pack(child);
    }
    return out;
  }
  return { ...job, forms: pack(job.forms), option_lists,
    instructions: job.instructions + '\n\nSHARED FORM OPTIONS: options_ref and time_points_ref name a complete list in option_lists. Pick references from that list exactly as from inline options. All options are preserved; submitted form fields are unchanged.' };
}
