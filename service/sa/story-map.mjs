// STORY MAP - the structural Scene & 4-Cell Board Beat layer above raw 25-word time points.
// Groups time points into scenes (anchored to screenplay scene headings when present, or top-level locations with A-B-A
// mention smoothing), evaluates scored 4-cell sliding windows inside each scene, folds same_as and born_from character
// aliases, unifies dialogue ownership across screenplay structure + dialogue nodes + time_point.dialogue, and enforces
// true sentence + dialogue closure for `complete_beat`.
import { foldSameAs, swapMentionsToParent, canonicalSpeakerName, isRoleOrMentionLabel } from './same-as.mjs';
import { resolveTimeOfDay } from './time_points.mjs';
import { topLocation, BOARD_SIZE } from './media.mjs';
import { deliveryOfSpeaker } from './media-inputs.mjs';
import { parseScriptStructure, inferDeliveryFromProseContext } from './script-structure.mjs';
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
 * Checks whether two dialogue fragments `lineA` and `lineB` appear contiguously in the verbatim text window
 * (`textWindow`) with zero narrative/action words between them. Works on any unstructured prose or script text.
 */
function areFragmentsContiguousInText(lineA, lineB, textWindow) {
  const kA = normLineKey(lineA);
  const kB = normLineKey(lineB);
  const kWin = normLineKey(textWindow);
  if (!kA || !kB || !kWin) return false;
  const combined = `${kA} ${kB}`;
  return kWin.includes(combined);
}

/**
 * Unified Dialogue Resolver (Unstructured-Text-First):
 * Works identically on unstructured prose, treatments, notes, and screenplays without relying on screenplay formatting.
 * Combines:
 *   1. Active `sa_nodes (kind === 'dialogue')` and `sa_time_points.dialogue` (respecting live edits and retired nodes).
 *   2. Universal contiguous-utterance healing across verbatim `t.text` windows (merges over-split fragments like
 *      `"Milo."` + `"The tap."` or `"Yep."` + `"Got"` + `"it, boss."` when contiguous in the source text).
 *   3. Universal voiceover / off-screen detection from prose context (`in voiceover`, `(V.O.)`, `narrates`, `off-screen`)
 *      plus opportunistic local cue blocks when present.
 *   4. Single-time-point ownership (`start_time_point`): every spoken line is owned ONCE by the time point where it starts
 *      (0 duplicate lines across cells/boards).
 */
export function resolveUnifiedDialogue({ orderedTps = [], rawNodes = [], edges = [], scriptStructure = null } = {}) {
  const activeDialogueNodes = rawNodes.filter(n => n?.kind === 'dialogue' && !n.fields?._retired);
  const retiredDialogueNodes = rawNodes.filter(n => n?.kind === 'dialogue' && n.fields?._retired);
  const byId = new Map(rawNodes.map(n => [n.id, n]));
  const tpIndex = new Map(orderedTps.map((t, i) => [t.id, i]));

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

  // Index active and retired dialogue nodes by their starting time point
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

  const blocks = Array.isArray(scriptStructure?.dialogue_blocks) ? scriptStructure.dialogue_blocks : [];
  const blocksByStartTp = new Map();
  for (const b of blocks) {
    if (!b?.start_time_point) continue;
    if (!blocksByStartTp.has(b.start_time_point)) blocksByStartTp.set(b.start_time_point, []);
    blocksByStartTp.get(b.start_time_point).push(b);
  }

  const dialogueByTp = new Map(orderedTps.map(t => [t.id, []]));
  const hasAnyDialogueNodesInProject = activeDialogueNodes.length > 0 || retiredDialogueNodes.length > 0;

  // Step 1: Gather candidate lines per time point from unified sources (active `dialogue` nodes, `t.dialogue`, and text blocks)
  for (const t of orderedTps) {
    const tpId = t.id;
    const tpRawList = Array.isArray(t.dialogue) ? t.dialogue : null;
    const tpNormList = normalizeDialogueList(t.dialogue, rawNodes, edges);
    const tpActiveNodes = activeNodesByTp.get(tpId) ?? [];
    const tpRetiredKeys = retiredLinesByTp.get(tpId) ?? new Set();

    // If `t.dialogue` was explicitly cleared (`[]`) and all dialogue nodes on this TP were retired, keep it empty
    const explicitlyCleared = Array.isArray(tpRawList) && tpRawList.length === 0 && tpActiveNodes.length === 0 && retiredDialogueNodes.some(n => (n.time_points || []).includes(tpId));
    if (explicitlyCleared) {
      dialogueByTp.set(tpId, []);
      continue;
    }

    const startBlocks = blocksByStartTp.get(tpId) ?? [];
    const merged = [];
    const usedNodeIds = new Set();

    // 1A. Start with extracted `t.dialogue` entries and active `dialogue` nodes on this TP
    for (const d of tpNormList) {
      const dk = normLineKey(d.line);
      if (!dk || tpRetiredKeys.has(dk)) continue;
      const mNode = tpActiveNodes.find(n => !usedNodeIds.has(n.id) && normLineKey(n.fields?.line ?? n.name) === dk);
      if (mNode) usedNodeIds.add(mNode.id);
      const userEdited = Boolean(mNode?.fields?._user_edited);
      const line = userEdited ? (clean(mNode.fields?.line ?? mNode.name) ?? d.line) : d.line;
      const nodeSpk = mNode ? speakerOfDialogueNode(mNode) : null;
      const spk = (userEdited && nodeSpk) ? nodeSpk : (d.speaker ?? nodeSpk);
      const proseDel = inferDeliveryFromProseContext(`${t.text ?? ''} ${t.action ?? ''} ${mNode?.description ?? ''} ${mNode?.fields?.notes ?? ''}`);
      const del = mNode?.fields?.delivery ?? (d._explicit ? d.delivery : null) ?? (proseDel !== 'on_camera' ? proseDel : (d.delivery ?? deliveryOfSpeaker(spk, null)));
      const spanEndTp = mNode && Array.isArray(mNode.time_points) && mNode.time_points.length > 1 ? mNode.time_points.at(-1) : tpId;
      if (!merged.some(m => normLineKey(m.line) === normLineKey(line))) {
        merged.push({
          ...(spk ? { speaker: spk } : {}),
          line,
          delivery: del,
          start_time_point: tpId,
          ...(spanEndTp !== tpId ? { end_time_point: spanEndTp } : {}),
          _user_edited: userEdited,
        });
      }
    }

    for (const n of tpActiveNodes) {
      if (usedNodeIds.has(n.id)) continue;
      const line = clean(n.fields?.line ?? n.name);
      if (!line) continue;
      const nk = normLineKey(line);
      if (tpRetiredKeys.has(nk) || merged.some(m => normLineKey(m.line) === nk)) continue;
      usedNodeIds.add(n.id);
      const userEdited = Boolean(n.fields?._user_edited);
      const spk = speakerOfDialogueNode(n);
      const proseDel = inferDeliveryFromProseContext(`${t.text ?? ''} ${t.action ?? ''} ${n.description ?? ''} ${n.fields?.notes ?? ''}`);
      const del = n.fields?.delivery ?? (proseDel !== 'on_camera' ? proseDel : deliveryOfSpeaker(spk, null));
      const spanEndTp = Array.isArray(n.time_points) && n.time_points.length > 1 ? n.time_points.at(-1) : tpId;
      merged.push({
        ...(spk ? { speaker: spk } : {}),
        line,
        delivery: del,
        start_time_point: tpId,
        ...(spanEndTp !== tpId ? { end_time_point: spanEndTp } : {}),
        _user_edited: userEdited,
      });
    }

    // 1B. Enrich or supplement with any local text blocks (`quoted_prose` or `local_cue`) starting at `tpId`
    for (const b of startBlocks) {
      const bKey = normLineKey(b.line);
      if (!bKey || tpRetiredKeys.has(bKey)) continue;
      if (hasAnyDialogueNodesInProject && tpRetiredKeys.size > 0 && [...tpRetiredKeys].some(rk => bKey.includes(rk))) {
        const stillHasActivePart = merged.some(m => bKey.includes(normLineKey(m.line)));
        if (!stillHasActivePart) continue;
      }

      const scriptSpk = b.speaker ? canonicalSpeakerName(b.speaker, rawNodes, edges).replace(/\s*\([^)]*\)\s*$/g, '').trim() : null;
      const proseDel = inferDeliveryFromProseContext(`${t.text ?? ''} ${t.action ?? ''}`);
      const blockDel = b.delivery !== 'on_camera' ? b.delivery : proseDel;

      // Check if `b` matches or contains existing extracted fragments on `merged`
      const coveredIndices = [];
      for (let idx = 0; idx < merged.length; idx++) {
        const m = merged[idx];
        const mk = normLineKey(m.line);
        if (!mk) continue;
        if (mk === bKey || (!m._user_edited && bKey.includes(mk))) {
          coveredIndices.push(idx);
        }
      }

      if (coveredIndices.length > 0) {
        const firstIdx = coveredIndices[0];
        const primary = merged[firstIdx];
        if (!primary._user_edited && b.line.length > primary.line.length) {
          primary.line = b.line;
        }
        if (!primary.speaker && scriptSpk) primary.speaker = scriptSpk;
        if (primary.delivery === 'on_camera' && blockDel !== 'on_camera') primary.delivery = blockDel;
        if (b.end_time_point && b.end_time_point !== tpId) primary.end_time_point = b.end_time_point;
        // Remove any secondary fragments on this same TP that were absorbed into `primary`
        for (let k = coveredIndices.length - 1; k >= 1; k--) {
          if (!merged[coveredIndices[k]]._user_edited) {
            merged.splice(coveredIndices[k], 1);
          }
        }
      } else if (b.source_type === 'local_cue' || (!hasAnyDialogueNodesInProject && merged.length === 0)) {
        // When no extracted dialogue nodes exist yet (or an explicit local cue was found), surface the block
        merged.push({
          ...(scriptSpk ? { speaker: scriptSpk } : {}),
          line: b.line,
          delivery: blockDel,
          start_time_point: tpId,
          ...(b.end_time_point && b.end_time_point !== tpId ? { end_time_point: b.end_time_point } : {}),
        });
      }
    }

    dialogueByTp.set(tpId, merged);
  }

  // Step 2: Universal Intra-TP Contiguous Fragment Healer (works on unstructured prose without quotes or cues)
  // If two fragments on the same TP have the same speaker (or one has no speaker) and are contiguous in `t.text + tNext.text`, merge them.
  for (let i = 0; i < orderedTps.length; i++) {
    const t = orderedTps[i];
    const tNext = orderedTps[i + 1];
    const textWin = `${t.text ?? ''} ${tNext?.text ?? ''}`;
    const list = dialogueByTp.get(t.id) ?? [];
    let j = 0;
    while (j < list.length - 1) {
      const a = list[j], b = list[j + 1];
      const spkA = normSpeaker(a.speaker), spkB = normSpeaker(b.speaker);
      const speakerCompatible = !spkA || !spkB || spkA === spkB;
      if (!a._user_edited && !b._user_edited && speakerCompatible && areFragmentsContiguousInText(a.line, b.line, textWin)) {
        a.line = `${a.line.replace(/\s+$/, '')} ${b.line.replace(/^\s+/, '')}`.trim();
        if (!a.speaker && b.speaker) a.speaker = b.speaker;
        if (a.delivery === 'on_camera' && b.delivery !== 'on_camera') a.delivery = b.delivery;
        if (b.end_time_point) a.end_time_point = b.end_time_point;
        list.splice(j + 1, 1);
      } else {
        j++;
      }
    }
  }

  // Step 3: Universal Cross-TP Deduplication & Contiguous Split-Quote Joining (Single Ownership at `start_time_point`)
  for (let i = 0; i < orderedTps.length - 1; i++) {
    const tA = orderedTps[i], tB = orderedTps[i + 1];
    const listA = dialogueByTp.get(tA.id) ?? [], listB = dialogueByTp.get(tB.id) ?? [];
    if (!listA.length || !listB.length) continue;

    // 3A. Remove any entry on `tB` that is an exact duplicate or already-included suffix of a line on `tA`
    for (let bIdx = listB.length - 1; bIdx >= 0; bIdx--) {
      const itemB = listB[bIdx];
      const kB = normLineKey(itemB.line);
      if (!kB) continue;
      const ownerA = listA.find(itemA => {
        const kA = normLineKey(itemA.line);
        return kA && (kA === kB || kA.endsWith(kB) || (kB.split(' ').length >= 3 && kA.includes(kB)));
      });
      if (ownerA) {
        ownerA.end_time_point = itemB.end_time_point ?? tB.id;
        listB.splice(bIdx, 1);
      }
    }

    // 3B. Join split utterances across the `tA -> tB` boundary when contiguous in `tA.text + tB.text` or open punctuation
    const lastA = listA.at(-1), firstB = listB[0];
    if (!lastA || !firstB) continue;
    const spkA = normSpeaker(lastA.speaker), spkB = normSpeaker(firstB.speaker);
    if (spkA && spkB && spkA !== spkB) continue;
    const textWin = `${tA.text ?? ''} ${tB.text ?? ''}`;
    const openEnd = !/[.!?…"”']$/.test(lastA.line.trim());
    const contStart = /^[a-z,;—\-…]/.test(firstB.line.trim());
    const contiguousInStream = !lastA._user_edited && !firstB._user_edited && areFragmentsContiguousInText(lastA.line, firstB.line, textWin);
    if (openEnd || contStart || contiguousInStream) {
      const joined = `${lastA.line.replace(/\s+$/, '')} ${firstB.line.replace(/^\s+/, '')}`.trim();
      lastA.line = joined;
      lastA.full_line = joined;
      if (!lastA.speaker && firstB.speaker) lastA.speaker = firstB.speaker;
      lastA.end_time_point = firstB.end_time_point ?? tB.id;
      listB.shift();
    }
  }

  // Strip internal `_user_edited` flag from output objects
  for (const list of dialogueByTp.values()) {
    for (const item of list) delete item._user_edited;
  }

  return dialogueByTp;
}

/**
 * Pure compiler: builds the complete Story Map (resolved time points, scenes, 4-cell board candidates, spoiler line,
 * and workspace output guides) from nodes, timePoints, edges, and optional sources.
 * Designed for unstructured text first; screenplay cues are used only as local hints where clearly present.
 */
export function buildStoryMap({ project_id = null, nodes: rawNodes = [], timePoints: rawTps = [], edges = [], sources = [] } = {}) {
  const { nodes, timePoints: foldedTps, canonOf } = foldSameAs(rawNodes, rawTps, edges);
  const rootCastOf = buildCastRootMap(nodes, edges, canonOf);
  const byId = new Map(nodes.map(n => [n.id, n]));
  const swapProse = txt => swapMentionsToParent(txt, rawNodes, edges);
  const orderedTps = [...foldedTps].sort((a, b) => ((a.order ?? 0) - (b.order ?? 0)) || String(a.id).localeCompare(String(b.id)));
  const todByTp = new Map(resolveTimeOfDay(orderedTps).map(r => [r.time_point, r.time_of_day]));

  // Parse universal text structure beneath the 25-word time points
  const scriptStructure = parseScriptStructure({ sources, timePoints: orderedTps });
  const dialogueByTp = resolveUnifiedDialogue({ orderedTps, rawNodes, edges, scriptStructure });

  // Index opportunistic local scene headings ONLY at the time points where they explicitly appear
  const headingAtTp = new Map();
  let SyntheticLocCounter = 0;
  const syntheticLocations = new Map();
  for (const h of scriptStructure.scene_headings || []) {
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

  // Also map locations cited on `sa_nodes (kind === 'locations')` by their `time_points` so unstructured text where
  // `node.time_points` was populated (even if `tp.location` wasn't) still resolves its place
  const nodeLocByTp = new Map();
  for (const n of nodes) {
    if (n.kind !== 'locations' || n.fields?._retired) continue;
    const topId = topLocation(n.id, byId) ?? n.id;
    for (const tpId of n.time_points || []) {
      if (!nodeLocByTp.has(tpId)) nodeLocByTp.set(tpId, topId);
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

  // 1. Resolve per-TP location (Unstructured-Text-First):
  //    - Primary source: `t.location` (or `nodeLocByTp` / local `headingAtTp` at `t.id`).
  //    - Guard 1 (Universal Dialogue-Mentioned Location Guard): If `rawPlace` switches from `prevPlace` (`A`) to `B`
  //      without an explicit scene heading at `t.id`, and `B`'s name appears inside spoken dialogue or quotes at `t.id`
  //      (e.g., `"Right by Second Chance Records, yeah?"`), `B` is a conversational mention, NOT a physical scene move!
  //    - Guard 2 (Universal A-B-A Island Smoothing): Smooth 1..4 TP `A -> B -> A` islands back to `A`.
  const isLocationMentionedInDialogue = (locId, tpObj, idx) => {
    const locNode = byId.get(locId);
    if (!locNode?.name) return false;
    const locKey = placeKey(locNode.name);
    if (!locKey || locKey.length < 3) return false;

    // Check resolved dialogue lines on this time point (or adjacent time point if quote spans across)
    const dLines = [
      ...(dialogueByTp.get(tpObj.id) ?? []),
      ...(idx > 0 ? (dialogueByTp.get(orderedTps[idx - 1].id) ?? []) : []),
    ];
    if (dLines.some(d => placeKey(d.line).includes(locKey))) return true;

    // Check quoted spans inside `tpObj.text`
    const quotes = String(tpObj.text ?? '').match(/"[^"]*"|“[^”]*”/g) || [];
    if (quotes.some(q => placeKey(q).includes(locKey))) return true;

    // Check conversational preposition patterns (`"right by X"`, `"work at X"`, `"talked about X"`, `"heard of X"`)
    const escapedKey = locKey.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/\s+/g, '\\s+');
    const mentionRe = new RegExp(`\\b(?:right\\s+by|next\\s+to|near|work\\s+at|works\\s+at|worked\\s+at|heard\\s+about|talked\\s+about|talking\\s+about|mention(?:ed|s)?|remember)\\s+(?:the\\s+)?${escapedKey}\\b`, 'i');
    if (mentionRe.test(String(tpObj.text ?? ''))) return true;

    return false;
  };

  const rawPlaces = orderedTps.map(t => {
    const h = headingAtTp.get(t.id);
    if (h?.location_id) return h.location_id;
    const rawLoc = t.location ? canonOf(t.location) : (nodeLocByTp.get(t.id) ?? null);
    return topLocation(rawLoc, byId) ?? rawLoc ?? null;
  });

  // Pass 1A: Filter out conversational/dialogue-mentioned location switches (`"Second Chance Records"` mentioned while at `"The Last Light Bar"`)
  const mentionFilteredPlaces = [...rawPlaces];
  let runningPlace = null;
  for (let i = 0; i < mentionFilteredPlaces.length; i++) {
    const t = orderedTps[i];
    if (headingAtTp.has(t.id)) {
      runningPlace = headingAtTp.get(t.id).location_id ?? mentionFilteredPlaces[i] ?? runningPlace;
      mentionFilteredPlaces[i] = runningPlace;
      continue;
    }
    const cand = mentionFilteredPlaces[i];
    if (cand && runningPlace && cand !== runningPlace) {
      if (isLocationMentionedInDialogue(cand, t, i)) {
        // Suppress this dialogue-mentioned location on `i` and any immediately following 1..3 TPs that carry the same mentioned location without a heading
        const mentionedLoc = cand;
        for (let k = i; k < Math.min(mentionFilteredPlaces.length, i + 4); k++) {
          if (headingAtTp.has(orderedTps[k].id)) break;
          if (mentionFilteredPlaces[k] === mentionedLoc || mentionFilteredPlaces[k] === null) {
            mentionFilteredPlaces[k] = runningPlace;
          } else {
            break;
          }
        }
        continue;
      }
    }
    if (cand) runningPlace = cand;
    else if (runningPlace) mentionFilteredPlaces[i] = runningPlace;
  }

  // Pass 1B: Smooth 1..4 TP A-B-A location islands where no scene heading occurs at the transition into B
  const smoothedPlaces = [...mentionFilteredPlaces];
  for (let i = 1; i < smoothedPlaces.length - 1; i++) {
    const prevP = smoothedPlaces[i - 1];
    if (!prevP || smoothedPlaces[i] === prevP) continue;
    let endIsland = -1;
    for (let k = i; k < Math.min(smoothedPlaces.length - 1, i + 4); k++) {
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

  let activeHeading = null;
  const resolvedTps = [];
  let prevPlace = null;
  let prevPrimaryCast = null;

  for (let idx = 0; idx < orderedTps.length; idx++) {
    const t = orderedTps[idx];
    if (headingAtTp.has(t.id)) {
      activeHeading = headingAtTp.get(t.id);
    }
    const rawLoc = t.location ? canonOf(t.location) : (nodeLocByTp.get(t.id) ?? null);
    const tpTopPlace = smoothedPlaces[idx];
    const place = tpTopPlace ?? activeHeading?.location_id ?? prevPlace ?? null;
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
