// The inspector's story data, in the shape of the MCP lane's draft get_chr_window_graph contract
// (morpheus.chr_window/v1, morpheus-cloud-mcp docs/contracts/chr-window.md). Until the core ships that tool, windows
// are cut here from open_workspace's whole graph; afterwards they come from the tool and the views stay the same.

// The desktop graph's categories and colours (storyGraph.ts GRAPH_CATEGORIES); chr is a Story node.
export const CATEGORIES = [
  { id: 'Characters', color: '#f3bf74', types: ['cast', 'age', 'state', 'state_trigger', 'xtr', 'crd', 'arc'] },
  { id: 'Places', color: '#3bd4a0', types: ['loc', 'subloc', 'cho'] },
  { id: 'Props', color: '#9b85ff', types: ['prop', 'mode'] },
  { id: 'World', color: '#8df0ff', types: ['syn', 'aes', 'vis', 'cul', 'spc', 'lore', 'fac'] },
  { id: 'Story', color: '#ff7eb6', types: ['chr', 'lane', 'nar', 'ke', 'cfl', 'thm', 'rel', 'mov', 'vw', 'scene', 'page', 'cut', 'beat', 'evt', 'panel', 'frame'] },
  { id: 'Dialogue', color: '#c9d6ff', types: ['dlg', 'dlgx', 'speech_tag'] },
];
const CATEGORY_OF = Object.fromEntries(CATEGORIES.flatMap(c => c.types.map(t => [t, c.id])));
export const categoryOf = type => CATEGORY_OF[type] || 'World';
export const COLOR = Object.fromEntries(CATEGORIES.map(c => [c.id, c.color]));

// storyGraph.ts GRAPH_TYPE_LABEL, with the cloud's canonical name for chr.
// Atom class is the inspector band. Leftover v1.5 types classify with the vault kind they became.
const ATOM = {
  lane: 'span', chr: 'point', thm: 'theme', vis: 'setting', aes: 'principles', lore: 'world', cul: 'culture', spc: 'existence',
  ke: 'event', cast: 'character', loc: 'location', fac: 'faction', nar: 'narrative', cfl: 'conflict', vw: 'perspective',
  state: 'wardrobe', rel: 'relationship', mov: 'movement', dlg: 'dialogue', dlgx: 'dialogue',
};
const BAND = {
  span: 'Story', point: 'Story', genre: 'World', theme: 'World', setting: 'World', era: 'World', principles: 'World', tone: 'World',
  world: 'World', culture: 'World', existence: 'World', advancement: 'World', event: 'Story', ambience: 'World', character: 'Characters',
  location: 'Places', prop: 'Props', faction: 'World', narrative: 'Story', goal: 'Story', conflict: 'Story', arc: 'Characters', plot: 'Story',
  perspective: 'Story', wardrobe: 'Characters', relationship: 'Story', color: 'Story', media_style: 'Story', sound: 'Story', progression: 'Story',
  movement: 'Story', dialogue: 'Dialogue',
};
const KIND_LABEL = {
  span: 'Span', point: 'Point', genre: 'Genre', theme: 'Theme', setting: 'Setting', era: 'Era', principles: 'Principles', tone: 'Tone',
  world: 'World', culture: 'Culture', existence: 'Existence', advancement: 'Advancement', event: 'Event', ambience: 'Ambience',
  character: 'Character', location: 'Location', prop: 'Prop', faction: 'Faction', narrative: 'Narrative', goal: 'Goal', conflict: 'Conflict',
  arc: 'Arc', plot: 'Plot', perspective: 'Perspective', wardrobe: 'Wardrobe', relationship: 'Relationship', color: 'Color',
  media_style: 'Media style', sound: 'Sound', progression: 'Progression', movement: 'Movement', dialogue: 'Dialogue',
};
const VAULT_KIND = new Set(Object.keys(KIND_LABEL));
export const atomClass = type => ATOM[type] || type;
export function presentNode(n = {}) {
  const kind = n.kind || n.type;
  const atom = atomClass(kind);
  const vault = VAULT_KIND.has(kind);
  const level = Number.isInteger(n.fields?.level) ? n.fields.level : Number.isInteger(n.level) ? n.level : null;
  return {
    kind, atomClass: atom, level,
    band: BAND[atom] || null,
    label: KIND_LABEL[atom] || null,
    heading: vault ? (level != null ? 'Level ' + level : n.wave != null ? 'Level ' + n.wave : null) : n.wave != null ? 'Wave ' + n.wave : null,
  };
}
export function axisLabel(event) {
  if (/^chr_\d+$/.test(event?.cid || '')) return chrLabel(event.seq);
  return event?.label || event?.title || event?.cid || '';
}

export const TYPE_LABEL = {
  syn: 'Synopsis', aes: 'Aesthetic', vis: 'Visual register', cul: 'Culture', spc: 'Species', cast: 'Character', age: 'Age',
  xtr: 'Extra', crd: 'Crowd', loc: 'Location', subloc: 'Sublocation', prop: 'Prop', mode: 'Prop mode', dlg: 'Source dialogue',
  dlgx: 'Dialogue', cho: 'Choreography', chr: 'CHR event', lane: 'Story lane', rel: 'Relationship', fac: 'Faction',
  nar: 'Narrative', ke: 'Key event', cfl: 'Conflict', thm: 'Theme', lore: 'Lore', arc: 'Character arc', vw: 'Viewpoint',
  mov: 'Movement', state: 'Character state', state_trigger: 'State trigger', speech_tag: 'Speech tag', scene: 'Scene',
  beat: 'Beat', cut: 'Cut', evt: 'Event', page: 'Page', panel: 'Panel', frame: 'Frame',
};

export const WINDOW = 10;
// A node is (project_id, cid, scope); scope is null for shared nodes.
export const keyOf = (cid, scope = null) => (scope || '') + '|' + cid;
const pad2 = n => String(n).padStart(2, '0');
export const chrLabel = seq => 'CHR ' + pad2(seq);
// Projects written before CHR events exist: their scenes and beats stand in on the timeline, in authored order.
const STAND_IN = new Set(['scene', 'beat', 'cut', 'evt', 'page', 'panel', 'frame']);
// One hop from a node in the window to what it belongs to (chr-window.md, Required context).
const OWNER_EDGES = new Set(['belongs_to', 'owns']);
// Association roles that make a moment's frame and its clip (media-associations.md); thumbnail is today's media_id.
const FRAME_ROLES = new Set(['director_board', 'board_cell', 'thumbnail']);
const CLIP_ROLES = new Set(['shot_render', 'thumbnail']);

export const kindOf = asset => (asset?.mime_type || '').split('/')[0];

// Everything the views read about one open_workspace payload, indexed once.
export function storyOf(payload) {
  const nodes = payload.graph.nodes.map((n, at) => {
    const shown = presentNode(n);
    return { ...n, scope: n.scope ?? null, key: keyOf(n.cid, n.scope ?? null), category: n.category || shown.band || categoryOf(n.type), kind: shown.kind, atomClass: shown.atomClass, level: shown.level, at };
  });
  const byKey = new Map(nodes.map(n => [n.key, n]));
  // Edges name their ends as {cid, scope} (the window), from_cid/from_scope (graph exports, scope only when not null)
  // or bare cids (today's view); a cid without a scope resolves to its shared node, else the first node that has it.
  const byCid = new Map();
  for (const n of nodes) if (!byCid.has(n.cid) || n.scope === null) byCid.set(n.cid, n);
  const end = (cid, scope) => (scope !== undefined ? byKey.get(keyOf(cid, scope)) : null) || byCid.get(cid);
  const edges = [];
  for (const e of payload.graph.edges) {
    const a = end(e.from?.cid ?? e.from_cid, e.from?.scope ?? e.from_scope), b = end(e.to?.cid ?? e.to_cid, e.to?.scope ?? e.to_scope);
    if (a && b && a !== b) edges.push({ from: a.key, to: b.key, type: e.type || 'related_to' });
  }
  const adjacency = new Map(nodes.map(n => [n.key, new Set()]));
  const owners = new Map();
  for (const e of edges) {
    adjacency.get(e.from).add(e.to); adjacency.get(e.to).add(e.from);
    if (OWNER_EDGES.has(e.type)) {
      const [owned, owner] = e.type === 'belongs_to' ? [e.from, e.to] : [e.to, e.from];
      if (!owners.has(owned)) owners.set(owned, []);
      owners.get(owned).push(owner);
    }
  }

  const assets = new Map((payload.media || []).map(a => [a.asset_id, a]));
  // Associations: the contract's table when the payload has one, else today's single media_id per node.
  const assocOf = new Map();
  const associations = payload.associations || nodes.filter(n => n.media_id).map(n => ({
    association_id: null, cid: n.cid, scope: n.scope, asset_id: n.media_id, role: 'thumbnail', is_primary_thumbnail: true, sort_order: 0,
  }));
  for (const a of associations) {
    const k = keyOf(a.cid ?? a.node?.cid ?? a.node_cid, a.scope ?? a.node?.scope ?? a.node_scope ?? null);
    if (!assocOf.has(k)) assocOf.set(k, []);
    assocOf.get(k).push(a);
  }
  for (const list of assocOf.values()) list.sort((a, b) => (b.is_primary_thumbnail - a.is_primary_thumbnail) || (a.sort_order - b.sort_order));
  const nodesOf = new Map();
  for (const [k, list] of assocOf) for (const a of list) {
    if (!nodesOf.has(a.asset_id)) nodesOf.set(a.asset_id, []);
    if (byKey.has(k)) nodesOf.get(a.asset_id).push({ key: k, role: a.role, is_primary_thumbnail: a.is_primary_thumbnail, is_stale: Boolean(a.is_stale) });
  }
  // Who speaks each line of dialogue: spoken_by edges (dialogue → cast), or spoken_by in the node's fields.
  const speakers = new Map();
  const speak = (line, cast) => { if (!speakers.has(line)) speakers.set(line, []); speakers.get(line).push(cast); };
  for (const e of edges) if (e.type === 'spoken_by') speak(e.from, e.to);
  for (const n of nodes) {
    const named = n.spoken_by ?? n.fields?.spoken_by;
    for (const cid of [].concat(named || [])) { const cast = byCid.get(cid); if (cast) speak(n.key, cast.key); }
  }

  const pointRank = n => {
    const point = /^point_(\d+)$/.exec(n.cid), chrId = /^chr_(\d+)$/.exec(n.cid);
    if (point) return [0, Number(point[1])];
    if (chrId) return [1, Number(chrId[1])];
    return [2, n.cid];
  };
  const chr = nodes.filter(n => n.atomClass === 'point');
  const standIn = !chr.length;
  // Story order: point_NNNN, then leftover chr_NNNN, then any other point. Stand-ins keep authored order.
  const events = (standIn ? nodes.filter(n => STAND_IN.has(n.type)) : chr).slice().sort((a, b) => {
    if (standIn) return (a.order ?? Infinity) - (b.order ?? Infinity) || a.at - b.at;
    const [ba, na] = pointRank(a), [bb, nb] = pointRank(b);
    if (ba !== bb) return ba - bb;
    if (typeof na === 'number' && typeof nb === 'number' && na !== nb) return na - nb;
    return String(na).localeCompare(String(nb)) || a.at - b.at;
  });
  const indexOf = new Map(events.map((e, i) => [e.key, i]));
  // Every node's CHR indexes across the whole project: what places it on the timeline axis.
  const chrOf = new Map();
  for (const n of nodes) {
    if (indexOf.has(n.key)) continue;
    const list = [...adjacency.get(n.key)].filter(k => indexOf.has(k)).map(k => indexOf.get(k)).sort((a, b) => a - b);
    if (list.length) chrOf.set(n.key, list);
  }
  const primaryOf = k => (assocOf.get(k) || []).map(a => assets.get(a.asset_id)).find(Boolean) || null;
  // The image a node or event shows on the graph: its first ready, current image (primary thumbnail first), else
  // whatever is primary.
  const imageOf = k => (assocOf.get(k) || []).filter(a => !a.is_stale).map(a => assets.get(a.asset_id))
    .find(x => x && x.status === 'ready' && kindOf(x) === 'image') || null;
  // An event's media, as the contract's MomentState: a current clip (a shot_render video), a job still running, a
  // current board or cell (frame), else written. Stale media is not current. A board or clip covers a block of
  // moments; association_meta says which slice of the clip is this one. Today's single media_id counts by kind.
  const media = e => {
    const linked = (assocOf.get(e.key) || []).map(a => ({ a, asset: assets.get(a.asset_id) })).filter(x => x.asset && !x.a.is_stale);
    const ready = linked.filter(x => x.asset.status === 'ready');
    const clip = ready.find(x => kindOf(x.asset) === 'video' && CLIP_ROLES.has(x.a.role));
    const frame = ready.find(x => kindOf(x.asset) === 'image' && FRAME_ROLES.has(x.a.role));
    const pending = linked.some(x => x.asset.status !== 'ready');
    const slice = clip?.a.association_meta || {};
    return {
      clip: clip?.asset || null, frame: frame?.asset || null,
      clip_start_ms: slice.clip_start_ms ?? 0, clip_duration_ms: slice.clip_duration_ms ?? clip?.asset.duration_ms ?? null,
      state: e.media_state || (clip ? 'clip' : pending ? 'rendering' : frame ? 'frame' : 'written'),
    };
  };
  const stateOf = new Map(events.map(e => [e.key, media(e)]));

  return {
    project: payload.project, revision: payload.graph.revision ?? payload.project?.revision ?? 0,
    nodes, byKey, edges, adjacency, owners, speakers, events, indexOf, standIn, chrOf, assets, assocOf, nodesOf, primaryOf, imageOf, stateOf,
    media: payload.media || [],
  };
}

// One window of up to `limit` CHR events and the story that touches them, shaped like get_chr_window_graph.
export function chrWindow(story, { start = 0, limit = WINDOW, anchor = null } = {}) {
  const total = story.events.length;
  const last = Math.max(0, total - limit);
  if (anchor !== null && story.indexOf.has(anchor)) start = story.indexOf.get(anchor) - 4;
  start = Math.min(Math.max(0, start), last);
  const slice = story.events.slice(start, start + limit);
  const inWindow = new Set(slice.map(e => e.key));
  const chosen = new Map();
  for (const e of slice) for (const k of story.adjacency.get(e.key)) {
    if (story.indexOf.has(k)) continue;
    if (!chosen.has(k)) chosen.set(k, { in_window: 'first_degree', chr: [] });
    chosen.get(k).chr.push(story.indexOf.get(e.key));
  }
  // Speakers: the cast named by spoken_by on dialogue in the window, even when a line is their only tie to it.
  for (const k of [...chosen.keys()]) {
    for (const cast of story.speakers.get(k) || []) {
      if (!chosen.has(cast) && !story.indexOf.has(cast)) chosen.set(cast, { in_window: 'speaker', chr: [] });
    }
  }
  for (const k of [...chosen.keys()]) {
    if (chosen.get(k).in_window !== 'first_degree') continue;
    for (const owner of story.owners.get(k) || []) {
      if (!chosen.has(owner) && !story.indexOf.has(owner)) chosen.set(owner, { in_window: 'context', chr: [] });
    }
  }
  // Before the chronology exists, the graph still shows the project's entities as they are added.
  if (!total) for (const n of story.nodes) if (!story.indexOf.has(n.key) && !chosen.has(n.key)) chosen.set(n.key, { in_window: 'first_degree', chr: [] });
  const shown = new Set([...inWindow, ...chosen.keys()]);
  const thumb = k => (story.imageOf?.(k) || story.primaryOf(k))?.asset_id ?? null;
  return {
    kind: 'morpheus.chr_window/v1',
    project_id: story.project?.id,
    project_revision: story.revision,
    stand_in: story.standIn,
    window: {
      start_chr_index: start, limit, total_chr: total, has_prev: start > 0, has_next: start + limit < total,
      chr_cids: slice.map(e => e.cid),
    },
    chr_events: slice.map(e => {
      const m = story.stateOf.get(e.key), index = story.indexOf.get(e.key);
      return {
        node_id: e.node_id ?? null, cid: e.cid, scope: e.scope, type: e.type, index, seq: index + 1, label: e.label, summary: e.summary,
        version: e.version ?? null, is_stale: Boolean(e.is_stale), media_state: m.state,
        frame_asset_id: m.frame?.asset_id ?? null, clip_asset_id: m.clip?.asset_id ?? null,
        image_asset_id: (m.frame && kindOf(m.frame) === 'image' ? m.frame : story.imageOf?.(e.key))?.asset_id ?? null,
      };
    }),
    nodes: [...chosen].map(([k, c]) => {
      const n = story.byKey.get(k), all = story.chrOf.get(k) || [];
      return {
        node_id: n.node_id ?? null, cid: n.cid, scope: n.scope, type: n.type, wave: n.wave, category: n.category, label: n.label,
        summary: n.summary, links: n.links ?? story.adjacency.get(k).size, version: n.version ?? null, is_stale: Boolean(n.is_stale),
        in_window: c.in_window, window_chr_cids: c.chr.sort((a, b) => a - b).map(i => story.events[i].cid),
        chr_span: all.length ? { first_index: all[0], last_index: all[all.length - 1] } : null,
        primary_thumbnail_asset_id: thumb(k),
      };
    }).sort((a, b) => (a.cid < b.cid ? -1 : a.cid > b.cid ? 1 : 0)),
    edges: story.edges.filter(e => shown.has(e.from) && shown.has(e.to)).map(e => {
      const a = story.byKey.get(e.from), b = story.byKey.get(e.to);
      return { from: { cid: a.cid, scope: a.scope }, to: { cid: b.cid, scope: b.scope }, type: e.type };
    }),
    // Every event's media state, for the scrubber (asked of the MCP lane as include_strip).
    strip: story.events.map((e, i) => [i, story.stateOf.get(e.key).state]),
    truncated: false,
  };
}

// The drawer: a node's links across the whole project, not just the window.
export function nodeDetail(story, key) {
  const n = story.byKey.get(key);
  if (!n) return null;
  const chr = (story.chrOf.get(key) || []).map(i => ({ cid: story.events[i].cid, key: story.events[i].key, index: i, seq: i + 1 }));
  const neighbors = story.edges.filter(e => e.from === key || e.to === key).map(e => {
    const other = story.byKey.get(e.from === key ? e.to : e.from);
    return { key: other.key, cid: other.cid, scope: other.scope, type: other.type, label: other.label, category: other.category, edge_type: e.type, direction: e.from === key ? 'out' : 'in' };
  }).filter(x => !story.indexOf.has(x.key));
  const associations = (story.assocOf.get(key) || []).map(a => ({ ...a, asset: story.assets.get(a.asset_id) || null })).filter(a => a.asset);
  return { node: n, chr, neighbors, associations, index: story.indexOf.get(key) ?? null };
}

// The selection the host reads as model context (selection-context.md, morpheus.selection/v1). Never stored.
const clockOf = ms => { const s = Math.round(ms / 1000); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); };

export function selectionPayload(story, sel, win) {
  const node = sel?.key ? story.byKey.get(sel.key) : null;
  const lastSeq = win ? Math.min(win.total_chr, win.start_chr_index + win.limit) : 0;
  const first = win ? story.events[win.start_chr_index] : null;
  const lastEvent = win ? story.events[lastSeq - 1] : null;
  const type = !sel ? 'none' : sel.type;
  const payload = {
    kind: 'morpheus.selection/v1',
    project_id: story.project?.id,
    project_revision: story.project?.revision ?? null,
    selection: {
      type,
      // The core's node_id once it has one; until then scope/cid, which names the node just as uniquely.
      selected_node_id: node ? node.node_id ?? (node.scope || 'shared') + '/' + node.cid : null,
      cid: node?.cid ?? null, scope: node ? node.scope : null, node_type: node?.type ?? null,
      label: node?.label ?? sel?.label ?? null, version: node?.version ?? null, revision_id: node?.revision_id ?? null,
      asset_id: sel?.asset_id ?? null,
      // A moment pinned in the cut: where it is in the whole sequence, and how far into this event's clip.
      time_ms: sel?.time_ms ?? null, offset_ms: sel?.offset_ms ?? null,
    },
    active_chr_window: win ? {
      start_chr_index: win.start_chr_index, limit: win.limit, total_chr: win.total_chr,
      first_cid: first?.cid ?? null, last_cid: lastEvent?.cid ?? null,
    } : null,
    // The project this conversation works on: the chat keeps using it for Morpheus Wire tools until another is picked.
    project: story.project ? { id: story.project.id, name: story.project.name ?? null } : null,
    pinned: Boolean(sel),
    selected_at: new Date().toISOString(),
  };
  const where = first ? '; timeline window ' + chrLabel(win.start_chr_index + 1) + '–' + pad2(lastSeq) + ' of ' + win.total_chr : '';
  const what = !sel ? 'Cleared the selection' : node
    ? 'Selected ' + node.cid + ' (' + (node.scope || 'shared') + (node.version ? ', v' + node.version : '') + ') "' + node.label + '"' + (sel.asset_id ? ' with asset ' + sel.asset_id : '')
    : 'Selected media asset ' + sel.asset_id + (sel.label ? ' "' + sel.label + '"' : '');
  const when = sel?.time_ms != null ? ' at ' + clockOf(sel.time_ms) + ' in the cut' + (sel.offset_ms != null ? ' (' + clockOf(sel.offset_ms) + ' into the clip)' : '') : '';
  const working = story.project ? ' This conversation is working on the project "' + (story.project.name || 'Untitled') + '" (project_id ' + story.project.id + '): use that project_id for Morpheus Wire tools until another project is picked.' : '';
  payload.summary = what + when + ' in ' + (story.project?.name || 'the project') + where + '.' + working;
  return payload;
}
