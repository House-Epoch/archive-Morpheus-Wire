// STORY MAP - the structural Scene & 4-Cell Board Beat layer above raw 25-word time points.
// Groups time points into scenes (anchored to screenplay scene headings when present, or top-level locations with A-B-A
// mention smoothing), evaluates scored 4-cell sliding windows inside each scene, folds same_as and born_from character
// aliases, unifies dialogue ownership across screenplay structure + dialogue nodes + time_point.dialogue, and enforces
// true sentence + dialogue closure for `complete_beat`.
import { foldSameAs, swapMentionsToParent, canonicalSpeakerName, isRoleOrMentionLabel } from './same-as.mjs';
import { resolveTimeOfDay } from './time_points.mjs';
import { topLocation, BOARD_SIZE } from './media.mjs';
import { deliveryOfSpeaker } from './media-inputs.mjs';
import { parseScriptStructure } from './script-structure.mjs';
import { placeKey } from '../../pregraph/skill/merge-rules.mjs';

const clean = v => (typeof v === 'string' && v.trim() ? v.trim() : null);
const asIds = v => (Array.isArray(v) ? v : typeof v === 'string' && v ? [v] : []).filter(x => typeof x === 'string');
const normSpeaker = s => String(s ?? '')
  .replace(/\([^)]*\)/g, '')
  .replace(/\b(v\.?o\.?|o\.?s\.?|voice\s*over|off[- ]?screen)\b/gi, '')
  .trim()
  .toLowerCase();
const normLineKey = s => String(s ?? '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();

const PRONOUN_START_RE = /^(?:he|she|they|him|her|his|their|it)\b/i;

/**
 * Word-safe summary helper: never truncates mid-word.
 */
function safeSummary(text, maxChars = 240) {
  const s = String(text ?? '').replace(/\s+/g, ' ').trim();
  if (!s || s.length <= maxChars) return s;
  // Find the last sentence or word boundary before maxChars, or extend to the end of the current word
  const nextSpace = s.indexOf(' ', maxChars);
  if (nextSpace < 0 || nextSpace - maxChars <= 16) {
    return nextSpace < 0 ? s : s.slice(0, nextSpace).trim();
  }
  const prevSpace = s.lastIndexOf(' ', maxChars);
  return (prevSpace > 0 ? s.slice(0, prevSpace) : s.slice(0, maxChars)).trim();
}

/**
 * Resolves born_from and identity_of character aliases to their canonical root character node id.
 */
export function buildCastRootMap(nodes = [], edges = [], canonOf = x => x) {
  const byId = new Map(nodes.map(n => [n.id, n]));
  const isCast = id => byId.get(id)?.kind === 'characters';
  const order = new Map(nodes.map((n, i) => [n.id, i]));
  const aliasOf = new Map();
  for (const n of nodes) {
    if (n.kind === 'characters' && isCast(n.fields?.identity_of) && n.fields.identity_of !== n.id) {
      aliasOf.set(n.id, canonOf(n.fields.identity_of));
    }
  }
  for (const e of edges) {
    if (e.relation && e.relation !== 'born_from' && e.edge_type && e.edge_type !== 'born_from') continue;
    const child = canonOf(e.child_id ?? e.from_id), parent = canonOf(e.parent_id ?? e.to_id);
    if (child !== parent && isCast(child) && isCast(parent) && !aliasOf.has(child)) aliasOf.set(child, parent);
  }
  const rootOf = id => {
    const cId = canonOf(id);
    if (!isCast(cId)) return cId;
    const path = [], at = new Map();
    let cur = cId;
    while (cur !== undefined && !at.has(cur)) {
      at.set(cur, path.length);
      path.push(cur);
      cur = aliasOf.get(cur);
    }
    if (cur === undefined) return path[path.length - 1];
    return path.slice(at.get(cur)).reduce((a, b) => ((order.get(b) ?? 0) < (order.get(a) ?? 0) ? b : a));
  };
  return rootOf;
}

function normalizeDialogueList(raw, rawNodes = [], edges = []) {
  return (Array.isArray(raw) ? raw : []).map(x => {
    if (typeof x === 'string') {
      const line = x.trim();
      return line ? { line, delivery: 'on_camera' } : null;
    }
    const rawSpk = x?.speaker ? String(x.speaker).trim() : undefined;
    const spk = rawSpk ? canonicalSpeakerName(rawSpk, rawNodes, edges).replace(/\s*\([^)]*\)\s*$/g, '').trim() : undefined;
    const delivery = deliveryOfSpeaker(rawSpk, x?.delivery);
    const line = String(x?.line ?? x?.text ?? '').trim();
    return line ? { ...(spk ? { speaker: spk } : {}), line, delivery, _explicit: Boolean(x?.delivery || x?.speaker) } : null;
  }).filter(Boolean);
}

/**
 * Matches a screenplay heading's `location_name` to the canonical top-level location node in `nodes`.
 */
function matchHeadingToLocationNode(headingLocName, nodes, byId) {
  if (!headingLocName) return null;
  const targetKey = placeKey(headingLocName);
  if (!targetKey) return null;
  const locNodes = nodes.filter(n => n.kind === 'locations' && !n.fields?._retired);
  // 1. Exact placeKey match on node name or folded_names
  for (const n of locNodes) {
    const names = [n.name, ...(n.folded_names || [])].filter(Boolean);
    if (names.some(nm => placeKey(nm) === targetKey)) {
      return topLocation(n.id, byId) ?? n.id;
    }
  }
  // 2. Prefix / suffix / containment match on placeKey
  let best = null, bestScore = 0;
  const tWords = targetKey.split(' ').filter(Boolean);
  for (const n of locNodes) {
    const names = [n.name, ...(n.folded_names || [])].filter(Boolean);
    for (const nm of names) {
      const nk = placeKey(nm);
      if (!nk) continue;
      if (nk.includes(targetKey) || targetKey.includes(nk)) {
        const score = Math.min(nk.length, targetKey.length) + 10;
        if (score > bestScore) { bestScore = score; best = topLocation(n.id, byId) ?? n.id; }
      } else {
        const nWords = nk.split(' ').filter(Boolean);
        const overlap = tWords.filter(w => w.length >= 3 && nWords.includes(w)).length;
        if (overlap >= 1 && overlap === Math.min(tWords.length, nWords.length)) {
          if (overlap > bestScore) { bestScore = overlap; best = topLocation(n.id, byId) ?? n.id; }
        }
      }
    }
  }
  return best;
}

/**
 * Unified Dialogue Resolver:
 * Combines:
 *   1. Deterministic screenplay dialogue blocks from `scriptStructure.dialogue_blocks` (owned once by `start_time_point`,
 *      with `(V.O.)` -> `'voiceover'`, `(O.S.)` -> `'off_screen'`, full unbroken spoken line, and speaker cue).
 *   2. Active `sa_nodes (kind === 'dialogue')` (including live edits via `story_atom_change` to `name`/`line`, `delivery`,
 *      `speaker`, or `spoken_by` semantic relations, and respecting retired `dialogue` nodes).
 *   3. `sa_time_points.dialogue` (including live edits via `time_point` form such as `dialogue: []` or `{ line, speaker, delivery }`).
 * Guarantees:
 *   - Every spoken line is owned ONCE by its starting time point (0 duplicate lines across cells/boards).
 *   - Live edits to `dialogue` nodes or `time_point.dialogue` take immediate precedence.
 */
export function resolveUnifiedDialogue({ orderedTps = [], rawNodes = [], edges = [], scriptStructure = null } = {}) {
  const activeDialogueNodes = rawNodes.filter(n => n?.kind === 'dialogue' && !n.fields?._retired);
  const retiredDialogueNodes = rawNodes.filter(n => n?.kind === 'dialogue' && n.fields?._retired);
  const byId = new Map(rawNodes.map(n => [n.id, n]));
  const tpIndex = new Map(orderedTps.map((t, i) => [t.id, i]));

  // Speaker from `dialogue` node (`fields.speaker` or `spoken_by` semantic relation)
  const speakerOfDialogueNode = n => {
    if (n.fields?.speaker) {
      const spkNode = byId.get(n.fields.speaker);
      const rawName = spkNode?.name ?? n.fields.speaker;
      return canonicalSpeakerName(rawName, rawNodes, edges).replace(/\s*\([^)]*\)\s*$/g, '').trim();
    }
    const rels = Array.isArray(n.fields?._semantic_relations) ? n.fields._semantic_relations : [];
    const spoken = rels.find(r => r?.relation === 'spoken_by' && typeof r.target === 'string');
    if (spoken) {
      const spkNode = byId.get(spoken.target);
      const rawName = spkNode?.name ?? spoken.target;
      return canonicalSpeakerName(rawName, rawNodes, edges).replace(/\s*\([^)]*\)\s*$/g, '').trim();
    }
    return null;
  };

  // Index active and retired dialogue nodes by time point
  const activeNodesByTp = new Map();
  for (const n of activeDialogueNodes) {
    const tps = [...(n.time_points || [])].sort((a, b) => (tpIndex.get(a) ?? 0) - (tpIndex.get(b) ?? 0));
    const startTp = n.fields?.start_time_point && tpIndex.has(n.fields.start_time_point) ? n.fields.start_time_point : tps[0];
    if (!startTp) continue;
    if (!activeNodesByTp.has(startTp)) activeNodesByTp.set(startTp, []);
    activeNodesByTp.get(startTp).push(n);
  }
  const retiredLinesByTp = new Map();
  for (const n of retiredDialogueNodes) {
    const k = normLineKey(n.fields?.line ?? n.name);
    if (!k) continue;
    for (const tpId of n.time_points || []) {
      if (!retiredLinesByTp.has(tpId)) retiredLinesByTp.set(tpId, new Set());
      retiredLinesByTp.get(tpId).add(k);
    }
  }

  const dialogueByTp = new Map(orderedTps.map(t => [t.id, []]));
  const blocks = scriptStructure?.format === 'screenplay' && Array.isArray(scriptStructure?.dialogue_blocks) && scriptStructure.dialogue_blocks.length > 0
    ? scriptStructure.dialogue_blocks
    : null;

  if (blocks) {
    // Group deterministic screenplay blocks by start_time_point
    const blocksByStartTp = new Map();
    for (const b of blocks) {
      if (!blocksByStartTp.has(b.start_time_point)) blocksByStartTp.set(b.start_time_point, []);
      blocksByStartTp.get(b.start_time_point).push(b);
    }

    for (const t of orderedTps) {
      const tpId = t.id;
      const tpRawList = Array.isArray(t.dialogue) ? t.dialogue : null;
      const tpNormList = normalizeDialogueList(t.dialogue, rawNodes, edges);
      const tpActiveNodes = activeNodesByTp.get(tpId) ?? [];
      const tpRetiredKeys = retiredLinesByTp.get(tpId) ?? new Set();
      const hasAnyDialogueNodesInProject = activeDialogueNodes.length > 0 || retiredDialogueNodes.length > 0;

      // If `t.dialogue` was explicitly cleared (`[]`) after nodes existed, or contains structured object overrides
      const explicitlyCleared = Array.isArray(tpRawList) && tpRawList.length === 0 && tpActiveNodes.length === 0 && retiredDialogueNodes.some(n => (n.time_points || []).includes(tpId));
      if (explicitlyCleared) {
        dialogueByTp.set(tpId, []);
        continue;
      }

      const startBlocks = blocksByStartTp.get(tpId) ?? [];
      const outLines = [];
      const usedNodeIds = new Set();

      for (const b of startBlocks) {
        const bKey = normLineKey(b.line);
        if (!bKey) continue;
        // Check if retired
        if (tpRetiredKeys.has(bKey)) continue;

        // Match corresponding dialogue node (if any) to pick up user edits to name/line/delivery/speaker
        const matchingNode = tpActiveNodes.find(n => {
          if (usedNodeIds.has(n.id)) return false;
          const nk = normLineKey(n.fields?.line ?? n.name);
          return nk && (nk === bKey || bKey.includes(nk) || nk.includes(bKey) || n.fields?._user_edited);
        });
        if (matchingNode) usedNodeIds.add(matchingNode.id);

        // Match corresponding structured entry on `t.dialogue` (if edited via time_point form)
        const matchingTpObj = tpNormList.find(d => {
          const dk = normLineKey(d.line);
          return dk && (dk === bKey || bKey.includes(dk) || dk.includes(bKey));
        });

        // If the project has dialogue nodes at this TP, and every fragment of this block was retired, skip it
        if (hasAnyDialogueNodesInProject && !matchingNode && tpRetiredKeys.size > 0) {
          const allFragmentsRetired = [...tpRetiredKeys].some(rk => bKey.includes(rk));
          if (allFragmentsRetired && !matchingTpObj) continue;
        }

        const editedLine = matchingNode?.fields?._user_edited ? clean(matchingNode.fields?.line ?? matchingNode.name) : null;
        const finalLine = editedLine ?? b.line;
        const nodeSpk = matchingNode ? speakerOfDialogueNode(matchingNode) : null;
        const scriptSpk = b.speaker ? canonicalSpeakerName(b.speaker, rawNodes, edges).replace(/\s*\([^)]*\)\s*$/g, '').trim() : null;
        const finalSpeaker = (matchingNode?.fields?._user_edited && nodeSpk) ? nodeSpk : (matchingTpObj?.speaker || scriptSpk || nodeSpk);
        const finalDelivery = matchingNode?.fields?.delivery
          ?? (matchingTpObj?._explicit ? matchingTpObj.delivery : null)
          ?? (b.delivery !== 'on_camera' ? b.delivery : (matchingTpObj?.delivery ?? 'on_camera'));

        const entry = {
          ...(finalSpeaker ? { speaker: finalSpeaker } : {}),
          line: finalLine,
          delivery: finalDelivery,
          start_time_point: tpId,
          ...(b.end_time_point && b.end_time_point !== tpId ? { end_time_point: b.end_time_point } : {}),
        };
        outLines.push(entry);
      }

      // Also include any user-created / user-edited dialogue nodes or explicit time_point object entries at this TP that weren't in `startBlocks`
      for (const n of tpActiveNodes) {
        if (usedNodeIds.has(n.id)) continue;
        if (!n.fields?._user_edited) continue;
        const line = clean(n.fields?.line ?? n.name);
        if (!line) continue;
        const lk = normLineKey(line);
        if (outLines.some(o => normLineKey(o.line) === lk)) continue;
        const spk = speakerOfDialogueNode(n);
        const del = n.fields?.delivery ?? deliveryOfSpeaker(spk, null);
        outLines.push({
          ...(spk ? { speaker: spk } : {}),
          line,
          delivery: del,
          start_time_point: tpId,
        });
      }

      for (const d of tpNormList) {
        if (!d._explicit) continue;
        const lk = normLineKey(d.line);
        if (!lk || tpRetiredKeys.has(lk)) continue;
        // Skip continuation fragments that already belong to an earlier TP's block
        const ownedEarlier = blocks.some(b => b.start_time_point !== tpId && normLineKey(b.line).includes(lk));
        if (ownedEarlier && !d._explicit) continue;
        if (outLines.some(o => normLineKey(o.line) === lk || normLineKey(o.line).includes(lk))) continue;
        outLines.push({
          ...(d.speaker ? { speaker: d.speaker } : {}),
          line: d.line,
          delivery: d.delivery ?? 'on_camera',
          start_time_point: tpId,
        });
      }

      dialogueByTp.set(tpId, outLines);
    }
  } else {
    // Prose / non-screenplay fallback: unify active `dialogue` nodes and `t.dialogue`, then join across 25-word boundaries
    // and assign ownership once to the starting time point.
    for (const t of orderedTps) {
      const tpId = t.id;
      const tpActiveNodes = activeNodesByTp.get(tpId) ?? [];
      const tpRetiredKeys = retiredLinesByTp.get(tpId) ?? new Set();
      const tpNormList = normalizeDialogueList(t.dialogue, rawNodes, edges);
      const merged = [];

      // First take from `t.dialogue`, enriched by matching active `dialogue` nodes
      for (const d of tpNormList) {
        const dk = normLineKey(d.line);
        if (!dk || tpRetiredKeys.has(dk)) continue;
        const mNode = tpActiveNodes.find(n => normLineKey(n.fields?.line ?? n.name) === dk);
        const line = mNode?.fields?._user_edited ? (clean(mNode.fields?.line ?? mNode.name) ?? d.line) : d.line;
        const spk = d.speaker ?? (mNode ? speakerOfDialogueNode(mNode) : null);
        const del = mNode?.fields?.delivery ?? d.delivery ?? deliveryOfSpeaker(spk, null);
        if (!merged.some(m => normLineKey(m.line) === normLineKey(line))) {
          merged.push({ ...(spk ? { speaker: spk } : {}), line, delivery: del });
        }
      }
      // Next add any active `dialogue` nodes on this TP whose line was renamed (e.g. via `story_atom_change`) or not in `t.dialogue`
      for (const n of tpActiveNodes) {
        const line = clean(n.fields?.line ?? n.name);
        if (!line) continue;
        const nk = normLineKey(line);
        if (tpRetiredKeys.has(nk) || merged.some(m => normLineKey(m.line) === nk)) continue;
        const spk = speakerOfDialogueNode(n);
        const del = n.fields?.delivery ?? deliveryOfSpeaker(spk, null);
        merged.push({ ...(spk ? { speaker: spk } : {}), line, delivery: del });
      }
      dialogueByTp.set(tpId, merged);
    }

    // Join split quotes across adjacent time points and deduplicate so each quote is owned ONCE by its starting time point
    for (let i = 0; i < orderedTps.length - 1; i++) {
      const tA = orderedTps[i], tB = orderedTps[i + 1];
      const listA = dialogueByTp.get(tA.id) ?? [], listB = dialogueByTp.get(tB.id) ?? [];
      const lastA = listA.at(-1), firstB = listB[0];
      if (!lastA || !firstB) continue;
      const spkA = normSpeaker(lastA.speaker), spkB = normSpeaker(firstB.speaker);
      if (spkA && spkB && spkA !== spkB) continue;
      const kA = normLineKey(lastA.line), kB = normLineKey(firstB.line);
      if (kA === kB) {
        // Exact duplicate line across adjacent TPs: keep on tA, remove from tB
        lastA.end_time_point = tB.id;
        listB.shift();
        continue;
      }
      const openEnd = !/[.!?…"”']$/.test(lastA.line.trim());
      const contStart = /^[a-z,;—\-…]/.test(firstB.line.trim());
      if (openEnd || contStart) {
        const joined = `${lastA.line.replace(/\s+$/, '')} ${firstB.line.replace(/^\s+/, '')}`.trim();
        lastA.line = joined;
        lastA.full_line = joined;
        lastA.end_time_point = tB.id;
        listB.shift();
      }
    }
  }

  return dialogueByTp;
}

/**
 * Pure compiler: builds the complete Story Map (resolved time points, scenes, 4-cell board candidates, spoiler line,
 * and workspace output guides) from nodes, timePoints, edges, and optional sources.
 */
export function buildStoryMap({ project_id = null, nodes: rawNodes = [], timePoints: rawTps = [], edges = [], sources = [] } = {}) {
  const { nodes, timePoints: foldedTps, canonOf } = foldSameAs(rawNodes, rawTps, edges);
  const rootCastOf = buildCastRootMap(nodes, edges, canonOf);
  const byId = new Map(nodes.map(n => [n.id, n]));
  const swapProse = txt => swapMentionsToParent(txt, rawNodes, edges);
  const orderedTps = [...foldedTps].sort((a, b) => ((a.order ?? 0) - (b.order ?? 0)) || String(a.id).localeCompare(String(b.id)));
  const todByTp = new Map(resolveTimeOfDay(orderedTps).map(r => [r.time_point, r.time_of_day]));

  // Parse deterministic screenplay/prose structure beneath the 25-word time points
  const scriptStructure = parseScriptStructure({ sources, timePoints: orderedTps });
  const dialogueByTp = resolveUnifiedDialogue({ orderedTps, rawNodes, edges, scriptStructure });

  // Build map of time points that have an explicit screenplay scene heading
  const headingAtTp = new Map();
  let SyntheticLocCounter = 0;
  const syntheticLocations = new Map();
  if (scriptStructure.format === 'screenplay') {
    for (const h of scriptStructure.scene_headings) {
      const matchedId = matchHeadingToLocationNode(h.location_name, nodes, byId);
      let locId = matchedId;
      if (!locId && h.location_name) {
        const key = placeKey(h.location_name);
        if (!syntheticLocations.has(key)) {
          SyntheticLocCounter++;
          const synId = `location_${key.replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '') || SyntheticLocCounter}`;
          syntheticLocations.set(key, { id: synId, name: h.location_name, time_of_day: h.time_of_day });
        }
        locId = syntheticLocations.get(key).id;
      }
      headingAtTp.set(h.start_time_point, {
        ...h,
        location_id: locId,
      });
    }
  }

  // Track which time points span a multi-TP dialogue block (for boundary_notes / complete_beat checks)
  const dialogueSpans = [];
  for (const [startTp, dList] of dialogueByTp.entries()) {
    const sIdx = orderedTps.findIndex(t => t.id === startTp);
    for (const d of dList) {
      if (d.end_time_point && d.end_time_point !== startTp) {
        const eIdx = orderedTps.findIndex(t => t.id === d.end_time_point);
        if (sIdx >= 0 && eIdx > sIdx) {
          dialogueSpans.push({ startTp, endTp: d.end_time_point, sIdx, eIdx, line: d.line, speaker: d.speaker });
        }
      }
    }
  }

  // 1. Resolve per-TP location (anchored to scene headings for screenplays, with A-B-A island smoothing for prose/mentions)
  const rawPlaces = orderedTps.map(t => {
    const rawLoc = t.location ? canonOf(t.location) : null;
    return topLocation(rawLoc, byId) ?? rawLoc ?? null;
  });

  // Smooth 1..3 TP A-B-A location islands where no scene heading occurs at the transition into B
  const smoothedPlaces = [...rawPlaces];
  for (let i = 1; i < smoothedPlaces.length - 1; i++) {
    const prevP = smoothedPlaces[i - 1];
    if (!prevP || smoothedPlaces[i] === prevP) continue;
    // Look ahead up to 3 TPs to see if location returns to prevP without a scene heading
    let endIsland = -1;
    for (let k = i; k < Math.min(smoothedPlaces.length - 1, i + 3); k++) {
      if (headingAtTp.has(orderedTps[k].id)) break;
      if (smoothedPlaces[k + 1] === prevP && !headingAtTp.has(orderedTps[k + 1].id)) {
        endIsland = k;
        break;
      }
    }
    if (endIsland >= i) {
      for (let k = i; k <= endIsland; k++) smoothedPlaces[k] = prevP;
    }
  }

  // For screenplays with scene headings, lock each scene's place between consecutive scene headings unless every TP in a span was explicitly retagged
  let activeHeading = null;
  const resolvedTps = [];
  let prevPlace = null;
  let prevPrimaryCast = null;

  for (let idx = 0; idx < orderedTps.length; idx++) {
    const t = orderedTps[idx];
    if (headingAtTp.has(t.id)) {
      activeHeading = headingAtTp.get(t.id);
    }
    const rawLoc = t.location ? canonOf(t.location) : null;
    const tpTopPlace = smoothedPlaces[idx];
    const place = (activeHeading?.location_id ?? tpTopPlace ?? prevPlace ?? null);
    const sublocation = rawLoc && rawLoc !== place && topLocation(rawLoc, byId) === place ? rawLoc : null;

    // Filter out role-only/mention nodes ("the stylist", "DOOR-HOLDER", "DRIVER", "MALE OFFICER") from cast lists
    const cast = [...new Set(
      asIds(t.cast)
        .map(id => rootCastOf(id))
        .filter(id => {
          const node = byId.get(id);
          return node?.kind === 'characters' && !node.fields?._retired && !isRoleOrMentionLabel(node);
        })
    )];
    const props = [...new Set(asIds(t.props).map(id => canonOf(id)).filter(id => byId.get(id)?.kind === 'props' && !byId.get(id)?.fields?._retired))];
    const rawAction = clean(t.action);
    const samePlace = place && prevPlace && place === prevPlace && !headingAtTp.has(t.id);
    const activeCast = cast[0] ?? (samePlace ? prevPrimaryCast : null);
    const activeCastName = activeCast ? (clean(byId.get(activeCast)?.name) ?? activeCast) : null;
    let resolved_action = rawAction;
    let subject_continuity = null;
    if (rawAction && activeCastName) {
      const namesInAction = cast.map(id => clean(byId.get(id)?.name)).filter(Boolean);
      const mentionsAnyCast = namesInAction.some(name => {
        const firstToken = name.split(/\s+/)[0];
        return firstToken && new RegExp(`\\b${firstToken.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\b`, 'i').test(rawAction);
      });
      if (PRONOUN_START_RE.test(rawAction) || (!mentionsAnyCast && samePlace && prevPrimaryCast && !cast.length)) {
        subject_continuity = activeCast;
        resolved_action = `${activeCastName}: ${rawAction}`;
      }
    }

    const dialogue = dialogueByTp.get(t.id) ?? [];
    const sentMeta = scriptStructure.tp_sentence_meta?.get(t.id);
    const spill_in_words = sentMeta?.spill_in_words ?? 0;
    const spill_out_words = sentMeta?.spill_out_words ?? 0;
    const spanContinuesIn = dialogueSpans.find(sp => sp.sIdx < idx && sp.eIdx >= idx) ?? null;
    const spanContinuesOut = dialogueSpans.find(sp => sp.sIdx <= idx && sp.eIdx > idx) ?? null;

    const sentence_open_start = Boolean(sentMeta ? sentMeta.sentence_open_start : /^[a-z,;—\-…]/.test(String(t.text ?? '').trim())) || Boolean(spanContinuesIn);
    const sentence_open_end = Boolean(sentMeta ? sentMeta.sentence_open_end : (Boolean(clean(t.text)) && !/[.!?…"”')\]—\-]$/.test(String(t.text ?? '').trim()))) || Boolean(spanContinuesOut);

    resolvedTps.push({
      id: t.id,
      order: t.order,
      text: swapProse(clean(t.text) ?? ''),
      clean_text: swapProse(clean(sentMeta?.clean_text) ?? clean(t.text) ?? ''),
      place,
      sublocation,
      scene_heading: headingAtTp.get(t.id)?.heading ?? null,
      time_of_day: headingAtTp.get(t.id)?.time_of_day ?? todByTp.get(t.id) ?? clean(t.time_of_day) ?? activeHeading?.time_of_day ?? null,
      cast,
      props,
      action: swapProse(rawAction),
      resolved_action: swapProse(resolved_action),
      ...(subject_continuity ? { subject_continuity } : {}),
      dialogue,
      spill_in_words,
      spill_out_words,
      sentence_open_start,
      sentence_open_end,
      _dialogue_in: spanContinuesIn,
      _dialogue_out: spanContinuesOut,
    });

    if (place) prevPlace = place;
    if (cast.length >= 1) prevPrimaryCast = cast[0];
    else if (!samePlace) prevPrimaryCast = null;
  }

  // 2. Group time points into Scenes by consecutive top-level place (with screenplay scene-heading place lock + A-B-A smoothing already applied)
  const scenes = [];
  for (const tp of resolvedTps) {
    const cur = scenes.at(-1);
    const startsNewScene = !cur || (tp.place && cur.location && tp.place !== cur.location);

    if (startsNewScene) {
      const idx = scenes.length + 1;
      const locNode = tp.place ? byId.get(tp.place) : null;
      const synLoc = [...syntheticLocations.values()].find(s => s.id === tp.place);
      scenes.push({
        scene_id: `scene_${String(idx).padStart(2, '0')}`,
        index: idx,
        ...(tp.scene_heading ? { scene_heading: tp.scene_heading } : {}),
        location: tp.place ?? null,
        location_name: clean(locNode?.name) ?? synLoc?.name ?? headingAtTp.get(tp.id)?.location_name ?? tp.place ?? 'Unplaced',
        sublocations: tp.sublocation ? [tp.sublocation] : [],
        time_of_day: tp.time_of_day ?? null,
        time_points: [tp.id],
        _rows: [tp],
      });
    } else {
      cur.time_points.push(tp.id);
      cur._rows.push(tp);
      if (!cur.location && tp.place) {
        cur.location = tp.place;
        const locNode = byId.get(tp.place);
        const synLoc = [...syntheticLocations.values()].find(s => s.id === tp.place);
        cur.location_name = clean(locNode?.name) ?? synLoc?.name ?? tp.place;
      }
      if (tp.sublocation && !cur.sublocations.includes(tp.sublocation)) cur.sublocations.push(tp.sublocation);
      if (!cur.time_of_day && tp.time_of_day) cur.time_of_day = tp.time_of_day;
    }
  }

  // Spoiler line: default ~75% mark of the story (for stories with >= 8 time points, never the final 25% resolution)
  const totalTps = resolvedTps.length;
  const spoilerCutoffIdx = totalTps >= 8 ? Math.floor(totalTps * 0.75) : totalTps;
  const spoiler_line = totalTps >= 8 && resolvedTps[spoilerCutoffIdx]
    ? {
        cutoff_index: spoilerCutoffIdx,
        before_time_point: resolvedTps[spoilerCutoffIdx].id,
        safe_time_points: resolvedTps.slice(0, spoilerCutoffIdx).map(t => t.id),
        restricted_time_points: resolvedTps.slice(spoilerCutoffIdx).map(t => t.id),
      }
    : null;
  const restrictedSet = new Set(spoiler_line?.restricted_time_points ?? []);

  // Helper to evaluate a candidate board (4-cell window or short scene)
  const evaluateBoardWindow = (cRows, sc, extra = {}) => {
    const boardIds = cRows.map(r => r.id);
    const inBoard = new Set(boardIds);
    const firstRow = cRows[0], lastRow = cRows.at(-1);
    const boundary_notes = [];

    if (firstRow?._dialogue_in && !inBoard.has(firstRow._dialogue_in.startTp)) {
      boundary_notes.push(`Starts mid-quote continued from ${firstRow._dialogue_in.startTp}`);
    }
    if (lastRow?._dialogue_out && !inBoard.has(lastRow._dialogue_out.endTp)) {
      boundary_notes.push(`Ends mid-quote continuing into ${lastRow._dialogue_out.endTp}`);
    }
    if (firstRow?.sentence_open_start) {
      boundary_notes.push(`Starts mid-sentence (${firstRow.spill_in_words} words spilled in from previous time point)`);
    }
    if (lastRow?.sentence_open_end) {
      boundary_notes.push(`Ends mid-sentence (${lastRow.spill_out_words} words spill out into next time point)`);
    }
    if (firstRow?.subject_continuity && !firstRow.cast.includes(firstRow.subject_continuity)) {
      boundary_notes.push(`Cell 1 inherits subject ${clean(byId.get(firstRow.subject_continuity)?.name) ?? firstRow.subject_continuity} from preceding beat`);
    }

    const on_screen_dialogue = [];
    const voiceover_dialogue = [];
    const seenBoardLines = new Set();
    for (const r of cRows) {
      for (const d of r.dialogue) {
        const lk = `${normSpeaker(d.speaker)}|${normLineKey(d.line)}`;
        if (seenBoardLines.has(lk)) continue;
        seenBoardLines.add(lk);
        const item = { time_point: r.id, ...(d.speaker ? { speaker: d.speaker } : {}), line: d.line, delivery: d.delivery };
        if (d.delivery === 'voiceover' || d.delivery === 'off_screen') voiceover_dialogue.push(item);
        else on_screen_dialogue.push(item);
      }
    }

    const cast = [...new Set(cRows.flatMap(r => r.cast))];
    const cast_names = cast.map(id => clean(byId.get(id)?.name) ?? id);
    const past_spoiler_line = boardIds.some(id => restrictedSet.has(id));
    const complete_beat = boundary_notes.length === 0 && boardIds.length === BOARD_SIZE;

    // Score window quality for trailer selection & optimal tiling
    const score = (complete_beat ? 100 : 0)
      - (firstRow?.spill_in_words ?? 0) * 3
      - (lastRow?.spill_out_words ?? 0) * 3
      - boundary_notes.length * 25
      + Math.min(20, (on_screen_dialogue.length + voiceover_dialogue.length) * 5)
      + Math.min(15, cast.length * 5);

    const cells = cRows.map((r, idx) => ({
      cell: idx + 1,
      time_point: r.id,
      preview: safeSummary(r.resolved_action || r.clean_text || r.text || '', 160),
      action: r.resolved_action,
      clean_text: r.clean_text,
      on_screen_dialogue: r.dialogue.filter(d => d.delivery === 'on_camera').map(d => ({ ...(d.speaker ? { speaker: d.speaker } : {}), line: d.line })),
      voiceover_dialogue: r.dialogue.filter(d => d.delivery !== 'on_camera').map(d => ({ ...(d.speaker ? { speaker: d.speaker } : {}), line: d.line, delivery: d.delivery })),
    }));

    return {
      scene_id: sc.scene_id,
      location: sc.location,
      location_name: sc.location_name,
      time_of_day: firstRow?.time_of_day ?? sc.time_of_day,
      time_points: boardIds,
      cell_count: boardIds.length,
      full_board: boardIds.length === BOARD_SIZE,
      ...extra,
      complete_beat,
      score,
      boundary_notes,
      cast,
      cast_names,
      on_screen_dialogue,
      voiceover_dialogue,
      past_spoiler_line,
      summary: safeSummary(cRows.map(r => r.resolved_action || r.clean_text || r.text).filter(Boolean).join(' | '), 260),
      cells,
    };
  };

  // 3. Build 4-Cell Board Candidates within each scene (base sequential cover + all `complete_beat: true` 4-cell sliding windows)
  const board_candidates = [];
  for (const sc of scenes) {
    const rows = sc._rows;
    sc.start_time_point = rows[0]?.id ?? null;
    sc.end_time_point = rows.at(-1)?.id ?? null;
    sc.count = rows.length;
    sc.cast = [...new Set(rows.flatMap(r => r.cast))];
    sc.cast_names = sc.cast.map(id => clean(byId.get(id)?.name) ?? id);
    sc.props = [...new Set(rows.flatMap(r => r.props))];
    const actions = rows.map(r => r.resolved_action || r.clean_text || r.text).filter(Boolean);
    sc.summary = safeSummary(actions.slice(0, 2).join(' — '), 240) || sc.location_name;

    const sceneCandidates = [];
    const seenKeys = new Set();
    const addCandidate = (cRows, extra = {}) => {
      const key = cRows.map(r => r.id).join(',');
      if (seenKeys.has(key)) return;
      seenKeys.add(key);
      sceneCandidates.push(evaluateBoardWindow(cRows, sc, extra));
    };

    if (rows.length <= BOARD_SIZE) {
      addCandidate(rows, { short_scene: rows.length < BOARD_SIZE, film_cover: true });
    } else {
      // A. Base sequential 4-cell cover from scene start (with aligned trailing 4-cell note on any remainder)
      for (let i = 0; i < rows.length; i += BOARD_SIZE) {
        const slice = rows.slice(i, i + BOARD_SIZE);
        if (slice.length === BOARD_SIZE) {
          addCandidate(slice, { short_scene: false, film_cover: true });
        } else if (slice.length > 0) {
          addCandidate(slice, {
            short_scene: true,
            film_cover: true,
            aligned_4_cell_time_points: rows.slice(rows.length - BOARD_SIZE).map(r => r.id),
          });
        }
      }
      // B. Evaluate all 4-cell sliding windows across the scene; include every `complete_beat: true` window (and trailing 4-cell anchor)
      for (let s = 0; s <= rows.length - BOARD_SIZE; s++) {
        const winRows = rows.slice(s, s + BOARD_SIZE);
        const evaluated = evaluateBoardWindow(winRows, sc, { short_scene: false, sliding_window: true });
        if (evaluated.complete_beat || s === rows.length - BOARD_SIZE) {
          const key = winRows.map(r => r.id).join(',');
          if (!seenKeys.has(key)) {
            seenKeys.add(key);
            sceneCandidates.push(evaluated);
          }
        }
      }
    }

    // Sort scene candidates by starting time point order
    sceneCandidates.sort((a, b) => {
      const aOrd = resolvedTps.findIndex(t => t.id === a.time_points[0]);
      const bOrd = resolvedTps.findIndex(t => t.id === b.time_points[0]);
      return aOrd - bOrd || b.cell_count - a.cell_count;
    });

    for (const cand of sceneCandidates) {
      const bIdx = board_candidates.length + 1;
      const posRatio = totalTps > 0 ? (resolvedTps.findIndex(t => t.id === cand.time_points[0]) / totalTps) : 0;
      const suggested_role = cand.past_spoiler_line
        ? 'button'
        : bIdx === 1 || (cand.voiceover_dialogue.length > 0 && posRatio < 0.25)
          ? 'hook'
          : posRatio < 0.25
            ? 'world'
            : posRatio < 0.45
              ? 'inciting'
              : posRatio < 0.65
                ? 'escalation'
                : 'turn';
      board_candidates.push({
        board_id: `board_${String(bIdx).padStart(2, '0')}`,
        index: bIdx,
        ...cand,
        suggested_role,
      });
    }

    delete sc._rows;
  }

  for (const r of resolvedTps) {
    delete r._dialogue_in;
    delete r._dialogue_out;
  }

  const fullSafeBoards = board_candidates.filter(b => b.full_board && !b.past_spoiler_line);
  const completeSafeBoards = fullSafeBoards.filter(b => b.complete_beat);
  const trailerPool = completeSafeBoards.length ? completeSafeBoards : fullSafeBoards;

  const output_guides = {
    film: {
      selection_unit: 'all_scenes_in_story_order',
      board_size: BOARD_SIZE,
      total_scenes: scenes.length,
      total_boards: board_candidates.filter(b => b.film_cover).length,
      audio_model: 'on_screen_dialogue_plus_scene_vo',
    },
    trailer: {
      selection_unit: '4_cell_board_picks',
      board_size: BOARD_SIZE,
      default_target_seconds: 60,
      default_board_budget: 4,
      spoiler_line: spoiler_line?.before_time_point ?? null,
      eligible_full_boards: trailerPool.map(b => b.board_id),
      audio_model: 'separate_narration_track_ducks_clip_audio_to_25_percent',
    },
    social: {
      selection_unit: '1_to_2_contiguous_4_cell_boards',
      board_size: BOARD_SIZE,
      default_aspect_ratio: '9:16',
      eligible_full_boards: trailerPool.slice(0, 4).map(b => b.board_id),
      audio_model: 'hook_in_cell_1_tight_on_screen_audio',
    },
    music_video: {
      selection_unit: '4_cell_boards_on_song_grid',
      board_size: BOARD_SIZE,
      seconds_per_time_point: 5,
      audio_model: 'master_song_replaces_clip_dialogue',
    },
    comic: {
      selection_unit: '4_panel_page_beats',
      board_size: BOARD_SIZE,
      audio_model: 'lettered_speech_balloons_and_narration_captions',
    },
  };

  return {
    project_id,
    format: scriptStructure.format,
    total_time_points: totalTps,
    board_size: BOARD_SIZE,
    spoiler_line,
    scenes,
    board_candidates,
    time_points: resolvedTps,
    output_guides,
  };
}

/**
 * Loads the project graph (including `sa_sources` for deterministic screenplay structure) and compiles its Story Map.
 */
export async function compileStoryMap(store, project_id) {
  const [nodes, timePoints, edges, sources] = await Promise.all([
    store.list('sa_nodes', { project_id }, { order: 'id.asc' }),
    store.list('sa_time_points', { project_id }, { order: 'order.asc' }),
    store.list('sa_edges', { project_id }),
    store.list('sa_sources', { project_id }).catch(() => []),
  ]);
  return buildStoryMap({ project_id, nodes, timePoints, edges, sources });
}
