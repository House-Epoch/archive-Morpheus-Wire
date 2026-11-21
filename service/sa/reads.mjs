// READS - story_atom_find / node / window / source over the store. Every read returns the verbatim time-point source
// slices of the time points it touches (capped), so the agent always works from the source words.
import { levelOf } from './level_dag.mjs';
import { isTimePoint } from './ids.mjs';
import { currentLinks } from './stale.mjs';
import { loadGraph, STATE_KIND } from './validator.mjs';
import { castBilling, resolveTimeOfDay } from './time_points.mjs';
import { buildStoryMap, compileStoryMap, snapTimePointsToWholeUnits, queryStateAt, flowOf } from './story-map.mjs';
import { foldSameAs, foldedParentEdges, personaOf } from './same-as.mjs';
import { READ_BUDGETS, fitBudget, tokensOf, tpRanges } from './budget.mjs';

export const MAX_NODES = 60;
export const MAX_SLICES = 24;
export const MAX_FIND_SLICES = 8;
const fail = code => { throw new Error(code); };

// Per-project in-memory cache keyed on graph revision fingerprint so repeated reads never re-compile the Story Map
const _storyMapCache = new Map();
function fnv1a(str, h = 2166136261) {
  const s = String(str ?? '');
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}
function computeGraphFingerprint(nodes = [], tps = [], edges = [], sources = []) {
  let h = 2166136261;
  for (const n of nodes) {
    h = fnv1a(`${n.id}:${n.version || 0}:${n.name || ''}:${n.description || ''}:${(n.time_points || []).join(',')}:${(n.media || []).map(m => `${m.media_id || ''}:${m.role || ''}:${m.stale ? 1 : 0}`).join(',')}:${n.fields?._retired ? 1 : 0}:${JSON.stringify(n.fields || {})}|`, h);
  }
  for (const e of edges) {
    h = fnv1a(`${e.child_id ?? e.from_id}->${e.parent_id ?? e.to_id}|`, h);
  }
  for (const t of tps) {
    h = fnv1a(`${t.id}:${t.location || ''}:${(t.cast || []).join(',')}:${(t.props || []).join(',')}:${t.action || ''}:${t.text || ''}:${JSON.stringify(t.dialogue || [])}:${JSON.stringify([t.order, t.source_id, t.source_span])}|`, h);
  }
  for (const s of sources) {
    h = fnv1a(`${JSON.stringify([s.id, s.order, s.format, s.text])}|`, h);
  }
  return `${nodes.length}:${tps.length}:${edges.length}:${sources.length}:${h.toString(36)}`;
}

// A look value may already name its noun ("medium skin", "brown eyes"): the noun is added only when it is missing.
const withNoun = (v, noun) => (new RegExp('\\b' + noun.replace(/s$/, '') + 's?\\b', 'i').test(String(v)) ? String(v) : `${v} ${noun}`);   // "eye colors" names it too
export function invalidateStoryMapCache(project_id = null) {
  if (project_id) _storyMapCache.delete(project_id);
  else _storyMapCache.clear();
}

export function getCachedStoryMap({ project_id, nodes = [], timePoints = [], edges = [], sources = [] }) {
  if (!project_id) return buildStoryMap({ project_id, nodes, timePoints, edges, sources });
  const fp = computeGraphFingerprint(nodes, timePoints, edges, sources);
  const hit = _storyMapCache.get(project_id);
  if (hit && hit.fp === fp) return hit.map;
  const map = buildStoryMap({ project_id, nodes, timePoints, edges, sources });
  _storyMapCache.set(project_id, { fp, map });
  if (_storyMapCache.size > 64) {
    const firstKey = _storyMapCache.keys().next().value;
    if (firstKey !== undefined) _storyMapCache.delete(firstKey);
  }
  return map;
}

function cleanPublicFields(f) {
  if (!f || typeof f !== 'object') return {};
  const out = {};
  for (const [k, v] of Object.entries(f)) {
    if (!k.startsWith('_') && v !== undefined) out[k] = v;
  }
  if (typeof out.notes === 'string' && out.notes.includes('absorbs mention')) {
    const lines = out.notes.split('\n');
    const organic = [];
    const absorbedQuotes = [];
    let absorbedCount = 0;
    for (const line of lines) {
      const m = line.match(/^absorbs mention\s+"[^"]*"\s+(?:at\s+time_point_\d+\s*[:—]|—)\s*"(.*)"\s*$/);
      if (m) {
        absorbedCount++;
        if (m[1].length >= 12) absorbedQuotes.push(m[1].trim());
      } else {
        organic.push(line);
      }
    }
    const uniqueQuotes = [...new Set(absorbedQuotes)].slice(0, 5);
    out.absorbed_mentions_count = absorbedCount;
    if (uniqueQuotes.length) out.absorbed_evidence = uniqueQuotes;
    if (absorbedCount > 5) {
      out.notes = [
        ...organic,
        ...uniqueQuotes.map(q => `evidence: "${q}"`),
        `(+${absorbedCount} absorbed pronoun/alias mentions)`,
      ].filter(Boolean).join('\n');
    }
  }
  if (f._retired !== undefined) {
    Object.defineProperty(out, '_retired', { value: f._retired, enumerable: false, configurable: true });
  }
  return out;
}

const brief = (n, tpToScene = null) => {
  const scenes = tpToScene
    ? [...new Set((n.time_points || []).map(tp => tpToScene.get(tp)).filter(Boolean))]
    : [];
  const f = n.fields || {};
  const traits = [
    f.age ? `age: ${f.age}` : null,
    f.species && f.species !== 'human' ? `species: ${f.species}` : null,
    n.kind !== 'locations' && (f.appearance || f.build || f.face || f.hair || f.hair_color || f.eyes || f.skin)
      ? [
          f.appearance,
          f.build,
          f.face,
          f.hair || (f.hair_color ? withNoun(f.hair_color, 'hair') : null),
          f.eyes ? withNoun(f.eyes, 'eyes') : null,
          f.skin ? withNoun(f.skin, 'skin') : null,
        ].filter(Boolean).filter((p, i, a) => a.indexOf(p) === i).join(', ')
      : null,
    f.wardrobe ? `wardrobe: ${f.wardrobe}` : null,
    f.differences ? `state: ${f.differences}` : null,
    n.kind === 'locations' && (f.setting || f.architecture || f.appearance || f.lighting || f.weather)
      ? [f.appearance, f.architecture, f.setting, f.lighting, f.weather].filter(Boolean).join(', ')
      : null,
  ].filter(Boolean).filter((p, i, a) => a.indexOf(p) === i).join(' · ');
  const semRels = Array.isArray(f._semantic_relations) ? f._semantic_relations : [];
  const ownerRel = semRels.find(r => ['spoken_by', 'done_by', 'held_by', 'worn_by'].includes(r?.relation) && r?.target);
  const owner = ownerRel?.target ?? (Array.isArray(f.worn_by) && f.worn_by.length ? f.worn_by[0] : (typeof f.worn_by === 'string' ? f.worn_by : null));
  return {
    node: n.id,
    kind: n.kind,
    level: n.level,
    name: n.name,
    version: n.version,
    stale: Boolean(n.stale),
    time_points: (n.time_points || []).length,
    ...(n.description ? { description: n.description } : {}),
    ...(traits ? { traits } : {}),
    ...(owner ? { owner } : {}),
    ...(scenes.length ? { scenes } : {}),
  };
};
const slice = t => ({ time_point: t.id, order: t.order, text: t.text });
const cmpNodeId = (a, b) => (a.id < b.id ? -1 : 1);

/**
 * CAST LISTS (read projection, storage unchanged): a base cast node exposes identities[] = itself (is_base) followed by its
 * age variants (identity_of), and each identity exposes states[] = the state nodes whose of_node is that identity.
 * Icon and sheet come only from the identity's own non-state links; a state link never becomes an icon or a sheet.
 * mediaOf(row) returns that row's current links; the default reads the stored node media.
 */
export function castIdentities(base, rows, mediaOf = row => currentLinks(row.media)) {
  const entry = (row, is_base) => {
    const links = mediaOf(row).filter(l => !l.stale && l.role !== 'state');
    const sheet = links.find(l => l.role === 'sheet') ?? links.find(l => l.role === 'reference');
    const icon = links.find(l => l.role === 'icon');
    const states = rows.filter(r => r.kind === STATE_KIND && r.fields?.of_node === row.id).sort(cmpNodeId).map(s => ({
      id: s.id, differences: s.fields?.differences ?? null, time_points: s.time_points || [],
      confirmed: s.fields?.confirmed === true, media_ids: mediaOf(s).filter(l => !l.stale).map(l => l.media_id),
    }));
    return { id: row.id, name: row.name ?? null, age: row.fields?.age ?? null, is_base, sheet_media_id: sheet?.media_id ?? null, icon_media_id: icon?.media_id ?? null, states };
  };
  const ages = rows.filter(r => r.kind === 'characters' && r.fields?.identity_of === base.id && r.id !== base.id).sort(cmpNodeId);
  return [entry(base, true), ...ages.map(r => entry(r, false))];
}

async function timePoints(store, project_id) {
  const tps = await store.list('sa_time_points', { project_id }, { order: 'order.asc' });
  return { tps, byId: new Map(tps.map(t => [t.id, t])) };
}
function range(byId, from, to) {
  const a = from ? byId.get(from) : null, b = to ? byId.get(to) : null;
  if ((from && !a) || (to && !b)) fail('NO_SUCH_TIME_POINT');
  return { lo: a ? a.order : -Infinity, hi: b ? b.order : Infinity };
}
const slicesOf = (ids, byId, limit = MAX_SLICES) => [...new Set(ids)].map(id => byId.get(id)).filter(Boolean).sort((a, b) => a.order - b.order).slice(0, limit).map(slice);

function scoreNodeMatch(n, q, wordRe) {
  if (!q) return 10;
  const idStr = String(n.id || '').toLowerCase();
  const nameStr = String(n.name || '').toLowerCase().trim();
  const aliases = [...(n.same_as_members || []), ...(n.folded_names || [])].map(s => String(s || '').toLowerCase().trim()).filter(Boolean);
  const descStr = String(n.description || '').toLowerCase();
  const rawNotes = String(n.fields?.notes || '');
  const cleanedNotes = rawNotes
    .split('\n')
    .filter(line => !/^(?:absorbs mention|mention time_point_|refers_to time_point_)/i.test(line.trim()))
    .join('\n')
    .toLowerCase();
  const notesStr = cleanedNotes;
  const wardrobeStr = String(n.fields?.wardrobe || n.fields?.differences || '').toLowerCase();

  const isInfoNode = n.kind === 'information';
  const isProseNode = n.kind === 'action' || n.kind === 'dialogue' || isInfoNode;
  if (nameStr === q || idStr === q || idStr === `character_${q}` || idStr === `location_${q}` || idStr === `prop_${q}`) return isInfoNode ? 50 : 100;
  if (aliases.some(a => a === q || a === `character_${q}` || a === `location_${q}`)) return isInfoNode ? 45 : 85;
  if (!isProseNode && wordRe && (wordRe.test(nameStr) || aliases.some(a => wordRe.test(a)))) return 70;
  if (!isProseNode && (nameStr.startsWith(q) || aliases.some(a => a.startsWith(q)))) return 60;
  if (wordRe && (wordRe.test(nameStr) || wordRe.test(descStr) || wordRe.test(notesStr) || wordRe.test(wardrobeStr))) return isInfoNode ? 35 : 45;
  if ([idStr, nameStr, descStr, notesStr, wardrobeStr, ...aliases].some(s => s.includes(q))) return isInfoNode ? 15 : 20;
  return 0;
}

/** find: query matches id / name / description / notes; filter by kind, level, with_nodes, or a time point range (from/to). */
export async function find(store, project_id, { query, q: qArg, kind, level, from, to, with_nodes = null, with_source = false } = {}) {
  const [{ tps, byId }, rawNodes, edges, sources] = await Promise.all([
    timePoints(store, project_id),
    store.list('sa_nodes', { project_id }, { order: 'id.asc' }),
    store.list('sa_edges', { project_id }),
    store.list('sa_sources', { project_id }).catch(() => []),
  ]);
  const { nodes, canonOf } = foldSameAs(rawNodes, [], edges);
  const map = tps.length ? getCachedStoryMap({ project_id, nodes: rawNodes, timePoints: tps, edges, sources }) : null;
  const tpToScene = new Map();
  for (const sc of map?.scenes || []) {
    for (const tpId of sc.time_points || []) tpToScene.set(tpId, sc.scene_id);
  }
  const { lo, hi } = range(byId, from, to);
  const rawQuery = query ?? qArg;
  const q = typeof rawQuery === 'string' ? rawQuery.toLowerCase().trim() : '';
  const escapedQ = q.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const wordRe = q ? new RegExp(`\\b${escapedQ}\\b`, 'i') : null;
  const lvl = level == null ? null : Number(String(level).replace(/^l/i, ''));

  let requiredTps = null;
  if (Array.isArray(with_nodes) && with_nodes.length) {
    for (const rawTargetId of with_nodes) {
      const cid = canonOf(String(rawTargetId || '').trim());
      const targetNode = nodes.find(x => x.id === cid || x.id === rawTargetId);
      const tSet = new Set([
        ...(targetNode?.time_points || []),
        ...(map?.indexes?.where_is?.[cid]?.time_points || []),
      ]);
      requiredTps = requiredTps ? new Set([...requiredTps].filter(tp => tSet.has(tp))) : tSet;
    }
  }

  const scored = [];
  for (const n of nodes) {
    if (kind && n.kind !== kind) continue;
    if (lvl != null && n.level !== lvl) continue;
    if (lo !== -Infinity || hi !== Infinity) {
      const inWin = (n.time_points || []).some(id => { const o = byId.get(id)?.order; return o >= lo && o <= hi; });
      if (!inWin) continue;
    }
    if (requiredTps && !(n.time_points || []).some(id => requiredTps.has(id))) continue;
    const score = scoreNodeMatch(n, q, wordRe);
    if (score > 0) scored.push({ n, score });
  }

  // Rank information nodes last (score 35 whole-word, 15 substring) and cut lower tiers when stronger matches exist:
  // - Tier 1 (score >= 60): Entity name/alias match -> cut description/prose/information matches (< 60)
  // - Tier 2 (score >= 45): Non-information whole-word match -> cut information/substring matches (< 45)
  // - Tier 3 (score >= 35): Information whole-word match -> cut substring matches (< 35)
  const hasEntityMatch = q.length > 0 && scored.some(x => x.score >= 60);
  const hasNonInfoWordMatch = q.length > 0 && scored.some(x => x.score >= 45);
  const hasInfoWordMatch = q.length > 0 && scored.some(x => x.score >= 35);
  const minScore = hasEntityMatch ? 60 : (hasNonInfoWordMatch ? 45 : (hasInfoWordMatch ? 35 : 0));
  const filtered = minScore > 0 ? scored.filter(x => x.score >= minScore) : scored;
  filtered.sort((a, b) => (b.score - a.score) || ((b.n.time_points?.length || 0) - (a.n.time_points?.length || 0)) || cmpNodeId(a.n, b.n));

  const hits = filtered.map(x => x.n);
  const shown = hits.slice(0, MAX_NODES);
  const sliceLimit = with_source ? MAX_SLICES : MAX_FIND_SLICES;

  const directTpIds = [];
  if (q) {
    const normQuote = s => String(s ?? '').toLowerCase().replace(/[“”"‘’']/g, '').replace(/[^a-z0-9\s]+/g, ' ').replace(/\s+/g, ' ').trim();
    const nq = normQuote(q);
    const STOP = new Set(['the', 'and', 'for', 'from', 'with', 'that', 'this', 'does', 'not', 'she', 'her', 'his', 'him', 'you', 'are', 'was', 'were', 'has', 'have', 'had', 'into', 'onto', 'over', 'under', 'then', 'when', 'where', 'what', 'who']);
    const qWords = nq.split(' ').filter(w => w.length >= 3 && !STOP.has(w));
    const qPhrases = [];
    const allWords = nq.split(' ').filter(Boolean);
    for (let i = 0; i + 2 < allWords.length; i++) {
      qPhrases.push(`${allWords[i]} ${allWords[i + 1]} ${allWords[i + 2]}`);
    }
    const tpScored = [];
    for (const t of tps) {
      if (t.order < lo || t.order > hi) continue;
      if (requiredTps && !requiredTps.has(t.id)) continue;
      const dlgText = Array.isArray(t.dialogue)
        ? t.dialogue.map(d => (typeof d === 'string' ? d : `${d?.speaker || ''} ${d?.line || d?.text || ''}`)).join(' ')
        : '';
      const rawText = [t.text, t.action, dlgText].filter(Boolean).join(' ');
      const nt = normQuote(rawText);
      if (!nt) continue;
      let s = 0;
      if (nq && nt.includes(nq)) s = 100;
      else {
        const phraseHits = qPhrases.filter(p => nt.includes(p)).length;
        const wordHits = qWords.filter(w => new RegExp(`\\b${w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\b`).test(nt)).length;
        if (phraseHits > 0) s = 60 + phraseHits * 10 + wordHits * 2;
        else if (qWords.length >= 2 && wordHits >= Math.max(2, Math.ceil(qWords.length * 0.5))) s = 30 + wordHits * 5;
        else if (qWords.length === 1 && wordRe && wordRe.test(rawText)) s = 25;
      }
      if (s > 0) tpScored.push({ id: t.id, score: s, order: t.order });
    }
    tpScored.sort((a, b) => (b.score - a.score) || (a.order - b.order));
    for (const x of tpScored.slice(0, sliceLimit)) directTpIds.push(x.id);
  }

  const combinedTpIds = [...new Set([...directTpIds, ...shown.flatMap(n => n.time_points || [])])];
  return {
    project_id,
    total: hits.length,
    nodes: shown.map(n => brief(n, tpToScene)),
    source: slicesOf(combinedTpIds, byId, sliceLimit),
  };
}

/** node: one node, its born_from parents and children, current media, version count and its source slices. */
export async function readNode(store, project_id, id, { include_inbound = false, full = true, budget = READ_BUDGETS.node } = {}) {
  if (isTimePoint(id)) return readWindow(store, project_id, id, id);
  const [rawNodes, { tps, byId }, allEdges, versions] = await Promise.all([
    store.list('sa_nodes', { project_id }, { includeRetired: true }),
    timePoints(store, project_id),
    store.list('sa_edges', { project_id }),
    store.list('sa_node_versions', { project_id, node_id: id }),
  ]);
  const n = typeof id === 'string' ? rawNodes.find(x => x.id === id) ?? await store.get('sa_nodes', { project_id, id }, { includeRetired: true }) : null;
  if (!n) fail('NO_SUCH_NODE');
  const activeNodes = rawNodes.filter(x => !x.fields?._retired);
  const { nodes: foldedNodes, canonOf } = foldSameAs(activeNodes, [], allEdges);
  const canonId = canonOf(id);
  const folded = foldedNodes.find(x => x.id === canonId) ?? foldedNodes.find(x => x.id === id) ?? null;
  const map = tps.length ? getCachedStoryMap({ project_id, nodes: activeNodes, timePoints: tps, edges: allEdges, sources: [] }) : null;
  const tpToScene = new Map();
  for (const sc of map?.scenes || []) {
    for (const tpId of sc.time_points || []) tpToScene.set(tpId, sc.scene_id);
  }

  const targetMemberIds = new Set([id, canonId, ...(folded?.same_as_members || [])]);
  const up = allEdges.filter(e => e.child_id === id);
  const down = allEdges.filter(e => targetMemberIds.has(e.parent_id));
  const activeIdSet = new Set(activeNodes.map(x => x.id));
  const wardrobeChildren = n.kind === 'characters'
    ? activeNodes
        .filter(w => w.kind === 'wardrobe' && (
          (Array.isArray(w.fields?.worn_by) ? w.fields.worn_by : [w.fields?.worn_by]).some(x => targetMemberIds.has(x)) ||
          (Array.isArray(w.fields?._semantic_relations) && w.fields._semantic_relations.some(r => r?.relation === 'worn_by' && targetMemberIds.has(r.target)))
        ))
        .map(w => w.id)
    : [];
  const children = [...new Set([...down.map(e => e.child_id), ...wardrobeChildren])].filter(cid => activeIdSet.has(cid)).sort();
  const billing = n.kind === 'characters' ? (await castBilling(store, project_id)).find(b => b.node === id) : null;
  const identities = n.kind === 'characters' && !n.fields?.identity_of ? castIdentities(n, activeNodes) : null;
  const mergedTpIds = folded && folded.id === n.id && Array.isArray(folded.time_points) && folded.time_points.length >= (n.time_points || []).length
    ? folded.time_points
    : (n.time_points || []);
  const scenes = [...new Set(mergedTpIds.map(tp => tpToScene.get(tp)).filter(Boolean))];
  const allInbound = [];
  const inboundCounts = {};
  for (const other of activeNodes) {
    for (const r of Array.isArray(other.fields?._semantic_relations) ? other.fields._semantic_relations : []) {
      if (r && targetMemberIds.has(r.target)) {
        const rel = String(r.relation || 'related');
        inboundCounts[rel] = (inboundCounts[rel] || 0) + 1;
        const relTps = Array.isArray(r.time_points) && r.time_points.length ? r.time_points : (other.time_points || []);
        const lastOrder = relTps.reduce((max, tpId) => Math.max(max, byId.get(tpId)?.order ?? -1), -1);
        const rawName = String(other.name || '');
        allInbound.push({
          from_node: other.id,
          from_kind: other.kind,
          from_name: rawName.length > 120 ? `${rawName.slice(0, 117)}...` : rawName,
          relation: rel,
          time_points: include_inbound ? relTps : relTps.slice(-3),
          _lastOrder: lastOrder,
        });
      }
    }
  }
  allInbound.sort((a, b) => (a._lastOrder - b._lastOrder) || a.from_node.localeCompare(b.from_node));
  const cleanInbound = allInbound.map(({ _lastOrder, ...rest }) => rest);
  const recentInbound = cleanInbound.slice(-5).reverse();

  const out = {
    project_id,
    node: {
      ...brief(n, tpToScene),
      retired: Boolean(n.fields?._retired),
      description: n.description,
      fields: cleanPublicFields(n.fields),
      confidence: n.confidence,
      stale_reason: n.stale_reason,
      time_point_ids: n.time_points || [],
      ...(scenes.length ? { scenes } : {}),
      ...(folded?.same_as_members?.length > 1 ? { folded_aliases: folded.same_as_members.filter(m => m !== n.id), folded_names: folded.folded_names || [] } : {}),
      ...(identities ? { identities } : {}),
      ...(currentLinks(n.media).some(l => !l.stale && l.role !== 'state') ? {
        thumbnail_media_id: (
          currentLinks(n.media).find(l => !l.stale && l.role === 'icon') ??
          currentLinks(n.media).find(l => !l.stale && l.role === 'reference') ??
          currentLinks(n.media).find(l => !l.stale && l.role === 'sheet') ??
          currentLinks(n.media).find(l => !l.stale && l.role === 'style_ref') ??
          currentLinks(n.media).find(l => !l.stale && l.role === 'frame') ??
          currentLinks(n.media).find(l => !l.stale && l.role === 'comic_page') ??
          currentLinks(n.media).find(l => !l.stale && l.role !== 'state')
        )?.media_id ?? null,
      } : {}),
    },
    born_from: up.map(e => ({ node: e.parent_id, kind: e.parent_kind, status: e.status })),
    children,
    media: currentLinks(n.media).map(l => ({ media_id: l.media_id, role: l.role, workspace_id: l.workspace_id, time_point: l.time_point, stale: Boolean(l.stale) })),
    versions: versions.length,
    semantic_relations: n.fields?._semantic_relations || [],
    ...(cleanInbound.length ? {
      inbound_relations: {
        total: cleanInbound.length,
        counts: inboundCounts,
        recent: recentInbound,
        ...(include_inbound ? { items: cleanInbound } : {}),
      },
    } : {}),
    ...(billing ? { billing: billing.billing } : {}),
    source: slicesOf(n.time_points || [], byId, MAX_SLICES),
  };
  if (full) return out;
  return compactNode(out, { orderOf: tp => byId.get(tp)?.order ?? NaN, kindOf: cid => activeNodes.find(x => x.id === cid)?.kind ?? 'unknown', budget });
}

/**
 * WP4 node read sized for an LLM (default 3K tokens): time points as ranges, children as counts per kind, the five most recent
 * inbound relations, source slices paged to the budget; a field too large for the budget is named in omitted_fields.
 * Pass full: true (story_atom_node) for every list in full.
 */
function compactNode(out, { orderOf, kindOf, budget }) {
  const { time_point_ids = [], ...node } = out.node;
  const children_by_kind = {};
  for (const c of out.children || []) children_by_kind[kindOf(c)] = (children_by_kind[kindOf(c)] || 0) + 1;
  const { children, source, inbound_relations, ...rest } = out;
  const { scenes: nodeScenes = [], ...nodeRest } = node;
  const base = {
    ...rest,
    node: { ...nodeRest, time_point_count: time_point_ids.length, scene_count: nodeScenes.length },
    children_count: (children || []).length, children_by_kind,
    ...(inbound_relations ? { inbound_relations: { total: inbound_relations.total, counts: inbound_relations.counts, recent: inbound_relations.recent } } : {}),
    full_lists: 'story_atom_node {node, full: true} returns every time point id, child id, inbound relation and field',
  };
  const omitted = [];
  const sizeOf = k => tokensOf(base.node.fields?.[k]);
  while (tokensOf(base) > budget * 0.8 && base.node.fields && Object.keys(base.node.fields).length) {
    const big = Object.keys(base.node.fields).sort((a, b) => sizeOf(b) - sizeOf(a))[0];
    const { [big]: _drop, ...keep } = base.node.fields;
    base.node = { ...base.node, fields: keep };
    omitted.push(big);
  }
  if (omitted.length) base.omitted_fields = omitted;
  // scenes, time point ranges and source slices are paged lists (page.<list>.next_cursor; full: true for all of them)
  const { out: fitted } = fitBudget(base, [{ key: 'scenes', items: nodeScenes }, { key: 'time_point_ranges', items: tpRanges(time_point_ids, orderOf) }, { key: 'source', items: source || [] }], budget);
  return fitted;
}

/** window: the time points from..to with verbatim text and their TIME POINT fields, plus the nodes touching them. */
export async function readWindow(store, project_id, from, to, { snap = false } = {}) {
  const [{ tps: rawTps, byId }, rawNodes, edges, sources] = await Promise.all([
    timePoints(store, project_id),
    store.list('sa_nodes', { project_id }, { order: 'id.asc' }),
    store.list('sa_edges', { project_id }),
    store.list('sa_sources', { project_id }).catch(() => []),
  ]);
  const { nodes, timePoints: tps } = foldSameAs(rawNodes, rawTps, edges);
  const map = rawTps.length ? getCachedStoryMap({ project_id, nodes: rawNodes, timePoints: rawTps, edges, sources }) : null;
  const tpToScene = new Map();
  for (const sc of map?.scenes || []) {
    for (const tpId of sc.time_points || []) tpToScene.set(tpId, sc.scene_id);
  }
  let effFrom = from, effTo = to, snap_info = null;
  if (snap && map) {
    snap_info = snapTimePointsToWholeUnits(map, { from, to });
    if (snap_info.snapped_time_points.length) {
      effFrom = snap_info.snapped_time_points[0];
      effTo = snap_info.snapped_time_points.at(-1);
    }
  }
  const { lo, hi } = range(byId, effFrom, effTo);
  const inRange = tps.filter(t => t.order >= lo && t.order <= hi);
  if (inRange.length > MAX_SLICES * 4) fail('WINDOW_TOO_LARGE');
  const ids = new Set(inRange.map(t => t.id));
  const tod = new Map(resolveTimeOfDay(tps).map(r => [r.time_point, r.time_of_day]));
  const cardByTp = new Map((map?.time_point_cards || []).map(c => [c.time_point, c]));
  const resolvedByTp = new Map((map?.time_points || []).map(r => [r.id, r]));
  const sceneById = new Map((map?.scenes || []).map(s => [s.scene_id, s]));
  return {
    project_id,
    ...(snap_info ? { snap_info } : {}),
    time_points: inRange.map(t => {
      const c = cardByTp.get(t.id);
      const r = resolvedByTp.get(t.id);
      const sc = c?.scene_id ? sceneById.get(c.scene_id) : null;
      return {
        ...slice(t),
        ...(c?.scene_id ? { scene_id: c.scene_id } : {}),
        location: r?.place ?? t.location,
        ...(r?.sublocation ? { sublocation: r.sublocation } : {}),
        ...(t.location && t.location !== (r?.place ?? t.location) ? { stated_location: t.location } : {}),
        cast: r?.cast?.length ? r.cast : (t.cast || []),
        ...(sc?.cast?.length ? { scene_cast: sc.cast } : {}),
        props: r?.props?.length ? r.props : (t.props || []),
        action: r?.resolved_action ?? t.action,
        dialogue: r && Array.isArray(r.dialogue) ? r.dialogue : (t.dialogue || []),
        time_of_day: r?.time_of_day ?? tod.get(t.id),
        source_span: t.source_span,
        ...(c?.card ? { card: c.card } : {}),
      };
    }),
    nodes: nodes.filter(n => (n.time_points || []).some(id => ids.has(id))).slice(0, MAX_NODES * 2).map(n => brief(n, tpToScene)),
  };
}

/** graph: the whole active graph in one read (time points, nodes, born_from parents, semantic facts, counts, story_map). */
export async function readGraph(store, project_id, { mode, include_cards = false, cursor = {}, budget = null } = {}) {
  const [graph, { tps }, sources] = await Promise.all([
    loadGraph(store, project_id),
    timePoints(store, project_id),
    store.list('sa_sources', { project_id }).catch(() => []),
  ]);
  const nodes = [...graph.nodes.values()].sort((a, b) => (a.id < b.id ? -1 : 1));
  const parents = {}, semantic = [], by_kind = {}, edges = [];
  let born_from = 0;
  for (const n of nodes) {
    by_kind[n.kind] = (by_kind[n.kind] || 0) + 1;
    const ps = graph.parents.get(n.id);
    if (ps?.length) {
      parents[n.id] = [...ps];
      born_from += ps.length;
      for (const p of ps) edges.push({ child_id: n.id, parent_id: p, relation: 'born_from' });
    }
    for (const r of Array.isArray(n.fields?._semantic_relations) ? n.fields._semantic_relations : [])
      semantic.push({ node: n.id, relation: r.relation, target: r.target, time_points: r.time_points || [], ...(r.position !== undefined ? { position: r.position } : {}) });
  }
  // Surface folded alias parent links in `folded_parents` and `counts.folded_parent_links` without mutating explicit `parents`/`born_from`
  const folded_parents = {};
  let folded_parent_links = 0;
  for (const fe of foldedParentEdges(nodes, edges)) {
    const cur = folded_parents[fe.child_id] || [];
    if (!cur.includes(fe.parent_id)) {
      folded_parents[fe.child_id] = [...cur, fe.parent_id];
      folded_parent_links += 1;
      edges.push(fe);
    }
  }
  const map = getCachedStoryMap({ project_id, nodes, timePoints: tps, edges, sources });
  const counts = { nodes: nodes.length, by_kind, born_from, folded_parent_links, semantic: semantic.length, scenes: map.scenes.length, board_candidates: map.board_candidates.length };

  if (mode === 'brief') return graphBrief({ project_id, nodes, map, counts, cursor, budget: budget ?? READ_BUDGETS.brief });
  if (mode === 'cards') {
    const tpToScene = new Map();
    for (const sc of map.scenes || []) {
      for (const tpId of sc.time_points || []) tpToScene.set(tpId, sc.scene_id);
    }
    // WP4: cards leave out the per-time-point rows (action, camera, dialogue, narrative voice, time of day, staging information)
    // and the parents map (counts.born_from keeps the number); node cards and scenes are paged to the 8K-token budget.
    const LINE_LEVEL_KINDS = new Set(['action', 'dialogue', 'time_of_day', 'information', 'camera', 'narrative_voice']);
    const cardsBase = {
      project_id,
      mode: 'cards',
      counts,
      cast_roster: map.cast_roster.filter(c => !c.is_extra).map(c => ({ id: c.id, name: c.name, ...(c.billing ? { billing: c.billing } : {}), ...(c.time_points_count ?? c.count ? { count: c.time_points_count ?? c.count } : {}) })),
      location_roster: map.location_roster.map(l => ({ id: l.id, name: l.name, ...(l.sublocations?.length ? { sublocations: l.sublocations.length } : {}) })),
      ...(map.story_compass ? { story_compass: map.story_compass } : {}),
      ...(include_cards ? { time_point_cards: map.time_point_cards } : {}),
    };
    const { out: cardsOut } = fitBudget(cardsBase, [
      { key: 'node_cards', items: nodes.filter(n => !n.fields?._retired && !LINE_LEVEL_KINDS.has(n.kind)).map(n => brief(n, tpToScene)) },
      { key: 'scenes', items: map.scenes.map(toSceneTocItem) },
    ], include_cards ? Infinity : (budget ?? READ_BUDGETS.cards), cursor);
    // No content_text: the model-visible text is this budgeted JSON itself (many hosts show the model only the text block).
    return cardsOut;
  }

  const flowAt = flowOf(nodes);
  const out = {
    project_id,
    time_points: tps.map(t => {
      const fl = flowAt.get(t.id);
      return {
        id: t.id,
        order: t.order,
        text: t.text,
        ...(t.location ? { location: t.location } : {}),
        ...(Array.isArray(t.cast) && t.cast.length ? { cast: t.cast } : {}),
        ...(Array.isArray(t.props) && t.props.length ? { props: t.props } : {}),
        ...(t.action ? { action: t.action } : {}),
        ...(Array.isArray(t.dialogue) && t.dialogue.length ? { dialogue: t.dialogue } : {}),
        ...(t.time_of_day ? { time_of_day: t.time_of_day } : {}),
        ...(t.scene_flow ?? fl?.flow ? { scene_flow: t.scene_flow ?? fl?.flow } : {}),
        ...(t.beat ?? fl?.beat ? { beat: t.beat ?? fl?.beat } : {}),
      };
    }),
    nodes: nodes.map(n => ({ id: n.id, kind: n.kind, level: n.level, name: n.name, version: n.version, description: n.description, fields: n.fields,
      time_points: n.time_points || [], ...(n.fields?._retired ? { retired: true } : {}) })),
    parents,
    ...(folded_parent_links > 0 ? { folded_parents } : {}),
    semantic,
    counts,
  };
  Object.defineProperty(out, 'story_map', {
    value: {

      spoiler_line: map.spoiler_line,
      scenes: map.scenes,
      board_candidates: map.board_candidates,
      time_points: map.time_points,
      time_point_cards: map.time_point_cards,
      cast_roster: map.cast_roster,
      location_roster: map.location_roster,
      indexes: map.indexes,
      output_guides: map.output_guides,
    },
    enumerable: false,
    configurable: true,
    writable: true,
  });
  // one-line text for the MCP content (non-enumerable: the payload travels in structuredContent only)
  Object.defineProperty(out, 'content_text', { value: `Graph ${project_id}: ${tps.length} time points, ${nodes.length} nodes, ${born_from} born_from, ${semantic.length} semantic facts. The full dump is in structured content only; for readable text use mode "brief" or "cards", story_atom_window or story_atom_node.` });
  return out;
}

async function fullStoryMap(store, project_id) {
  const [nodes, timePoints, edges, sources] = await Promise.all([
    store.list('sa_nodes', { project_id }, { order: 'id.asc' }),
    store.list('sa_time_points', { project_id }, { order: 'order.asc' }),
    store.list('sa_edges', { project_id }),
    store.list('sa_sources', { project_id }).catch(() => []),
  ]);
  return getCachedStoryMap({ project_id, nodes, timePoints, edges, sources });
}

/** story_map: compact table of contents (scenes, rosters, spoiler_line, board_ids, story_compass, output_guides) by default; pass include_details: true for full board_candidates, time_points, time_point_cards, and indexes. */
export async function readStoryMap(store, project_id, { include_details = false, include_cards = false, cursor = {}, budget } = {}) {
  const out = await fullStoryMap(store, project_id);
  if (include_details) {
    Object.defineProperty(out, 'content_text', {
      value: `Story map ${project_id}: ${out.scenes.length} scenes, ${out.board_candidates.length} board candidates (${out.total_time_points} time points).`,
    });
    return out;
  }
  const compactSpoiler = out.spoiler_line
    ? {
        cutoff_index: out.spoiler_line.cutoff_index,
        before_time_point: out.spoiler_line.before_time_point,
        safe_count: out.spoiler_line.safe_time_points?.length ?? 0,
        restricted_count: out.spoiler_line.restricted_time_points?.length ?? 0,
      }
    : null;
  const compactBase = {
    project_id: out.project_id,
    total_time_points: out.total_time_points,
    spoiler_line: compactSpoiler,
    board_candidates_count: out.board_candidates.length,
    complete_boards_count: out.board_candidates.filter(b => b.complete_beat).length,
    ...(out.lanes?.length ? { lanes: out.lanes } : {}),
    ...(out.story_compass ? { story_compass: out.story_compass } : {}),
    ...(out.graph_notes?.length ? { graph_notes: out.graph_notes } : {}),
    output_guides: out.output_guides,
    ...(include_cards ? { time_point_cards: out.time_point_cards } : {}),
  };
  // Sized like mode "cards" (8K tokens) and paged the same way (page.<list>.next_cursor); the model-visible text is this JSON.
  const { out: compactOut } = fitBudget(compactBase, [
    { key: 'scenes', items: out.scenes.map(toSceneTocItem) },
    { key: 'cast_roster', items: out.cast_roster.filter(c => !c.is_extra) },
    { key: 'location_roster', items: out.location_roster },
    { key: 'board_ids', items: out.board_candidates.map(b => b.board_id ?? b.candidate_id) },
  ], include_cards ? Infinity : (budget ?? READ_BUDGETS.cards), cursor);
  return compactOut;
}

const toSceneTocItem = s => ({
  scene_id: s.scene_id,
  ...(s.scene_key ? { scene_key: s.scene_key } : {}),
  index: s.index,
  ...(s.scene_heading ? { scene_heading: s.scene_heading } : {}),
  location: s.location,
  location_name: s.location_name,
  ...(s.sublocations?.length ? { sublocations: s.sublocations } : {}),
  time_of_day: s.time_of_day,
  ...(s.lane ? { lane: s.lane } : {}),
  ...(s.lanes?.length > 1 ? { lanes: s.lanes } : {}),
  start_time_point: s.start_time_point,
  end_time_point: s.end_time_point,
  count: s.count,

  cast: s.cast,
  cast_names: s.cast_names,
  props_count: Array.isArray(s.props) ? s.props.length : 0,
  ...(s.transition_from_prev ? { transition_from_prev: s.transition_from_prev } : {}),
  summary: s.summary,
});

/** scenes: first-class scene table of contents (or a single scene with its boards and time-point cards). */
export async function readScenes(store, project_id, { scene_id = null, include_cards = false, include_details = false } = {}) {
  const map = await fullStoryMap(store, project_id);
  if (scene_id) {
    const sc = map.scenes.find(s => s.scene_id === scene_id || String(s.index) === String(scene_id).replace(/^scene_0*/i, ''));
    if (!sc) fail('NO_SUCH_SCENE');
    const boards = map.board_candidates.filter(b => b.scene_id === sc.scene_id);
    const cards = map.time_point_cards.filter(c => c.scene_id === sc.scene_id);
    return {
      project_id,
      scene: sc,
      board_candidates: boards,
      time_point_cards: cards,
    };
  }
  return {
    project_id,
    total_scenes: map.scenes.length,
    total_time_points: map.total_time_points,

    scenes: include_details ? map.scenes : map.scenes.map(toSceneTocItem),
    cast_roster: map.cast_roster.filter(c => !c.is_extra),
    location_roster: map.location_roster,
    ...(include_cards ? { time_point_cards: map.time_point_cards } : {}),
  };
}

/** state_at: point-in-time character look, wardrobe, active states, co-present cast, and dialogue in a scene or time point. */
export async function readStateAt(store, project_id, { node, scene_id = null, time_point = null } = {}) {
  if (!node) fail('NODE_REQUIRED');
  const map = await fullStoryMap(store, project_id);
  const res = queryStateAt(map, { node, scene_id, time_point });
  if (!res) fail('NO_SUCH_NODE');
  return { project_id, ...res, identity_at: await identityAt(store, project_id, res.node, time_point ? [time_point] : (res.scene?.time_points ?? map.scenes?.find(s => s.scene_id === res.query?.scene_id)?.time_points ?? [])) };
}

/**
 * WP1 state_at layers for one character at the given time points: identity (who the audience sees), performer (the body behind it,
 * from persona_of, with physical and whether the reveal has happened by then), wardrobe (outfits worn_by it covering those time
 * points) and states (confirmed, not dropped states of it covering them). Stored values only.
 */
async function identityAt(store, project_id, nodeId, tps) {
  const [rawNodes, rawTps] = await Promise.all([store.list('sa_nodes', { project_id }, { order: 'id.asc' }), store.list('sa_time_points', { project_id })]);
  const { nodes, canonOf } = foldSameAs(rawNodes.filter(n => !n.fields?._retired), []);
  const byId = new Map(nodes.map(n => [n.id, n]));
  const n = byId.get(canonOf(nodeId));
  if (!n || n.kind !== 'characters') return null;
  const at = new Set(tps);
  const order = new Map(rawTps.map(t => [t.id, Number(t.order) || 0]));
  const covers = x => (x.time_points || []).some(t => at.has(t));
  const ids = v => (Array.isArray(v) ? v : typeof v === 'string' && v ? [v] : []);
  const p = personaOf(n, canonOf);
  const perf = p ? byId.get(p.performer) : null;
  const revealed = p?.revealed_at ? (order.get(p.revealed_at) ?? Infinity) <= Math.max(...[...at].map(t => order.get(t) ?? -Infinity)) : false;
  const states = nodes.filter(s => s.kind === 'state' && s.fields?.confirmed === true && s.fields?.dropped !== true && canonOf(s.fields?.of_node) === n.id && covers(s))
    .map(s => ({ node: s.id, differences: s.fields?.differences ?? null, time_points: (s.time_points || []).filter(t => at.has(t)) }));
  const wardrobe = nodes.filter(w => w.kind === 'wardrobe' && ids(w.fields?.worn_by).some(x => canonOf(x) === n.id) && covers(w))
    .map(w => ({ node: w.id, name: w.name ?? null, appearance: w.fields?.appearance ?? w.description ?? null, time_points: (w.time_points || []).filter(t => at.has(t)) }));
  return {
    time_points: [...at],
    identity: { node: n.id, name: n.name ?? null },
    performer: perf ? { node: perf.id, name: perf.name ?? null, physical: p.physical, revealed_at: p.revealed_at, revealed } : null,
    wardrobe, states,
  };
}

/** readiness: pre-generation readiness report across characters, locations, and states. */
export async function readReadiness(store, project_id) {
  const map = await fullStoryMap(store, project_id);
  const { noticeCounts } = await import('./flags.mjs');
  return {
    project_id,
    ...map.indexes.readiness_report,
    notices: await noticeCounts(store, project_id),   // WP4: counts, not flags
  };
}

/** source: the verbatim time-point slices for the given time point ids, in story order. */
export async function readSource(store, project_id, ids) {
  if (!Array.isArray(ids) || !ids.length) fail('TIME_POINTS_REQUIRED');
  if (ids.length > MAX_SLICES * 4) fail('WINDOW_TOO_LARGE');
  const { byId } = await timePoints(store, project_id);
  const missing = ids.filter(id => !byId.has(id));
  if (missing.length) fail('NO_SUCH_TIME_POINT');
  return { project_id, source: [...new Set(ids)].map(id => byId.get(id)).sort((a, b) => a.order - b.order).map(t => ({ ...slice(t), source_span: t.source_span })) };
}

// project overview (navigator / first contact): counts per level, time points, open flags, workspaces, scenes, and start_here
export async function overview(store, project_id) {
  const [nodes, tps, flags, wss, project, edges, sources] = await Promise.all([
    store.list('sa_nodes', { project_id }),
    store.list('sa_time_points', { project_id }),
    store.list('sa_flags', { project_id, status: 'open' }),
    store.list('sa_workspaces', { project_id }),
    store.get('sa_projects', { id: project_id }),
    store.list('sa_edges', { project_id }),
    store.list('sa_sources', { project_id }).catch(() => []),
  ]);
  const levels = {};
  for (const n of nodes) { const l = `l${n.level ?? levelOf(n.kind)}`; levels[l] = (levels[l] || 0) + 1; }
  const map = tps.length ? getCachedStoryMap({ project_id, nodes, timePoints: tps, edges, sources }) : null;
  const storyConfirmedFlag = Boolean(project.story_confirmed_at);
  const rSummary = map?.indexes?.readiness_report?.summary ?? null;

  let phase = 'empty';
  let next_step = project.staging_of ? 'Ingest the source into this staging project with story_atom_start.'
    : 'Stage a source with story_atom_pregraph_stage and ingest it into its staging_project_id with story_atom_start, or write the story with story_atom_change.';
  let recommended_tools = project.staging_of ? ['story_atom_start'] : ['story_atom_pregraph_stage', 'story_atom_start', 'story_atom_change'];
  if (tps.length > 0 && nodes.length === 0) {
    phase = 'ingested_unbuilt';
    next_step = 'Build the Story Atom graph with story_atom_pregraph_start, then poll story_atom_run.';
    recommended_tools = ['story_atom_pregraph_start', 'story_atom_run'];
  } else if (project.staging_of && project.living_stage_completed_at && !project.promoted_at) {
    phase = 'review_staging';
    next_step = 'Review and correct this staging graph (story_atom_audit lens "beat", story_atom_change on this id), then story_atom_pregraph_promote.';
    recommended_tools = ['story_atom_audit', 'story_atom_change', 'story_atom_pregraph_promote'];
  } else if (tps.length > 0 && !project.living_stage_completed_at) {
    phase = 'building_graph';
    next_step = 'Poll the graph build (story_atom_run {run}) until graph_status is satisfied.';
    recommended_tools = ['story_atom_run', 'story_atom_projects'];
  } else if (project.living_stage_completed_at && !storyConfirmedFlag) {
    phase = 'confirm_story';
    next_step = 'Review the scenes and cast_roster below with the person, then confirm the story (story_atom_projects action "confirm_story") or enrich looks (story_atom_enrich_start).';
    recommended_tools = ['story_atom_projects', 'story_atom_enrich_start', 'story_atom_states'];
  } else if (storyConfirmedFlag && (!rSummary?.ready_for_storyboards)) {
    phase = 'references_and_states';
    next_step = 'Confirm character states (story_atom_states action "suggest") and generate style/character/location references before storyboards.';
    recommended_tools = ['story_atom_states', 'story_atom_workspace', 'morpheus_plan_boards'];
  } else if (storyConfirmedFlag) {
    phase = 'storyboards_and_output';
    next_step = 'Plan boards (1 to 6 frames each) from story_map board_candidates, review frames, and render clips.';
    recommended_tools = ['story_atom_projects', 'story_atom_workspace', 'morpheus_plan_boards'];
  }

  const sourceWords = sources.reduce((sum, s) => sum + (Number(s?.word_count) || (typeof s?.text === 'string' ? s.text.trim().split(/\s+/).filter(Boolean).length : 0)), 0);
  const words = sourceWords > 0
    ? sourceWords
    : tps.reduce((sum, t) => sum + (typeof t?.text === 'string' ? t.text.trim().split(/\s+/).filter(Boolean).length : 0), 0);

  return {
    project_id, name: project.name, time_points: tps.length, words, nodes: nodes.length, levels, open_flags: flags.length,
    workspaces: wss.map(w => ({ workspace_id: w.id, name: w.name, output: w.output, time_points: w.time_points.length })),
    current_workspace_id: project.current_workspace_id ?? null,
    living_stage_complete: Boolean(project.living_stage_completed_at),
    story_confirmed: storyConfirmedFlag,
    start_here: {
      phase,
      next_step,
      recommended_tools,
      ...(rSummary ? { readiness: rSummary } : {}),
    },
    ...(map ? {
      story_map_summary: {
        scenes: map.scenes.length,
        board_candidates: map.board_candidates.length,
        board_frames: map.board_candidates.map(b => b.frames),
        spoiler_line: map.spoiler_line?.before_time_point ?? null,
      },
      scenes: map.scenes.map(s => ({
        scene_id: s.scene_id,
        index: s.index,
        location: s.location,
        location_name: s.location_name,
        time_of_day: s.time_of_day,
  ...(s.lane ? { lane: s.lane } : {}),
  ...(s.lanes?.length > 1 ? { lanes: s.lanes } : {}),
        start_time_point: s.start_time_point,
        end_time_point: s.end_time_point,
        count: s.count,
      
        cast_names: s.cast_names,
        summary: s.summary,
      })),
      cast_roster: map.cast_roster.filter(c => !c.is_extra).map(c => ({
        id: c.id,
        name: c.name,
        age: c.age,
        scenes: c.scenes,
        time_point_count: c.time_point_count,
        has_look: c.has_look,
        has_reference: c.has_reference,
      })),
      location_roster: map.location_roster.map(l => ({
        id: l.id,
        name: l.name,
        scenes: l.scenes,
        time_point_count: l.time_point_count,
        has_look: l.has_look,
        has_reference: l.has_reference,
      })),
      ...(map.story_compass ? { story_compass: map.story_compass } : {}),
    } : {}),
  };
}

/**
 * WP4 brief (default 2K tokens): logline, cast with personas, place tree, scene list. The story at a glance; every list is paged
 * (page.<list>.next_cursor) and the rest is one read away (cards, scene, window, node).
 */
function graphBrief({ project_id, nodes, map, counts, cursor = {}, budget }) {
  const live = nodes.filter(n => !n.fields?._retired);
  const byId = new Map(live.map(n => [n.id, n]));
  const { canonOf } = foldSameAs(live, []);
  const firstText = kinds => { for (const k of kinds) { const n = live.find(x => x.kind === k && (x.description || x.name)); if (n) return String(n.description || n.name).slice(0, 300); } return null; };
  const logline = firstText(['plot', 'genre', 'theme', 'events']);
  const personasOf = new Map();
  for (const n of live) { const p = personaOf(n, canonOf); if (p) (personasOf.get(p.performer) ?? personasOf.set(p.performer, []).get(p.performer)).push({ node: n.id, name: n.name, ...(p.physical ? { physical: p.physical } : {}) }); }
  const cast = map.cast_roster.filter(c => !c.is_extra).map(c => {
    const p = personaOf(byId.get(c.id), canonOf);
    return { node: c.id, name: c.name, ...(p ? { persona_of: byId.get(p.performer)?.name ?? p.performer } : {}), ...(personasOf.get(c.id)?.length ? { personas: personasOf.get(c.id).map(x => x.name) } : {}) };
  });
  const locs = live.filter(n => n.kind === 'locations');
  const places = locs.filter(l => !l.fields?.parent || !byId.has(l.fields.parent)).map(l => {
    const rooms = locs.filter(r => r.fields?.parent === l.id).map(r => r.name);
    return { node: l.id, name: l.name, ...(rooms.length ? { rooms } : {}) };
  });
  const scenes = map.scenes.map(sc => ({ scene_id: sc.scene_id, place: sc.location_name ?? sc.location, from: sc.start_time_point, to: sc.end_time_point, ...(sc.time_of_day ? { time_of_day: sc.time_of_day } : {}) }));
  const base = { project_id, mode: 'brief', logline, counts: { nodes: counts.nodes, scenes: counts.scenes, cast: cast.length, places: places.length },
    next: 'mode cards (8K) for node cards; story_atom_projects scenes / story_atom_window for a span; story_atom_node for one node' };
  const { out } = fitBudget(base, [{ key: 'cast', items: cast }, { key: 'places', items: places }, { key: 'scenes', items: scenes }], budget, cursor);
  // No content_text: the model-visible text is this budgeted JSON itself (many hosts show the model only the text block).
  return out;
}
