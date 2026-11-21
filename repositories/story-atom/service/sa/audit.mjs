// GRAPH AUDIT (WP5, spec 2026-11-09): story_atom_audit {project_id, lens} returns CANDIDATES, never edits. Each candidate names the
// nodes, quotes the source slices, says why it was picked and suggests one story_atom_change op; the conversational agent decides,
// confirms with the person and applies it (skills/sa-groom). The candidates come from plain code reads of the stored graph (no model
// call here); they are advice, so a heuristic that is wrong costs a "no", never a change.
//   identity    two characters that look like one person (one name inside the other) and are not linked by same_as or persona_of
//   presence    characters and places that never appear on screen (no time point casts or places them, no staging shows them)
//   place       two places whose names look like one place (one inside the other, same last word, close spelling)
//   wardrobe    outfit nodes that are a bare garment, a count or a sentence fragment, or that nobody wears
//   state       states whose difference is a feeling rather than a look (an emotional beat stored as a visual state)
//   continuity  one person wearing two outfits at the same time point
import { foldSameAs, personaOf } from './same-as.mjs';

//   beat        (asked for by name only) each time point's verbatim text beside what the graph stored for it: place, cast, props
//               with their kinds, worn wardrobe, action and who does it. Organizing only: the agent compares and decides (D4).
export const AUDIT_LENSES = Object.freeze(['identity', 'presence', 'place', 'wardrobe', 'state', 'continuity', 'beat']);
const asIds = v => (Array.isArray(v) ? v : typeof v === 'string' && v ? [v] : []).filter(x => typeof x === 'string');
const words = s => String(s ?? '').toLowerCase().normalize('NFKD').replace(/[^a-z0-9\s]+/g, ' ').split(/\s+/).filter(Boolean);
const compact = s => words(s).filter(w => !['the', 'a', 'an'].includes(w)).join('');
function dice(a, b) {
  const grams = s => { const g = []; for (let i = 0; i < s.length - 1; i++) g.push(s.slice(i, i + 2)); return g; };
  const x = grams(a), y = grams(b); if (!x.length || !y.length) return 0;
  const pool = [...y]; let hit = 0;
  for (const g of x) { const i = pool.indexOf(g); if (i >= 0) { hit++; pool.splice(i, 1); } }
  return (2 * hit) / (x.length + y.length);
}
const GARMENTS = /^(?:(?:a|an|the|one|two|three|four|five|some|another|[a-z]+(?:th|st|nd|rd))\s+)?(?:[a-z]+\s+)?(?:shirt|shirts|coat|coats|jacket|jackets|dress|dresses|hat|hats|shoes|boots|pants|jeans|uniform|uniforms|outfit|outfits|clothes|tie|scarf|sweater|hoodie|apron)s?\.?$/i;
const COUNTED = /^(?:one|two|three|four|five|six|several|a (?:second|third|fourth|fifth))\b|^a fourth\b|\.$/i;
const FEELINGS = /\b(?:angry|anger|sad|sadness|happy|happiness|nervous|anxious|anxiety|afraid|fear|scared|jealous|guilty|guilt|ashamed|shame|embarrassed|hopeful|hope|lonely|heartbroken|in love|relieved|relief|confident|insecure|annoyed|frustrated|bored|excited|calm|upset|hurt feelings|grief|grieving|resentful|suspicious|curious)\b/i;
const LOOKS = /\b(?:wet|soaked|bloody|blood|bruise|bruised|torn|ripped|dirty|muddy|bandage|bandaged|cut|scar|burn|burned|haircut|dyed|makeup|tears on|crying|red-eyed|pale|sweat|sweating|broken|cast on|limp)\b/i;

/** story_atom_audit: the candidates of one lens (or every lens), with their source slices. Read only. */
export async function auditGraph(store, project_id, { lens = null, limit = 50, from = null, to = null } = {}) {
  if (lens && !AUDIT_LENSES.includes(lens)) throw new Error('UNKNOWN_LENS');
  const [rawNodes, rawTps] = await Promise.all([store.list('sa_nodes', { project_id }, { order: 'id.asc' }), store.list('sa_time_points', { project_id }, { order: 'order.asc' })]);
  const live = rawNodes.filter(n => !n.fields?._retired);
  if (lens === 'beat') return beatRows(project_id, live, rawTps, { from, to, limit });
  const { nodes, canonOf } = foldSameAs(live, rawTps);
  const byId = new Map(nodes.map(n => [n.id, n]));
  const tpById = new Map(rawTps.map(t => [t.id, t]));
  const slices = ids => asIds(ids).slice(0, 2).map(id => tpById.get(id)).filter(Boolean).map(t => ({ time_point: t.id, text: t.text }));
  const staged = new Set();
  for (const n of nodes) if (n.fields?.staging && typeof n.fields.staging === 'object') for (const st of Object.values(n.fields.staging)) for (const v of (st?.visible_cast ?? [])) if (v?.id) staged.add(canonOf(v.id));
  const onScreenCast = new Set(rawTps.flatMap(t => asIds(t.cast).map(canonOf)));
  const onScreenPlace = new Set(rawTps.map(t => t.location && canonOf(t.location)).filter(Boolean));
  const chars = nodes.filter(n => n.kind === 'characters'), places = nodes.filter(n => n.kind === 'locations');
  const out = [];
  const want = l => !lens || lens === l;   // 'beat' returned above: it is never part of "all"
  const cand = (l, ns, reason, suggested_op, tps = ns.flatMap(id => byId.get(id)?.time_points ?? [])) =>
    out.push({ lens: l, nodes: ns.map(id => ({ node: id, kind: byId.get(id)?.kind, name: byId.get(id)?.name })), source: slices(tps), reason, suggested_op: { tool: 'story_atom_change', args: { project_id, ...suggested_op } } });

  if (want('identity')) {
    const linked = (a, b) => personaOf(a, canonOf)?.performer === b.id || personaOf(b, canonOf)?.performer === a.id;
    for (let i = 0; i < chars.length; i++) for (let j = i + 1; j < chars.length; j++) {
      const a = chars[i], b = chars[j], wa = words(a.name), wb = words(b.name);
      if (!wa.length || !wb.length || linked(a, b)) continue;
      const [short, long] = wa.length <= wb.length ? [a, b] : [b, a];
      const ws = words(short.name), wl = words(long.name);
      if (ws.length < wl.length && ws.every(w => wl.includes(w)) && ws.some(w => w.length > 2))
        cand('identity', [short.id, long.id], `"${short.name}" is part of "${long.name}": the same person (alias), a persona (persona), or two people (no change)?`, { op: 'alias', node: short.id, target: long.id });
    }
  }
  if (want('presence')) {
    for (const c of chars) if (!onScreenCast.has(c.id) && !staged.has(c.id) && !personaOf(c, canonOf))
      cand('presence', [c.id], `${c.name} is never on screen: no time point casts them and no staging shows them (mentioned only?)`, { op: 'retire', node: c.id, reason: 'mentioned only, never on screen', confirm: false });
    for (const l of places) if (!onScreenPlace.has(l.id) && !places.some(r => canonOf(r.fields?.parent) === l.id && onScreenPlace.has(r.id)))
      cand('presence', [l.id], `${l.name} is never where a time point happens (mentioned only?)`, { op: 'retire', node: l.id, reason: 'mentioned only, never a scene place', confirm: false });
  }
  if (want('place')) {
    for (let i = 0; i < places.length; i++) for (let j = i + 1; j < places.length; j++) {
      const a = places[i], b = places[j], ca = compact(a.name), cb = compact(b.name);
      if (!ca || !cb || canonOf(a.fields?.parent) === b.id || canonOf(b.fields?.parent) === a.id) continue;
      const la = words(a.name).at(-1), lb = words(b.name).at(-1);
      const why = ca.includes(cb) || cb.includes(ca) ? 'one name inside the other'
        : la && la === lb && la.length >= 4 ? `both end in "${la}"`
        : ca.length >= 6 && cb.length >= 6 && (ca.endsWith(cb.slice(-4)) && cb.endsWith(ca.slice(-4))) ? `both end in "${ca.slice(-4)}"`
        : dice(ca, cb) >= 0.7 ? 'close spelling' : null;
      if (why) cand('place', [a.id, b.id], `"${a.name}" and "${b.name}" may be one place (${why}): fold, nest one inside the other, or keep both?`, { op: 'fold', node: a.id, target: b.id, confirm: false });
    }
  }
  if (want('wardrobe')) {
    for (const w of nodes.filter(n => n.kind === 'wardrobe')) {
      const nm = String(w.name ?? '').replace(/^[^:]*:\s*/, '').trim();
      const nobody = !asIds(w.fields?.worn_by).some(id => byId.get(canonOf(id))?.kind === 'characters');
      const bare = GARMENTS.test(nm) || COUNTED.test(nm);
      if (bare || nobody) cand('wardrobe', [w.id], [bare && `"${w.name}" is a bare garment, a count or a fragment, not an outfit`, nobody && 'nobody wears it'].filter(Boolean).join('; '),
        nobody ? { op: 'link', relation: 'worn_by', node: w.id, target: '<character>' } : { op: 'rename', node: w.id, name: '<who: what the outfit is>' });
    }
  }
  if (want('state')) {
    for (const s of nodes.filter(n => n.kind === 'state')) {
      const d = String(s.fields?.differences ?? s.name ?? '');
      if (FEELINGS.test(d) && !LOOKS.test(d))
        cand('state', [s.id], `"${d}" reads as a feeling, not a look: an emotional beat stored as a visual state${s.fields?.confirmed === true ? ' (confirmed)' : ''}`, { op: 'retire', node: s.id, reason: 'an emotional beat, not a visual state', confirm: false });
    }
  }
  if (want('continuity')) {
    for (const c of chars) {
      const outfits = nodes.filter(w => w.kind === 'wardrobe' && asIds(w.fields?.worn_by).some(id => canonOf(id) === c.id));
      for (let i = 0; i < outfits.length; i++) for (let j = i + 1; j < outfits.length; j++) {
        const both = (outfits[i].time_points || []).filter(t => (outfits[j].time_points || []).includes(t));
        if (both.length) cand('continuity', [c.id, outfits[i].id, outfits[j].id], `${c.name} wears "${outfits[i].name}" and "${outfits[j].name}" at the same ${both.length} time point(s)`, { op: 'place', node: outfits[j].id, time_points: both, confirm: false }, both);
      }
    }
  }
  const cap = Math.max(1, Math.min(200, Number(limit) || 50));
  return { project_id, lens: lens ?? 'all', count: out.length, candidates: out.slice(0, cap), ...(out.length > cap ? { more: out.length - cap } : {}),
    how: 'Candidates only: nothing was changed. Read each with the person (skills/sa-groom); apply the ones they agree with through story_atom_change (the suggested_op is a starting point; fill <...> placeholders).' };
}

/**
 * lens beat: one row per time point (from..to, at most `limit`), its verbatim text beside what the graph stored for it.
 * Deterministic organizing only (D4): no row is judged right or wrong. The one note is structural: a props entry whose node
 * is not a prop (a place or an outfit stored as a prop), or a prop that shares its name with an outfit worn at that point.
 */
function beatRows(project_id, live, tps, { from = null, to = null, limit = 50 } = {}) {
  const byId = new Map(live.map(n => [n.id, n]));
  const label = id => { const n = byId.get(id); return n ? { node: id, name: n.name, kind: n.kind } : { node: id, kind: null }; };
  const orderOf = id => tps.find(t => t.id === id)?.order;
  const lo = from ? orderOf(from) : -Infinity, hi = to ? orderOf(to) : Infinity;
  if ((from && lo === undefined) || (to && hi === undefined)) throw new Error('NO_SUCH_TIME_POINT');
  const span = tps.filter(t => t.order >= lo && t.order <= hi);
  const cap = Math.max(1, Math.min(200, Number(limit) || 50));
  const doneBy = new Map(), worn = new Map();
  for (const n of live) {
    for (const r of Array.isArray(n.fields?._semantic_relations) ? n.fields._semantic_relations : []) {
      if (r?.relation !== 'done_by' || typeof r.target !== 'string') continue;
      for (const tp of asIds(r.time_points?.length ? r.time_points : n.time_points)) (doneBy.get(tp) ?? doneBy.set(tp, []).get(tp)).push(byId.get(r.target)?.name ?? r.target);
    }
    if (n.kind === 'wardrobe') for (const tp of asIds(n.time_points)) (worn.get(tp) ?? worn.set(tp, []).get(tp)).push(n);
  }
  const beats = span.slice(0, cap).map(t => {
    const props = asIds(t.props).map(label);
    const outfits = worn.get(t.id) ?? [];
    const outfitWords = outfits.map(w => compact(String(w.name ?? '').replace(/^[^:]*:\s*/, '')));
    const notes = [
      ...props.filter(p => p.kind && p.kind !== 'props').map(p => `props lists ${p.name ?? p.node}, a ${p.kind} node`),
      ...props.filter(p => { const c = compact(p.name); return p.kind === 'props' && c.length >= 3 && outfitWords.some(w => w.length >= 3 && (w.includes(c) || c.includes(w))); })
        .map(p => `prop ${p.name} shares its name with an outfit worn here`),
    ];
    return { time_point: t.id, text: t.text ?? null,
      place: t.location ? label(t.location) : null,
      cast: asIds(t.cast).map(id => byId.get(id)?.name ?? id),
      props, wardrobe_worn: outfits.map(w => w.name),
      action: t.action ?? null, action_by: [...new Set(doneBy.get(t.id) ?? [])],
      ...(notes.length ? { notes } : {}) };
  });
  return { project_id, lens: 'beat', count: span.length, beats, ...(span.length > cap ? { more: span.length - cap, next_from: span[cap].id } : {}),
    how: 'Nothing was judged or changed. For each row, compare place, props, cast and action_by with the text: does the text put this moment here, are these the objects in it, who does the action? Correct what is wrong with story_atom_change (op place / move / link, the time_point form), then read the row again.' };
}
