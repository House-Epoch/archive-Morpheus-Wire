// How a cast member and a place read in the chat's story context (server.mjs getProjectStoryContext). The look fields come from
// graph enrichment (Story Atom writes them; provenance 'inferred' marks what the source does not state). Pure: no I/O.
const text = v => (Array.isArray(v) ? v.map(text).filter(Boolean).join(', ') : v && typeof v === 'object' ? '' : String(v ?? '')).replace(/\s+/g, ' ').trim();
const tag = node => (node?.fields?.provenance === 'inferred' ? ' (inferred)' : '');

/** "Name (description, look, age, outfit) (inferred)": the inferred tag is outside the cut so it is never trimmed away. */
export function castLine(c) {
  const f = c?.fields ?? {};
  const desc = [c?.description, f.appearance, f.species, f.age && 'age ' + text(f.age), f.skin && 'skin ' + text(f.skin), f.hair_color && 'hair ' + text(f.hair_color), f.eyes && 'eyes ' + text(f.eyes), f.wardrobe]
    .map(text).filter(Boolean).join(', ');
  return desc ? `${c.name} (${desc.slice(0, 220)})${tag(c)}` : c.name;
}

/** "Place (description, architecture, era, light, weather) (inferred)". */
export function placeLine(l) {
  const f = l?.fields ?? {};
  const desc = [l?.description, f.architecture, f.era && 'era ' + text(f.era), f.lighting, f.weather]
    .map(text).filter(Boolean).join(', ');
  return desc ? `${l.name} (${desc.slice(0, 180)})${tag(l)}` : l.name;
}
