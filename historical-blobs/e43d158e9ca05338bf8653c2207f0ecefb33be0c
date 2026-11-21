/**
 * Extract SpatialLang briefs from a Morpheus-wire project graph.
 *
 * Morpheus-wire is the first service provider. Its pipeline phase 2 is
 * "spatial per location": every location node in the narrative graph must
 * become a built world. So the real input to this engine is not a prose brief
 * someone typed — it is a location node plus the world it sits in and the
 * scenes that happen there.
 *
 * That register is materially different from synthetic briefs. Real location
 * descriptions are SHORT and atmospheric:
 *
 *   "fog-shrouded pier with failed lights and a half-submerged blue door"
 *
 * Nineteen words, no dimensions, no counts, one impossible object. The engine
 * has to build a world from that, and the scenes that occur there are what say
 * how much world is needed.
 *
 *   node eval/extract-morpheus.mjs --project <dir> --out eval/briefs/morpheus.json
 *
 * `--project` is a directory containing graph/world.json (and optionally
 * graph/scenes.json, graph/entities.json). Pass it more than once to merge
 * several projects into one corpus.
 */
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import path from 'node:path';

const argv = process.argv.slice(2);
const projects = argv.reduce((acc, arg, i) => (arg === '--project' ? [...acc, argv[i + 1]] : acc), []);
const outPath = path.resolve(argv.includes('--out') ? argv[argv.indexOf('--out') + 1] : 'eval/briefs/morpheus.json');

if (!projects.length) {
  console.error('usage: node eval/extract-morpheus.mjs --project <dir> [--project <dir>] [--out <file>]');
  process.exit(2);
}

async function readJson(file) {
  try { return JSON.parse(await readFile(file, 'utf8')); } catch { return null; }
}

/** Sentence-case a fragment so the composed brief reads as prose. */
function sentence(text) {
  const trimmed = String(text ?? '').trim().replace(/\s+/gu, ' ');
  if (!trimmed) return '';
  const cased = trimmed[0].toUpperCase() + trimmed.slice(1);
  return /[.!?]$/u.test(cased) ? cased : `${cased}.`;
}

/**
 * Compose the brief. Order matters: the location itself first, because that is
 * the subject, then the world context, then what happens there. Scene summaries
 * are included because they imply required content — "the pair follows the
 * compass through fog to the door" means the door must be reachable on foot.
 */
/**
 * Sublocations carry six-direction topology already written out as prose
 * (`north_view: ...`, `northwest_view: ...`). That is the richest spatial signal
 * upstream produces and the engine currently discards it entirely. Keep the
 * direction labels — they are the difference between "a gully" and "a gully to
 * the northwest".
 */
function summariseSublocation(sub, maxPerView = 220) {
  const text = String(sub.description ?? '');
  const views = [...text.matchAll(/\b([a-z]+)_view:\s*([^\n]+)/gu)]
    .map(([, dir, body]) => `${dir.replace(/_/gu, ' ')}: ${body.trim().slice(0, maxPerView)}`);
  if (!views.length) return sentence(`${sub.name}: ${text.slice(0, 240)}`);
  return `${sub.name} — ${views.join(' ')}`;
}

function composeBrief({ location, world, scenes, props, sublocations = [] }) {
  const parts = [];
  parts.push(sentence(`${location.name}: ${location.description ?? 'no description given'}`));

  const era = world?.world?.era ?? world?.story?.era;
  const tech = world?.world?.advancements;
  if (era) parts.push(sentence(`Setting: ${era}${tech ? `, ${tech}` : ''}`));

  if (sublocations.length) {
    parts.push(sentence(`Areas within it: ${sublocations.map((s) => s.name).filter(Boolean).join(', ')}`));
    // One worked topology sample keeps the brief inside a sane length while
    // still exposing the directional structure to the compiler.
    const withViews = sublocations.find((s) => /_view:/u.test(String(s.description ?? '')));
    if (withViews) parts.push(sentence(summariseSublocation(withViews)));
  }

  if (scenes.length) {
    const beats = scenes.map((s) => s.summary ?? s.title).filter(Boolean);
    parts.push(sentence(`Scenes here: ${beats.slice(0, 4).join('; ')}`));
  }
  if (props.length) {
    parts.push(sentence(`Objects present: ${props.map((p) => p.name).filter(Boolean).join(', ')}`));
  }
  return parts.join(' ');
}

const briefs = [];
const sources = [];

for (const projectDir of projects) {
  const root = path.resolve(projectDir);
  const graphDir = path.join(root, 'graph');

  // Two shapes in the wild: the split fixture form (graph/world.json + scenes.json)
  // and the production v5 form (graph/narrative_graph.json with everything inline).
  const v5 = await readJson(path.join(graphDir, 'narrative_graph.json'));
  const world = v5 ?? (await readJson(path.join(graphDir, 'world.json'))) ?? (await readJson(path.join(root, 'world.json')));
  if (!world) { console.error(`skip ${root}: no narrative_graph.json or world.json`); continue; }

  const scenesDoc = v5 ?? (await readJson(path.join(graphDir, 'scenes.json'))) ?? { scenes: [] };
  const slug = path.basename(root).replace(/[^a-z0-9-]+/giu, '-').toLowerCase();
  sources.push(root);

  const locations = world.locations ?? world.world?.locations ?? [];
  const allSubs = world.sublocations ?? [];
  const idOf = (node) => node.location_id ?? node.id;
  const propsById = new Map((world.props ?? []).map((p) => [idOf(p) ?? p.prop_id, p]));

  for (const location of locations) {
    const locId = idOf(location);
    const scenes = (scenesDoc.scenes ?? []).filter((s) => {
      const refs = s.entities?.locations ?? s.location_ids ?? (s.location_id ? [s.location_id] : []);
      return refs.includes(locId);
    });
    const sublocations = allSubs.filter((s) => s.parent_location_id === locId);
    const propIds = new Set(scenes.flatMap((s) => s.entities?.props ?? s.prop_ids ?? []));
    const castIds = new Set(scenes.flatMap((s) => s.entities?.cast ?? s.cast_ids ?? []));
    const props = [...propIds].map((id) => propsById.get(id)).filter(Boolean);

    briefs.push({
      id: `${slug}--${locId}`,
      genre: 'morpheus',
      tags: ['real-case', 'location-node', ...(scenes.length ? ['has-scenes'] : ['no-scenes']),
        ...(sublocations.length ? ['has-sublocations'] : [])],
      text: composeBrief({ location, world, scenes, props, sublocations }),
      provenance: {
        project: path.basename(root),
        locationId: locId,
        locationName: location.name,
        sceneCount: scenes.length,
        castCount: castIds.size,
        propCount: props.length,
        sublocationCount: sublocations.length,
        // What the production pipeline achieved for this same location.
        productionStatus: location.spatial_construct?.status ?? null,
      },
    });
  }
}

briefs.sort((a, b) => a.id.localeCompare(b.id));
await mkdir(path.dirname(outPath), { recursive: true });
await writeFile(outPath, `${JSON.stringify({
  note: 'Extracted from Morpheus-wire project graphs by eval/extract-morpheus.mjs. These are REAL cases: every brief is a location node the pipeline must turn into a built world. Do not hand-edit — re-extract instead.',
  sources,
  briefs,
}, null, 2)}\n`, 'utf8');

console.log(`extracted ${briefs.length} location brief(s) from ${sources.length} project(s) -> ${outPath}\n`);
for (const b of briefs) {
  console.log(`  ${b.id}  (${b.provenance.sceneCount} scenes, ${b.provenance.propCount} props)`);
  console.log(`    ${b.text}\n`);
}
