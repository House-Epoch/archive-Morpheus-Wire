// MEDIA INPUTS - the reads Morpheus Wire asks for before it prompts a route (spec round 2). Read only; nothing is written.
//   styleReference: the STYLE REFERENCE of a workspace = the current style_ref link on its media_style node (the workspace
//                   keeps only which media style it uses); the project STYLE LINE = the style_line field of that node.
//   locationSlice: a location's FULL slice (node fields, description, sub-locations, contained props, fixtures, layout
//                  notes, interior|exterior) with every person and their actions stripped: the dollhouse has no people.
//   identityFields: a cast identity's CHARACTER NAME, APPEARANCE, AGE, WARDROBE and NOTABLE MARK, mapped from existing fields.
//   propSlice: a prop's NAME, DESCRIPTION, MATERIAL and DETAILS (appearance), people stripped.
//   stateFields: a state's node, of_node (its base: cast identity, location, prop or wardrobe), confirmed and dropped.
// graphFields is the one internal read (POST /internal/graph_fields) that Morpheus Wire calls for these.
import { currentLinks } from './stale.mjs';
import { getWorkspace } from './workspaces.mjs';
import { getProject, storyConfirmed } from './projects.mjs';
import { splitLook } from './state-suggest.mjs';
import { STATE_KIND } from './validator.mjs';
import { foldSameAs, personaOf } from './same-as.mjs';
import { stateConfirmed } from './states.mjs';
import { castSheet, boardPlace } from './media.mjs';
import { frameManifest } from './frame-manifest.mjs';

const LOCATION = 'locations';
const CAST = 'characters';
const PROP = 'props';
const asIds = v => (Array.isArray(v) ? v : typeof v === 'string' && v ? [v] : []).filter(x => typeof x === 'string');
const asStrings = v => (Array.isArray(v) ? v : typeof v === 'string' && v.trim() ? [v] : []).filter(x => typeof x === 'string' && x.trim());
const clean = v => (typeof v === 'string' && v.trim() ? v.trim() : null);
/** One moment's staging as the words a picture prompt carries; each visible person is named with what they wear and whether they are lip-syncing. */
export function stagingLine(m, nameOf = id => id, outfitOf = () => null) {
  if (!m || typeof m !== 'object') return null;
  const seen = (Array.isArray(m.visible_cast) ? m.visible_cast : []).map(v => {
    const outfit = outfitOf(v?.id);
    const bits = [v?.role, v?.screen_position, v?.posture, v?.facing && `facing ${v.facing}`, v?.eyes && `looking ${v.eyes}`, v?.performance, outfit && `wearing ${outfit}`, v?.lip_sync === true ? 'is lip-syncing' : 'is not lip-syncing'];
    return `${nameOf(v?.id)}: ${bits.filter(Boolean).join(', ')}`;
  });
  const gone = (Array.isArray(m.referenced_cast) ? m.referenced_cast : []).map(nameOf);
  return [m.shot, ...seen, gone.length && `Not in the picture: ${gone.join(', ')}`, m.held_pose && `Pose: ${m.held_pose}`, m.background && `Background: ${m.background}`, m.lighting && `Light: ${m.lighting}`]
    .filter(Boolean).join('. ') || null;
}

/** The outfit a sheet shows: the one worn at the most time points (the first of equals). */
export const mainOutfit = list => [...list].sort((a, b) => (b.time_points?.length ?? 0) - (a.time_points?.length ?? 0))[0] ?? null;
/** What a person wears on this board: each outfit worn_by them with the board's time points it covers (a person, then a wardrobe, is the order a picture uses). */
// The outfit timeline (enrichment, fields.cause) is what a person wears; raw clothing mentions from the Time Graph stand in only when there is none.
const timelineFirst = (items, inBoard) => { const timed = items.filter(w => w.fields?.cause !== undefined && (w.time_points || []).some(t => inBoard.has(t))); return timed.length ? timed : items; };
export const outfitsOnBoard = (nodes, ids, inBoard) => timelineFirst(nodes.filter(w => w.kind === 'wardrobe' && asIds(w.fields?.worn_by).some(id => ids.includes(id))), inBoard)
  .map(w => {
    const media_id = currentLinks(w.media || []).find(l => !l.stale && ['reference', 'icon', 'state', 'sheet'].includes(l.role))?.media_id ?? null;
    return { node: w.id, name: w.name ?? null, appearance: w.fields?.appearance ?? w.description ?? null, time_points: (w.time_points || []).filter(t => inBoard.has(t)), ...(media_id ? { media_id } : {}) };
  })
  .filter(o => o.time_points.length)
  // in board order: the outfit worn at the board's earlier time point first (each time point's active outfit is the one listing it)
  .sort((a, b) => [...inBoard].findIndex(t => a.time_points.includes(t)) - [...inBoard].findIndex(t => b.time_points.includes(t)));

// A place's per-scene looks (enrichment, fields.scene_looks): [{time_points, lighting, weather, look}], people stripped, as written.
const sceneLooks = (n, text = v => v) => (Array.isArray(n.fields?.scene_looks) ? n.fields.scene_looks : []).filter(l => l && typeof l === 'object')
  .map(l => ({ time_points: asIds(l.time_points), lighting: text(l.lighting), weather: text(l.weather), look: text(l.look) }));
// Motion (enrichment): the action nodes born_from a character, read from the born_from edges.
const MOTION = 'action';
async function motionOf(store, project_id, nodes, owners) {
  const edges = (await Promise.all(owners.map(id => store.list('sa_edges', { project_id, parent_id: id })))).flat();
  const ids = new Set(edges.map(e => e.child_id));
  return nodes.filter(n => n.kind === MOTION && ids.has(n.id) && n.fields?.intensity !== undefined);
}
const motionLine = a => [clean(a.name), clean(a.fields?.movement), a.fields?.intensity && `${a.fields.intensity} intensity`].filter(Boolean).join(': ');
const escapeRe = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

export function deliveryOfSpeaker(speaker, explicit = null) {
  if (explicit === 'voiceover' || explicit === 'off_screen' || explicit === 'on_camera') return explicit;
  const s = String(speaker ?? '');
  if (/\b(v\.?o\.?|voice\s*over|narrat(?:or|ion)?)\b/i.test(s)) return 'voiceover';
  if (/\b(o\.?s\.?|off[- ]?screen)\b/i.test(s)) return 'off_screen';
  return 'on_camera';
}

/**
 * Drops every sentence or semicolon clause that names a person (a cast or identity name, whole word, any case), so one name in a
 * long list does not cost the whole description. A text with nothing left
 * is null. Actions are never read at all: a location slice takes fields only, and no action node is ever in it.
 */
// The graph's own bookkeeping lands in a node's notes: what a mention may refer to, which parent was kept. Only what was written about the place is its notes.
const BOOKKEEPING = /time_point_\d|Binding Round|^(?:graph_note|unresolved|mention resolved|role: extra)\b/i;
const writtenNotes = v => (typeof v === 'string' ? v.split('\n').filter(l => !BOOKKEEPING.test(l.trim())).join('\n').trim() || null : v);

export function stripPeople(text, names = []) {
  const t = clean(text);
  if (!t) return null;
  const people = names.map(n => clean(n)).filter(n => n && n.length > 1);
  const pattern = people.length ? new RegExp(`\\b(?:${people.map(escapeRe).join('|')})\\b`, 'i') : null;
  return t.split(/(?<=[.!?;])\s+/).filter(sentence => !(pattern && pattern.test(sentence))).join(' ').trim() || null;
}

/**
 * The STYLE REFERENCE of a workspace (core default when workspaceId is null). Its media style node is the workspace's, else
 * the project default. The style image is that node's current style_ref link (this workspace's link first, then the newest).
 * A legacy workspace pointer is read only when the node has no current link. style_line is the project STYLE LINE.
 */
/** An overridden moment no longer shows what the graph staged: it carries its own staging or none. */
export const momentStaging = (t, lineOf) => (t.overridden ? clean(t.staging) ?? null : [lineOf(t), clean(t.staging)].filter(Boolean).join('; ') || null);

export function applyWorkspaceOverrides(ws, rawNodes, rawTps) {
  const ov = ws?.arrangement?.overrides || ws?.overrides;
  if (!ov || typeof ov !== 'object') return { rawNodes, rawTps };
  const nodeOv = ov.nodes && typeof ov.nodes === 'object' ? ov.nodes : {};
  const tpOv = ov.time_points && typeof ov.time_points === 'object' ? ov.time_points : {};
  const nextNodes = Object.keys(nodeOv).length
    ? rawNodes.map(n => {
        const patch = nodeOv[n.id];
        if (!patch || typeof patch !== 'object') return n;
        const { name, description, time_points, fields, ...rest } = patch;
        return {
          ...n,
          ...(name !== undefined ? { name } : {}),
          ...(description !== undefined ? { description } : {}),
          ...(Array.isArray(time_points) ? { time_points } : {}),
          fields: { ...(n.fields || {}), ...(fields && typeof fields === 'object' ? fields : {}), ...rest },
        };
      })
    : rawNodes;
  const nextTps = Object.keys(tpOv).length
    ? rawTps.map(t => {
        const held = tpOv[t.id];
        const patch = typeof held === 'string' ? { action: held } : held;
        if (!patch || typeof patch !== 'object') return t;
        const replaces = patch.action !== undefined || patch.text !== undefined || patch.staging !== undefined;
        return { ...t, ...patch, ...(patch.action !== undefined && patch.text === undefined ? { text: patch.action } : {}), ...(replaces ? { overridden: true } : {}) };
      })
    : rawTps;
  return { rawNodes: nextNodes, rawTps: nextTps };
}

export async function styleReference(store, project_id, workspace_id = null) {
  const ws = workspace_id ? await getWorkspace(store, project_id, workspace_id) : null;
  const project = await getProject(store, project_id);
  const id = ws?.media_style || project.default_media_style || null;
  let row = id ? await store.get('sa_nodes', { project_id, id }) : null;
  if (!row) {
    const styleNodes = (await store.list('sa_nodes', { project_id, kind: 'media_style' })).filter(n => !n.fields?._retired);
    row = styleNodes.find(n => currentLinks(n.media || []).some(l => l.role === 'style_ref' && !l.stale) || clean(n.fields?.style_line)) ?? null;
  }
  const styleNode = row?.kind === 'media_style' ? row : null;
  const current = currentLinks(styleNode?.media || []).filter(l => l.role === 'style_ref' && !l.stale)
    .sort((a, b) => Number(b.workspace_id === ws?.id) - Number(a.workspace_id === ws?.id) || String(b.at || '').localeCompare(String(a.at || '')));
  const link = current[0] || null;
  const legacy = !link && ws?.style_ref ? ws.style_ref : null;
  return {
    media_style: styleNode?.id ?? null,
    style_ref: link?.media_id ?? legacy,
    style_ref_source: link ? 'media_style' : legacy ? 'legacy_workspace' : null,
    style_line: clean(styleNode?.fields?.style_line),
  };
}

/**
 * A location's full slice, people stripped. Sub-locations (any depth) and the props placed at the location's time points
 * (or its sub-locations') are contained. contents = the tags a route reads: interior|exterior, description, appearance,
 * layout notes, fixtures, then one line per sub-location and per prop. A same_as member reads as its group's canonical, the
 * members' notes filling what it leaves empty. Returns null when node is not a location.
 */
export async function locationSlice(store, project_id, nodeId) {
  const [rawNodes, rawTps] = await Promise.all([store.list('sa_nodes', { project_id }, { order: 'id.asc' }), store.list('sa_time_points', { project_id })]);
  const { nodes, timePoints: tps, canonOf } = foldSameAs(rawNodes, rawTps);
  const loc = nodes.find(n => n.id === canonOf(nodeId) && n.kind === LOCATION);
  if (!loc) return null;
  const people = nodes.filter(n => n.kind === CAST).map(n => n.name);
  const text = v => stripPeople(v, people);
  const inside = new Set([loc.id]);
  for (let grew = true; grew;) {
    grew = false;
    for (const n of nodes) if (n.kind === LOCATION && !inside.has(n.id) && inside.has(n.fields?.parent)) { inside.add(n.id); grew = true; }
  }
  const here = tps.filter(t => inside.has(t.location));
  const pointIds = new Set(here.map(t => t.id));
  const pointProps = new Set(here.flatMap(t => asIds(t.props)));
  const place = n => ({
    node: n.id, name: clean(n.name), interior_exterior: n.fields?.interior_exterior ?? null,
    description: text(n.description), appearance: text(n.fields?.appearance), layout_notes: text(writtenNotes(n.fields?.notes)),
    fixtures: asStrings(n.fields?.contents).map(text).filter(Boolean),
    architecture: text(n.fields?.architecture), era: text(n.fields?.era), weather: text(n.fields?.weather),
    scene_looks: sceneLooks(n, text),
  });
  const subs = nodes.filter(n => n.kind === LOCATION && n.id !== loc.id && inside.has(n.id));
  // A scene look is the look of the room it plays in: one whose every time point plays inside a sub-location goes with that room.
  const byId = new Map(nodes.map(n => [n.id, n]));
  const playsAt = new Map(here.map(t => [t.id, t.location]));
  const within = (room, at) => { for (const seen = new Set(); at && !seen.has(at); at = byId.get(at)?.fields?.parent) { if (at === room) return true; seen.add(at); } return false; };
  const roomOfLook = l => subs.find(s => l.time_points.length && l.time_points.every(id => within(s.id, playsAt.get(id))))?.id ?? null;
  const ownLooks = sceneLooks(loc, text).filter(l => !roomOfLook(l));
  const room = s => ({ ...place(s), scene_looks: [...place(s).scene_looks, ...sceneLooks(loc, text).filter(l => roomOfLook(l) === s.id)] });
  const props = nodes.filter(n => n.kind === 'props' && (pointProps.has(n.id) || (n.time_points || []).some(id => pointIds.has(id))))
    .map(p => ({ node: p.id, name: clean(p.name), description: text(p.description), appearance: text(p.fields?.appearance) }));
  // Parent locations & surrounding world environment on the outside perimeter of this location slice
  const parentNodes = [];
  const seenParents = new Set([loc.id]);
  for (let cur = loc; cur?.fields?.parent;) {
    const pid = canonOf(cur.fields.parent);
    if (!pid || seenParents.has(pid)) break;
    seenParents.add(pid);
    const pNode = nodes.find(n => n.id === pid && n.kind === LOCATION);
    if (!pNode) break;
    parentNodes.push(pNode);
    cur = pNode;
  }
  const parentPlaces = parentNodes.map(place);
  const worldSurround = nodes.filter(n => n.kind === 'setting' || n.kind === 'world')
    .map(w => ({ node: w.id, name: clean(w.name), description: text(w.description) }))
    .filter(w => w.description);
  const parentTags = [
    ...parentPlaces.map(p => {
      const details = [p.interior_exterior, p.description, p.appearance, p.layout_notes, ...(p.fixtures || [])].filter(Boolean).join('; ');
      return `Surrounding parent environment (${p.name ?? p.node})${details ? `: ${details}` : ''}`;
    }),
    ...worldSurround.map(w => `Surrounding world environment (${w.name ?? w.node}): ${w.description}`),
  ];
  const parent_slice = parentPlaces.length || worldSurround.length
    ? { parents: parentPlaces, surrounding: worldSurround }
    : null;
  const slice = { ...place(loc), scene_looks: ownLooks, sub_locations: subs.map(room), props, ...(parent_slice ? { parent_slice } : {}) };
  const tags = [
    slice.interior_exterior, slice.description, slice.appearance, slice.layout_notes, ...slice.fixtures,
    slice.architecture && `Architecture: ${slice.architecture}`, slice.era && `Era: ${slice.era}`, slice.weather && `Weather: ${slice.weather}`,
    ...sceneLooks(loc, text).map(l => `Scene look: ${[l.look, l.lighting && `lit ${l.lighting}`, l.weather].filter(Boolean).join(', ')}`),
    ...slice.sub_locations.map(s => `Sub-location: ${s.name ?? s.node}${s.description ? ` (${s.description})` : ''}`),
    ...slice.sub_locations.flatMap(s => s.fixtures),
    ...props.map(p => `Object: ${p.name ?? p.node}${p.appearance ? ` (${p.appearance})` : ''}`),
    ...parentTags,
  ].map(t => (typeof t === 'string' ? t.trim() : t)).filter(Boolean);
  // LIGHTING for the eye-level routes: the place's lighting field, else the sentence of its own words (description, appearance, contents) that says how it is lit,
  // else the time of day from its time points (12-master-plan-board-verbatim: lighting from time point).
  const said = [loc.fields?.lighting, ...[text(loc.description), text(loc.fields?.appearance), ...asStrings(loc.fields?.contents).map(text)].flatMap(v => String(v ?? '').split(/(?<=[.;])\s+/))].map(t => (typeof t === 'string' ? t.trim() : '')).filter(Boolean);
  // Whole words only ("lit" is not "little"); a sentence that says light outright wins over one that only names a lamp, the latest first.
  const strong = /\b(?:light|lights|lighting|lit|sunlight|sunlit|moonlight|moonlit|candlelight|glow|glows|glowing|daylight)\b/i;
  const weak = /\b(?:lamps?|lanterns?|sun|moon|candles?|dusk|dawn|shadows?|morning|afternoon|evening|night|twilight|sunset|sunrise|noon)\b/i;
  const latest = re => [...said].reverse().find(t => re.test(t));
  const tod = here.map(t => clean(t.time_of_day)).find(Boolean) ?? null;
  const hasLocMedia = Array.isArray(loc.media) && loc.media.some(m => !m.superseded && !m.superseded_by && ['reference', 'icon', 'sheet'].includes(m.role));
  const lighting = clean(loc.fields?.lighting) ?? latest(strong) ?? latest(weak) ?? (tod ? `${tod} lighting` : (hasLocMedia || slice.description || slice.appearance || slice.name ? 'natural ambient lighting' : null));
  return { node: loc.id, contents: [...new Set(tags)], slice: { ...slice, lighting }, lighting };
}

// An age said in words, as written: "mid-twenties", "late teens", "in her forties", "elderly". Null when none is said.
const AGE_WORDS = /\b(?:(?:early|mid|late)[- ]?)?(?:teens|twenties|thirties|forties|fifties|sixties|seventies|eighties|nineties)\b|\b(?:elderly|middle[- ]aged|young adult|adult|teenage|teenager|teen|adolescent|preteen|child|infant|toddler|senior)\b/i;
// The clothing phrase a text names ("black driver's coat"), as the Studio's fill-media-fields reads it (studio/chat-tools/fill-fields.mjs clothingIn).
const CLOTHING = 'clothes|clothing|outfit|attire|garments|coat|jacket|dress|shirt|t-shirt|tee|blouse|sweater|jumper|cardigan|hoodie|vest|trousers|pants|jeans|skirt|shorts|suit|uniform|overalls|apron|tunic|robe|gown|cloak|parka|raincoat|scarf|hat|gloves|boots|shoes|sneakers|heels';
const CLOTH_PHRASE_RE = new RegExp(`((?:[A-Za-z'’-]+ ){0,3})(${CLOTHING})s?\\b`, 'i');
const LEAD_STOP = new Set(['a', 'an', 'the', 'her', 'his', 'their', 'its', 'wearing', 'wears', 'wore', 'in', 'and', 'with', 'of']);
const clothingIn = text => {
  const m = CLOTH_PHRASE_RE.exec(typeof text === 'string' ? text : '');
  if (!m) return null;
  const before = m[1].trim().split(/\s+/).filter(Boolean);
  while (before.length && LEAD_STOP.has(before[0].toLowerCase())) before.shift();
  return [...before, m[2]].join(' ');
};
const agePhrase = text => (typeof text === 'string' ? AGE_WORDS.exec(text)?.[0] ?? null : null);

/**
 * A cast identity's fields. Age: the age field, else the age stated in the appearance (an age variant falls back to its base's
 * appearance): a number when one is stated, else the age as worded ("mid-twenties"). When an identity image (reference/icon/sheet
 * or picture field) is present on the node or its base, unset appearance/age/wardrobe fall back to the image identity.
 */
/** How many people one cast entry is, when it is more than one (fields.people, written by casting); null for one person. */
export const groupSize = n => { const v = Math.floor(Number(n?.fields?.people)); return Number.isFinite(v) && v > 1 ? v : null; };

export async function identityFields(store, project_id, nodeId) {
  const { nodes, canonOf } = foldSameAs(await store.list('sa_nodes', { project_id }, { order: 'id.asc' }));
  const n = nodes.find(x => x.id === canonOf(nodeId) && x.kind === CAST);
  if (!n) return null;
  const base = n.fields?.identity_of ? nodes.find(x => x.id === n.fields.identity_of) : null;
  const hasImage = Boolean(
    clean(n.fields?.picture) || clean(base?.fields?.picture) ||
    [n, base].filter(Boolean).some(c => Array.isArray(c.media) && c.media.some(m => !m.superseded_by && ['reference', 'icon', 'sheet'].includes(m.role)))
  );
  const rawAppearance = clean(n.fields?.appearance) ?? clean(base?.fields?.appearance) ?? clean(n.fields?.picture) ?? clean(base?.fields?.picture);
  // Enrichment writes a look as species, skin, hair_color and eyes, never as appearance text: with no appearance, the look is composed
  // from them (the identity's own, else its base's), the way the Studio reads them (studio/story-look.mjs castLine).
  const look = key => clean(n.fields?.[key]) ?? clean(base?.fields?.[key]);
  const composedLook = [look('species'), look('skin') && `skin ${look('skin')}`, look('hair_color') && `hair ${look('hair_color')}`, look('eyes') && `eyes ${look('eyes')}`].filter(Boolean).join(', ') || null;
  const description = clean(n.description) ?? clean(base?.description);
  const appearance = rawAppearance ?? composedLook ?? (hasImage ? (description ?? 'as shown in the reference portrait') : null);
  // Age: a number when one is stated (numeric field, or digits in a text), else the age as worded in the field ("adult", "child", "mid-twenties"), else one read from the appearance or description.
  const ageField = n.fields?.age;
  const ageText = typeof ageField === 'string' ? ageField : null;
  const ageNumber = ageField != null && ageField !== '' && Number.isFinite(Number(ageField)) ? Number(ageField) : null;
  const statedAge = ageNumber ?? splitLook(ageText)?.age ?? agePhrase(ageText) ?? clean(ageText)
    ?? splitLook(rawAppearance)?.age ?? agePhrase(rawAppearance) ?? splitLook(n.description)?.age ?? agePhrase(n.description);
  const age = statedAge ?? (hasImage ? 'as shown in the reference portrait' : null);
  const owners = new Set([n.id, base?.id, ...(n.same_as_members || []), ...(base?.same_as_members || [])].filter(Boolean));
  // Wardrobe, wherever enrichment puts it: wardrobe nodes worn_by the identity or born_from it (child edges), then wardrobe_* fields on the node,
  // then the wardrobe field, then the clothing the appearance or description names.
  const childIds = new Set((await Promise.all([...owners].map(id => store.list('sa_edges', { project_id, parent_id: id })))).flat().map(e => e.child_id));
  const wardrobeLine = w => [clean(w.name), clean(w.fields?.appearance) ?? clean(w.description)].filter(Boolean).join(': ');
  const wornNodes = wardrobeLine(mainOutfit(nodes.filter(w => w.kind === 'wardrobe' && (asIds(w.fields?.worn_by).some(id => owners.has(id)) || childIds.has(w.id)))) ?? {}) || null;
  const wardrobeFields = [n, base].filter(Boolean).flatMap(c => Object.entries(c.fields ?? {}).filter(([k]) => /^wardrobe_/.test(k))
    .map(([k, v]) => { const t = clean(typeof v === 'string' ? v : null); return t ? `${k.slice('wardrobe_'.length).replace(/_/g, ' ')}: ${t}` : null; }).filter(Boolean)).join('; ') || null;
  const wardrobe = wornNodes ?? clean(n.fields?.wardrobe) ?? clean(base?.fields?.wardrobe) ?? wardrobeFields
    ?? clothingIn(rawAppearance) ?? clothingIn(description) ?? rawAppearance ?? (hasImage ? 'as shown in the reference portrait' : null);
  const notable_mark = asStrings(n.fields?.marks).map(clean).filter(Boolean).join('; ') || null;
  const motion = (await motionOf(store, project_id, nodes, [...owners])).map(motionLine).filter(Boolean).join('; ') || null;
  const people = groupSize(n) ?? groupSize(base);
  return { node: n.id, character_name: clean(n.name), appearance, age, wardrobe, notable_mark, ...(people ? { people } : {}),
    ...Object.fromEntries(['species', 'skin', 'hair_color', 'eyes'].map(k => [k, look(k)]).filter(([, v]) => v)), ...(motion ? { motion } : {}) };
}

/**
 * A prop's slice for its prop prompt (propSliceFill reads these four names): name, description, material, details.
 * description = the node's description (else its description/look/summary field), details = its stated appearance (else details field), material = fields.material (no form asks for it yet,
 * so it is null until one does). People are stripped from every text. Returns null when node is not a prop.
 */
export async function propSlice(store, project_id, nodeId) {
  const { nodes, canonOf } = foldSameAs(await store.list('sa_nodes', { project_id }, { order: 'id.asc' }));
  const p = nodes.find(n => n.id === canonOf(nodeId) && n.kind === PROP);
  if (!p) return null;
  const text = v => stripPeople(v, nodes.filter(n => n.kind === CAST).map(n => n.name));
  // The look a prop prompt needs, as the Studio reads it: description = the node description, else its description / look / summary field; details = its
  // appearance, else its details field; with neither, the appearance fills description and the notes text is the last resort.
  const f = p.fields ?? {};
  const first = (...vs) => vs.map(text).find(Boolean) ?? null;
  const details = first(f.appearance, f.details);
  const description = first(p.description, f.description, f.look, f.summary) ?? (details ? null : first(writtenNotes(f.notes)));
  return { name: clean(p.name), description, material: text(f.material), details };
}

/**
 * A wardrobe node's slice and the wearer's identity fields with wardrobe set to this outfit's appearance.
 */
export async function wardrobeSlice(store, project_id, nodeId) {
  const { nodes, canonOf } = foldSameAs(await store.list('sa_nodes', { project_id }, { order: 'id.asc' }));
  const w = nodes.find(n => n.id === canonOf(nodeId) && n.kind === 'wardrobe');
  if (!w) return null;
  const wearerId = asIds(w.fields?.worn_by).find(id => nodes.some(n => n.id === canonOf(id) && n.kind === CAST)) ?? null;
  const who = wearerId ? await identityFields(store, project_id, wearerId) : null;
  const outfitLook = [clean(w.name), clean(w.fields?.appearance) ?? clean(w.description)].filter(Boolean).join(': ') || clean(w.name);
  return {
    wardrobe_slice: {
      node: w.id,
      name: clean(w.name),
      appearance: clean(w.fields?.appearance) ?? clean(w.description),
      worn_by: who?.node ?? wearerId,
      time_points: Array.isArray(w.time_points) ? w.time_points : [],
    },
    identity: who ? { ...who, wardrobe: outfitLook ?? who.wardrobe } : { node: w.id, character_name: clean(w.name), wardrobe: outfitLook },
  };
}

/**
 * A state node's confirmation, read from its fields the way states.mjs stateStatus does: confirmed and dropped are the two
 * flags the person sets in the conversation (never a form field). Returns null when node is not a state.
 */
export async function stateFields(store, project_id, nodeId) {
  const s = await store.get('sa_nodes', { project_id, id: nodeId });
  if (!s || s.kind !== STATE_KIND) return null;
  return { node: s.id, of_node: s.fields?.of_node ?? null, confirmed: s.fields?.confirmed === true, dropped: s.fields?.dropped === true };
}

/**
 * POST /internal/graph_fields: what Morpheus Wire needs for a route. Always the style reference and STYLE LINE; with a node,
 * its contents (a location's tags) and its full location slice, a cast identity's fields, a prop's slice, a wardrobe's slice, or a state's
 * confirmation. A node that is none of these is NO_SUCH_NODE, so a wrong id is never answered with an empty slice.
 */
export async function graphFields(store, { project_id, workspace_id = null, node = null }) {
  const project = await getProject(store, project_id);
  const out = { project_id, workspace_id, story_confirmed: storyConfirmed(project), ...(await styleReference(store, project_id, workspace_id)) };
  if (!node) return out;
  const loc = await locationSlice(store, project_id, node);
  const who = loc ? null : await identityFields(store, project_id, node);
  const prop = loc || who ? null : await propSlice(store, project_id, node);
  const ward = loc || who || prop ? null : await wardrobeSlice(store, project_id, node);
  const state = loc || who || prop || ward ? null : await stateFields(store, project_id, node);
  if (!loc && !who && !prop && !ward && !state) throw new Error('NO_SUCH_NODE');
  if (loc) Object.assign(out, { contents: loc.contents, location: loc.slice, ...(loc.lighting ? { lighting: loc.lighting } : {}) });
  if (who) out.identity = who;
  if (prop) {
    out.prop_slice = prop;
    // The prop's grid: the confirmed states, in the order required_media lists them.
    const { nodes, canonOf } = foldSameAs(await store.list('sa_nodes', { project_id }, { order: 'id.asc' }));
    const confirmed = nodes.filter(s => s.kind === STATE_KIND && stateConfirmed(s) && s.fields?.of_node === canonOf(node));
    out.states = confirmed.map(s => clean(s.fields?.differences) || clean(s.name));
    out.state_nodes = confirmed.map(s => s.id);
  }
  if (ward) Object.assign(out, { wardrobe_slice: ward.wardrobe_slice, identity: ward.identity });
  if (state) out.state = state;
  return out;
}

const normSpeaker = s => String(s ?? '')
  .replace(/\([^)]*\)/g, '')
  .replace(/\b(v\.?o\.?|o\.?s\.?|voice\s*over|off[- ]?screen)\b/gi, '')
  .trim()
  .toLowerCase();

/**
 * POST /internal/board_inputs: what Morpheus Wire builds one storyboard from (EJ 2026-10-26), read for the board that holds
 * `time_point` in the workspace's running order (the same split as required_media). Each time point in cell order: its verbatim
 * source text (the cell guide), location, time of day, cast, props, action and dialogue. The board's location is the top-level
 * place; places inside it are its sub-locations, with how often each appears in the workspace. Cast and props are only those in
 * these time points: cast billed by how often they appear in the workspace, props with their connection count. A same_as group
 * reads as its canonical node (same-as.mjs), so one place is one sub-location and its notes reach every cell. Read only.
 */
export async function boardInputs(store, { project_id, workspace_id, time_point }) {
  const { boardsOf, topLocation } = await import('./media.mjs');
  const { parseScriptStructure, inferDeliveryFromProseContext } = await import('./script-structure.mjs');
  const ws = await getWorkspace(store, project_id, workspace_id);
  const [baseNodes, baseTps, edges, sources] = await Promise.all([
    store.list('sa_nodes', { project_id }, { order: 'id.asc' }),
    store.list('sa_time_points', { project_id }),
    store.list('sa_edges', { project_id }),
    store.list('sa_sources', { project_id }).catch(() => []),
  ]);
  const { rawNodes, rawTps } = applyWorkspaceOverrides(ws, baseNodes, baseTps);
  const { nodes, timePoints: tps, canonOf } = foldSameAs(rawNodes, rawTps, edges);
  const byId = new Map(nodes.map(n => [n.id, n]));
  const orderedTps = [...tps].sort((a, b) => ((a.order ?? 0) - (b.order ?? 0)) || String(a.id).localeCompare(String(b.id)));
  const scriptStructure = parseScriptStructure({ sources, timePoints: orderedTps });
  const scriptBlocksByTp = new Map();
  for (const b of scriptStructure.dialogue_blocks || []) {
    if (!b?.start_time_point) continue;
    if (!scriptBlocksByTp.has(b.start_time_point)) scriptBlocksByTp.set(b.start_time_point, []);
    scriptBlocksByTp.get(b.start_time_point).push(b);
  }
  const activeDialogueNodes = rawNodes.filter(n => n?.kind === 'dialogue' && !n.fields?._retired);
  const activeActionNodes = rawNodes.filter(n => n?.kind === 'action' && !n.fields?._retired);
  const semanticActor = (node, relation, tpId) => {
    const rels = Array.isArray(node?.fields?._semantic_relations) ? node.fields._semantic_relations : [];
    const applicable = rels.filter(r => r?.relation === relation
      && (!Array.isArray(r.time_points) || r.time_points.length === 0 || r.time_points.includes(tpId)));
    if (!applicable.length) return { state: 'absent' };
    const actorIds = new Set();
    for (const r of applicable) {
      if (typeof r.target !== 'string' || !r.target) return { state: 'unresolved' };
      const id = canonOf(r.target);
      if (byId.get(id)?.kind !== CAST) return { state: 'unresolved' };
      actorIds.add(id);
    }
    if (actorIds.size !== 1) return { state: 'unresolved' };
    const id = [...actorIds][0];
    const name = clean(byId.get(id)?.name);
    return name ? { state: 'resolved', id, name } : { state: 'unresolved' };
  };
  const semanticDialogueSpeaker = (matches, tpId, explicitSpeaker = null) => {
    const explicit = clean(explicitSpeaker) ?? (matches.length === 1 ? clean(matches[0].fields?.speaker) : null);
    // WP1: the speaker cue goes to the model exactly as stored (no name swap, not even through same_as); the node link is in the graph
    if (explicit) return explicit;
    if (matches.length !== 1) return undefined;
    const actor = semanticActor(matches[0], 'spoken_by', tpId);
    return actor.state === 'resolved' ? actor.name : undefined;
  };
  const tpById = new Map(orderedTps.map(t => [t.id, t]));
  const idxById = new Map(orderedTps.map((t, i) => [t.id, i]));
  const board = boardsOf(ws.time_points, orderedTps, nodes.filter(n => n.kind === LOCATION), ws.arrangement, nodes).find(b => b.includes(time_point));
  if (!board) throw new Error('NO_SUCH_TIME_POINT');
  const inBoard = new Set(board);
  const wsTps = ws.time_points.map(id => tpById.get(id)).filter(Boolean);
  const count = (id, field) => wsTps.filter(t => (field === 'location' ? t.location === id : asIds(t[field]).includes(id))).length;
  const rows = board.map(id => tpById.get(id)).filter(Boolean);
  let place = rows.map(t => boardPlace(t.location || null, byId)).find(Boolean) ?? null;
  // No stored location on any of these time points: the place the story map resolves for them, so the board keeps its location sheet.
  if (!place) {
    const { compileStoryMap } = await import('./story-map.mjs');
    const map = await compileStoryMap(store, project_id).catch(() => null);
    const inMap = new Map((map?.time_points || []).map(r => [r.id, r.place]));
    place = rows.map(t => boardPlace(inMap.get(t.id) || null, byId)).find(Boolean) ?? null;
  }
  const rawLines = (d, tpId) => {
    const tpRow = tpById.get(tpId);
    const tpNodes = activeDialogueNodes.filter(n => (n.time_points || []).includes(tpId));
    const sBlocks = scriptBlocksByTp.get(tpId) || [];
    const proseDel = inferDeliveryFromProseContext(`${tpRow?.text ?? ''} ${tpRow?.action ?? ''}`);
    return (Array.isArray(d) ? d : []).map(x => {
      if (typeof x === 'string') {
        const line = x.trim();
        const matchingNodes = tpNodes.filter(n => (n.fields?.line ?? n.name)?.trim() === line);
        const matchNode = matchingNodes.length === 1 ? matchingNodes[0] : null;
        const speaker = semanticDialogueSpeaker(matchingNodes, tpId);
        const matchBlock = sBlocks.find(b => b.line === line || b.line.includes(line) || line.includes(b.line));
        const nodeDel = matchNode?.fields?.delivery ?? (matchBlock?.delivery !== 'on_camera' ? matchBlock?.delivery : (proseDel !== 'on_camera' ? proseDel : null));
        const entry = { ...(speaker ? { speaker } : {}), line: matchNode?.fields?._user_edited ? (matchNode.fields?.line ?? matchNode.name) : line };
        if (nodeDel && nodeDel !== 'on_camera') {
          entry.delivery = nodeDel;
        } else {
          Object.defineProperty(entry, 'delivery', { value: 'on_camera', enumerable: false, configurable: true, writable: true });
        }
        return entry;
      }
      const rawSpk = x?.speaker ? String(x.speaker) : undefined;
      const lineText = String(x?.line ?? x?.text ?? '').trim();
      const matchingNodes = tpNodes.filter(n => (n.fields?.line ?? n.name)?.trim() === lineText);
      const matchNode = matchingNodes.length === 1 ? matchingNodes[0] : null;
      const spk = semanticDialogueSpeaker(matchingNodes, tpId, rawSpk);
      const matchBlock = sBlocks.find(b => b.line === lineText || b.line.includes(lineText) || lineText.includes(b.line));
      const delivery = deliveryOfSpeaker(rawSpk, x?.delivery ?? matchNode?.fields?.delivery ?? (matchBlock?.delivery !== 'on_camera' ? matchBlock?.delivery : (proseDel !== 'on_camera' ? proseDel : null)));
      const entry = {
        ...(spk ? { speaker: spk } : {}),
        line: matchNode?.fields?._user_edited ? (matchNode.fields?.line ?? matchNode.name) : lineText,
        ...(delivery !== 'on_camera' || x?.delivery || matchNode?.fields?.delivery ? { delivery } : {}),
      };
      if (delivery === 'on_camera' && !x?.delivery && !matchNode?.fields?.delivery) {
        Object.defineProperty(entry, 'delivery', { value: 'on_camera', enumerable: false, configurable: true, writable: true });
      }
      return entry;
    }).filter(x => x.line);
  };

  const linesByTp = new Map(orderedTps.map(t => [t.id, rawLines(t.dialogue, t.id)]));
  // Join split dialogue across adjacent story time points in the same top-level location when a speaker's quote continues.
  for (let i = 0; i < orderedTps.length - 1; i++) {
    const tA = orderedTps[i], tB = orderedTps[i + 1];
    const placeA = topLocation(tA.location || null, byId), placeB = topLocation(tB.location || null, byId);
    if (placeA && placeB && placeA !== placeB) continue;
    const listA = linesByTp.get(tA.id) ?? [], listB = linesByTp.get(tB.id) ?? [];
    const lastA = listA.at(-1), firstB = listB[0];
    if (!lastA || !firstB) continue;
    const spkA = normSpeaker(lastA.speaker), spkB = normSpeaker(firstB.speaker);
    if (!spkA || spkA !== spkB) continue;
    const openEnd = !/[.!?…"”']$/.test(lastA.line.trim());
    const contStart = /^[a-z,;—\-…]/.test(firstB.line.trim());
    const crossBoundary = inBoard.has(tA.id) !== inBoard.has(tB.id) && (lastA.line.trim().split(/\s+/).length <= 5 || firstB.line.trim().split(/\s+/).length <= 5);
    if (openEnd || contStart || crossBoundary) {
      const baseA = lastA.full_line ?? lastA.line;
      const joined = `${baseA.replace(/\s+$/, '')} ${firstB.line.replace(/^\s+/, '')}`.trim();
      lastA.full_line = joined;
      firstB.full_line = joined;
      if (inBoard.has(tB.id) && !inBoard.has(tA.id)) lastA.merged_into = tB.id;
      if (inBoard.has(tA.id) && !inBoard.has(tB.id)) firstB.merged_into = tA.id;
    }
  }

  // Resolve pronoun-leading actions across adjacent story time points in the same top-level location so no cell drops its subject.
  const PRONOUN_LEAD_RE = /^(He|She|They|His|Her|Their)\b/;
  const resolvedActionByTp = new Map();
  const workspaceOverrides = ws?.arrangement?.overrides || ws?.overrides;
  const hasActionTextOverride = tpId => {
    const patch = workspaceOverrides?.time_points?.[tpId];
    return typeof patch === 'string' || Boolean(patch && typeof patch === 'object'
      && (Object.hasOwn(patch, 'action') || Object.hasOwn(patch, 'text')));
  };
  let lastSceneSubject = null;
  let lastScenePlace = null;
  for (const t of orderedTps) {
    const tpPlace = topLocation(t.location || null, byId) ?? t.location ?? null;
    if (tpPlace !== lastScenePlace) {
      lastSceneSubject = null;
      lastScenePlace = tpPlace;
    }
    const rawAct = clean(t.action);
    const castIds = asIds(t.cast).filter(id => byId.get(id)?.kind === CAST);
    const firstCastName = castIds.map(id => clean(byId.get(id)?.name)).find(Boolean) ?? null;
    let resolved = rawAct;
    const actionMatches = rawAct
      ? activeActionNodes.filter(n => (n.time_points || []).includes(t.id)
          && clean(n.fields?.action ?? n.name) === rawAct)
      : [];
    if (rawAct && !hasActionTextOverride(t.id)) {
      if (actionMatches.length === 1) {
        const actor = semanticActor(actionMatches[0], 'done_by', t.id);
        if (actor.state === 'resolved') {
          if (PRONOUN_LEAD_RE.test(rawAct) && !rawAct.toLowerCase().includes(actor.name.toLowerCase())) {
            resolved = rawAct.replace(/^(He|She|They)\b/, actor.name).replace(/^(His|Her|Their)\b/, `${actor.name}'s`);
          }
        } else if (actor.state === 'absent') {
          const subj = lastSceneSubject ?? firstCastName;
          if (PRONOUN_LEAD_RE.test(rawAct) && subj && !rawAct.toLowerCase().includes(subj.toLowerCase())) {
            resolved = rawAct.replace(/^(He|She|They)\b/, subj).replace(/^(His|Her|Their)\b/, `${subj}'s`);
          }
        }
      } else if (actionMatches.length === 0) {
        const subj = lastSceneSubject ?? firstCastName;
        if (PRONOUN_LEAD_RE.test(rawAct) && subj && !rawAct.toLowerCase().includes(subj.toLowerCase())) {
          resolved = rawAct.replace(/^(He|She|They)\b/, subj).replace(/^(His|Her|Their)\b/, `${subj}'s`);
        }
      }
    }
    if (firstCastName) lastSceneSubject = firstCastName;
    resolvedActionByTp.set(t.id, resolved);
  }

  const stagingAt = new Map(nodes.filter(n => n.fields?.staging).flatMap(n => Object.entries(n.fields.staging)));
  const lineAt = t => momentStaging(t, t => stagingLine(stagingAt.get(t.id), id => clean(byId.get(id)?.name) ?? id,
    id => outfitsOnBoard(nodes, [id, ...(byId.get(id)?.same_as_members || [])], new Set([t.id]))[0]?.appearance ?? null));
  const time_points = rows.map(t => ({
    time_point: t.id, source: clean(t.text) ?? '', location: t.location ?? null, ...(lineAt(t) ? { staging: lineAt(t) } : {}), ...(clean(t.lane) ? { lane: clean(t.lane) } : {}),
    ...(t.location && t.location !== place ? { parent_location: place, sublocation_name: clean(byId.get(t.location)?.name) ?? t.location } : {}),
    time_of_day: clean(t.time_of_day), cast: asIds(t.cast).filter(id => byId.get(id)?.kind === CAST), props: asIds(t.props).filter(id => byId.get(id)?.kind === PROP),
    action: resolvedActionByTp.get(t.id) ?? clean(t.action), dialogue: linesByTp.get(t.id) ?? [],
    // WP2: the structured visibility contract for this frame (the staging line above is derived text, kept for older readers)
    frame_manifest: frameManifest(t, { nodes, byId, canonOf, staging: stagingAt }),
  }));

  const firstIdx = idxById.get(board[0]) ?? -1;
  const lastIdx = idxById.get(board.at(-1)) ?? -1;
  const sameScene = t => {
    const tpPlace = topLocation(t.location || null, byId);
    return !place || !tpPlace || tpPlace === place;
  };
  const toContextTp = (t, extra = {}) => ({
    time_point: t.id,
    ...extra,
    source: clean(t.text) ?? '',
    action: resolvedActionByTp.get(t.id) ?? clean(t.action),
    dialogue: linesByTp.get(t.id) ?? [],
    cast: asIds(t.cast).filter(id => byId.get(id)?.kind === CAST),
    context_only: true,
  });

  const context_before = [];
  for (let i = firstIdx - 1; i >= 0 && context_before.length < 3; i--) {
    const t = orderedTps[i];
    if (!sameScene(t)) break;
    if (inBoard.has(t.id)) continue;
    context_before.unshift(toContextTp(t));
  }

  const skipped = [];
  let prevBoardTp = board[0];
  for (let i = firstIdx + 1; i < lastIdx; i++) {
    const t = orderedTps[i];
    if (inBoard.has(t.id)) { prevBoardTp = t.id; continue; }
    if (!sameScene(t)) continue;
    skipped.push(toContextTp(t, { after_time_point: prevBoardTp }));
  }

  const context_after = [];
  for (let i = lastIdx + 1; i < orderedTps.length && context_after.length < 3; i++) {
    const t = orderedTps[i];
    if (!sameScene(t)) break;
    if (inBoard.has(t.id)) continue;
    context_after.push(toContextTp(t));
  }

  const wsFirst = ws.time_points.indexOf(board[0]);
  const wsLast = ws.time_points.lastIndexOf(board.at(-1));
  const cutSummary = t => ({
    time_point: t.id,
    location: topLocation(t.location || null, byId) ?? t.location ?? null,
    source: clean(t.text) ?? '',
    action: resolvedActionByTp.get(t.id) ?? clean(t.action),
  });
  const prevWs = wsFirst > 0 ? tpById.get(ws.time_points[wsFirst - 1]) : null;
  const cut_from = prevWs && (idxById.get(prevWs.id) !== firstIdx - 1 || !sameScene(prevWs)) ? cutSummary(prevWs) : null;
  const nextWs = wsLast >= 0 && wsLast < ws.time_points.length - 1 ? tpById.get(ws.time_points[wsLast + 1]) : null;
  const cut_to = nextWs && (idxById.get(nextWs.id) !== lastIdx + 1 || !sameScene(nextWs)) ? cutSummary(nextWs) : null;

  const seenCast = [...new Set(time_points.flatMap(t => t.cast))];
  const billed = [...seenCast].sort((a, b) => count(b, 'cast') - count(a, 'cast') || seenCast.indexOf(a) - seenCast.indexOf(b));
  // States at time T (MEDIA_LOCKED §3): each entity's confirmed, not-dropped states pinned to a time point of this board, with those
  // time points; a cast member's include the states of the wardrobe it wears. Morpheus Wire resolves each frame to the state covering it.
  const statesOf = owners => nodes.filter(s => s.kind === STATE_KIND && stateConfirmed(s) && owners.includes(s.fields?.of_node))
    .map(s => ({ node: s.id, time_points: (s.time_points || []).filter(t => inBoard.has(t)), differences: s.fields?.differences ?? null })).filter(s => s.time_points.length);
  const worn = id => nodes.filter(w => w.kind === 'wardrobe' && asIds(w.fields?.worn_by).includes(id)).map(w => w.id);
  const motionIds = new Map();
  for (const e of edges) { if (!motionIds.has(e.parent_id)) motionIds.set(e.parent_id, new Set()); motionIds.get(e.parent_id).add(e.child_id); }
  const motionFor = id => {
    const ids = [id, ...(byId.get(id)?.same_as_members || [])];
    return nodes.filter(a => a.kind === MOTION && a.fields?.intensity !== undefined && ids.some(oid => motionIds.get(oid)?.has(a.id)))
      .map(a => ({ node: a.id, name: clean(a.name), intensity: a.fields.intensity ?? null, movement: clean(a.fields?.movement), time_points: (a.time_points || []).filter(t => inBoard.has(t)),
        per_time_point: (Array.isArray(a.fields?.per_time_point) ? a.fields.per_time_point : []).filter(p => p && inBoard.has(p.time_point)) }))
      .filter(m => m.time_points.length || m.per_time_point.length);
  };
  const withMotion = (e, id) => { const m = motionFor(id); return m.length ? { ...e, motion: m } : e; };
  const withStates = (e, owners) => { const st = statesOf(owners); return st.length ? { ...e, states: st } : e; };
  const aliasField = id => (byId.get(id)?.same_as_members?.length ? { same_as_members: byId.get(id).same_as_members } : {});
  // Each cast member carries its sheet field (castSheet: a media id, "skip", or null): the storyboard's one gate.
  const withOutfits = (e, id) => { const o = outfitsOnBoard(nodes, [id, ...(byId.get(id)?.same_as_members || [])], inBoard); return o.length ? { ...e, outfits: o } : e; };
  // WP1 persona: the on-screen identity keeps its own name in every text; the entry carries who plays it (performer). A board at or
  // across the reveal (revealed_at) carries both references, the persona's and the performer's.
  const boardIdx = board.map(id => idxById.get(id) ?? -1);
  const personaField = id => {
    const p = personaOf(byId.get(id), canonOf);
    if (!p || byId.get(p.performer)?.kind !== CAST) return {};
    const at = p.revealed_at ? idxById.get(p.revealed_at) : undefined;
    const reveal = at !== undefined && at >= Math.min(...boardIdx) && at <= Math.max(...boardIdx);
    return { performer: p.performer, performer_name: clean(byId.get(p.performer)?.name) ?? p.performer, ...(p.physical ? { physical: p.physical } : {}), revealed_at: p.revealed_at ?? null,
      ...(reveal ? { reveal: true, references: [id, p.performer], performer_sheet: castSheet(byId.get(p.performer)) } : {}) };
  };
  const cast = billed.map((id, i) => withOutfits(withStates(withMotion({ node: id, name: clean(byId.get(id)?.name) ?? id, billing: i + 1, sheet: castSheet(byId.get(id)), ...(groupSize(byId.get(id)) ? { people: groupSize(byId.get(id)) } : {}), ...aliasField(id), ...personaField(id) }, id), [id, ...worn(id)]), id));
  const props = [...new Set(time_points.flatMap(t => t.props))].map(id => withStates({ node: id, name: clean(byId.get(id)?.name) ?? id, connections: count(id, 'props'), ...aliasField(id) }, [id]));
  const subs = place ? nodes.filter(n => n.kind === LOCATION && n.id !== place && topLocation(n.id, byId) === place).map(n => ({ node: n.id, connections: count(n.id, 'location') })) : [];
  const placeLook = n => ({ ...(clean(n.fields?.lighting) ? { lighting: clean(n.fields.lighting) } : {}), ...(clean(n.fields?.weather) ? { weather: clean(n.fields.weather) } : {}),
    ...(clean(n.fields?.architecture) ? { architecture: clean(n.fields.architecture) } : {}), ...(clean(n.fields?.era) ? { era: clean(n.fields.era) } : {}),
    ...(sceneLooks(n).filter(l => l.time_points.some(t => inBoard.has(t))).length ? { scene_looks: sceneLooks(n).filter(l => l.time_points.some(t => inBoard.has(t))) } : {}) });
  const location = place ? withStates({ node: place, name: clean(byId.get(place)?.name) ?? place, ...aliasField(place), ...placeLook(byId.get(place) ?? {}), sublocations: subs }, [place]) : null;
  const style = await styleReference(store, project_id, workspace_id);
  const scene_time_points_count = orderedTps.filter(t => sameScene(t)).length;
  const pick = Array.isArray(ws.arrangement?.picks)
    ? ws.arrangement.picks.find(p => Array.isArray(p?.time_points) && p.time_points.some(id => inBoard.has(id))) ?? null
    : null;
  const non_adjacent_cells = [];
  for (let i = 0; i < board.length - 1; i++) {
    const aIdx = idxById.get(board[i]) ?? -1;
    const bIdx = idxById.get(board[i + 1]) ?? -1;
    if (aIdx >= 0 && bIdx >= 0 && Math.abs(bIdx - aIdx) > 1) {
      non_adjacent_cells.push({ from: board[i], to: board[i + 1], gap: Math.abs(bIdx - aIdx) - 1 });
    }
  }
  // workspace_offset: the board's first time point's index in the running order (x 5 s = where it sits on the workspace song, A1).
  return {
    project_id, workspace_id, workspace_output: ws.output ?? null,
    workspace_arrangement_present: ws.arrangement !== null && ws.arrangement !== undefined,
    workspace_aspect_ratio_supported: true,
    workspace_aspect_ratio: ws.aspect_ratio || '16:9',
    node: board[0], workspace_offset: ws.time_points.indexOf(board[0]),
    story_time_points_count: orderedTps.length, scene_time_points_count,
    ...(pick ? { pick } : {}),
    ...(Number(pick?.duration_seconds) > 0
      ? { duration_seconds: Number(pick.duration_seconds) }
      : (Number(ws.arrangement?.target_seconds) > 0 && boards.length > 0
        ? { duration_seconds: Math.max(4, Math.min(30, Math.round(Number(ws.arrangement.target_seconds) / boards.length))) }
        : {})),
    ...(non_adjacent_cells.length ? { non_adjacent_cells } : {}),
    time_points, context_before, skipped, context_after,
    ...(cut_from ? { cut_from } : {}), ...(cut_to ? { cut_to } : {}),
    cast, props, location,
    style_line: style.style_line, style_ref: style.style_ref, media_style: style.media_style,
  };
}
