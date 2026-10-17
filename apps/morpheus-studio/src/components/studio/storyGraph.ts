// Story Atom's graph as the Project tab shows it: who is who, what each node means in words,
// and where each node sits on the canvas, with the moments laid out along one timeline.
import type { StudioEntity, StudioGraphEdge, StudioGraphNode, StudioMoment, StudioView } from '../../types';
import { separate, settle, type ForceBody, type ForceLink } from './graphForce';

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
  mov: 'Movement', state: 'Character state', state_trigger: 'State trigger', speech_tag: 'Speech tag',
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
  { id: 'dialogue', label: 'Dialogue', color: '#c9d6ff', types: ['dlg', 'dlgx', 'speech_tag'] },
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
    else if (DIALOGUE_TYPES.includes(n.type) || n.type === 'speech_tag') continue;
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
    else if (DIALOGUE_TYPES.includes(n.type) || n.type === 'speech_tag') {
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
// Layout: one graph that reads like a map. The more links a node has, the bigger it is and the nearer
// the middle it sits, beside the other big ones; what hangs off it branches outward on longer links, so
// every character, place or prop gathers its own cluster and every kind of node keeps to its own side.
// The moments sit on one straight timeline underneath, with what belongs to each stacked over it.
// Nothing is random: the same graph always settles to the same picture.

export type NodeRole = 'center' | 'hub' | 'satellite' | 'moment' | 'stack' | 'line';
export interface PlacedNode {
  id: string; x: number; y: number; size: number; role: NodeRole;
  /** Links the node has on the graph as shown. */
  degree: number;
  /** The node its cluster gathers round: its biggest owner, or the moment it is stacked over. */
  cluster: string;
  /** What it hangs off: its owner, a neighbour at least twice as linked, or its moment; null for a hub. */
  parent: string | null;
}
export interface GraphLayout {
  placed: Map<string, PlacedNode>;
  timeline: { y: number; axisY: number; x0: number; slot: number; ids: string[] } | null;
  bounds: { minX: number; minY: number; maxX: number; maxY: number };
}

export const NODE_SIZE = { min: 10, max: 84 };

/** A node's diameter from its links: it grows with the square root, so hubs stand out without swallowing the rest. */
export function degreeSize(degree: number): number {
  return Math.round(Math.min(NODE_SIZE.max, Math.max(NODE_SIZE.min, 9 + 6 * Math.sqrt(Math.max(0, degree)))));
}

const STACK_TYPES = ['vw', 'mov'];
const OWNER_KEYS = ['cast_id', 'prop_id', 'location_id', 'loc_id', 'parent_id', 'parent', 'owner', 'place', 'speaker'];
const OWNER_PREFIX: Record<string, string[]> = {
  age: ['cast'], state: ['cast'], state_trigger: ['cast'], arc: ['cast'], dlg: ['cast'], dlgx: ['cast'],
  mode: ['prop'], subloc: ['loc'], cho: ['loc', 'cast'], lore: ['loc', 'prop', 'cast'],
};
/** Which side each kind leans to, in degrees clockwise from the right: the world on the left, the people and what they say
 * over the top, the story top right, places and props on the right. The bottom is left open for the timeline. */
const CATEGORY_ANGLE: Record<GraphCategory, number> = { world: 180, people: 228, dialogue: 268, story: 312, places: 356, props: 36 };
const STACK_SIZE = 10, LINE_SIZE = 16;

type Put = (id: string, x: number, y: number, role: NodeRole, size: number, cluster: string, parent: string | null) => void;
const cmp = (a: string, b: string) => (a < b ? -1 : a > b ? 1 : 0);
/** A stable number in [0, 1) from an id (FNV-1a), for the small offsets that keep equal nodes from landing on one spot. */
function idNoise(id: string): number {
  let h = 2166136261;
  for (let i = 0; i < id.length; i++) { h ^= id.charCodeAt(i); h = Math.imul(h, 16777619); }
  return (h >>> 0) / 4294967296;
}

export function layoutStoryGraph(nodes: StudioGraphNode[], edges: StudioGraphEdge[], moments: StudioMoment[]): GraphLayout {
  const placed = new Map<string, PlacedNode>();
  const sorted = [...nodes].sort((a, b) => cmp(a.id, b.id));
  const byId = new Map(sorted.map((n) => [n.id, n]));
  const links = new Map<string, Set<string>>();
  for (const e of edges) {
    if (e.source === e.target || !byId.has(e.source) || !byId.has(e.target)) continue;
    (links.get(e.source) ?? links.set(e.source, new Set()).get(e.source)!).add(e.target);
    (links.get(e.target) ?? links.set(e.target, new Set()).get(e.target)!).add(e.source);
  }
  const near = new Map(Array.from(links, ([id, s]) => [id, Array.from(s).sort(cmp)]));
  const degree = (id: string) => links.get(id)?.size ?? 0;
  const put: Put = (id, x, y, role, size, cluster, parent) => placed.set(id, { id, x, y, size, role, degree: degree(id), cluster, parent });

  // Moments: one straight line under everything, in story order, evenly spaced.
  const seqOf = new Map(moments.map((m, i) => [m.id, i]));
  const chrs = sorted.filter((n) => n.type === 'chr')
    .sort((a, b) => (seqOf.get(a.id) ?? 1e6) - (seqOf.get(b.id) ?? 1e6) || cmp(a.id, b.id));
  const chrIds = new Set(chrs.map((n) => n.id));
  const slot = chrs.length <= 12 ? 150 : chrs.length <= 30 ? 120 : 96;
  const x0 = (-chrs.length * slot) / 2;
  const slotX = new Map(chrs.map((n, i) => [n.id, x0 + (i + 0.5) * slot]));

  const ownerMoment = (n: StudioGraphNode): string | null => {
    if (DIALOGUE_TYPES.includes(n.type)) return dialogueMoment(n, chrs);
    if (!STACK_TYPES.includes(n.type)) return null;
    const direct = typeof n.fields?.chr_id === 'string' ? (n.fields.chr_id as string) : n.id.match(/chr_\d+/)?.[0] ?? null;
    if (direct && chrIds.has(direct)) return direct;
    return (near.get(n.id) ?? []).find((id) => chrIds.has(id)) ?? null;
  };
  const stacks = new Map<string, StudioGraphNode[]>();
  const free: StudioGraphNode[] = [];
  for (const n of sorted) {
    if (chrIds.has(n.id)) continue;
    const m = ownerMoment(n);
    if (m) (stacks.get(m) ?? stacks.set(m, []).get(m)!).push(n);
    else free.push(n);
  }

  placeFree(free, byId, near, degree, slotX, chrs.length * slot, put);

  let lowest = 160;
  for (const p of placed.values()) lowest = Math.max(lowest, p.y + p.size / 2 + 24);
  let timeline: GraphLayout['timeline'] = null;
  if (chrs.length) {
    // Over each moment, its lines of dialogue in the order they are said, then what the viewer feels and how it moves.
    const rank = (n: StudioGraphNode) => (DIALOGUE_TYPES.includes(n.type) ? 0 : 1);
    const seq = (n: StudioGraphNode) => Number(n.fields?.seq ?? 0);
    const columns = new Map(chrs.map((c) => [c.id, (stacks.get(c.id) ?? [])
      .sort((a, b) => rank(a) - rank(b) || seq(a) - seq(b) || cmp(a.type, b.type) || cmp(a.id, b.id))]));
    const step = (n: StudioGraphNode) => (rank(n) === 0 ? 26 : 22);
    const tallest = Math.max(0, ...Array.from(columns.values()).map((col) => col.reduce((h, n) => h + step(n), 0)));
    const y = lowest + Math.max(110, tallest + 60);
    chrs.forEach((n) => {
      const x = slotX.get(n.id)!;
      put(n.id, x, y, 'moment', Math.min(44, Math.max(24, degreeSize(degree(n.id)))), n.id, null);
      let up = 36;
      for (const s of columns.get(n.id) ?? []) {
        put(s.id, x, y - up, rank(s) === 0 ? 'line' : 'stack', rank(s) === 0 ? LINE_SIZE : STACK_SIZE, n.id, n.id);
        up += step(s);
      }
    });
    timeline = { y, axisY: y + 44, x0, slot, ids: chrs.map((n) => n.id) };
  }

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

/**
 * Everything that is not on the timeline, as clusters. Each node follows its owner (the character a line is said by, the prop a
 * mode belongs to) or else its biggest linked neighbour with at least twice its links, up to a node nothing that big links to:
 * the cluster's hub. Two characters of about the same weight each keep their own cluster. Hubs start near the middle on their kind's side, the biggest closest in; their members fan out from them, the
 * smallest furthest. A force pass then settles it: links pull, every node pushes, big nodes are pulled hard to the middle and
 * small ones only lightly, so the big group together and the small reach out.
 */
function placeFree(
  free: StudioGraphNode[], byId: Map<string, StudioGraphNode>, near: Map<string, string[]>, degree: (id: string) => number,
  slotX: Map<string, number>, timelineWidth: number, put: Put,
) {
  if (!free.length) return;
  const freeIds = new Set(free.map((n) => n.id));
  const center = free.find((n) => n.type === 'syn') ?? null;
  const centerId = center?.id ?? '';
  // Ahead of b when it has more links, then by id: a strict order, so leading never loops.
  const ahead = (a: string, b: string) => degree(b) - degree(a) || cmp(a, b);
  const size = (id: string) => degreeSize(degree(id));

  const owner = (n: StudioGraphNode): string | null => {
    for (const key of OWNER_KEYS) {
      const v = n.fields?.[key];
      if (typeof v === 'string' && v !== n.id && v !== centerId && freeIds.has(v)) return v;
    }
    for (const prefix of OWNER_PREFIX[n.type] ?? []) {
      const linked = (near.get(n.id) ?? []).find((id) => id !== centerId && freeIds.has(id) && byId.get(id)!.type === prefix);
      if (linked) return linked;
      // `age_old_keeper_elder` belongs to `cast_old_keeper` even before anything links them; the longest name wins.
      const named = free.filter((h) => h.type === prefix && h.id !== n.id && n.id.includes(h.id.slice(prefix.length + 1)))
        .sort((a, b) => b.id.length - a.id.length || ahead(a.id, b.id))[0];
      if (named) return named.id;
    }
    return null;
  };
  const biggerNeighbour = (n: StudioGraphNode): string | null => {
    let best: string | null = null;
    for (const m of near.get(n.id) ?? []) {
      if (m === centerId || !freeIds.has(m) || degree(m) < 2 * Math.max(1, degree(n.id))) continue;
      if (!best || ahead(m, best) < 0) best = m;
    }
    return best;
  };
  const parent = new Map<string, string | null>();
  for (const n of free) if (n.id !== centerId) parent.set(n.id, owner(n) ?? biggerNeighbour(n));

  // Follow each node up to its hub. Owners can name each other in a ring; the ring is cut at its biggest member.
  const hubOf = new Map<string, string>();
  if (center) hubOf.set(centerId, centerId);
  for (const n of free) {
    const path: string[] = [];
    let cur = n.id;
    for (;;) {
      const known = hubOf.get(cur);
      if (known) { path.forEach((id) => hubOf.set(id, known)); break; }
      const at = path.indexOf(cur);
      if (at >= 0) {
        const head = path.slice(at).sort(ahead)[0];
        parent.set(head, null);
        path.length = 0;
        cur = n.id;
        continue;
      }
      path.push(cur);
      const up = parent.get(cur);
      if (!up) { path.forEach((id) => hubOf.set(id, cur)); break; }
      cur = up;
    }
  }
  const children = new Map<string, string[]>();
  for (const [id, up] of parent) if (up) (children.get(up) ?? children.set(up, []).get(up)!).push(id);
  for (const list of children.values()) list.sort(ahead);

  const maxDeg = Math.max(1, ...free.map((n) => degree(n.id)));
  const weight = (id: string) => Math.sqrt(degree(id) / maxDeg);
  const spread = 90 + 15 * Math.sqrt(free.length);
  const rad = (deg: number) => (deg * Math.PI) / 180;
  const linkLength = (a: string, b: string) => (size(a) + size(b)) / 2 + 14 + 70 / Math.sqrt(Math.max(1, Math.min(degree(a), degree(b))));

  // Starting places: hubs on their kind's side, the biggest nearest the middle, members fanned out beyond them.
  const start = new Map<string, { x: number; y: number }>();
  if (center) start.set(centerId, { x: 0, y: 0 });
  const hubs = free.filter((n) => n.id !== centerId && !parent.get(n.id));
  const byKind = new Map<GraphCategory, StudioGraphNode[]>();
  for (const h of hubs) { const k = nodeCategory(h.type).id; (byKind.get(k) ?? byKind.set(k, []).get(k)!).push(h); }
  for (const [kind, list] of byKind) {
    list.sort((a, b) => ahead(a.id, b.id));
    const step = Math.min(24, 70 / Math.sqrt(list.length));
    list.forEach((h, k) => {
      const a = rad(CATEGORY_ANGLE[kind] + (k % 2 ? 1 : -1) * Math.ceil(k / 2) * step + (idNoise(h.id) - 0.5) * 6);
      const r = spread * (0.35 + 0.85 * (1 - weight(h.id))) + 12 * Math.sqrt(k);
      start.set(h.id, { x: Math.cos(a) * r, y: Math.sin(a) * r });
    });
  }
  const queue = [...hubs.map((h) => h.id), ...(center ? [centerId] : [])];
  for (let i = 0; i < queue.length; i++) {
    const id = queue[i], at = start.get(id)!;
    const kids = children.get(id) ?? [];
    if (!kids.length) continue;
    const up = parent.get(id);
    const from = up ? start.get(up)! : { x: 0, y: 0 };
    const out = id === centerId ? 0 : Math.atan2(at.y - from.y, at.x - from.x || 1e-6);
    const fan = up ? Math.PI * 0.7 : Math.PI * 1.5;
    const gap = Math.min(fan / kids.length, 0.55);
    kids.forEach((c, k) => {
      const a = out + (k - (kids.length - 1) / 2) * gap + (idNoise(c) - 0.5) * 0.08;
      const r = linkLength(id, c) * (1 + 0.15 * Math.floor(k / 12));
      start.set(c, { x: at.x + Math.cos(a) * r, y: at.y + Math.sin(a) * r });
      queue.push(c);
    });
  }

  const index = new Map(free.map((n, i) => [n.id, i]));
  const bodies: ForceBody[] = free.map((n) => {
    const s = size(n.id), w = weight(n.id), at = start.get(n.id) ?? { x: 0, y: 0 };
    // A big node is pulled hard to the middle; a small one only lightly, toward its kind's side, so it reaches further out.
    // Up and down pull harder than side to side, so the graph spreads wide like the stage and the timeline under it.
    const kCenter = 0.008 + 0.06 * w, kSide = 0.012 * (1 - w);
    const side = rad(CATEGORY_ANGLE[nodeCategory(n.type).id]);
    const sx = Math.cos(side) * spread, sy = Math.sin(side) * spread;
    // A node in moments leans toward where they sit on the timeline, so the graph reads left to right like the story.
    const xs = (near.get(n.id) ?? []).map((id) => slotX.get(id)).filter((v): v is number => v !== undefined);
    const kTime = xs.length ? 0.05 * Math.min(1, xs.length / 3) : 0;
    const tx = xs.length ? (xs.reduce((a, b) => a + b, 0) / xs.length) * 0.8 : 0;
    const kx = kCenter + kSide + kTime, ky = (kCenter + kSide) * 1.6;
    const named = n.id === centerId || (!parent.get(n.id) && !!children.get(n.id)?.length);
    return {
      // A hub is always named, so it keeps room round it for its name.
      x: at.x, y: at.y, r: s / 2 + (named ? 18 : 0), charge: 60 + 2.5 * s,
      kx, ky, gx: (kSide * sx + kTime * tx) / kx, gy: (kSide * sy * 1.6) / ky,
      fixed: n.id === centerId,
    };
  });
  const tree = new Set<string>();
  for (const [id, up] of parent) if (up) tree.add([id, up].sort(cmp).join('::'));
  const pairs = new Set<string>();
  const springs: { a: string; b: string; tree: boolean }[] = [];
  for (const n of free) {
    for (const m of near.get(n.id) ?? []) {
      if (!freeIds.has(m) || m <= n.id) continue;
      const key = `${n.id}::${m}`;
      pairs.add(key);
      springs.push({ a: n.id, b: m, tree: tree.has(key) });
    }
  }
  // An owner with no link to what it owns still holds it close.
  for (const key of tree) if (!pairs.has(key)) { const [a, b] = key.split('::'); springs.push({ a, b, tree: true }); }
  const count = new Map<string, number>();
  for (const s of springs) { count.set(s.a, (count.get(s.a) ?? 0) + 1); count.set(s.b, (count.get(s.b) ?? 0) + 1); }
  // The links inside a cluster hold it together; the links between clusters only lean them toward each other.
  const forceLinks: ForceLink[] = springs.map((s) => ({
    a: index.get(s.a)!, b: index.get(s.b)!, length: linkLength(s.a, s.b) * (s.tree ? 1 : 1.25),
    strength: (s.tree ? 1 : 0.3) / Math.min(count.get(s.a)!, count.get(s.b)!),
  }));
  settle(bodies, forceLinks, { iterations: free.length > 400 ? 200 : 300, pad: 8 });

  // A small graph over a long timeline opens out to span it, more across than down like the stage, instead of huddling in the
  // middle: the clusters move apart, each as one piece, so every group stays as tight as it settled.
  let minX = 0, maxX = 0, minY = 0, maxY = 0;
  for (const b of bodies) {
    minX = Math.min(minX, b.x - b.r); maxX = Math.max(maxX, b.x + b.r);
    minY = Math.min(minY, b.y - b.r); maxY = Math.max(maxY, b.y + b.r);
  }
  const wide = timelineWidth * 0.8;
  const sx = Math.max(1, wide / Math.max(1, maxX - minX)), sy = Math.min(sx, Math.max(1, wide / 1.9 / Math.max(1, maxY - minY)));
  if (sx > 1) {
    const shift = new Map<string, { dx: number; dy: number }>();
    const hubBody = (id: string) => bodies[index.get(hubOf.get(id) ?? id)!];
    for (const n of free) {
      const h = hubOf.get(n.id) ?? n.id;
      if (!shift.has(h)) { const b = hubBody(n.id); shift.set(h, { dx: b.x * (sx - 1), dy: b.y * (sy - 1) }); }
    }
    free.forEach((n, i) => { const d = shift.get(hubOf.get(n.id) ?? n.id)!; bodies[i].x += d.dx; bodies[i].y += d.dy; });
    separate(bodies, 8);
  }

  free.forEach((n, i) => {
    const role: NodeRole = n.id === centerId ? 'center' : !parent.get(n.id) && (children.get(n.id)?.length || degree(n.id) >= 8) ? 'hub' : 'satellite';
    put(n.id, bodies[i].x, bodies[i].y, role, size(n.id), hubOf.get(n.id) ?? n.id, parent.get(n.id) ?? null);
  });
}


/** Where a moment's media has got to: words only, a frame, a clip on its way, or the clip. */
export type MomentState = 'written' | 'frame' | 'rendering' | 'clip';

export function momentStates(moments: StudioMoment[], renderingVideo: boolean): Map<string, MomentState> {
  const firstPending = moments.findIndex((m) => !m.clipUrl);
  return new Map(moments.map((m, i) => [m.id,
    m.clipUrl ? 'clip' : renderingVideo && i === firstPending ? 'rendering' : m.frameUrl ? 'frame' : 'written']));
}

// ---------------------------------------------------------------------------
// Time points. The Laya build's key events (ke_*) carry exact token spans, so they are
// the graph's time axis: beats (scene_*) group them, touches/contains edges say what
// each point brings on stage, and the time bar scopes the graph to a window of them.

/** One tick on the graph's time bar: a key event in story order. */
export interface GraphTimePoint {
  id: string;
  /** span_from token offset — the story-order key. */
  at: number;
  spanTo: number | null;
  /** The beat (scene node) that contains this point, when the graph says so. */
  beat: string | null;
  /** ke_t_012 -> "12". */
  label: string;
  excerpt: string;
}

/** Key events in story order, each tied to its beat where a `contains` edge says so. */
export function graphTimePoints(nodes: StudioGraphNode[], edges: StudioGraphEdge[]): GraphTimePoint[] {
  const typeOf = new Map(nodes.map((n) => [n.id, n.type]));
  const beatOf = new Map<string, string>();
  for (const e of edges) {
    if (e.type === 'contains' && typeOf.get(e.source) === 'scene' && typeOf.get(e.target) === 'ke' && !beatOf.has(e.target)) {
      beatOf.set(e.target, e.source);
    }
  }
  return nodes
    .filter((n) => n.type === 'ke')
    .map((n) => {
      const f = (n.fields ?? {}) as Record<string, unknown>;
      const at = Number(f.span_from);
      const to = Number(f.span_to);
      return {
        id: n.id,
        at: Number.isFinite(at) ? at : Number.MAX_SAFE_INTEGER,
        spanTo: Number.isFinite(to) ? to : null,
        beat: beatOf.get(n.id) ?? null,
        label: n.id.replace(/^ke_t_0*/, '') || n.id,
        excerpt: typeof f.excerpt === 'string' ? f.excerpt : '',
      };
    })
    .sort((a, b) => a.at - b.at || a.id.localeCompare(b.id));
}

/**
 * The nodes inside a window of the time bar (morpheus.chr_window/v1): the window's key
 * events, the beats holding them (the evt_ → beat_ context hop), and every entity a
 * windowed event touches (first degree). A null start scopes nothing (all-time view).
 */
export function timeScopeIds(
  edges: StudioGraphEdge[], points: GraphTimePoint[], start: number | null, size: number,
): Set<string> | null {
  if (start == null || !points.length) return null;
  const lo = Math.max(0, Math.min(start, Math.max(0, points.length - 1)));
  const hi = Math.min(points.length, lo + size);
  const inWindow = new Set(points.slice(lo, hi).map((p) => p.id));
  const visible = new Set<string>(inWindow);
  for (const p of points.slice(lo, hi)) if (p.beat) visible.add(p.beat);
  for (const e of edges) {
    if (e.type !== 'touches') continue;
    if (inWindow.has(e.source)) visible.add(e.target);
    else if (inWindow.has(e.target)) visible.add(e.source);
  }
  return visible;
}

/** Beats in story order with where their first tick sits on the bar, for segment labels. */
export function timeBeats(nodes: StudioGraphNode[], points: GraphTimePoint[]): { id: string; label: string; first: number; count: number }[] {
  const seqOf = new Map(
    nodes.filter((n) => n.type === 'scene').map((n) => [n.id, Number((n.fields ?? {}).seq) || 0]),
  );
  const grouped = new Map<string, { first: number; count: number }>();
  points.forEach((p, i) => {
    if (!p.beat) return;
    const g = grouped.get(p.beat) ?? { first: i, count: 0 };
    g.first = Math.min(g.first, i);
    g.count += 1;
    grouped.set(p.beat, g);
  });
  return Array.from(grouped, ([id, g]) => ({ id, label: `Beat ${seqOf.get(id) ?? ''}`.trim(), ...g }))
    .sort((a, b) => (seqOf.get(a.id) ?? 0) - (seqOf.get(b.id) ?? 0) || a.first - b.first);
}
