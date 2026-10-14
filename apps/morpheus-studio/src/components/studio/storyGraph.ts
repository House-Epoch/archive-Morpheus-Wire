// Story Atom's graph as the Project tab shows it: who is who, what each node means in words,
// and where each node sits on the canvas, with the moments laid out along one timeline.
import type { StudioEntity, StudioGraphEdge, StudioGraphNode, StudioMoment, StudioView } from '../../types';

export const STYLE_LABEL: Record<string, string> = {
  chiaroscuro_live: 'Neon noir', live_clear: 'Live action', western_comic: 'Western comic', anime: 'Anime',
};
export const SCOPE_LABEL: Record<string, string> = {
  film: 'Film', short_story: 'Short film', trailer: 'Trailer', music_video: 'Music video', comic: 'Comic',
};

export const GRAPH_TYPE_LABEL: Record<string, string> = {
  syn: 'Synopsis', aes: 'Aesthetic', vis: 'Visual register', cul: 'Culture', spc: 'Species',
  cast: 'Character', age: 'Age', xtr: 'Extra', crd: 'Crowd', loc: 'Location', subloc: 'Sublocation',
  prop: 'Prop', mode: 'Prop mode', dlg: 'Source dialogue', dlgx: 'Dialogue', cho: 'Choreography',
  chr: 'Moment', lane: 'Story lane', rel: 'Relationship', fac: 'Faction', nar: 'Narrative',
  ke: 'Key event', cfl: 'Conflict', thm: 'Theme', lore: 'Lore', arc: 'Character arc', vw: 'Viewpoint',
  mov: 'Movement', state: 'Character state', state_trigger: 'State trigger',
};

/** Story Atom's agents by the name the creator knows them by (pipeline/storyatom/live.py). */
const AGENT_LABEL: Record<string, string> = {
  expand_prompt_agent: 'Expanding the idea', synopsis_agent: 'Synopsis', aesthetic_agent: 'Look',
  visuals_agent: 'Visual language', cultures_agent: 'Cultures', species_agent: 'Species', cast_agent: 'Cast',
  location_agent: 'Places', prop_agent: 'Props', body_roster_agent: 'Extras & crowds', dialogue_agent: 'Dialogue',
  thematic_agent: 'Themes', choreography_agent: 'Choreography', chrono_agent: 'Moments', relation_agent: 'Relationships',
  faction_agent: 'Factions', lore_agent: 'Lore', dlgx_agent: 'Expanded dialogue', arc_agent: 'Arcs', viewer_agent: 'Viewer',
  movement_action_agent: 'Movement', states_agent: 'Wardrobe & states', presence_agent: 'Who is where',
  director: 'Director', director_chat: 'Director',
};

export type GraphCategory = 'people' | 'places' | 'props' | 'world' | 'story' | 'dialogue';

export const GRAPH_CATEGORIES: { id: GraphCategory; label: string; color: string; types: string[] }[] = [
  { id: 'people', label: 'Characters', color: '#f3bf74', types: ['cast', 'age', 'state', 'state_trigger', 'xtr', 'crd', 'arc'] },
  { id: 'places', label: 'Places', color: '#3bd4a0', types: ['loc', 'subloc', 'cho'] },
  { id: 'props', label: 'Props', color: '#9b85ff', types: ['prop', 'mode'] },
  { id: 'world', label: 'World', color: '#65d3ff', types: ['syn', 'aes', 'vis', 'cul', 'spc', 'lore', 'fac'] },
  { id: 'story', label: 'Story', color: '#ff7eb6', types: ['chr', 'lane', 'nar', 'ke', 'cfl', 'thm', 'rel', 'mov', 'vw'] },
  { id: 'dialogue', label: 'Dialogue', color: '#c9d6ff', types: ['dlg', 'dlgx'] },
];

export function nodeCategory(type: string): { id: GraphCategory; label: string; color: string } {
  return GRAPH_CATEGORIES.find((cat) => cat.types.includes(type)) ?? GRAPH_CATEGORIES[3];
}

export function agentLabel(authoredBy: string): string {
  if (!authoredBy) return '';
  return AGENT_LABEL[authoredBy] ?? capitalize(authoredBy.replace(/_agent$/, '').replace(/_/g, ' '));
}

export const DIALOGUE_TYPES = ['dlg', 'dlgx'];

/** A source-line range ("r0016", 16, or [16, 18]) as numbers. */
function sourceRange(extent: unknown): [number, number] | null {
  const num = (v: unknown) => (typeof v === 'number' ? v : typeof v === 'string' ? Number(v.replace(/^r0*/i, '') || NaN) : NaN);
  const parts = Array.isArray(extent) ? extent.map(num) : [num(extent)];
  const ok = parts.filter((v) => Number.isFinite(v));
  return ok.length ? [Math.min(...ok), Math.max(...ok)] : null;
}

/**
 * When a line of dialogue is said: the moment it was written for (`chr_id`), the moment that lists it,
 * or, for a line lifted from the source, the moment whose stretch of the source it falls in.
 */
export function dialogueMoment(line: StudioGraphNode, moments: StudioGraphNode[]): string | null {
  const f = line.fields ?? {};
  const ids = new Set(moments.map((m) => m.id));
  const direct = typeof f.chr_id === 'string' ? f.chr_id : line.id.match(/chr_\d+/)?.[0];
  if (direct && ids.has(direct)) return direct;
  const listing = moments.find((m) => Array.isArray(m.fields?.dialogue) && (m.fields.dialogue as unknown[]).includes(line.id));
  if (listing) return listing.id;
  const range = sourceRange(f.extent);
  if (!range) return null;
  const hit = moments.find((m) => {
    const r = sourceRange(m.fields?.extent);
    return r && r[0] <= range[1] && range[0] <= r[1];
  });
  return hit?.id ?? null;
}

/** Who says a line: a cast member or extra by id, a name the source gives, or the narrator. */
export function dialogueSpeaker(line: StudioGraphNode): { id: string | null; name: string } {
  const f = line.fields ?? {};
  const id = typeof f.speaker === 'string' && /^[a-z]+_/.test(f.speaker) ? f.speaker : null;
  const gap = f.speaker_gap && typeof f.speaker_gap === 'object' ? (f.speaker_gap as Record<string, unknown>).expression : null;
  const named = typeof f.speaker_name === 'string' ? f.speaker_name : typeof f.speaker === 'string' && !id ? f.speaker : typeof gap === 'string' ? gap : '';
  return { id, name: named || (f.mode === 'narration' ? 'Narrator' : '') };
}

/** The words of a line, as written. */
export function dialogueText(line: StudioGraphNode): string {
  const f = line.fields ?? {};
  return String(f.text ?? f.line ?? line.body ?? '').trim();
}

/** Every node the project knows, with the cast, places, props and moments the files hold even before Story Atom writes them. */
export function buildVaultGraph(studio: StudioView): {
  nodes: StudioGraphNode[];
  edges: StudioGraphEdge[];
  entityById: Map<string, StudioEntity>;
} {
  const entityById = new Map<string, StudioEntity>();
  for (const c of studio.cast) entityById.set(c.id, c);
  for (const l of studio.locations) entityById.set(l.id, l);
  for (const p of studio.props) entityById.set(p.id, p);

  const byId = new Map<string, StudioGraphNode>();
  const cover = studio.brief.coverUrl ?? studio.brief.moodboardUrl ?? null;
  for (const raw of studio.authoredGraph ?? []) {
    const entity = entityById.get(raw.id);
    byId.set(raw.id, { ...raw, imageUrl: raw.imageUrl ?? entity?.imageUrl ?? (raw.type === 'syn' ? cover : null) });
  }

  const hasSyn = Array.from(byId.values()).some((n) => n.type === 'syn');
  if (!hasSyn && (studio.brief.name || studio.brief.synopsis || studio.brief.premise || studio.brief.logline)) {
    const briefFields: Record<string, unknown> = {};
    if (studio.brief.synopsis) briefFields.synopsis = studio.brief.synopsis;
    if (studio.brief.premise) briefFields.premise = studio.brief.premise;
    if (studio.brief.look) briefFields.visual_look = studio.brief.look;
    if (studio.brief.notes) briefFields.notes = studio.brief.notes;
    byId.set('syn_main', {
      id: 'syn_main', wave: '1', type: 'syn', title: studio.brief.name || 'Project synopsis', authoredBy: 'director_chat',
      scope: studio.brief.scope, fields: briefFields,
      body: studio.brief.synopsis || studio.brief.logline || studio.brief.premise || '',
      imageUrl: cover,
    });
  }

  const addEntity = (e: StudioEntity, type: string, key: string) => {
    if (byId.has(e.id)) return;
    byId.set(e.id, {
      id: e.id, wave: '2', type, title: e.name || e.id, authoredBy: 'director', scope: studio.brief.scope,
      fields: e.description ? { [key]: e.description } : {}, body: e.description || '', imageUrl: e.imageUrl,
    });
  };
  studio.cast.forEach((c) => addEntity(c, 'cast', 'appearance'));
  studio.locations.forEach((l) => addEntity(l, 'loc', 'atmosphere'));
  studio.props.forEach((p) => addEntity(p, 'prop', 'description'));
  for (const m of studio.moments) {
    if (byId.has(m.id)) continue;
    byId.set(m.id, {
      id: m.id, wave: '3', type: 'chr', title: `Moment ${m.seq}`, authoredBy: 'director', scope: studio.brief.scope,
      fields: { line: m.line }, body: m.line, imageUrl: m.frameUrl,
    });
  }

  // Dialogue the moments carry but the graph has no line for yet becomes lines of its own.
  const momentNodes = Array.from(byId.values()).filter((n) => n.type === 'chr');
  const spoken = new Set(Array.from(byId.values()).filter((n) => DIALOGUE_TYPES.includes(n.type))
    .map((n) => dialogueMoment(n, momentNodes)).filter(Boolean));
  const castByName = new Map(studio.cast.map((c) => [c.name.trim().toLowerCase(), c.id]));
  for (const m of studio.moments) {
    if (spoken.has(m.id)) continue;
    m.dialogue.forEach((d, i) => {
      const id = `dlgx_${m.id}_${String(i + 1).padStart(4, '0')}`;
      if (byId.has(id) || !d.text?.trim()) return;
      const speaker = castByName.get((d.speaker || '').trim().toLowerCase());
      byId.set(id, {
        id, wave: '3.2', type: 'dlgx', title: d.text, authoredBy: 'director', scope: studio.brief.scope,
        fields: { text: d.text, chr_id: m.id, seq: i + 1, ...(speaker ? { speaker } : { speaker_name: d.speaker || '' }) }, body: '',
      });
    });
  }

  const nodes = Array.from(byId.values());
  const seen = new Set<string>();
  const edges: StudioGraphEdge[] = [];
  const addEdge = (source: string, target: string, type: string) => {
    if (!source || !target || source === target || !byId.has(source) || !byId.has(target)) return;
    const pair = [source, target].sort().join('::');
    if (seen.has(pair)) return;
    seen.add(pair);
    edges.push({ source, target, type });
  };
  for (const e of studio.authoredEdges ?? []) addEdge(e.source, e.target, e.type || 'related_to');
  for (const m of studio.moments) {
    for (const cid of m.castIds) addEdge(m.id, cid, 'appears_in');
    for (const lid of m.locationIds) addEdge(m.id, lid, 'located_at');
  }
  for (const n of nodes) {
    for (const ref of mentionedIds(`${JSON.stringify(n.fields ?? {})} ${n.body ?? ''}`)) addEdge(n.id, ref, 'references');
  }
  // A line of dialogue hangs off the moment it is said in and the one who says it.
  const chrs = nodes.filter((n) => n.type === 'chr');
  for (const n of nodes) {
    if (!DIALOGUE_TYPES.includes(n.type)) continue;
    const when = dialogueMoment(n, chrs), who = dialogueSpeaker(n).id;
    if (when) addEdge(n.id, when, 'said_in');
    if (who) addEdge(n.id, who, 'said_by');
  }
  const syn = nodes.find((n) => n.type === 'syn');
  if (syn) {
    for (const n of nodes) if (['cast', 'loc', 'prop', 'aes', 'vis', 'cul', 'spc'].includes(n.type)) addEdge(syn.id, n.id, 'anchors');
  }
  return { nodes, edges, entityById };
}

const ID_PATTERN = /\b(?:cast|loc|subloc|prop|mode|chr|syn|aes|vis|cul|spc|age|state|rel|fac|nar|ke|cfl|thm|lore|arc|dlg|dlgx|cho|lane|xtr|crd|vw|mov)_[a-z0-9_]+\b/gi;

function mentionedIds(text: string): string[] {
  return Array.from(new Set((text.match(ID_PATTERN) ?? []).map((id) => id.toLowerCase())));
}

function capitalize(text: string): string {
  return text ? text[0].toUpperCase() + text.slice(1) : text;
}

function truncate(text: string, max: number): string {
  return text.length > max ? `${text.slice(0, max - 1).trimEnd()}…` : text;
}

function humanizeId(id: string, type: string): string {
  const rest = id.startsWith(`${type}_`) ? id.slice(type.length + 1) : id.split('_').slice(1).join('_') || id;
  return capitalize(rest.replace(/_/g, ' ').trim());
}

const GENERIC_TITLES = new Set([...Object.values(GRAPH_TYPE_LABEL), 'Chronicle moment', 'Relation', 'Viewpoint',
  'Movement and action', 'Character arc', 'Prop mode', 'Story lane', 'Location', 'Character', 'Prop', 'Aesthetic']
  .map((t) => t.toLowerCase()));

/** A readable name for every node: the cast's own names, the moment's line, and a plain name for the rest. */
export function nodeNames(studio: StudioView, nodes: StudioGraphNode[], entityById: Map<string, StudioEntity>): Map<string, string> {
  const names = new Map<string, string>();
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const momentById = new Map(studio.moments.map((m) => [m.id, m]));
  const str = (v: unknown) => (typeof v === 'string' ? v.trim() : '');
  const isId = (v: string) => /^[a-z]+_[a-z0-9_]+$/.test(v);

  // First pass: names that stand on their own.
  for (const n of nodes) {
    const entity = entityById.get(n.id);
    const title = str(n.title);
    if (n.type === 'syn') names.set(n.id, studio.brief.name || title || 'Synopsis');
    else if (entity?.name) names.set(n.id, capitalize(entity.name));
    else if (n.type === 'chr' && momentById.get(n.id)?.line) names.set(n.id, capitalize(momentById.get(n.id)!.line));
    else if (DIALOGUE_TYPES.includes(n.type)) continue;
    else if (str(n.fields?.name) && !['mode', 'age', 'state', 'subloc'].includes(n.type)) names.set(n.id, capitalize(str(n.fields?.name)));
    else if (title && !GENERIC_TITLES.has(title.toLowerCase()) && !['mode', 'age', 'state', 'subloc', 'chr'].includes(n.type) && !isId(title)) names.set(n.id, capitalize(title));
  }
  const nameOf = (id: string) => names.get(id) ?? '';
  const momentNo = (chrId: string) => {
    const m = momentById.get(chrId);
    return m ? String(m.seq).padStart(2, '0') : chrId.replace(/^chr_0*/, '');
  };
  const chrOf = (n: StudioGraphNode) => str(n.fields?.chr_id) || n.id.match(/chr_\d+/)?.[0] || '';
  const ownerOf = (n: StudioGraphNode) => {
    for (const key of ['cast_id', 'prop_id', 'location_id', 'loc_id', 'parent_id', 'owner']) {
      const v = str(n.fields?.[key]);
      if (v && byId.has(v)) return v;
    }
    // `age_old_keeper_elder` belongs to `cast_old_keeper`, `mode_glass_bottle_lifted` to `prop_glass_bottle`.
    const prefix = n.type === 'mode' ? 'prop_' : n.type === 'subloc' ? 'loc_' : 'cast_';
    return Array.from(byId.keys()).find((id) => id.startsWith(prefix) && n.id.includes(id.slice(prefix.length))) ?? '';
  };

  // Second pass: names built from other names.
  for (const n of nodes) {
    if (names.has(n.id)) continue;
    const f = n.fields ?? {};
    const label = GRAPH_TYPE_LABEL[n.type] ?? capitalize(n.type.replace(/_/g, ' '));
    let name = '';
    if (n.type === 'chr') name = capitalize(resolveIds(str(f.line) || n.body || n.title || n.id, names));
    else if (DIALOGUE_TYPES.includes(n.type)) {
      const sp = dialogueSpeaker(n);
      const who = (sp.id && (nameOf(sp.id) || humanizeId(sp.id, sp.id.split('_')[0]))) || sp.name;
      const said = `“${resolveIds(dialogueText(n), names)}”`;
      name = who ? `${who}: ${said}` : said;
    }
    else if (['mode', 'age', 'state', 'subloc'].includes(n.type)) {
      const own = nameOf(ownerOf(n));
      const part = str(f.name) || str(f.band) || str(f.stage) || humanizeId(n.id, n.type);
      name = own ? `${own}, ${part.toLowerCase()}` : capitalize(part);
    } else if (n.type === 'arc') name = nameOf(str(f.cast_id)) ? `${nameOf(str(f.cast_id))}'s arc` : label;
    else if (n.type === 'rel') {
      const a = nameOf(str(f.from)), b = nameOf(str(f.to));
      name = a && b ? `${a} and ${b.replace(/^The /, 'the ')}` : label;
      if (str(f.type)) name += ` · ${str(f.type)}`;
    } else if (n.type === 'vw') name = chrOf(n) ? `What the viewer feels, moment ${momentNo(chrOf(n))}` : label;
    else if (n.type === 'mov') name = chrOf(n) ? `Movement, moment ${momentNo(chrOf(n))}` : label;
    else if (n.type === 'cho') name = str(f.activity) ? truncate(capitalize(resolveIds(str(f.activity), names)), 60) : label;
    else {
      const rest = n.id.replace(/^[a-z]+_/, '');
      name = rest === 'main' || /^\d+$/.test(rest) ? `${label}${/^\d+$/.test(rest) ? ` ${Number(rest)}` : ''}` : humanizeId(n.id, n.type);
    }
    names.set(n.id, name || label);
  }
  return names;
}

/**
 * Replace node ids in authored prose with the names the creator knows. Inside a sentence a long name
 * (a choreography's whole activity, a relationship's two sides) reads as what it is instead, and words
 * the sentence already says before the id are not said twice ("the glowing prop_bottle").
 */
export function resolveIds(text: string, names: Map<string, string>): string {
  return text.replace(ID_PATTERN, (id: string, at: number) => {
    const key = id.toLowerCase(), type = key.split('_')[0];
    const full = names.get(key);
    let name = !full ? key.replace(/^[a-z]+_/, '').replace(/_/g, ' ')
      : full.length > 40 || full.includes(' · ') ? `the ${(GRAPH_TYPE_LABEL[type] ?? type).toLowerCase()}`
      : full.replace(/^The /, 'the ');
    const before = text.slice(0, at).toLowerCase(), words = name.split(' ');
    for (let k = words.length - 1; k > 0; k--) {
      if (before.endsWith(`${words.slice(0, k).join(' ').toLowerCase()} `)) { name = words.slice(k).join(' '); break; }
    }
    return name;
  });
}

const SUMMARY_KEYS: Record<string, string[]> = {
  syn: ['premise', 'changes', 'synopsis'], cast: ['disposition', 'description', 'appearance'], loc: ['description', 'atmosphere'],
  prop: ['description', 'function'], aes: ['register'], vis: ['palette_logic', 'light_behaviour'], cul: ['definition'],
  spc: ['capabilities', 'general'], lore: ['account'], nar: ['spine'], ke: ['weight', 'why'], cfl: ['resolution'],
  thm: ['statement'], cho: ['activity', 'relation'], chr: ['line'], rel: ['statement'], arc: ['to', 'from'],
  mov: ['description'], vw: ['tension'], age: ['build', 'face'], mode: ['appearance', 'cause'], lane: ['name'],
  dlg: ['line'], dlgx: ['text'],
};
const GENERAL_SUMMARY = ['synopsis', 'logline', 'premise', 'statement', 'spine', 'definition', 'description', 'account',
  'register', 'activity', 'appearance', 'line', 'summary', 'text', 'general', 'wants'];
const SKIP_KEYS = new Set(['cid', 'name', 'title', 'grain', 'lane', 'lane_seq', 'first_seen', 'kind', 'attested', 'branch',
  'gender', 'band', 'stage', 'toolAction', 'toolSummary', 'chr_id', 'cast_id', 'prop_id', 'loc_id', 'location_id', 'place',
  'genotype', 'role', 'scale', 'facing', 'from_chr', 'resolution_kind', 'relation', 'type', 'reference_source', 'moments',
  'speaker', 'speaker_name', 'speaker_gap', 'addressee', 'seq', 'mode', 'freedom', 'ambient', 'voice_source', 'tense']);
const FACET_LABEL: Record<string, string> = {
  delivery: 'Delivery', tone: 'Tone', warrant: 'Why it is said', access: 'Whose head it enters', distance: 'Distance',
  grain_check: 'Why it is here', tension: 'What the audience feels', ends_on: 'Ends on', turns_on: 'Turns on',
  not_this: 'Not this', moral_line: 'Will never', under_pressure: 'Under pressure', palette_logic: 'Palette',
  light_behaviour: 'Light', signature_image: 'Signature image', period_characteristics: 'Period', changes: 'What changes',
  costs: 'What it costs', follows: 'Whose eyes', why: 'Why it matters', weight: 'What it carries', account: 'The account',
  residue: 'What it left behind', cost: 'What it costs', visible: 'What we see', to: 'Ends as', from: 'Starts as',
  wants: 'Wants', avoids: 'Avoids', contradiction: 'Contradiction', disposition: 'Disposition', tells: 'Tells',
  appearance: 'Appearance', atmosphere: 'Atmosphere', visual_look: 'Look', notes: 'Notes', performance: 'Performance',
};

const FACET_ORDER = ['contradiction', 'wants', 'moral_line', 'turns_on', 'changes', 'costs', 'ends_on', 'not_this', 'why', 'weight',
  'grain_check', 'tension', 'delivery', 'tone', 'warrant', 'palette_logic', 'light_behaviour', 'signature_image', 'residue', 'from', 'to', 'cost', 'visible',
  'appearance', 'description', 'atmosphere', 'under_pressure', 'tells', 'performance'];
const facetRank = (key: string) => {
  const i = FACET_ORDER.indexOf(key);
  return i < 0 ? FACET_ORDER.length : i;
};

/** What Story Atom understands about a node, in sentences: one lead paragraph and a few labelled facets. */
export function nodeUnderstanding(node: StudioGraphNode, names: Map<string, string>, facetLimit = 4): { summary: string; facets: { key: string; label: string; text: string }[] } {
  const fields = node.fields ?? {};
  const prose = (key: string) => {
    const v = fields[key];
    if (typeof v === 'string' && v.trim().length >= 3) return v.trim();
    if (Array.isArray(v) && v.length && v.every((x) => typeof x === 'string') && (v as string[]).join(' ').length > 24) {
      return (v as string[]).map((x) => x.trim()).join(' · ');
    }
    return '';
  };
  const tidy = (text: string) => capitalize(resolveIds(text, names)).replace(/\s+/g, ' ');
  const keys = [...(SUMMARY_KEYS[node.type] ?? []), ...GENERAL_SUMMARY];
  const summaryKey = keys.find((k) => prose(k).length >= 12) ?? null;
  const summary = summaryKey ? tidy(prose(summaryKey)) : (node.body?.trim() ? tidy(node.body) : '');
  const facets = Object.keys(fields)
    .filter((k) => k !== summaryKey && !SKIP_KEYS.has(k) && !/^(evidence|aliases|extent|span|escalations|edges|tags)$/.test(k))
    .map((k) => ({ key: k, text: prose(k) }))
    .filter((f) => f.text.length >= 20 && !/^[a-z]+_[a-z0-9_]+$/.test(f.text))
    // The facets with a name of their own say the most; the rest follow in the order Story Atom wrote them.
    .sort((a, b) => facetRank(a.key) - facetRank(b.key))
    .slice(0, facetLimit)
    .map((f) => ({ key: f.key, label: FACET_LABEL[f.key] ?? capitalize(f.key.replace(/_/g, ' ')), text: tidy(f.text) }));
  return { summary, facets };
}

/** What the graph says about one moment: why it is in the story, what the audience feels, how it moves. */
export function momentStory(chrId: string, nodes: StudioGraphNode[], names: Map<string, string>): { why: string; feel: string; motion: string } {
  const chr = nodes.find((n) => n.id === chrId);
  const owned = (type: string) => nodes.find((n) => n.type === type && ((n.fields?.chr_id as string) === chrId || n.id.includes(chrId)));
  const text = (v: unknown) => (typeof v === 'string' ? capitalize(resolveIds(v.trim(), names)) : '');
  return {
    why: text(chr?.fields?.grain_check),
    feel: text(owned('vw')?.fields?.tension),
    motion: text(owned('mov')?.fields?.description),
  };
}

// ---------------------------------------------------------------------------
// Layout: the synopsis at the centre, the world around it, characters, places and props on an
// arc above, what belongs to them gathered round them, and every moment on one straight timeline.

export type NodeRole = 'center' | 'hub' | 'world' | 'story' | 'satellite' | 'moment' | 'stack' | 'line';
export interface PlacedNode { id: string; x: number; y: number; size: number; role: NodeRole }
export interface GraphLayout {
  placed: Map<string, PlacedNode>;
  timeline: { y: number; axisY: number; x0: number; slot: number; ids: string[] } | null;
  bounds: { minX: number; minY: number; maxX: number; maxY: number };
}

const HUB_ORDER = ['cast', 'loc', 'prop'];
const WORLD_TYPES = ['aes', 'vis', 'cul', 'spc', 'fac'];
const STACK_TYPES = ['vw', 'mov'];
const STORY_ORDER = ['nar', 'thm', 'cfl', 'ke', 'rel', 'lane'];
const OWNER_PREFIX: Record<string, string[]> = {
  age: ['cast'], state: ['cast'], state_trigger: ['cast'], arc: ['cast'], dlg: ['cast'], dlgx: ['cast'],
  mode: ['prop'], subloc: ['loc'], cho: ['loc', 'cast'], lore: ['loc', 'prop', 'cast'],
};
const SIZE: Record<NodeRole, number> = { center: 88, hub: 60, world: 16, story: 18, satellite: 14, moment: 28, stack: 10, line: 16 };

export function layoutStoryGraph(nodes: StudioGraphNode[], edges: StudioGraphEdge[], moments: StudioMoment[]): GraphLayout {
  const placed = new Map<string, PlacedNode>();
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const adj = new Map<string, string[]>();
  for (const e of edges) {
    (adj.get(e.source) ?? adj.set(e.source, []).get(e.source)!).push(e.target);
    (adj.get(e.target) ?? adj.set(e.target, []).get(e.target)!).push(e.source);
  }
  const put = (id: string, x: number, y: number, role: NodeRole, size = SIZE[role]) => placed.set(id, { id, x, y, size, role });

  const center = nodes.find((n) => n.type === 'syn');
  if (center) put(center.id, 0, 0, 'center');

  // Characters, places and props on an arc over the top, left to right.
  const hubs = nodes.filter((n) => HUB_ORDER.includes(n.type))
    .sort((a, b) => HUB_ORDER.indexOf(a.type) - HUB_ORDER.indexOf(b.type) || a.id.localeCompare(b.id));
  const rx = Math.min(1100, Math.max(380, 330 + hubs.length * 30));
  const ry = rx * 0.55;
  const hubSize = hubs.length > 12 ? 48 : SIZE.hub;
  hubs.forEach((n, i) => {
    const a = ((hubs.length === 1 ? 180 : 160 + 220 * (i + 0.5) / hubs.length) * Math.PI) / 180;
    put(n.id, Math.cos(a) * rx, Math.sin(a) * ry, 'hub', n.type === 'cast' ? hubSize + 4 : hubSize);
  });
  const hubIds = new Set(hubs.map((n) => n.id));

  // Moments: one straight line under everything, in story order, evenly spaced.
  const seqOf = new Map(moments.map((m, i) => [m.id, i]));
  const chrs = nodes.filter((n) => n.type === 'chr')
    .sort((a, b) => (seqOf.get(a.id) ?? 1e6) - (seqOf.get(b.id) ?? 1e6) || a.id.localeCompare(b.id));
  const chrIds = new Set(chrs.map((n) => n.id));

  const ownerHub = (n: StudioGraphNode): string | null => {
    const prefixes = OWNER_PREFIX[n.type];
    if (!prefixes) return null;
    for (const key of ['cast_id', 'prop_id', 'location_id', 'loc_id', 'parent_id', 'owner', 'place', 'speaker']) {
      const v = n.fields?.[key];
      if (typeof v === 'string' && hubIds.has(v)) return v;
    }
    const near = adj.get(n.id) ?? [];
    for (const prefix of prefixes) {
      const hit = near.find((id) => hubIds.has(id) && byId.get(id)?.type === prefix);
      if (hit) return hit;
    }
    // `age_old_keeper_elder` belongs to `cast_old_keeper` even before anything links them.
    for (const prefix of prefixes) {
      const hit = hubs.find((h) => h.type === prefix && n.id.includes(h.id.slice(prefix.length + 1)));
      if (hit) return hit.id;
    }
    return null;
  };
  const ownerMoment = (n: StudioGraphNode): string | null => {
    if (DIALOGUE_TYPES.includes(n.type)) return dialogueMoment(n, chrs);
    if (!STACK_TYPES.includes(n.type)) return null;
    const direct = typeof n.fields?.chr_id === 'string' ? (n.fields.chr_id as string) : n.id.match(/chr_\d+/)?.[0] ?? null;
    if (direct && chrIds.has(direct)) return direct;
    return (adj.get(n.id) ?? []).find((id) => chrIds.has(id)) ?? null;
  };

  const satellites = new Map<string, StudioGraphNode[]>();
  const stacks = new Map<string, StudioGraphNode[]>();
  const world: StudioGraphNode[] = [];
  const story: StudioGraphNode[] = [];
  for (const n of nodes) {
    if (placed.has(n.id) || chrIds.has(n.id)) continue;
    const m = ownerMoment(n);
    if (m) { (stacks.get(m) ?? stacks.set(m, []).get(m)!).push(n); continue; }
    const h = ownerHub(n);
    if (h) { (satellites.get(h) ?? satellites.set(h, []).get(h)!).push(n); continue; }
    if (WORLD_TYPES.includes(n.type) || n.type === 'lore') world.push(n);
    else story.push(n);
  }

  // The world's frame, close over the synopsis.
  world.sort((a, b) => WORLD_TYPES.concat('lore').indexOf(a.type) - WORLD_TYPES.concat('lore').indexOf(b.type) || a.id.localeCompare(b.id));
  const perRow = 7;
  world.forEach((n, i) => {
    const row = Math.floor(i / perRow), inRow = Math.min(perRow, world.length - row * perRow), k = i % perRow;
    const a = ((inRow === 1 ? 270 : 212 + 116 * k / (inRow - 1)) * Math.PI) / 180;
    const r = 150 + row * 70;
    put(n.id, Math.cos(a) * r * 1.3, Math.sin(a) * r, 'world');
  });

  // Narratives, themes, conflicts, key events and relationships ringed between the centre and the arc.
  story.sort((a, b) => {
    const ia = STORY_ORDER.indexOf(a.type), ib = STORY_ORDER.indexOf(b.type);
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib) || a.id.localeCompare(b.id);
  });
  const ringCap = 22;
  story.forEach((n, i) => {
    const ring = Math.floor(i / ringCap), inRing = Math.min(ringCap, story.length - ring * ringCap), k = i % ringCap;
    const a = (2 * Math.PI * (k + 0.5)) / inRing + Math.PI * 0.08;
    const scale = 0.52 + ring * 0.16;
    put(n.id, Math.cos(a) * rx * scale, Math.sin(a) * ry * (scale + 0.12), 'story');
  });

  // What belongs to a character, place or prop fans out away from the centre.
  for (const [hubId, sats] of satellites) {
    const hub = placed.get(hubId)!;
    const out = Math.atan2(hub.y, hub.x || 0.0001);
    sats.sort((a, b) => a.type.localeCompare(b.type) || a.id.localeCompare(b.id));
    const rowCap = 7;
    sats.forEach((n, i) => {
      const row = Math.floor(i / rowCap), inRow = Math.min(rowCap, sats.length - row * rowCap), k = i % rowCap;
      const spread = Math.min(Math.PI * 0.9, 0.42 * inRow);
      const a = out + (inRow === 1 ? 0 : (k / (inRow - 1) - 0.5) * spread);
      const r = hub.size / 2 + 62 + row * 34;
      put(n.id, hub.x + Math.cos(a) * r, hub.y + Math.sin(a) * r, 'satellite');
    });
  }

  relax(placed);

  let lowest = 160;
  for (const p of placed.values()) lowest = Math.max(lowest, p.y + p.size / 2);
  let timeline: GraphLayout['timeline'] = null;
  if (chrs.length) {
    const slot = chrs.length <= 12 ? 150 : chrs.length <= 30 ? 120 : 96;
    // Over each moment, its lines of dialogue in the order they are said, then what the viewer feels and how it moves.
    const rank = (n: StudioGraphNode) => (DIALOGUE_TYPES.includes(n.type) ? 0 : 1);
    const seq = (n: StudioGraphNode) => Number(n.fields?.seq ?? 0);
    const columns = new Map(chrs.map((c) => [c.id, (stacks.get(c.id) ?? [])
      .sort((a, b) => rank(a) - rank(b) || seq(a) - seq(b) || a.type.localeCompare(b.type) || a.id.localeCompare(b.id))]));
    const step = (n: StudioGraphNode) => (rank(n) === 0 ? 26 : 22);
    const tallest = Math.max(0, ...Array.from(columns.values()).map((col) => col.reduce((h, n) => h + step(n), 0)));
    const y = lowest + Math.max(130, tallest + 70);
    const x0 = (-chrs.length * slot) / 2;
    chrs.forEach((n, i) => {
      const x = x0 + (i + 0.5) * slot;
      put(n.id, x, y, 'moment');
      let up = 36;
      for (const s of columns.get(n.id) ?? []) {
        put(s.id, x, y - up, rank(s) === 0 ? 'line' : 'stack');
        up += step(s);
      }
    });
    timeline = { y, axisY: y + 44, x0, slot, ids: chrs.map((n) => n.id) };
  }
  // Anything left (a stack whose moment is gone) joins the story ring's edge.
  for (const n of nodes) if (!placed.has(n.id)) put(n.id, 0, lowest + 40, 'story');

  const bounds = { minX: Infinity, minY: Infinity, maxX: -Infinity, maxY: -Infinity };
  for (const p of placed.values()) {
    bounds.minX = Math.min(bounds.minX, p.x - p.size / 2 - 40);
    bounds.maxX = Math.max(bounds.maxX, p.x + p.size / 2 + 40);
    bounds.minY = Math.min(bounds.minY, p.y - p.size / 2);
    bounds.maxY = Math.max(bounds.maxY, p.y + p.size / 2 + 24);
  }
  if (timeline) {
    bounds.minX = Math.min(bounds.minX, timeline.x0 - 110);
    bounds.maxX = Math.max(bounds.maxX, -timeline.x0 + 20);
    bounds.maxY = Math.max(bounds.maxY, timeline.axisY + 30);
  }
  if (!placed.size) Object.assign(bounds, { minX: -400, minY: -240, maxX: 400, maxY: 240 });
  return { placed, timeline, bounds };
}

/** Push overlapping nodes apart; the centre and the characters, places and props stay put. */
function relax(placed: Map<string, PlacedNode>) {
  const all = Array.from(placed.values());
  const movable = (p: PlacedNode) => p.role === 'world' || p.role === 'story' || p.role === 'satellite';
  const rounds = all.length > 400 ? 16 : 70;
  for (let round = 0; round < rounds; round++) {
    let moved = false;
    for (let i = 0; i < all.length; i++) {
      for (let j = i + 1; j < all.length; j++) {
        const a = all[i], b = all[j];
        const ma = movable(a), mb = movable(b);
        if (!ma && !mb) continue;
        let dx = b.x - a.x, dy = b.y - a.y;
        let d = Math.hypot(dx, dy);
        const min = (a.size + b.size) / 2 + 30;
        if (d >= min) continue;
        if (d < 0.01) { dx = Math.cos(i + j); dy = Math.sin(i + j); d = 1; }
        const push = min - d, ux = dx / d, uy = dy / d;
        if (ma && mb) { a.x -= ux * push / 2; a.y -= uy * push / 2; b.x += ux * push / 2; b.y += uy * push / 2; }
        else if (ma) { a.x -= ux * push; a.y -= uy * push; }
        else { b.x += ux * push; b.y += uy * push; }
        moved = true;
      }
    }
    if (!moved) break;
  }
}

/** Where a moment's media has got to: words only, a frame, a clip on its way, or the clip. */
export type MomentState = 'written' | 'frame' | 'rendering' | 'clip';

export function momentStates(moments: StudioMoment[], renderingVideo: boolean): Map<string, MomentState> {
  const firstPending = moments.findIndex((m) => !m.clipUrl);
  return new Map(moments.map((m, i) => [m.id,
    m.clipUrl ? 'clip' : renderingVideo && i === firstPending ? 'rendering' : m.frameUrl ? 'frame' : 'written']));
}
