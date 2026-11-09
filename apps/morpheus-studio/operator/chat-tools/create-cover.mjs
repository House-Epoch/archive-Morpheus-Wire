// Chat tool for the create-cover skill: what the cover still needs, the answers held while a build runs, the match of held answers
// to the graph after the build, and the link of an approved cover picture to the style node.
// Reads: ctx.sa (story_atom_projects, story_atom_find, story_atom_node through fill_fields) and ctx.store (held notes).
// Writes: details only through the fill_fields handler (write, one Graph Note correction each); the picture link through ctx.morpheus
// (link_node_media, the same call and args shape as the media tool). ctx.activeBuild() and ctx.builds() come from chatCtx; absent = no build.
import { createHash } from 'node:crypto';
export const COVER_NEEDS = ['style (look, palette, rendering)', 'genre and tone', "the main characters' looks", 'notable props and places'];
export const COVER_STEPS = [
  "1. Open with: \"Let's put a cover on it.\" Call cover plan. Follow the steps below in strict order — never skip ahead or start the next step until the current step is 100% locked.",
  '2. Step A — Style Reference Bootstrap (First Gate, one picture): If the person gives an image, ask if they want to reuse that styling; if so, analyze the image into a core aesthetic prompt (animation type & detail, or film camera/lens/lighting/color grading aesthetic) and practice replicating it first with fill_fields explore (node "the story look", candidate_style) on Z-Image, applying that aesthetic prompt to all images generated afterwards. If the prompt replication fails to get close enough to their sample(s), redo it with the given sample(s) as input (Nano Banana 2.1) by calling fill_fields explore (node "the story look", candidate_style, use_sample_input: true). The Style reference card shows the look picture with Yes / No buttons. When the person clicks Yes (or says yes), call cover style_ref (with the explore_id) to lock that one picture as the Style Reference and save style_line, genre, and tone. Do NOT move to characters until the Style Reference is locked.',
  "3. Step B — Main Characters' Identities (One Character at a Time, 1 Single Standalone Image per Card): Go through each main character in main_cast one by one. For the current character: (a) if the person uploaded a photo for them, link it (media link, role icon) and confirm their age, outfit, and marks; (b) otherwise, confirm/propose their look, age, outfit, and marks (fill_fields write or cover hold while building) and immediately show 1 single standalone preview image with fill_fields explore (node: character name). Never generate a 4-panel character sheet during chat exploration — the card shows 1 single image titled with the character's name and Yes / No buttons (the 4-panel character reference sheet is only built later in the references wave after approval). First & fresh images come from Z-Image; when iterating on a prior image, pass explore_id so Nano Banana 2.1 edits from that image (or fresh: true if completely denied).",
  '4. Lock each character before moving on: when the person clicks Yes (or approves the single preview image), lock their identity picture onto their card with media link (name, explore_id, role icon) and save any updated details with fill_fields write. On a no, ask what should be different (age, build, hair, face, outfit), offer two concrete options ("Do you picture them in their twenties, or older?"), and re-sketch from the closest image (explore_id) or fresh: true. Never move to the next character or the cover until the current character has both their locked identity picture and details.',
  '5. While the graph is still building: save every stated detail with cover hold, and call cover progress on later turns to weave new character or place names into the conversation naturally.',
  '6. When the build finishes: call cover match first to write all held notes onto the story records. If match returns ask, ask the person to disambiguate before writing.',
  "7. Step C — Main Location Identity & Movie Cover Image: Confirm and lock the main cover location's look and single standalone identity picture (fill_fields write -> fill_fields explore -> media link, role icon). Then call cover sketch to generate portrait movie cover options with the project title written on the cover, drawn from the locked Style Sheet, main cast identity pictures, and main location. Show the movie cover options, iterate if requested, and when the person approves one, call cover set to lock the movie cover (which populates the project selection page).",
  '8. Step D — Remaining Cast & Location Identities (Hard Gate Before Final Output Movement): After the cover is set, walk through every remaining cast node and every remaining location node one by one (fill_fields write -> fill_fields explore (1 single image) -> media link, role icon) until 100% of cast and location nodes have a locked identity picture. Important props (recurring or plot-critical) get the same 1-image treatment; minor props are sliced by Morpheus Wire from the media style. You are FORBIDDEN from talking about final output movement (storyboard frames, camera motion, shots, or video) until ALL cast and location nodes have their identity locked.',
].join('\n');
import { FIELDS, TOOLS as FILL_TOOLS, ageIn, hasRemembered, normName, sketchContext, storyWorld } from './fill-fields.mjs';
import { foldCharacters, needPersonApproval, needProject, obj, parentPlaces, sa, unwrap } from '../tool-helpers.mjs';

const ACTIONS = ['plan', 'hold', 'held', 'progress', 'match', 'sketch', 'set', 'style_ref'];
const HELD_MAX = 100;
const MAIN = 3;
// The error a choice gets when no new person message has come since the ask (or no ask was made): the model asks, then matches again.
const ASK_FIRST = 'ask_first: ask the person which one they mean, then match again with their answer.';
const SEEN_PROJECTS = 50;
const SEEN_NAMES = 500;
const FILLABLE = ['characters', 'locations', 'props', 'media_style'];
const TYPE_OF_KIND = { characters: 'cast', character: 'cast', locations: 'location', location: 'location', props: 'prop', prop: 'prop', media_style: 'style' };
// The story's look (style line, genre, tone) is held under this name and matched to the media style node, whatever it is called.
const STORY_LOOK = 'the story look';
const isStyleNote = fields => { const k = Object.keys(fields ?? {}); return k.length > 0 && k.every(f => (FIELDS.style ?? []).includes(f)); };
// The field names per kind, in the error the model reads, so a wrong call corrects itself.
const FIELD_HELP = Object.entries(FIELDS).map(([t, f]) => `${t}: ${f.join(', ')}`).join('; ');
const ALL_FIELDS = [...new Set(Object.values(FIELDS).flat())];
// Plain words for the cast fields the plan lists.
const LABEL = { appearance: 'look', age: 'age', wardrobe: 'outfit', marks: 'any marks' };

const txt = v => (typeof v === 'string' ? v.trim() : '');
const hasText = v => (typeof v === 'string' ? v.trim() !== '' : Boolean(v));
/** Plain list: "a, b and c". */
const words = list => (list.length <= 1 ? list.join('') : `${list.slice(0, -1).join(', ')} and ${list[list.length - 1]}`);
const fill = () => FILL_TOOLS.find(t => t.name === 'fill_fields');
const escapeRe = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
/** Whole-word containment of one normalised name in another. */
const wordIn = (hay, needle) => Boolean(needle) && new RegExp(`(?:^|\\s)${escapeRe(needle)}(?:\\s|$)`).test(hay);

/** The build of this project, or null. A build for another project does not block this one. */
async function buildFor(ctx, project) {
  const b = typeof ctx.activeBuild === 'function' ? await ctx.activeBuild() : null;
  return b && b.project === project ? b : null;
}

async function overviewOf(ctx, project) {
  return (await sa(ctx, 'story_atom_projects', { action: 'open', project_id: project })) ?? {};
}

/** Nodes of one kind from the graph search (the same search as graph_find). */
async function nodesOf(ctx, project, kind) {
  const res = await sa(ctx, 'story_atom_find', { project_id: project, kind });
  return (Array.isArray(res?.nodes) ? res.nodes : []).map(n => ({ id: n.node ?? n.id, name: n.name, kind: n.kind ?? n.type, count: Number(n.time_points ?? n.count) }))
    .filter(n => n.id && n.name);
}

/** All visual nodes of the graph (characters, locations, props), in one list. */
async function fillableOf(ctx, project) {
  const out = [];
  for (const kind of FILLABLE) out.push(...await nodesOf(ctx, project, kind));
  return out.filter(n => TYPE_OF_KIND[n.kind]);
}

/** The graph's parents map (child id -> parent ids) from story_atom_graph; null when that read fails (the cast then stays unfolded). */
async function parentsOf(ctx, project) {
  const graph = await sa(ctx, 'story_atom_graph', { project_id: project }).catch(() => null);
  return graph && typeof graph.parents === 'object' && graph.parents !== null ? graph.parents : null;
}

/** The characters, one per identity: aliases folded into their canonical character (foldCharacters). */
async function castOf(ctx, project) {
  const [list, parents] = await Promise.all([nodesOf(ctx, project, 'characters'), parentsOf(ctx, project)]);
  return parents ? foldCharacters(list, parents) : list;
}

/** The main characters: the most time points (top 3) when the search carries a count, else the first three. */
async function mainCast(ctx, project) {
  const cast = await castOf(ctx, project);
  const counted = cast.filter(n => Number.isFinite(n.count));
  const pool = counted.length ? [...counted].sort((a, b) => b.count - a.count) : cast;
  return pool.slice(0, MAIN);
}

// A node read with its pictures: Story Atom returns a node's media links beside the node, not inside it.
const readFull = (ctx, project, id) => sa(ctx, 'story_atom_node', { project_id: project, node: id })
  .then(r => (r ? { ...(r.node ?? r), ...(Array.isArray(r.children) ? { children: r.children } : {}), ...(Array.isArray(r.inbound_relations) ? { inbound_relations: r.inbound_relations } : {}), media: Array.isArray(r.media) ? r.media : Array.isArray(r.node?.media) ? r.node.media : [] } : null)).catch(() => null);
const PICTURE_ORDER = ['icon', 'reference', 'sheet'];
// A current picture first; a stale one (marked when the node's details changed) still shows the node, so it counts after them.
const pictureOf = node => (Array.isArray(node?.media) ? node.media : []).filter(m => m && PICTURE_ORDER.includes(m.role) && !m.superseded)
  .sort((a, b) => Number(Boolean(a.stale)) - Number(Boolean(b.stale)) || PICTURE_ORDER.indexOf(a.role) - PICTURE_ORDER.indexOf(b.role))[0]?.media_id ?? null;
const describeOf = node => txt(node?.fields?.appearance) || txt(node?.fields?.description) || txt(node?.description);
// The look node's picture of a role: the newest link not replaced by a newer one. Stale counts too: the look's words change after its
// picture is set (loop 7: the line read from the picture marked the new sheet stale, and a replaced cast portrait came back as the look).
const latestLink = (media, role) => (Array.isArray(media) ? media : []).filter(m => m?.role === role && !m.superseded).at(-1)?.media_id ?? null;

// EJ: a picture on a character, place or prop is also kept in words on that record ("From the picture: ..."), so the story can be drawn
// again from text alone and the chat knows the look without opening the picture. Read once per picture, in the background.
const DESCRIBED = new Set();
const DESCRIBE_KIND = { cast: 'cast', location: 'location', prop: 'prop' };
export function describeOnto(ctx, project, node, media_id) {
  const id = node?.id ?? node?.node; // a fillable pick carries id, a Story Atom read carries node or id
  if (typeof ctx?.describePicture !== 'function' || !id || !MEDIA_ID.test(String(media_id ?? ''))) return;
  const key = `${ctx.person?.id}|${project}|${id}|${media_id}`;
  if (DESCRIBED.has(key)) return;
  DESCRIBED.add(key);
  if (DESCRIBED.size > 500) DESCRIBED.delete(DESCRIBED.values().next().value);
  return (async () => {
    const full = node.kind && (node.fields || node.description !== undefined) ? node : await readFull(ctx, project, id);
    const kind = DESCRIBE_KIND[TYPE_OF_KIND[full?.kind]];
    if (!kind) return;
    // A picture that may not be a minor character's reference is never read into their words either.
    if (await minorPictureRefusal(ctx, project, full, media_id)) return;
    const said = await ctx.describePicture(media_id, kind);
    if (said) await fill().handler(ctx, { action: 'write', node: id, fields: { picture: said }, project_id: project });
  })().catch(() => { DESCRIBED.delete(key); });
}
// A character the story says is under eighteen: a stated age under 18 (digits or words, "teens"), or the words teenage/teenager/child.
const NUM = { one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10, eleven: 11, twelve: 12, thirteen: 13,
  fourteen: 14, fifteen: 15, sixteen: 16, seventeen: 17, eighteen: 18, nineteen: 19, twenty: 20, thirty: 30, forty: 40, fifty: 50, sixty: 60, seventy: 70, eighty: 80, ninety: 90 };
const yearsOf = said => {
  const s = String(said ?? '').toLowerCase();
  const d = /\d{1,3}/.exec(s);
  if (d) return Number(d[0]);
  if (/\bteens\b/.test(s)) return 15;
  const words = s.match(/[a-z]+/g) ?? [];
  const n = words.reduce((sum, w) => sum + (NUM[w] ?? 0), 0);
  return n || null;
};
export function minorOf(node) {
  const explicitAge = yearsOf(node?.fields?.age); if (explicitAge !== null) return explicitAge < 18;
  const text = [node?.fields?.age, node?.fields?.appearance, node?.description].filter(Boolean).join('. ');
  if (/\b(?:teenage|teenager|child)\b/i.test(text)) return true;
  const age = yearsOf(node?.fields?.age) ?? yearsOf(ageIn(text));
  return age !== null && age < 18;
}
// A picture becomes a minor character's reference only when a look at it finds nothing suggestive (loop 8: a person's picture with a
// plunging neckline was linked to a teenage character's record before the chat objected; references feed every later image of them).
// Null when the picture may be linked, else the refusal. A picture that cannot be checked is not linked.
export async function minorPictureRefusal(ctx, project, node, media_id) {
  return (await minorPictureCheck(ctx, project, node, media_id)).refusal;
}
// { refusal, checked }: checked is true when the record is a minor's and the look found the picture clean. The link then carries
// association_meta.safety 'clean', which Morpheus Wire requires before a minor's picture is used as image 3 of a sheet.
export async function minorPictureCheck(ctx, project, node, media_id, { explored = false } = {}) {
  const full = node?.description !== undefined || node?.fields ? node : await readFull(ctx, project, node?.id ?? node?.node);
  // A record that cannot be read is never taken as an adult's: nothing is linked to it unchecked (security review).
  if (!full) return { refusal: { linked: false, refused: 'unchecked', tell: 'That picture could not be checked against the story, so it was not linked. Try again in a moment.' }, checked: false };
  if (TYPE_OF_KIND[full.kind ?? node?.kind] !== 'cast' || !minorOf(full)) return { refusal: null, checked: false };
  const verdict = typeof ctx.describePicture === 'function' ? String(await ctx.describePicture(media_id, 'safety').catch(() => '')).trim() : '';
  if (/^CLEAN\b/i.test(verdict) || (!verdict && explored)) return { refusal: null, checked: true };
  const name = full.name ?? node?.name ?? 'This character';
  return { refusal: { linked: false, refused: 'minor_picture',
    tell: `That picture cannot be ${name}'s reference: ${name} is under eighteen in the story, and the picture ${verdict ? 'is suggestive' : 'could not be checked'}. Offer a sketch of ${name}, fully clothed, from the story instead.` }, checked: false };
}
const hasPictureWords = node => /From the picture: /.test([node?.description, ...Object.values(node?.fields ?? {})].join(' '));

async function plan(ctx, project) {
  if (await buildFor(ctx, project)) return { building: true, needs: COVER_NEEDS, main_cast: [], tell: null };
  const ov = await overviewOf(ctx, project);
  const storedProjects = typeof ctx.store?.getProjects === 'function' && ctx.person?.id
    ? await ctx.store.getProjects(ctx.person.id).catch(() => ({}))
    : {};
  const title = txt(storedProjects?.[project]?.name) || txt(ov.name) || txt(ov.title) || 'Untitled';
  const allCastList = await castOf(ctx, project).catch(() => []);
  const mainList = await mainCast(ctx, project);
  const mainIds = new Set(mainList.map(c => c.id));
  const main_cast = [];
  const castNodes = [];
  for (const c of mainList) {
    const chk = (await fill().handler(ctx, { action: 'check', node: c.id, project_id: project })) ?? {};
    const node = await readFull(ctx, project, c.id);
    castNodes.push({ id: c.id, name: c.name, node });
    main_cast.push({ name: c.name, missing: (chk.missing ?? []).map(f => LABEL[f] ?? f), pictured: Boolean(pictureOf(node)) });
  }
  const extraCastNodes = await Promise.all(
    allCastList.filter(c => !mainIds.has(c.id)).map(async c => ({ id: c.id, name: c.name, node: await readFull(ctx, project, c.id) }))
  );
  const allCastNodes = [...castNodes, ...extraCastNodes];
  // The look lives on the story's look node (its style reference picture, style line, genre and tone), not on the project: loop 7's
  // plan said "style" was missing after the person's picture became the look, and the chat told them it was not saved.
  const lookNode = (await nodesOf(ctx, project, 'media_style')).find(n => n.kind === 'media_style');
  const look = lookNode ? await readFull(ctx, project, lookNode.id) : null;
  const lf = look?.fields ?? {};
  const styled = hasText(ov.style) || hasText(lf.style_line) || (look?.media ?? []).some(m => m?.role === 'style_ref');
  // Genre and tone: the project's, the look's own fields, the look line that carries them, or the story's tone node.
  const toneNode = (await nodesOf(ctx, project, 'tone').catch(() => [])).some(n => n.kind === 'tone');
  const toned = ((hasText(ov.genre) || hasText(lf.genre)) && (hasText(ov.tone) || hasText(lf.tone))) || /\btone\b/i.test(txt(lf.style_line)) || toneNode;
  // All places, the most used first, with what they look like.
  const allPlacesList = [...await nodesOf(ctx, project, 'locations').catch(() => [])].sort((a, b) => (b.count || 0) - (a.count || 0));
  // Only the places the graph shows on their own (a room inside another place needs no picture of its own).
  const allPlaceNodes = parentPlaces(await Promise.all(allPlacesList.map(async p => ({ id: p.id, name: p.name, node: await readFull(ctx, project, p.id) }))), p => p.node);
  const placeNodes = allPlaceNodes.slice(0, 6);
  // The cover CANNOT be made without the Style Reference AND every main character's identity picture set (by showing & iterating images).
  const castLocked = main_cast.length > 0 && main_cast.every(c => c.pictured);
  // A place's words may sit in its own description (where a written look lands), not only in its fields (loop 7: a place's saved look
  // was asked for again).
  const placeLocked = placeNodes.some(p => Boolean(pictureOf(p.node)) || hasText(describeOf(p.node)) || hasText(p.node?.fields?.lighting));
  const missing_cast_identities = allCastNodes.filter(c => !pictureOf(c.node)).map(c => c.name);
  const missing_location_identities = allPlaceNodes.filter(p => !pictureOf(p.node)).map(p => p.name);
  const all_identities_locked = missing_cast_identities.length === 0 && missing_location_identities.length === 0;
  const needs = [];
  if (!styled) needs.push('style (look, palette, rendering)');
  for (const c of main_cast) if (!c.pictured && c.missing.includes('look')) needs.push(`${c.name}'s look`);
  if (!placeLocked) needs.push(placeNodes[0] ? `how ${placeNodes[0].name} looks` : 'a main place');
  if (!toned) needs.push('genre and tone');
  for (const c of main_cast) { const rest = c.missing.filter(m => m !== 'look'); if (rest.length) needs.push(`${c.name}'s ${words(rest)}`); }
  for (const c of main_cast) if (!c.pictured && !c.missing.includes('look')) needs.push(`${c.name}'s identity picture`);
  const ready = styled && castLocked && placeLocked;
  // A picture already on a cast member or place before its words were kept (or whose reading failed) is read now, in the background.
  for (const { node } of [...allCastNodes, ...allPlaceNodes]) if (node && pictureOf(node) && !hasPictureWords(node)) describeOnto(ctx, project, node, pictureOf(node));
  // The pictures and words a cover is made from: the look's style reference first, then the cast's and places' pictures, four at most.
  const styleRefId = latestLink(look?.media, 'style_ref');
  // A cast picture goes in only when it may be that character's reference (a minor's passes the safety look first).
  const castPictures = await Promise.all(castNodes.map(async c => {
    const pic = pictureOf(c.node);
    return pic && !(await minorPictureRefusal(ctx, project, c.node, pic).catch(() => true)) ? pic : null;
  }));
  const references = [...new Set([styleRefId, ...castPictures, ...placeNodes.map(p => pictureOf(p.node))].filter(Boolean))].slice(0, 4);
  const cover_cast = castNodes.map(c => ({ name: c.name, looks: describeOf(c.node) })).filter(c => c.looks);
  // The cover's place: one the person gave a picture of first, then one with words for its look, then the most used.
  const placeOf = p => ({ name: p.name, looks: describeOf(p.node) });
  const cover_place = (placeNodes.find(p => pictureOf(p.node)) ?? placeNodes.find(p => describeOf(p.node)) ?? placeNodes[0]);
  const coverPlace = cover_place ? placeOf(cover_place) : null;
  const nextUnsetCast = main_cast.find(c => !c.pictured);
  const next_step = !styled
    ? 'Step 1 (Style Reference Bootstrap): If the person gave an image, ask if they want to reuse that styling; if so, analyze its core aesthetic prompt (animation type & detail, or film camera/lens/lighting/grading) and practice replicating it with fill_fields(action: "explore", node: "the story look", candidate_style: "...") on Z-Image first. If it fails to get close enough, redo it with the sample as input (Nano Banana 2.1) via fill_fields(action: "explore", node: "the story look", candidate_style: "...", use_sample_input: true). Lock the chosen look picture as the Style Reference with cover(action: "style_ref") plus genre and tone.'
    : nextUnsetCast
      ? `Step 2 (Main Character Identity — ${nextUnsetCast.name}): Focus ONLY on ${nextUnsetCast.name} right now. Confirm/save ${nextUnsetCast.name}'s details with fill_fields(action: "write"), show concept images with fill_fields(action: "explore", node: "${nextUnsetCast.name}"), iterate on the image until approved, and lock ${nextUnsetCast.name}'s identity picture with media(action: "link", name: "${nextUnsetCast.name}", explore_id: "...", role: "icon") before moving to the next character or the cover. If the person names another character or place, make that one's picture first and come back to ${nextUnsetCast.name} after.`
      : !placeLocked
        ? `Step 3 (Main Place — ${placeNodes[0]?.name ?? 'the main place'}): Confirm how ${placeNodes[0]?.name ?? 'the main place'} looks and save with fill_fields(action: "write") before making the cover.`
        : `Step 4 (Cover): Style Reference, all main character identities, and main place are locked. Call cover(action: "sketch") now to show portrait movie cover options with the project title "${title}" written on the cover, then cover(action: "set") once picked. Remember: ALL cast and location nodes must have an identity picture locked before talking about final output or movement.`;
  const tell = ready
    ? `Ready for cover options: cover sketch now (portrait, from the look, the cast and ${coverPlace?.name ?? 'the main place'}); the person picks one${needs.length ? `; still open: ${words(needs.slice(0, 2))}` : ''}.`
    // Worded as the next thing to propose, not a status (loop 7: relayed as "<place>'s look hasn't been saved yet").
    : `Before the cover: ${words(needs.slice(0, 3))}. Propose the first from the story; never call it unsaved.`;
  return {
    building: false,
    title,
    ready,
    needs,
    next_step,
    references,
    cover_cast,
    cover_place: coverPlace,
    main_cast: main_cast.map(c => ({ name: c.name, missing: c.missing, pictured: c.pictured })),
    missing_cast_identities,
    missing_location_identities,
    all_identities_locked,
    tell,
  };
}

/**
 * Checks that EVERY cast node and EVERY location node in the project (or in the workspace's arrangement when workspace_id is scoped)
 * has a locked identity picture (icon/reference/sheet) before the chat agent is allowed to move to storyboards or final output movement.
 */
export async function allIdentitiesNeeds(ctx, project, workspace_id = null) {
  const [allCastNodes, parents, locList] = await Promise.all([
    nodesOf(ctx, project, 'characters').catch(() => []),
    parentsOf(ctx, project),
    nodesOf(ctx, project, 'locations').catch(() => []),
  ]);
  const castList = parents ? foldCharacters(allCastNodes, parents) : allCastNodes;
  const castNodeByName = new Map(allCastNodes.map(n => [normName(n.name), n.id]));

  let wsTps = null, wsReadback = [];
  const wsId = workspace_id || ctx?.workspaceId || (!ctx?.conversationId ? (await overviewOf(ctx, project).catch(() => null))?.current_workspace_id : null) || null;
  if (wsId) {
    const ws = await sa(ctx, 'story_atom_workspace', { action: 'read', project_id: project, workspace_id: wsId }).catch(() => null);
    const tps = Array.isArray(ws?.time_points) ? ws.time_points : Array.isArray(ws?.arrangement?.picks) ? ws.arrangement.picks.flatMap(p => p?.time_points || []) : null;
    if (Array.isArray(tps) && tps.length > 0) wsTps = new Set(tps);
    if (Array.isArray(ws?.time_point_readback)) wsReadback = ws.time_point_readback;
    else if (Array.isArray(ws?.readback?.first_moments)) wsReadback = ws.readback.first_moments;
  }

  let usedCastIds = null, usedLocIds = null;
  if (wsTps) {
    usedCastIds = new Set();
    usedLocIds = new Set();
    for (const r of wsReadback) {
      if (r?.location) usedLocIds.add(r.location);
      for (const c of r?.cast || []) usedCastIds.add(c);
    }
    const graph = await sa(ctx, 'story_atom_graph', { project_id: project }).catch(() => null);
    const gTps = Array.isArray(graph?.time_points) ? graph.time_points : [];
    const gNodes = Array.isArray(graph?.nodes) ? graph.nodes : [];
    const hasDirectTpDetails = gTps.some(t => wsTps.has(t.id ?? t.time_point) && (t.location || (Array.isArray(t.cast) && t.cast.length) || (Array.isArray(t.visible_cast) && t.visible_cast.length)));
    const hasTpDetails = hasDirectTpDetails
      || wsReadback.length > 0
      || gNodes.some(n => Array.isArray(n.time_points) && n.time_points.some(tp => wsTps.has(tp)));
    const gScenes = Array.isArray(graph?.scenes) ? graph.scenes : [];
    const hasSceneTpDetails = hasTpDetails
      || gScenes.some(s => (s.location || (Array.isArray(s.cast) && s.cast.length)) && ((Array.isArray(s.time_points) && s.time_points.some(tp => wsTps.has(tp))) || (s.start_time_point && wsTps.has(s.start_time_point)) || (s.end_time_point && wsTps.has(s.end_time_point))));
    if (hasDirectTpDetails) {
      for (const t of gTps) {
        const tid = t.id ?? t.time_point;
        if (!wsTps.has(tid)) continue;
        if (t.location) usedLocIds.add(t.location);
        for (const sub of t.sublocations || []) usedLocIds.add(sub);
        const vis = Array.isArray(t.visible_cast) && t.visible_cast.length ? t.visible_cast : null;
        const refOnly = new Set((Array.isArray(t.referenced_cast) ? t.referenced_cast : []).filter(c => !(vis && vis.includes(c))));
        const tpCast = vis ?? (t.cast || []).filter(c => !refOnly.has(c));
        for (const c of tpCast) usedCastIds.add(c);
      }
    } else if (hasSceneTpDetails) {
      for (const s of gScenes) {
        const inScene = (Array.isArray(s.time_points) && s.time_points.some(tp => wsTps.has(tp))) || (s.start_time_point && wsTps.has(s.start_time_point)) || (s.end_time_point && wsTps.has(s.end_time_point));
        if (!inScene) continue;
        if (s.location) usedLocIds.add(s.location);
        for (const sub of s.sublocations || []) usedLocIds.add(sub);
        for (const c of s.cast || []) usedCastIds.add(c);
      }
      for (const n of gNodes) {
        const nid = n.id ?? n.node;
        if (!Array.isArray(n.time_points) || !n.time_points.some(tp => wsTps.has(tp))) continue;
        if (n.kind === 'characters') usedCastIds.add(nid);
        if (n.kind === 'locations') usedLocIds.add(nid);
      }
    } else if (usedCastIds.size === 0 && usedLocIds.size === 0) {
      usedCastIds = null;
      usedLocIds = null;
    }
  }

  const [castFulls, locFulls] = await Promise.all([
    Promise.all(castList.map(async c => {
      const full = await readFull(ctx, project, c.id);
      const aliasIds = (c.aliases || []).map(a => castNodeByName.get(normName(a))).filter(id => id && id !== c.id);
      // Also fold unambiguous short-name / full-name character nodes (e.g. character_julie <-> character_julie_miller)
      const tokens = normName(c.name).split(/\s+/).filter(Boolean);
      for (const other of allCastNodes) {
        if (other.id === c.id || aliasIds.includes(other.id)) continue;
        const oTokens = normName(other.name).split(/\s+/).filter(Boolean);
        if ((tokens.length === 1 && oTokens[0] === tokens[0]) || (oTokens.length === 1 && tokens[0] === oTokens[0])) aliasIds.push(other.id);
      }
      const aliasFulls = aliasIds.length ? await Promise.all(aliasIds.map(id => readFull(ctx, project, id))) : [];
      return { full, aliasIds, aliasFulls };
    })),
    Promise.all(locList.map(l => readFull(ctx, project, l.id))),
  ]);

  // When wsTps is present and graph didn't give per-node time_points, check full.time_points if present on readFull nodes
  if (wsTps && !usedCastIds) {
    const anyNodeHasTps = castFulls.some(x => Array.isArray(x.full?.time_points)) || locFulls.some(f => Array.isArray(f?.time_points));
    const nodeTpsOf = f => Array.isArray(f?.time_points) ? f.time_points : (Array.isArray(f?.time_point_ids) ? f.time_point_ids : (Array.isArray(f?.node?.time_points) ? f.node.time_points : []));
    const anyNodeHasTpIds = anyNodeHasTps || castFulls.some(x => nodeTpsOf(x.full).length > 0) || locFulls.some(f => nodeTpsOf(f).length > 0);
    if (anyNodeHasTpIds) {
      if (!usedCastIds) usedCastIds = new Set();
      if (!usedLocIds) usedLocIds = new Set();
      castList.forEach((c, i) => {
        const tps = [...nodeTpsOf(castFulls[i].full), ...castFulls[i].aliasFulls.flatMap(af => nodeTpsOf(af))];
        if (tps.some(tp => wsTps.has(tp))) usedCastIds.add(c.id);
      });
      locList.forEach((l, i) => {
        if (nodeTpsOf(locFulls[i]).some(tp => wsTps.has(tp))) usedLocIds.add(l.id);
      });
    }
    if (false) {
      usedCastIds = new Set();
      usedLocIds = new Set();
      castList.forEach((c, i) => {
        const tps = [...(castFulls[i].full?.time_points || []), ...castFulls[i].aliasFulls.flatMap(af => af?.time_points || [])];
        if (tps.some(tp => wsTps.has(tp))) usedCastIds.add(c.id);
      });
      locList.forEach((l, i) => {
        if ((locFulls[i]?.time_points || []).some(tp => wsTps.has(tp))) usedLocIds.add(l.id);
      });
    }
  }

  // Resolve sub-locations to their parent places for workspace scoping
  if (usedLocIds) {
    const locById = new Map(locList.map((l, i) => [l.id, locFulls[i]]));
    for (const lid of [...usedLocIds]) {
      if (locById.get(lid)?.fields?.room_matters === true) continue;
      let cur = locById.get(lid)?.fields?.parent;
      const seen = new Set([lid]);
      while (cur && !seen.has(cur)) { seen.add(cur); usedLocIds.add(cur); cur = locById.get(cur)?.fields?.parent; }
    }
  }

  const filteredCast = castList.map((c, i) => ({ c, ...castFulls[i] }))
    .filter(({ full }) => !(full?.is_extra === true || full?.fields?.is_extra === true))
    .filter(({ c, aliasIds }) => !usedCastIds || !usedCastIds.size || usedCastIds.has(c.id) || aliasIds.some(id => usedCastIds.has(id)));
  const cast = filteredCast.map(({ c, full, aliasFulls }) => ({
    id: c.id,
    name: c.name,
    pictured: Boolean(pictureOf(full) || aliasFulls.some(af => pictureOf(af))),
  }));

  const allParentLocations = parentPlaces(locList.map((l, i) => ({ id: l.id, name: l.name, full: locFulls[i] })), l => l.full);
  const locations = allParentLocations
    .filter(l => !usedLocIds || !usedLocIds.size || usedLocIds.has(l.id))
    .map(l => ({ id: l.id, name: l.name, pictured: Boolean(pictureOf(l.full)) }));

  const missing_cast = cast.filter(c => !c.pictured).map(c => c.name);
  const missing_locations = locations.filter(l => !l.pictured).map(l => l.name);
  const needs = [
    ...missing_cast.map(n => `${n}'s identity picture`),
    ...missing_locations.map(n => `${n}'s identity picture`),
  ];
  return { cast, locations, missing_cast, missing_locations, needs, ready: needs.length === 0 };
}

// EJ loop 8: reference pictures are made from the graph's words (look, age, outfit; a place's description), so the chat adds those notes
// first: a references wave for a cast member or place that lacks them is not priced or sent. With no nodes named, the main cast and
// the most used place are checked. Returns [] when ready, else the plain needs ("Tom's look, age and outfit").
const REF_CAST_NEEDS = ['appearance', 'age', 'wardrobe'];
export async function referencesNeeds(ctx, project, nodeIds = []) {
  const fillable = await fillableOf(ctx, project);
  const byId = new Map(fillable.map(n => [n.id, n]));
  let chosen = nodeIds.map(id => byId.get(id)).filter(Boolean);
  if (!nodeIds.length) {
    // The most used place the graph shows on its own: a room inside another place is never the main place (live 2026-10-30: the
    // references wave waited on "how Lu Xian Pavilion - Grand Hall looks", a room of the pavilion).
    const ranked = fillable.filter(n => TYPE_OF_KIND[n.kind] === 'location').sort((a, b) => (b.count || 0) - (a.count || 0));
    let place = null;
    for (const n of ranked) {
      if (!String((await readFull(ctx, project, n.id))?.fields?.parent ?? '').trim()) { place = n; break; }
    }
    chosen = [...await mainCast(ctx, project), ...(place ? [place] : [])];
  }
  const needs = [];
  for (const n of chosen) {
    const type = TYPE_OF_KIND[n.kind];
    if (type === 'cast') {
      const [chk, full] = await Promise.all([
        fill().handler(ctx, { action: 'check', node: n.id, project_id: project }).catch(() => null),
        readFull(ctx, project, n.id),
      ]);
      const hasPic = Boolean(pictureOf(full));
      const missing = hasPic ? [] : ((chk ?? {}).missing ?? []).filter(f => REF_CAST_NEEDS.includes(f)).map(f => LABEL[f] ?? f);
      if (missing.length) needs.push(`${n.name}'s ${words(missing)}`);
    } else if (type === 'location' || type === 'prop') {
      const full = await readFull(ctx, project, n.id);
      const hasPic = Boolean(pictureOf(full));
      const hasDesc = Boolean(describeOf(full)) || hasRemembered(project, n.id, 'description') || hasRemembered(project, n.id, 'appearance');
      const hasLight = hasText(full?.fields?.lighting) || hasRemembered(project, n.id, 'lighting') || /\b(light|lit|lamp|lantern|sun|moon|candle|dusk|dawn|shadow|glow|morning|afternoon|evening|night)/i.test(describeOf(full));
      if (!hasPic && !hasDesc) needs.push(`how ${n.name} looks`);
      // A place's eye-level picture is lit as the story says, never guessed: its light is a note first (Morpheus Wire refuses it without).
      else if (type === 'location' && !hasPic && !hasLight) needs.push(`the light at ${n.name}`);
    }
  }
  return needs;
}

// Cover options (EJ): portrait movie cover sketches with the project title written on the cover, drawn from what is locked in
// (the look, the main cast's identity pictures & appearance, the main place), shown as a card the person picks from.
async function coverSketch(ctx, project) {
  if (typeof ctx.explore !== 'function') throw new Error('explore_unavailable');
  const p = await plan(ctx, project);
  if (p.building) return { ready: false, tell: 'Cover options come once your story is ready.' };
  if (!p.ready) return { ready: false, needs: p.needs, tell: `Before cover options: ${words(p.needs.slice(0, 3))}.` };
  const { world, look } = await storyWorld(ctx, project).catch(() => ({ world: '', look: '' }));
  const cast = p.cover_cast.slice(0, 2).map(c => `${c.name} (${c.looks})`);
  const place = p.cover_place ? `${p.cover_place.name}${p.cover_place.looks ? ` (${p.cover_place.looks})` : ''}` : 'the main place';
  const title = p.title || 'Untitled';
  const base = `A cinematic movie cover poster in portrait format with the project title "${title}" prominently written on the cover in bold movie-poster typography, one strong image. ${sketchContext({ world, look })}`;
  const options = [
    { label: 'The lead in front', prompt: `${base} ${cast[0] ?? 'The lead'} in the foreground, ${place} behind, with the movie title "${title}" written on the cover.`, size: '1024x1536' },
    ...(cast[1] ? [{ label: 'Two of them', prompt: `${base} ${cast[0]} and ${cast[1]} together, ${place} around them, with the movie title "${title}" written on the cover.`, size: '1024x1536' }] : []),
    { label: 'The place', prompt: `${base} ${place} at its most telling moment, ${cast[0] ?? 'the lead'} small within it, with the movie title "${title}" written on the cover.`, size: '1024x1536' },
  ];
  // EJ: the cover is drawn from pictures, not words alone: the style reference sheet first, then the cast's and place's pictures.
  let references = [];
  if (typeof ctx.mediaBytes === 'function') {
    references = (await Promise.all(p.references.map(id => ctx.mediaBytes(id).catch(() => null)))).filter(b => b?.length).map(b => ({ bytes: b, type: b[0] === 0xff && b[1] === 0xd8 ? 'image/jpeg' : 'image/png' }));
    if (!references.length) return { ready: false, tell: 'Not yet: the cover is drawn from the look, so the look comes first. Show the look sketches and ask the person to name one.' };
  }
  const note = references.length ? ` The first image is the style reference only: match its medium, light, palette and texture exactly; never copy the reference's banner text, but DO render the movie title "${title}" prominently on the movie cover poster. The other images are the cast and the place as they look: keep those looks.` : '';
  let got;
  try {
    got = await ctx.explore(options.map(o => ({ ...o, prompt: o.prompt + note, kind: 'cover', ...(references.length ? { references } : {}) })));
  } catch (err) {
    const inWords = `Here are the choices in words: ${words(options.map(o => o.label))}. Pick one, or tell me what to change.`;
    if (err?.code === 'explore_not_connected') return { ready: false, tell: `I can't make pictures until Morpheus is connected. Use Connect Morpheus at the top, then ask again. ${inWords}` };
    if (err?.code === 'explore_unreachable') return { ready: false, tell: `The Morpheus picture service can't be reached right now. ${inWords} Try again in a moment.` };
    throw err;
  }
  const images = Array.isArray(got) ? got : got?.explore ?? [];
  return { node_name: 'the cover', type: 'cover', title, explore: images.map(({ id, label }) => ({ id, label })),
    tell: 'Here are movie cover options with your project title on the cover. The images show on a card by themselves; never write links or ids. The card has no pick button: ask the person to name the one they like; it becomes the cover: cover set with its explore_id.' };
}

const nextId = held => `held_${held.reduce((m, n) => Math.max(m, Number(String(n.id).slice(5)) || 0), 0) + 1}`;

// Field names the model often uses for a field the tool already has. "look" means the story's look only when the note has no name.
// EJ loop (live): "visual_style" for the look was refused and cost the turn a retry; the look's everyday names map to style_line/tone.
const ALIAS = { style: 'style_line', visual_style: 'style_line', visual: 'style_line', medium: 'style_line', aesthetic: 'style_line', mood: 'tone',
  outfit: 'wardrobe', clothes: 'wardrobe', clothing: 'wardrobe', mark: 'marks', inside: 'interior_exterior', outside: 'interior_exterior',
  hair: 'appearance', face: 'appearance', light: 'lighting', genre_and_tone: 'tone', genre_tone: 'tone', palette: 'style_line' };
// Fields sent in groups ({ style: { genre, tone }, location: { ... } }, live loop 7) are read as one flat set.
const flatFields = given => Object.fromEntries(Object.entries(given).flatMap(([k, v]) => (v && typeof v === 'object' && !Array.isArray(v) ? Object.entries(v) : [[k, v]])));
/** Maps the aliases above to the field names; any other key stays as it was. */
function aliased(given, named) {
  return Object.fromEntries(Object.entries(given).map(([k, v]) => [k === 'look' ? (named ? 'appearance' : 'style_line') : (ALIAS[k] ?? k), v]));
}

// One hold per name, but the chat sometimes sends several in one with the name in each key ("garden_appearance", "Ada_visible_marks",
// loop 7: both went to the story's notes, not their records): each such key is held under its own name.
const PER_NAME_KEY = /^(.+?)_(?:visible_)?(appearance|looks?|marks?|outfit|clothes|clothing|wardrobe|age|description|lighting|light|material|details|hair|face)$/i;
const perNameKey = k => !ALL_FIELDS.includes(k) && !ALIAS[k] && PER_NAME_KEY.exec(k);
async function hold(ctx, project, a) {
  const flat = flatFields(a.fields && typeof a.fields === 'object' ? a.fields : {});
  if (Object.keys(flat).some(perNameKey)) {
    const groups = new Map();
    for (const [k, v] of Object.entries(flat)) {
      const m = perNameKey(k);
      if (!m) continue;
      const who = m[1].replace(/_/g, ' ').trim();
      groups.set(who, { ...(groups.get(who) ?? {}), [m[2].toLowerCase() === 'looks' ? 'look' : m[2].toLowerCase()]: v });
    }
    const rest = Object.fromEntries(Object.entries(flat).filter(([k]) => !perNameKey(k)));
    const parts = [];
    for (const [who, fields] of groups) parts.push(await hold(ctx, project, { name: who, fields }).catch(e => ({ name: who, error: e.message, tell: null })));
    if (Object.keys(rest).length || txt(a.text) || a.media_id || a.explore_id) parts.push(await hold(ctx, project, { ...a, fields: rest }));
    return { held: parts.some(p => p.held), written: parts.some(p => p.written), parts, tell: parts.map(p => p.tell).filter(Boolean).join(' ') || null };
  }
  const named = txt(a.name);
  const given = aliased(flatFields(a.fields && typeof a.fields === 'object' ? a.fields : {}), named && named.toLowerCase() !== STORY_LOOK);
  // EJ loop 7: a word with no field is kept in the person's words as note text, never refused (the chat retried refused holds until its
  // turn ran out, and then told the person their look was not saved).
  const fields = {}, extra = [];
  for (const [k, v] of Object.entries(given)) {
    if (!txt(v)) continue;
    if (ALL_FIELDS.includes(k)) fields[k] = txt(v).slice(0, 500);
    else extra.push(`${k.replace(/_/g, ' ')}: ${txt(v)}`);
  }
  const isStyle = k => (FIELDS.style ?? []).includes(k);
  const look = Object.fromEntries(Object.entries(fields).filter(([k]) => isStyle(k)));
  const rest = Object.fromEntries(Object.entries(fields).filter(([k]) => !isStyle(k)));
  const text = [txt(a.text), ...extra].filter(Boolean).join('; ').slice(0, 2000);
  const name = named || (Object.keys(look).length && !Object.keys(rest).length ? STORY_LOOK : '');
  if (!name) throw new Error(`name_required: one hold per character, place or prop, by the name in the script; the story's look uses only ${(FIELDS.style ?? []).join(', ')}`);
  // One note per name: a hold that mixes the story's look with a character, place or prop is split, the look part to the story look.
  if (Object.keys(look).length && Object.keys(rest).length) {
    const lookPart = await hold(ctx, project, { fields: look });
    const namedPart = await hold(ctx, project, { name, fields: rest, text, explore_id: a.explore_id, media_id: a.media_id, role: a.role });
    return { ...namedPart, look: lookPart, tell: [lookPart.tell, namedPart.tell].filter(Boolean).join(' ') || null };
  }
  // A picture held with the note (a sketch the person picked, or a picture they gave): it lands on the node with the details.
  const media_id = name === STORY_LOOK ? null : await mediaOf(ctx, a);
  const role = PICTURE_ROLES.includes(a.role) ? a.role : 'icon';
  if (!Object.keys(fields).length && !text && !media_id) throw new Error('nothing_to_hold');
  // Held only while a build runs or before any graph exists; a finished graph takes the answer now.
  if (!(await buildFor(ctx, project))) {
    const ov = await overviewOf(ctx, project);
    if (Number(ov.time_points) > 0) {
      // The look of a built story is written now, on its look node (filed when the story has none): loop 7's tone and genre for the
      // look were held and refused while the story was already built.
      let lookDone = false, noted = null;
      if (Object.keys(fields).length && isStyleNote(fields)) {
        // Story Atom's look node keeps one style line: the genre and tone go into it, so the person's words are kept (they were dropped).
        const line = [fields.style_line, fields.genre && `genre: ${fields.genre}`, fields.tone && `tone: ${fields.tone}`].filter(Boolean).join('; ').slice(0, 500);
        const style = await ensureStyleNode(ctx, project, line);
        if (style) {
          const r = await fill().handler(ctx, { action: 'write', node: style.id, fields: { style_line: line }, project_id: project });
          lookDone = r?.accepted !== false || Boolean(r?.already);
        }
      }
      // Words that fit no field of a character, place or prop are a story detail: the story's notes inbox (Graph Note) takes them.
      if (text && (lookDone || !Object.keys(fields).length)) noted = await storyNote(ctx, project, name === STORY_LOOK ? text : `${name}: ${text}`);
      if (lookDone || noted) {
        return { held: false, written: lookDone, noted: Boolean(noted), ...(noted ? { inbox: noted } : {}),
          tell: [lookDone && 'The look of the story now carries that.', noted && 'The rest is noted for the story.'].filter(Boolean).join(' ') };
      }
      const picture = media_id ? await pictureTo(ctx, project, { name, media_id, role }) : null;
      // A character's, place's or prop's details on a built story are written now on the node of that name (loop 7: "Yes, the red outfit
      // for <name>" answered write_now and the chat never made the write). An unclear name is asked; no node at all keeps write_now.
      if (Object.keys(fields).length && !isStyleNote(fields)) {
        const kinds = kindsForFields(fields);
        const pool = (await fillableOf(ctx, project)).filter(n => n.kind !== 'media_style');
        let cands = candidatesFor(pool.filter(n => !kinds || kinds.includes(n.kind)), name);
        // How a thing looks (appearance) fits a place or prop too, as its description (loop 7: a place's name matched no character, so the
        // person's words for it were never saved).
        if (!cands.length && Object.keys(fields).every(k => k === 'appearance')) cands = candidatesFor(pool, name);
        const exact = cands.filter(c => normName(c.name) === normName(name));
        const pick = exact.length === 1 ? exact[0] : cands.length === 1 ? cands[0] : null;
        if (pick) {
          const type = TYPE_OF_KIND[pick.kind];
          const asType = type === 'cast' || !fields.appearance ? fields : { description: fields.appearance, ...fields };
          const own = Object.fromEntries(Object.entries(asType).filter(([k]) => FIELDS[type].includes(k)));
          const r = Object.keys(own).length ? await fill().handler(ctx, { action: 'write', node: pick.id, fields: own, project_id: project }) : null;
          if (r && (r.accepted !== false || r.already)) {
            const noteId = text ? await storyNote(ctx, project, `${pick.name}: ${text}`) : null;
            return { held: false, written: true, node_name: pick.name, ...(noteId ? { noted: true, inbox: noteId } : {}), ...(picture ? { picture } : {}), tell: `Saved for ${pick.name}.` };
          }
        } else if (cands.length > 1) {
          return { held: false, written: false, ask: { name, candidates: cands.map(c => c.name) }, tell: askTell({ name, candidates: cands.map(c => c.name) }) };
        }
      }
      return { held: false, write_now: Boolean(Object.keys(fields).length || text), ...(picture ? { picture } : {}), tell: picture?.tell ?? null };
    }
  }
  if (!Object.keys(fields).length && !text) {
    await holdPicture(ctx, project, name, media_id, role);
    return { held: true, tell: `That picture is noted for ${name}; it goes on the story as soon as your story is ready.` };
  }
  const held = await ctx.store.readHeld(ctx.person.id, project);
  if (held.length >= HELD_MAX) throw new Error(`held_limit: ${HELD_MAX} notes for this project`);
  const note = { id: nextId(held), name, fields, text, ...(media_id ? { pictures: [{ media_id, role }] } : {}), at: new Date().toISOString() };
  await ctx.store.writeHeld(ctx.person.id, project, [...held, note]);
  // A held answer is not set or saved yet: the tell says so, so the reply cannot call it done.
  return { held: true, id: note.id, count: held.length + 1, tell: 'Noted for when your story is ready.' };
}

async function listHeld(ctx, project) {
  const held = await ctx.store.readHeld(ctx.person.id, project);
  return { notes: held.map(n => ({ id: n.id, name: n.name, fields: n.fields })), tell: null };
}

// Names already reported, per person and project (normalised), bounded: the oldest owner and the oldest names go first.
const seen = new Map();
function seenSet(owner) {
  if (!seen.has(owner)) {
    if (seen.size >= SEEN_PROJECTS) seen.delete(seen.keys().next().value);
    seen.set(owner, new Set());
  }
  return seen.get(owner);
}

async function progress(ctx, project) {
  const owner = ctx.person.id + '/' + project;
  if (!(await buildFor(ctx, project))) return { building: false, new: [], seen_count: seenSet(owner).size, unheard: [], tell: null };
  const nodes = await fillableOf(ctx, project);
  const keys = new Set(nodes.map(n => normName(n.name)));
  const mem = seenSet(owner);
  const fresh = [];
  for (const n of nodes) {
    const k = normName(n.name);
    if (!mem.has(k)) { mem.add(k); fresh.push(n.name); }
  }
  while (mem.size > SEEN_NAMES) mem.delete(mem.values().next().value);
  const held = await ctx.store.readHeld(ctx.person.id, project);
  const unheard = [...new Set(held.map(n => n.name).filter(name => !keys.has(normName(name))))];
  return { building: true, new: [...new Set(fresh)], seen_count: mem.size, unheard, tell: null };
}

/** The graph nodes a held name may mean: equal after normalising, the name inside the node name, or the node name inside the name. */
/** The node kinds a held note's fields belong to, or null when its fields do not say (then every kind competes). */
export function kindsForFields(fields) {
  const k = Object.keys(fields ?? {});
  if (k.some(f => FIELDS.cast.includes(f))) return ['characters', 'character', 'cast'];
  if (k.some(f => ['lighting', 'interior_exterior'].includes(f))) return ['locations', 'location'];
  if (k.length && k.every(f => [...FIELDS.location, ...FIELDS.prop].includes(f))) return ['locations', 'location', 'props', 'prop'];
  return null;
}
export function candidatesFor(nodes, name) {
  const q = normName(name);
  return nodes.filter(n => { const h = normName(n.name); return h === q || wordIn(h, q) || wordIn(q, h); });
}

/** The question for one ambiguous or unknown name, in plain words. */
function askTell(item) {
  // The name's own node is left out of the question when another candidate exists: "Is Mary the same person as Aunt Mary".
  const others = item.candidates.filter(c => normName(c) !== normName(item.name));
  const c = others.length ? others : item.candidates;
  if (!c.length) return `Is ${item.name} a new character, or another name?`;
  if (c.length === 1) return `Is ${item.name} the same person as ${c[0]}, or someone else?`;
  if (c.length === 2) return `Is ${item.name} the same person as ${words(c)}, or someone else?`;
  return `Which one is ${item.name}: ${words(c)}, or someone else?`;
}

/** How many messages the person has sent in this project's chat (build notices are the Studio's, not the person's). A pending ask is answered only by a count above the one it was made at. */
export async function personTurns(ctx, project) {
  return (await ctx.store.readChat(ctx.person.id, project)).filter(e => e?.role === 'user' && !e.notice).length;
}

async function match(ctx, project, a) {
  if (await buildFor(ctx, project)) return { status: 'building', tell: null };
  const choices = a.choices && typeof a.choices === 'object' ? a.choices : {};
  const turns = await personTurns(ctx, project);
  let rest = await ctx.store.readHeld(ctx.person.id, project);
  const nodes = await fillableOf(ctx, project);
  const written = [], ask = [], missing = [], failed = [], refused = [], waiting = [];
  let asksChanged = false;
  for (const note of [...rest]) {
    // The story's look goes to the media style node; everything else is matched by name.
    const look = isLookNote(note);
    // A note's fields say what it is (age or wardrobe: a character; lighting: a place): only nodes of that kind compete (live: "Ada"
    // asked "Is Ada's terrace the same person as Ada?"). Two characters that could both be the name (Mary / Aunt Mary) are still asked.
    const kinds = kindsForFields(note.fields);
    const cands = look ? nodes.filter(n => n.kind === 'media_style') : candidatesFor(nodes.filter(n => n.kind !== 'media_style' && (!kinds || kinds.includes(n.kind))), note.name);
    // The look waits for its node: the expression level grows after the build, so nothing is asked, guessed or reported as saved.
    // The build makes no media style node, so the look is sent once as a story note: Graph Note files it at level 6 as the look's
    // node, and a later match writes the fields and links the style reference (checkpoint 1).
    if (look && cands.length === 0) {
      if (!note.inbox && ctx.graphNote?.note && Object.keys(note.fields ?? {}).length) {
        const f = note.fields;
        const text = `The story's look, its media style: ${[f.style_line && `style line: ${f.style_line}`, f.genre && `genre: ${f.genre}`, f.tone && `tone: ${f.tone}`].filter(Boolean).join('; ')}.`;
        try {
          const before = await ctx.graphNote.status(project);
          if (!before?.running) await ctx.graphNote.start(project);
          const out = await ctx.graphNote.note(project, { text, kind: 'note' });
          if (out?.id) { rest = rest.map(n => (n.id === note.id ? { ...n, inbox: out.id } : n)); asksChanged = true; }
        } catch { /* the look stays held; the next match sends it again */ }
      }
      waiting.push({ id: note.id, name: note.name, reason: 'no_style_node_yet' });
      continue;
    }
    const pending = note.ask;
    const named = typeof choices[note.id] === 'string';
    // A choice counts only as an answer: the person must have sent a new message after the ask that it answers.
    const refuse = named && !(pending && turns > pending.turns);
    let pick = null;
    if (named && !refuse) pick = cands.find(c => normName(c.name) === normName(choices[note.id])) ?? null;
    // Written without asking only when the one candidate has exactly the held name; a partial match (Mary / Aunt Mary) is asked.
    else if (!named && cands.length === 1 && (look || normName(cands[0].name) === normName(note.name))) pick = cands[0];
    // A picture-only note says nothing of its kind: the one node with exactly its name wins ("Ada" over "Ada's terrace").
    else if (!named && note.pictures?.length && !Object.keys(note.fields ?? {}).length) {
      const exact = cands.filter(c => normName(c.name) === normName(note.name));
      if (exact.length === 1) pick = exact[0];
    }
    if (!pick) {
      if (refuse) refused.push({ id: note.id, name: note.name, error: ASK_FIRST });
      if (!refuse && cands.length === 0 && named) { missing.push({ id: note.id, name: note.name }); continue; }
      // The ask is recorded with the held note, so it survives a restart; a later ask keeps the first turn it was made at.
      const candidates = cands.map(c => c.name);
      ask.push({ id: note.id, name: note.name, candidates });
      if (!pending || (pending.candidates ?? []).join('|') !== candidates.join('|')) {
        const turn = pending?.turns ?? turns;
        rest = rest.map(n => (n.id === note.id ? { ...n, ask: { turns: turn, candidates } } : n));
        asksChanged = true;
      }
      continue;
    }
    const type = TYPE_OF_KIND[pick.kind];
    // The style reference picked while the story built (checkpoint 1) is linked to the look's node first.
    let refLinked = false;
    if (look && note.style_ref) {
      try { await linkStyleRef(ctx, project, pick.id, note.style_ref); refLinked = true; }
      catch { failed.push({ id: note.id, name: note.name }); continue; }
    }
    // The pictures held for the name land on its node (the links are keyed, so a retry after a failure is one link, not two).
    const pictures = Array.isArray(note.pictures) ? note.pictures.filter(p => MEDIA_ID.test(String(p?.media_id ?? ''))) : [];
    try {
      for (const p of pictures) {
        const role = PICTURE_ROLES.includes(p.role) ? p.role : 'icon';
        if (await minorPictureRefusal(ctx, project, pick, p.media_id)) continue;
        unwrap(await ctx.morpheus('link_node_media', { project_id: project, media_id: p.media_id, node: pick.id, role, rebase: true, idempotency_key: linkKey(project, pick.id, p.media_id, role + ':base') }));
        if (WORDED_ROLES.includes(role)) describeOnto(ctx, project, pick, p.media_id);
      }
    } catch { failed.push({ id: note.id, name: note.name }); continue; }
    const fields = Object.fromEntries(Object.entries(note.fields ?? {}).filter(([k]) => FIELDS[type].includes(k)));
    if (!Object.keys(fields).length && !refLinked && !pictures.length) { failed.push({ id: note.id, name: note.name }); continue; }
    let r = null;
    if (Object.keys(fields).length) {
      try { r = await fill().handler(ctx, { action: 'write', node: pick.id, fields, project_id: project }); }
      catch { failed.push({ id: note.id, name: note.name }); continue; }
    }
    if (r?.accepted === false && !r.already) { failed.push({ id: note.id, name: note.name }); continue; }
    written.push({ name: note.name, node_name: pick.name, note_id: note.id });
    rest = rest.filter(n => n.id !== note.id);
    await ctx.store.writeHeld(ctx.person.id, project, rest);
  }
  if (asksChanged) await ctx.store.writeHeld(ctx.person.id, project, rest);
  const names = [...new Set(written.map(w => w.name))];
  const parts = [];
  if (names.length) parts.push(`Saved what you told me about ${words(names)}.`);
  if (waiting.length) parts.push('The story\'s look is noted, not saved yet; it waits for your story to be ready.');
  if (ask.length) parts.push(askTell(ask[0]));
  else if (failed.length) parts.push(`Some of it did not land yet: ${words([...new Set(failed.map(f => f.name))])}. Want me to send it again?`);
  return { written, ask, missing, failed, refused, waiting, tell: parts.length ? parts.join(' ') : null };
}

/** The same key the media tool makes for a link, so a repeated link is one write. */
function linkKey(project, node, media_id, role) {
  return 'link_' + createHash('sha256').update([project, node, media_id, role, ''].join('|')).digest('hex').slice(0, 24);
}

// EJ: any picture the person picks or gives goes to the story when asked: a sketch (explore_id) is stored in Morpheus Wire first.
const MEDIA_ID = /^media_[0-9a-f]{32}$/;
async function mediaOf(ctx, a) {
  if (MEDIA_ID.test(String(a.media_id ?? ''))) return a.media_id;
  const id = String(a.explore_id ?? '');
  if (!EXPLORE_ID.test(id)) return null;
  if (typeof ctx.exploreMedia !== 'function') throw new Error('explore_link_unavailable');
  const media_id = (await ctx.exploreMedia(id))?.media_id;
  if (!MEDIA_ID.test(String(media_id ?? ''))) throw new Error('explore_upload_failed');
  return media_id;
}
const PICTURE_ROLES = ['icon', 'reference', 'state', 'sheet'];
// The base pictures kept in words too (a state is another look on top, never the base's words).
const WORDED_ROLES = ['icon', 'reference', 'sheet'];
// A picture held by name with the note of that name (one note per name), so match links it once the story is ready.
async function holdPicture(ctx, project, name, media_id, role) {
  const held = await ctx.store.readHeld(ctx.person.id, project);
  const at = held.findIndex(n => normName(n.name) === normName(name));
  const pic = { media_id, role };
  const same = p => p.media_id === media_id && p.role === role;
  if (at < 0 && held.length >= HELD_MAX) throw new Error(`held_limit: ${HELD_MAX} notes for this project`);
  const next = at >= 0 ? held.map((n, i) => (i === at ? { ...n, pictures: [...(n.pictures ?? []).filter(p => !same(p)), pic] } : n))
    : [...held, { id: nextId(held), name, fields: {}, text: '', pictures: [pic], at: new Date().toISOString() }];
  await ctx.store.writeHeld(ctx.person.id, project, next);
}
/**
 * A picture for a character, place or prop by name (the media link with a name): before the story is ready it waits in the held
 * notes (the inbox) and match links it then; once ready it is linked to the one node of that name now, or the person is asked which.
 */
export async function pictureTo(ctx, project, { name, media_id, role = 'icon', explored = false }) {
  const named = txt(name);
  if (!named) throw new Error('name_required');
  // The story's look ("the story look", "style", role style_ref) is the style reference, not a node picture.
  if (role === 'style_ref' || normName(named) === normName(STORY_LOOK) || /^(style|look|the look|visual style)$/i.test(named)) return styleRef(ctx, project, { media_id });
  if (!PICTURE_ROLES.includes(role)) throw new Error(`invalid_role: ${PICTURE_ROLES.join(', ')}`);
  const waits = Boolean(await buildFor(ctx, project)) || !(Number((await overviewOf(ctx, project)).time_points) > 0);
  if (waits) {
    await holdPicture(ctx, project, named, media_id, role);
    return { held: true, tell: `That picture is noted for ${named}; it goes on the story as soon as your story is ready.` };
  }
  const cands = candidatesFor(await fillableOf(ctx, project), named);
  const pick = cands.find(c => normName(c.name) === normName(named)) ?? (cands.length === 1 ? cands[0] : null);
  if (!pick) return { linked: false, ask: { name: named, candidates: cands.map(c => c.name) }, tell: askTell({ name: named, candidates: cands.map(c => c.name) }) };
  const { refusal, checked } = await minorPictureCheck(ctx, project, pick, media_id, { explored });
  if (refusal) return refusal;
  // A sketch the person picked for a cast member or place is the base its pictures are drawn from (EJ Q1): Morpheus Wire imports it.
  if (explored && await importExploration(ctx, project, pick.id, media_id, checked)) {
    await describeOnto(ctx, project, pick, media_id);
    return { linked: true, node_name: pick.name, role: 'reference', tell: `That picture is now on ${pick.name} in the story.` };
  }
  // The person's picture is the node's base (rebase): a later detail edit keeps it (Story Atom marks other pictures stale).
  unwrap(await ctx.morpheus('link_node_media', { project_id: project, media_id, node: pick.id, role, rebase: true, ...(checked ? { association_meta: { safety: 'clean' } } : {}),
    idempotency_key: linkKey(project, pick.id, media_id, role + ':base') }));
  if (WORDED_ROLES.includes(role)) await describeOnto(ctx, project, pick, media_id);
  return { linked: true, node_name: pick.name, role, tell: `That picture is now on ${pick.name} in the story.` };
}

// The kind Morpheus Wire takes an exploration picture for, from the record's id (cast or location); null for any other record.
const EXPLORED_KIND = id => (/^character_/.test(id) ? 'cast' : /^location_/.test(id) ? 'location' : null);
/**
 * A picked exploration sketch (already stored, media_id) imported by Morpheus Wire as the base of a cast member or place: stored clean,
 * linked as its reference and handed to Story Atom (import_exploration_image). The result, or null for a record of another kind.
 */
export async function importExploration(ctx, project, node, media_id, checked = false) {
  const kind = EXPLORED_KIND(String(node ?? ''));
  if (!kind) return null;
  const workspace_id = await workspaceOf(ctx, project);
  // A Morpheus Wire without the tool yet (morpheus-media#28 not deployed) says it is not available: the picture is then linked as before.
  const out = await ctx.morpheus('import_exploration_image', { project_id: project, ...(workspace_id ? { workspace_id } : {}), node, kind, media_id,
    selected_by_person: true, ...(checked ? { safety: 'clean' } : {}), idempotency_key: linkKey(project, node, media_id, 'exploration_base') })
    .catch(error => { if (/import_exploration_image is not available/.test(String(error?.message ?? ''))) return null; throw error; });
  return out === null ? null : unwrap(out);
}

// Checkpoint 1 (EJ): the style reference, set while the story builds or right after. The sketch the person picked is stored in
// Morpheus Wire and linked to the story's look (the media style node) as its style reference; before that node exists (the build
// runs, or no look node yet) it waits with the held story look, and match links it.
const EXPLORE_ID = /^ex_[0-9a-f]{12}$/;
// One sheet per look trial at a time: the chat sometimes links every sketch of a trial as the look, one call each, at once (loop 8: six
// sheets were made and uploaded; the last landed). Calls for sketches of the same trial share the first call's run for a short while.
const SHEET_RUNS = new Map();
const SHEET_RUN_MS = 120000;
async function latestStyleTrialOf(ctx, project) {
  const chat = await ctx?.store?.readChat?.(ctx.person?.id, project).catch(() => []);
  return [...(Array.isArray(chat) ? chat : [])].reverse().find(e => e?.role === 'tool' && e.structured?.type === 'style' && Array.isArray(e.structured?.explore) && e.structured.explore.length) ?? null;
}
async function trialIdsOf(ctx, project) {
  const trial = await latestStyleTrialOf(ctx, project);
  return (trial?.structured.explore ?? []).map(x => x?.id).filter(id => EXPLORE_ID.test(String(id)));
}
async function trialCandidateStyleOf(ctx, project) {
  const trial = await latestStyleTrialOf(ctx, project);
  const cand = txt(trial?.structured?.candidate_style);
  return cand && !/^Fluid candidate style:/i.test(cand) ? cleanStylePresetPrompt(cand) : '';
}
export function cleanStylePresetPrompt(text) {
  return String(text ?? '')
    .replace(/^\s*(?:a\s+)?(?:six|6|four|4)[- ](?:panel|cell|frame|part)\s+([^:.]*?)\b(?:style\s+sheet|reference\s+sheet|sheet|grid|collage)\b(?:\s+closely\s+matching\s+[^:]+)?\s*[:,-]?\s*/i, '$1: ')
    .replace(/\b(?:six|6|four|4)[- ](?:panel|cell|frame|part)\s+(?:style\s+|reference\s+|character\s+)?(?:sheet|grid|collage)\b/gi, 'visual style')
    .replace(/\b(?:style|reference|character)\s+sheet\b/gi, 'visual style')
    .replace(/\s*:\s*/g, ': ').replace(/^:\s*/, '')
    .replace(/\s+/g, ' ')
    .trim();
}
async function styleRef(ctx, project, a) {
  needPersonApproval(ctx);
  const ids = await trialIdsOf(ctx, project).catch(() => []);
  const givenIds = [a.explore_id, ...(Array.isArray(a.explore_ids) ? a.explore_ids : [])].filter(id => EXPLORE_ID.test(String(id ?? '')));
  const effectiveExploreId = givenIds[0] ?? (!a.media_id ? ids[0] : null) ?? null;
  const effectiveExploreIds = [...new Set([...givenIds, ...ids])];
  const enriched = {
    ...a,
    ...(effectiveExploreId ? { explore_id: effectiveExploreId } : {}),
    ...(effectiveExploreIds.length ? { explore_ids: effectiveExploreIds } : {}),
  };
  if (effectiveExploreId && ids.includes(effectiveExploreId)) {
    const key = `${ctx.person?.id}|${project}|${ids.join(',')}`;
    const run = SHEET_RUNS.get(key);
    if (run && Date.now() - run.at < SHEET_RUN_MS) return run.promise;
    const promise = styleRefOnce(ctx, project, enriched);
    SHEET_RUNS.set(key, { at: Date.now(), promise });
    if (SHEET_RUNS.size > 200) SHEET_RUNS.delete(SHEET_RUNS.keys().next().value);
    promise.catch(() => SHEET_RUNS.delete(key));
    return promise;
  }
  return styleRefOnce(ctx, project, enriched);
}
async function styleRefOnce(ctx, project, a) {
  // EJ: the look can come from a sketch the person picked (explore_id) or from a picture they gave (media_id); with neither, the
  // look's own clean picture (its reference, else its style reference) is made into the sheet again (loop 7: "set my picture as the
  // style reference" was answered with the newest upload, a place's picture).
  const before = await currentLookPicture(ctx, project).catch(() => null);
  let media_id = (await mediaOf(ctx, a)) ?? before;
  if (!media_id && a.explore_id === undefined && ctx.person?.id && typeof ctx.store?.readChat === 'function') {
    const chatEntries = await ctx.store.readChat(ctx.person.id, project).catch(() => []);
    const chatImgs = (chatEntries ?? []).filter(e => e?.role === 'user' && Array.isArray(e.files)).flatMap(e => e.files.filter(f => f?.kind === 'image' && MEDIA_ID.test(String(f?.media_id ?? ''))));
    if (chatImgs.length) media_id = chatImgs.at(-1).media_id;
  }
  if (!media_id) throw new Error('picture_required: the sketch the person picked (explore_id) or the picture they gave (media_id)');
  const building = Boolean(await buildFor(ctx, project));
  let style = building ? null : (await nodesOf(ctx, project, 'media_style')).find(n => n.kind === 'media_style');
  // A built story has no look node of its own (the build makes none): the chosen look is filed as one now, so the picture is linked
  // where Story Atom reads a style reference. The link goes through Morpheus, which checks the picture is this person's.
  const loggedCandidate = await trialCandidateStyleOf(ctx, project).catch(() => '');
  const styleLineCandidate = cleanStylePresetPrompt(txt(a.fields?.style_line ?? a.text) || loggedCandidate);
  const givenExploreIds = [a.explore_id, ...(Array.isArray(a.explore_ids) ? a.explore_ids : [])].filter(id => EXPLORE_ID.test(String(id ?? '')));
  const storedProj = (ctx.person?.id && typeof ctx.store?.getProjects === 'function' ? (await ctx.store.getProjects(ctx.person.id).catch(() => ({})))?.[project] : null) ?? {};
  const heldBefore = (ctx.person?.id && typeof ctx.store?.readHeld === 'function' ? await ctx.store.readHeld(ctx.person.id, project).catch(() => []) : []) ?? [];
  const heldLookBefore = heldBefore.find(n => isLookNote(n));
  const accumulatedExploreIds = [...new Set([
    ...givenExploreIds,
    ...(Array.isArray(heldLookBefore?.approved_explore_ids) ? heldLookBefore.approved_explore_ids : []),
    ...(Array.isArray(storedProj?.approved_style_explore_ids) ? storedProj.approved_style_explore_ids : []),
  ].filter(id => EXPLORE_ID.test(String(id ?? ''))))].slice(0, 12);
  if (ctx.person?.id && typeof ctx.store?.setProject === 'function' && (accumulatedExploreIds.length || styleLineCandidate)) {
    await ctx.store.setProject(ctx.person.id, project, {
      ...(accumulatedExploreIds.length ? { approved_style_explore_ids: accumulatedExploreIds } : {}),
      ...(styleLineCandidate ? { style_preset_prompt: styleLineCandidate } : {}),
    }).catch(() => {});
  }
  if (!style && !building) style = await ensureStyleNode(ctx, project, styleLineCandidate).catch(() => null);
  if (!style) {
    const held = await ctx.store.readHeld(ctx.person.id, project);
    const at = held.findIndex(n => isLookNote(n));
    const extraHeld = { ...(accumulatedExploreIds.length ? { approved_explore_ids: accumulatedExploreIds } : {}) };
    const next = at >= 0 ? held.map((n, i) => (i === at ? { ...n, style_ref: media_id, ...extraHeld, ...(styleLineCandidate && !n.fields?.style_line ? { fields: { ...n.fields, style_line: styleLineCandidate } } : {}) } : n))
      : [...held, { id: nextId(held), name: STORY_LOOK, fields: styleLineCandidate ? { style_line: styleLineCandidate } : {}, text: '', style_ref: media_id, ...extraHeld, at: new Date().toISOString() }];
    await ctx.store.writeHeld(ctx.person.id, project, next);
    return { held: true, approved: accumulatedExploreIds.length, tell: 'That picture is noted as the look of the story; it is set when your story is ready.' };
  }
  // The style reference is the ONE chosen picture, locked by Morpheus Wire (which stamps the STYLE REFERENCE ONLY band on its generation copy); the clean pick stays on the look node
  // as a plain reference. When the sheet cannot be made, the clean picture is the style reference, as before.
  const enrichedArgs = accumulatedExploreIds.length ? { ...a, explore_ids: accumulatedExploreIds } : a;
  const sheet = await styleSheet(ctx, project, enrichedArgs, media_id).catch(() => null);
  await linkStyleRef(ctx, project, style.id, sheet ?? media_id);
  // The clean pick stays beside the sheet (Story Atom keeps a look's pictures current when its words change; the newest one counts).
  if (sheet) unwrap(await ctx.morpheus('link_node_media', { project_id: project, media_id, node: style.id, role: 'reference', idempotency_key: linkKey(project, style.id, media_id, 'reference') }));
  // The look's words: given with the pick (or logged fluidly during the style trial), they are locked in now upon user confirmation.
  const said = styleLineCandidate;
  if (said) await fill().handler(ctx, { action: 'write', node: style.id, fields: { style_line: said.slice(0, 500) }, project_id: project }).catch(() => null);
  const lineNow = txt((await readFull(ctx, project, style.id))?.fields?.style_line);
  const describe = !said && (!lineNow || lineNow === PLAIN_LOOK_LINE || (before && before !== media_id));
  if (describe && typeof ctx.describeLook === 'function') {
    await ctx.describeLook(media_id)
      .then(line => (line ? fill().handler(ctx, { action: 'write', node: style.id, fields: { style_line: line }, project_id: project }) : null))
      .catch(() => undefined);
  }
  const approvedCount = accumulatedExploreIds.length;
  return { linked: true, roles: ['style_ref'], media_id: sheet ?? media_id, ...(sheet ? { style_sheet_media_id: sheet } : {}), approved: approvedCount,
    tell: 'That picture is now the look of the story.' };
}
/** The look's clean picture: its plain reference (kept beside the sheet), else its style reference; null when the story has none. */
async function currentLookPicture(ctx, project) {
  const style = (await nodesOf(ctx, project, 'media_style')).find(n => n.kind === 'media_style');
  const media = style ? (await readFull(ctx, project, style.id))?.media ?? [] : [];
  return latestLink(media, 'reference') ?? latestLink(media, 'style_ref');
}
/** One picture for compose_style_sheet from its bytes: base64 with its type (PNG, JPEG or WebP, read from the first bytes). */
const sheetPicture = bytes => {
  const b = Buffer.from(bytes);
  const mime_type = b[0] === 0xff && b[1] === 0xd8 ? 'image/jpeg' : b.subarray(8, 12).toString('latin1') === 'WEBP' ? 'image/webp' : 'image/png';
  return { data_base64: b.toString('base64'), mime_type };
};
/**
 * The style reference, locked by Morpheus Wire (compose_style_sheet) from ONE picture: the one the person chose (the picked sketch's
 * bytes, else the first approved explore id, else the stored picture by id). Morpheus Wire keeps it whole and stamps the STYLE REFERENCE
 * ONLY banner on its generation copy. The clean picture's media id; null when the project has no workspace yet (Morpheus Wire composes
 * per workspace).
 */
async function styleSheet(ctx, project, a, media_id) {
  const workspace_id = await workspaceOf(ctx, project);
  const given = [a.explore_id, ...(Array.isArray(a.explore_ids) ? a.explore_ids : [])].filter(id => EXPLORE_ID.test(String(id ?? '')));
  const picked = given[0] ?? null;
  const first = picked && typeof ctx.exploreBytes === 'function' ? await ctx.exploreBytes(picked) : null;
  const pictures = [first ? sheetPicture(first) : { media_id }];
  // Same pick, same workspace: the same style reference (Morpheus Wire answers a repeated key with the picture it made).
  const key = 'style-sheet-' + createHash('sha256').update([project, workspace_id ?? 'project_style', media_id, picked ?? ''].join('|')).digest('hex').slice(0, 32);
  const out = unwrap(await ctx.morpheus('compose_style_sheet', { project_id: project, ...(workspace_id ? { workspace_id } : {}), pictures, selected_by_person: true, idempotency_key: key }));
  return MEDIA_ID.test(String(out?.media_id ?? '')) ? out.media_id : null;
}
const isLookNote = n => isStyleNote(n?.fields) || Boolean(n?.style_ref) || String(n?.name ?? '').trim().toLowerCase() === STORY_LOOK;
// Story Atom reads a workspace's style reference as the style_ref link on the media style node the workspace uses (or the project
// default, set by the first pick): the link carries the workspace, and the workspace is told to use this node. Morpheus stamps the
// STYLE REFERENCE ONLY band on the style_ref role whenever a generation uses it.
// The look line a look node is filed with when nobody has words for it yet (the describer may replace this one, never a real line).
const PLAIN_LOOK_LINE = 'The look of the person\'s style reference picture.';
/** A story detail sent to the story's notes inbox (Graph Note) on a built story: the inbox id, or null when it could not be sent. */
async function storyNote(ctx, project, text) {
  if (!ctx.graphNote?.note) return null;
  try {
    const before = await ctx.graphNote.status(project);
    if (!before?.running) await ctx.graphNote.start(project);
    return (await ctx.graphNote.note(project, { text: String(text).slice(0, 2000), kind: 'note' }))?.id ?? null;
  } catch { return null; }
}
/** The story's look node, filed through Story Atom's forms when the story has none (its style line: the person's words, else plain). */
async function ensureStyleNode(ctx, project, styleLine = '') {
  const found = (await nodesOf(ctx, project, 'media_style')).find(n => n.kind === 'media_style');
  if (found) return found;
  const line = txt(styleLine).slice(0, 500) || PLAIN_LOOK_LINE;
  unwrap(await ctx.sa('story_atom_change', { project_id: project, forms: { media_style: [{ name: 'The story look', style_line: line, description: line }] } }));
  return (await nodesOf(ctx, project, 'media_style')).find(n => n.kind === 'media_style') ?? null;
}
// A conversation is bound to its own workspace only (never the project's current one); without a conversation, the project's.
const workspaceOf = async (ctx, project) => (ctx.conversationId ? (ctx.workspaceId || null)
  : (await sa(ctx, 'story_atom_projects', { action: 'open', project_id: project }).catch(() => null))?.current_workspace_id || null);
async function linkStyleRef(ctx, project, node, media_id) {
  const workspace_id = await workspaceOf(ctx, project);
  // Never a rebase: on the look node that would mark its other pictures stale. Story Atom keeps a look's pictures current when its words
  // change, and the same picture linked again is current again.
  unwrap(await ctx.morpheus('link_node_media', { project_id: project, media_id, node, role: 'style_ref', ...(workspace_id ? { workspace_id } : {}),
    idempotency_key: linkKey(project, node, media_id, 'style_ref' + (workspace_id ? ':' + workspace_id : '')) }));
  if (!workspace_id) return null;
  // The workspace's look goes the way the workspace tool sends it: a conversation's through its own configure path and scope checks.
  if (ctx.conversationId && typeof ctx.configureWorkspace === 'function') await ctx.configureWorkspace({ action: 'style', media_style: node });
  else {
    await sa(ctx, 'story_atom_workspace', { project_id: project, action: 'style', workspace_id, media_style: node });
    // The first conversation's header reads the project's workspace: its Style pillar now shows this sheet.
    await ctx.workspaceChanged?.();
  }
  return workspace_id;
}

// Story Atom's own refusals of a cover (the action exists, the cover is wrong): passed on, never answered with the old link.
const COVER_ERRORS = /\b(NO_SUCH_PROJECT|COVER_REQUIRED|INVALID_COVER_URL|INVALID_COVER)\b/;
async function setCover(ctx, project, a) {
  // The cover: an approved image (media_id) or a picked cover option (explore_id, stored in Morpheus Wire first).
  const media_id = await mediaOf(ctx, a);
  if (!media_id) throw new Error('media_id_required');
  const style = (await nodesOf(ctx, project, 'media_style')).find(n => String(n.kind ?? '') === 'media_style') ?? await ensureStyleNode(ctx, project).catch(() => null);
  if (!style) return { linked: false, tell: null, note: 'no style node yet' };
  const castInGraph = await mainCast(ctx, project).catch(() => []);
  if (castInGraph.length > 0) {
    const p = await plan(ctx, project);
    if (!p.ready) {
      return { linked: false, ready: false, needs: p.needs, next_step: p.next_step, tell: p.tell.replace(/^Before the cover:/, 'Before setting the cover:') };
    }
  }
  // A look already set from the person's picture stays the look: the cover only joins it (EJ: the cover must not replace the style picture).
  const styled = Boolean(latestLink((await readFull(ctx, project, style.id))?.media, 'style_ref'));
  const roles = styled ? ['cover'] : ['cover', 'style_ref'];
  // EJ (Cover card): Story Atom is only ever given a project-owned, linked media id, never a URL. So the picture is stored (a picked
  // sketch, by mediaOf) and linked through Morpheus Wire first; a picture named by id is opened there for this project before that (its
  // ownership check). Then the cover is the project's own in Story Atom (Rule-Clear-Authority 10), written with its cover action; a Story
  // Atom without that action yet (story-atom#43 not deployed) answers with another error, and the Morpheus Wire link stands alone.
  if (MEDIA_ID.test(String(a.media_id ?? ''))) unwrap(await ctx.morpheus('get_media_delivery', { project_id: project, media_id }));
  for (const role of roles) {
    const args = { project_id: project, media_id, node: style.id, role, idempotency_key: linkKey(project, style.id, media_id, role) };
    unwrap(await ctx.morpheus('link_node_media', args));
  }
  await sa(ctx, 'story_atom_projects', { action: 'cover', project_id: project, cover: { media_id } })
    .catch(error => { if (COVER_ERRORS.test(String(error?.message ?? ''))) throw error; });
  if (ctx.person?.id && typeof ctx.store?.setProject === 'function') {
    await ctx.store.setProject(ctx.person.id, project, { cover_media_id: media_id }).catch(() => {});
  }
  return { linked: true, roles, tell: styled ? 'That picture is now the cover of the story.' : 'The picture is now the cover and the look of the story.' };
}

export const TOOLS = [
  {
    name: 'cover',
    description: 'Look and cover. plan: gaps. hold: answer mid-build. held: list. progress: new names. match: held answers. sketch: cover options; set: picked one. style_ref: look (explore_id).',
    params: obj({
      action: { type: 'string', enum: ACTIONS },
      name: { type: 'string', maxLength: 120 },
      fields: { type: 'object' },
      text: { type: 'string', maxLength: 2000 },
      choices: { type: 'object' },
      media_id: { type: 'string' },
      explore_id: { type: 'string' },
      explore_ids: { type: 'array', items: { type: 'string' } },
      role: { type: 'string', maxLength: 20 },
    }, ['action']),
    async handler(ctx, a) {
      if (!ACTIONS.includes(a.action)) throw new Error('invalid_action');
      const project = needProject(ctx, a);
      if (a.action === 'plan') return plan(ctx, project);
      if (a.action === 'hold') return hold(ctx, project, a);
      if (a.action === 'held') return listHeld(ctx, project);
      if (a.action === 'progress') return progress(ctx, project);
      if (a.action === 'match') return match(ctx, project, a);
      if (a.action === 'style_ref') return styleRef(ctx, project, a);
      if (a.action === 'sketch') return coverSketch(ctx, project);
      return setCover(ctx, project, a);
    },
  },
];

