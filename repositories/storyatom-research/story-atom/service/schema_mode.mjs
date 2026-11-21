// SCHEMA MODE — pass A: one call per single time point with the FULL schema; pass B: same instruction over ~1000-word windows.
// Full-word type tags, lowercase snake ids (character_evan_mercer). Connections optional; unknown owners float.
export const TYPES = [['genre','L1','genre'],['theme','L1','theme'],['setting','L2','setting'],['era','L2','era'],['principle','L2','principles'],['tone','L2','tone'],['story_time','L2','story_time'],['progression','L2','progression'],['world','L3','world'],['culture','L3','culture'],['existence','L3','existence'],['advancement','L3','advancements'],['event','L3','events'],['character','L4','characters'],['location','L4','locations'],['prop','L4','props'],['faction','L4','factions'],['narrative','L4','narratives'],['information','L4','information'],['goal','L5','goals'],['conflict','L5','conflicts'],['arc','L5','arcs'],['plot','L5','plot'],['perspective','L5','perspective'],['narrator','L5','narrator'],['relationship','L5','relationships'],['motif','L5','motifs'],['character_interior','L5','character_interior'],['color','L6','color'],['media_style','L6','media_style'],['sound','L6','sound'],['ambience','L6','ambience'],['wardrobe','L6','wardrobe'],['camera','L6','camera'],['movement','L6','movement'],['action','L6','action'],['dialogue','L6','dialogue'],['narrative_voice','L6','narrative_voice']];
const TAGS = TYPES.map(t => t[0]).sort((a, b) => b.length - a.length), UI = Object.fromEntries(TYPES.map(([t, l, k]) => [t, `${l}.${k}`]));
const ENTITY = ['character', 'location', 'prop', 'faction'];
const slug = s => String(s ?? '').toLowerCase().normalize('NFKD').replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
export const typeOf = id => TAGS.find(t => id === t || id.startsWith(t + '_')) || null;
export function normId(type, id, label) {
  const s = slug(id || label); if (!s) return null;
  const want = TAGS.includes(slug(type)) ? slug(type) : null, have = typeOf(s);
  let base = want && s.startsWith(want + '_') ? s.slice(want.length + 1) : have ? s.slice(have.length + 1) : s;
  const tag = want || have; if (!tag) return null;
  if (!base) base = slug(label); if (!base) return null;
  return `${tag}_${base}`;
}
export const CORE = ['location', 'character', 'prop', 'action', 'dialogue'];
export const INSTR = `STORY ATOM — TEMPORAL PASS (minimum viable graph). Read the time point below and list only these five node types:
location — where this moment takes place. EVERY time point MUST have exactly one location. Nothing on screen = location_black. Before the story begins (titles, opening text) = location_intro_screen.
character — every person present or speaking. Add "details": short phrases for anything the text states about how they look in THIS moment (black hair, glasses, red leather jacket, bleeding lip). Only what is written; never invent. None stated = omit. Add "kind": "cast" (named, matters to the story), "extra" (one unnamed background person), or "group" (people who appear together as a unit, e.g. character_group_three_friends, with "members": [their names if given]).
prop — each physical object that matters in the moment, with "state": "held" (in hand, worn, being used) or "sitting" (set down, unused, just there). Unclear = "sitting".
action — each physical thing that happens and moves the story, labelled briefly (action_milo_slams_drawer). EVERY action gets action -done_by-> what caused it: a character, a prop, a location, or character_off_screen.
dialogue — each line of speech or on-screen text. The label is the EXACT words as written, verbatim, not a summary. EVERY dialogue gets dialogue -spoken_by-> its speaker; speaker unknown = character_off_screen. Text with no speaker on a black or intro screen (titles, credits, transitions) = "kind": "on_screen_text" and no speaker.
NAMING: id = <tag>_<name>, lowercase snake_case, full word tags only. Characters, locations and props use the fullest name as written, titles attached (character_officer_reed, location_second_chance_records). If an id in KNOWN_IDS is the same thing, reuse it EXACTLY.
CLOSE THE OWNERS NOW: dialogue -spoken_by-> character, action -done_by-> character/prop/location/character_off_screen, prop -held_by-> character when held, whenever the text shows who. Truly unclear = no edge. Never guess.
TOUCHES: every action -involves-> each prop, character or location it acts on or moves (action_chair_shifts -involves-> prop_chair; action_evan_climbs_stairs -involves-> location_last_light_side_stairs). Only what the text shows.
BLOCKING: when the text says where a character is within the place, add character -positioned_at-> location with position: short words from the text ("on the stairs", "behind the counter"). No evidence = no edge. No other node types or connections.
Every node lists the time point ids it appears in under "at".
SUBMIT: story_atom_submit {run, answer: {nodes: [{id, type, label, at: ["T_0001"], state?, details?: ["black hair"]}], edges: [{from, to, relation: "spoken_by" | "done_by" | "held_by" | "involves" | "positioned_at", position?}]}}.`;
export const INSTR_B = `STORY ATOM — GRAPH CLEANUP. You get the graph so far (characters, locations, and the dialogue/action in this window) and the ~1000-token source window as EVIDENCE. Do only three things:
1) MERGE characters the evidence proves are the same person (nickname, surname only, title + name), and MERGE locations that are the same place under different names. Each merge: {into: the id with the fullest name, members: [every id that is this one thing, including into], evidence: [time point ids], reason: one sentence}. MERGE props that are the same object (so one reference image serves all). Merge only same type with same type. Never merge on a shared role or title alone. SPLIT: if a group member appears WITHOUT the group, give {group: group id, member: new character id for that person, evidence: [time point ids]} so they stand on their own. Never merge location_black or location_intro_screen with anything.
2) INSIDE: for each location, ask: is this location inside another location? Check EVERY location against every other one, not just obvious pairs. A shared name part is a strong hint (location_station_back_stairs vs location_station); context is evidence too (someone walks from one place up into another, a room said to be behind or above a place, a home attached to a business). Nest as deep as the evidence goes, so a room can sit inside a home that sits inside a building. Only true top-level places keep no parent. If the evidence shows it is (a booth inside a diner, an office inside a station), give {location: child id, parent: parent id, evidence: [time point ids]}. One parent per location; chains are expected (location_bar_top inside location_bar inside location_milo_house). You may DEDUCE the parent from context (she is at the register, the scene is the bar = register inside bar) as long as the evidence time points support it. Nothing supports it = leave it out.
3) OWNERS for dialogue and action that have none yet: {dialogue or action: its id, character: character id, evidence: [time point ids]} — only where the text shows who.
Ids must come from the lists given. Empty lists are valid.
SUBMIT: story_atom_submit {run, answer: {merges: [...], inside: [...], splits: [...], speakers: [...]}}.`;

export const B_WIN = Number(process.env.SA_B_WIN || 30);   // 30 tps x 25 words ~ 750 words ~ 1000 tokens
export const A_WIN = Number(process.env.SA_A_WIN || 1);
export const jobsFor = (st, _W, WIN = B_WIN) => [...Array.from({ length: Math.ceil(st.tps.length / A_WIN) }, (_, i) => ({ job: 'A_point', from: i * A_WIN, to: Math.min(st.tps.length, (i + 1) * A_WIN) - 1 })),
  ...Array.from({ length: Math.ceil(st.tps.length / WIN) }, (_, i) => ({ job: 'B_window', from: i * WIN, to: Math.min(st.tps.length, (i + 1) * WIN) - 1 }))];
const layers = g => { const L = (g.layers ||= { A: { nodes: {}, edges: [] }, B: { nodes: {}, edges: [] } }); L.B.merges ||= []; return L; };
export function knownIds(g) {
  const L = layers(g), s = new Set(); for (const k of ['A', 'B']) for (const id of Object.keys(L[k].nodes)) if (ENTITY.includes(typeOf(id))) s.add(id); return [...s].sort();
}
// canonical id for every character: union of evidenced merges. A is never rewritten.
export function canon(g) { const L = layers(g), p = {}, f = x => p[x] && p[x] !== x ? (p[x] = f(p[x])) : x;
  for (const m of L.B.merges) for (const x of m.members) { const r = f(x), t = f(m.into); if (r !== t) p[r] = t; }
  return id => f(id); }
export function bJob(g, st, j) {
  const L = layers(g), c = canon(g), want = new Set(st.tps.slice(j.from, j.to + 1).map(t => t.id)), A = Object.values(L.A.nodes);
  const chars = new Map(); for (const n of A.filter(n => n.type === 'character')) { const k = c(n.id), e = chars.get(k) || { id: k, also: [], at: [] }; if (n.id !== k) e.also.push(n.id); e.at.push(...n.at); chars.set(k, e); }
  const all = [...chars.values()].map(e => ({ id: e.id, ...(e.also.length ? { merged: e.also } : {}), appears: new Set(e.at).size, first: [...e.at].sort()[0], here: e.at.some(t => want.has(t)) }));
  const owner = id => [...L.A.edges, ...L.B.edges].filter(e => e.from === id && /spoken_by|done_by/.test(e.relation)).map(e => c(e.to));
  const dialogue = A.filter(n => (n.type === 'dialogue' || n.type === 'action') && n.at.some(t => want.has(t))).map(n => ({ id: n.id, type: n.type, label: n.label, at: n.at.filter(t => want.has(t)), owner: owner(n.id)[0] || null }));
  const par = Object.fromEntries([...L.B.edges].filter(e => e.relation === 'inside').map(e => [c(e.from), c(e.to)]));
  const locs = [...new Map(A.filter(n => n.type === 'location').map(n => [c(n.id), { id: c(n.id), label: n.label, here: n.at.some(t => want.has(t)), parent: par[c(n.id)] || null }])).values()];
  const props = [...new Map(A.filter(n => n.type === 'prop').map(n => [c(n.id), { id: c(n.id), label: n.label, here: n.at.some(t => want.has(t)) }])).values()];
  const groups = A.filter(n => n.kind === 'group').map(n => ({ id: n.id, members: n.members || [], at: n.at.filter(t => want.has(t)) }));
  return { locations: locs, props, groups, characters_here: all.filter(x => x.here).map(({ here, ...x }) => x), characters_elsewhere: all.filter(x => !x.here).map(({ here, ...x }) => x), dialogue };
}
export function absorbB(g, j, want, ans) {
  if (!ans || (!Array.isArray(ans.merges) && !Array.isArray(ans.speakers) && !Array.isArray(ans.inside) && !Array.isArray(ans.splits))) return { rejected: 'answer needs merges: [] and speakers: [] (either may be empty).' };
  const L = layers(g), A = L.A.nodes, ev = x => (Array.isArray(x) ? x : [x]).filter(t => want.includes(t)); let merges = 0, speakers = 0, refused = 0;
  for (const m of ans.merges || []) {
    const into = normId(null, m?.into), ty = A[into]?.type, e = ev(m?.evidence), mem = [...new Set([into, ...(m?.members || []).map(x => normId(ty, x))].filter(x => A[x]?.type === ty))];
    if (!['character', 'location', 'prop'].includes(ty) || ['location_black', 'location_intro_screen'].some(z => mem.includes(z)) || mem.length < 2 || !A[into] || !e.length || !String(m?.reason || '').trim()) { refused++; continue; }
    L.B.merges.push({ into, members: mem, evidence: e, reason: String(m.reason).trim(), window: `${want[0]}..${want.at(-1)}` }); merges++;
  }
  for (const x of ans.speakers || []) {
    const d = x?.dialogue ? normId('dialogue', x.dialogue) : normId('action', x?.action), ch = normId('character', x?.character), e = ev(x?.evidence), rel = A[d]?.type === 'action' ? 'done_by' : 'spoken_by';
    if (!A[d] || !['dialogue', 'action'].includes(A[d].type) || !A[ch] || !e.length) { refused++; continue; }
    const k = `${d}|${rel}|${ch}`; if (!L.B.edges.some(z => z.k === k)) { L.B.edges.push({ k, from: d, to: ch, relation: rel, at: e[0], evidence: e }); speakers++; }
  }
  let inside = 0; for (const x of ans.inside || []) { const ch = normId('location', x?.location), p = normId('location', x?.parent), e = ev(x?.evidence);
    if (!A[ch] || !A[p] || ch === p || A[ch].type !== 'location' || A[p].type !== 'location' || !e.length) { refused++; continue; }
    const k = `${ch}|inside|${p}`; if (!L.B.edges.some(z => z.k === k)) { L.B.edges.push({ k, from: ch, to: p, relation: 'inside', at: e[0], evidence: e }); inside++; } }
  let splits = 0; L.B.nodes ||= {}; for (const x of ans.splits || []) { const gr = normId('character', x?.group), m = normId('character', x?.member), e = ev(x?.evidence);
    if (!A[gr] || A[gr].kind !== 'group' || !m || A[m] || !e.length) { refused++; continue; }
    const n = L.B.nodes[m] ||= { id: m, type: 'character', kind: 'cast', label: String(x.member), at: [], split_from: gr }; n.at = [...new Set([...n.at, ...e])].sort(); splits++; }
  return { merges, inside, splits, speakers, refused };
}
export function absorb(g, j, want, ans) {
  if (j.job === 'B_window') return absorbB(g, j, want, ans);
  if (!ans || !Array.isArray(ans.nodes)) return { rejected: 'answer.nodes must be an array (it may be empty).' };
  const locAt = new Set(ans.nodes.filter(x => typeOf(normId(x?.type, x?.id, x?.label) || '') === 'location').flatMap(x => Array.isArray(x.at) && x.at.length ? x.at : [want[0]]));
  const miss = want.filter(t => !locAt.has(t)); if (miss.length) return { rejected: `every time point needs a location (use location_black or location_intro_screen if empty). Missing: ${miss.join(', ')}` };
  const ids = new Set(ans.nodes.map(x => normId(x?.type, x?.id, x?.label)).filter(Boolean)), rid = x => normId(null, x) || x;
  const own = new Set((ans.edges || []).filter(e => /spoken_by|done_by/.test(slug(e?.relation))).map(e => rid(e.from)));
  const orphan = ans.nodes.filter(x => { const id = normId(x?.type, x?.id, x?.label) || '', t = typeOf(id); return (t === 'action' || (t === 'dialogue' && slug(x.kind) !== 'on_screen_text')) && !own.has(id) && !own.has(String(x.id)); }).map(x => x.id);
  if (orphan.length) return { rejected: `every action needs done_by and every dialogue needs spoken_by (use character_off_screen if unknown; on-screen text uses kind on_screen_text). Missing: ${orphan.join(', ')}` };
  const L = layers(g)[j.job === 'A_point' ? 'A' : 'B'], map = new Map(); let nodes = 0, edges = 0, bad = 0;
  for (const x of ans.nodes) {
    const id = normId(x?.type, x?.id, x?.label); if (!id) { bad++; continue; } map.set(String(x.id ?? ''), id);
    const at = (Array.isArray(x.at) ? x.at : [x.at]).filter(t => want.includes(t));
    const e = L.nodes[id] ||= { id, type: typeOf(id), label: String(x.label || '').trim() || id, at: [] };
    e.at = [...new Set([...e.at, ...(at.length ? at : [want[0]])])].sort(); nodes++;
    const det = (Array.isArray(x.details) ? x.details : x.details ? [x.details] : []).map(d => String(d).trim()).filter(Boolean);
    if (e.type === 'character' && det.length) for (const t of (at.length ? at : [want[0]])) (e.details ||= {})[t] = [...new Set([...((e.details || {})[t] || []), ...det])];
    if (x.kind) e.kind = slug(x.kind); if (Array.isArray(x.members) && x.members.length) e.members = [...new Set([...(e.members || []), ...x.members.map(String)])];
    if (e.type === 'prop') for (const t of (at.length ? at : [want[0]])) (e.state ||= {})[t] = /held|use|hand|worn|carr/.test(slug(x.state)) ? 'held' : 'sitting';
  }
  for (const e of Array.isArray(ans.edges) ? ans.edges : []) {
    const from = map.get(String(e?.from ?? '')) || normId(null, e?.from), to = map.get(String(e?.to ?? '')) || normId(null, e?.to);
    if (!from || !to || from === to) continue; const relation = slug(e.relation) || 'related_to', k = `${from}|${relation}|${to}`;
    if (!L.edges.some(z => z.k === k)) { const ed = { k, from, to, relation, at: want[0] }; if (e.position) ed.position = String(e.position).slice(0, 80); L.edges.push(ed); edges++; }
  }
  return { nodes, edges, bad };
}
export function view(g, upto = 'B') {
  const L = layers(g), c = upto === 'B' ? canon(g) : (x => x), nodes = new Map(), out = [], seen = new Set();
  for (const n of [...Object.values(L.A.nodes), ...(upto === 'B' ? Object.values(L.B.nodes || {}) : [])]) { const id = ['character', 'location'].includes(n.type) ? c(n.id) : n.id, base = L.A.nodes[id] || n;
    const e = nodes.get(id) || { id, type: UI[n.type] || n.type, label: base.label, props: { tag: n.type, aliases: [], merge_evidence: [] }, at: new Set() };
    if (id !== n.id) e.props.aliases.push(n.label); if (n.kind) e.props.kind = n.kind; if (n.members) e.props.members = n.members; if (n.split_from) e.props.split_from = n.split_from;
    if (n.details) for (const [t, d] of Object.entries(n.details)) (e.props.details ||= {})[t] = [...new Set([...((e.props.details || {})[t] || []), ...d])];
    if (n.state) e.props.state = { ...(e.props.state || {}), ...n.state }; n.at.forEach(t => e.at.add(t)); nodes.set(id, e); }
  if (upto === 'B') for (const m of L.B.merges) { const e = nodes.get(c(m.into)); if (e) e.props.merge_evidence.push({ members: m.members, evidence: m.evidence, reason: m.reason }); }
  for (const n of nodes.values()) for (const t of n.at) out.push({ source: n.id, target: t, kind: 'present_at' });
  for (const k of upto === 'B' ? ['A', 'B'] : ['A']) for (const e of L[k].edges) { const f = c(e.from), t = c(e.to), key = `${f}|${e.relation}|${t}`;
    if (f !== t && !seen.has(key) && nodes.has(f) && nodes.has(t)) { seen.add(key); out.push({ source: f, target: t, kind: e.relation, props: { pass: k } }); } }
  return { nodes: [...nodes.values()].map(({ at, ...n }) => ({ ...n, props: { ...n.props, at: [...at].sort() } })), edges: out,
    counts: { A: { nodes: Object.keys(L.A.nodes).length, edges: L.A.edges.length }, B: { merges: L.B.merges.length, edges: L.B.edges.length } } };
}
