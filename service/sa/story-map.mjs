// STORY MAP - the structural Scene & Board Beat layer above raw ~25-token time points (a board holds 1 to 6 frames).
// Groups time points into scenes (anchored to screenplay scene headings when present, or top-level locations with A-B-A
// mention smoothing), evaluates scored sliding board windows inside each scene, folds same_as and born_from character
// aliases, unifies dialogue ownership across screenplay structure + dialogue nodes + time_point.dialogue, and enforces
// true sentence + dialogue closure for `complete_beat`.
import { foldSameAs, canonicalSpeakerName, isRoleOrMentionLabel } from './same-as.mjs';
import { resolveTimeOfDay } from './time_points.mjs';
import { topLocation, DEFAULT_BOARD_FRAMES, MAX_BOARD_FRAMES, BOARD_FRAMES } from './media.mjs';
import { deliveryOfSpeaker } from './media-inputs.mjs';
import { parseScriptStructure, inferDeliveryFromProseContext } from './script-structure.mjs';
import { placeKey } from './shared/name-utils.mjs';

const clean = v => (typeof v === 'string' && v.trim() ? v.trim() : null);
const cleanDialogueLine = v => {
  if (typeof v !== 'string') return null;
  const s = v.trim().replace(/^["“”]+|["“”]+([.,!?…]*)$/g, '$1').replace(/^["“”]+|["“”]+$/g, '').trim();
  return s || null;
};
const asIds = v => (Array.isArray(v) ? v : typeof v === 'string' && v ? [v] : []).filter(x => typeof x === 'string');
const normSpeaker = s => String(s ?? '')
  .replace(/\([^)]*\)/g, '')
  .replace(/\b(v\.?o\.?|o\.?s\.?|voice\s*over|off[- ]?screen)\b/gi, '')
  .trim()
  .toLowerCase();
const normLineKey = s => String(s ?? '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();

// Time points are pure sequential narrative beats (zero fixed duration_seconds).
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

const FRONT_MATTER_RE = /\b(?:AN\s+ORIGINAL\s+(?:ANIMATED\s+)?SERIES|A\s+NEW\s+SERIES|(?:WRITTEN|CREATED|STORY|DIRECTED)\s+BY\s+[A-Z][A-Za-z'-]+(?:\s+[A-Z][A-Za-z'-]+){0,3}\.?|(?:[A-Z][A-Za-z/'’-]+\s+){0,3}EPISODE\s+(?:ONE|TWO|THREE|FOUR|FIVE|\d+)(?:\s*:\s*(?:The\s+|A\s+|An\s+)?[A-Z][A-Za-z'-]+(?:\s+[A-Z][A-Za-z'-]+){0,3})?\.?|PILOT\s+SCRIPT|ACT\s+(?:ONE|TWO|THREE|FOUR|[I1234]+)|COLD\s+OPEN|TEASER|FADE\s+IN:?|END\s+OF\s+ACT\s+\w+)\b[:\s—\-]*/gi;
const ALL_CAPS_HEADER_RE = /\b(?:[A-Z0-9/'’:,-]+\s+){2,}[A-Z0-9/'’:,-]+\.?\s*/g;
const SLUGLINE_INLINE_RE = /\b(?:INT\.|EXT\.|INT\/EXT\.|I\/E\.)\s+[A-Z0-9][^\n.!?]*?(?:\s+[-—–]\s+(?:DAY|NIGHT|DAWN|DUSK|MORNING|EVENING|LATER|CONTINUOUS|MOMENTS\s+LATER))?(?=\s+[A-Z]|\s*$)/g;

function stripSpeakerPrefix(text) {
  const s = clean(text);
  if (!s) return null;
  return s
    .replace(/^[A-Z][a-zA-Z0-9\s'’-]{0,24}:\s+(?=[A-Z“"])/, '')
    .replace(/(?:^|\s+)[A-Z][A-Z0-9\s'’()-]{1,24}:\s*$/, '')
    .trim() || s;
}

function stripFrontMatterAndCues(text) {
  const s = clean(text);
  if (!s) return '';
  return s
    .replace(FRONT_MATTER_RE, ' ')
    .replace(SLUGLINE_INLINE_RE, ' ')
    .replace(ALL_CAPS_HEADER_RE, ' ')
    .replace(/[“"][^”"]*[”"]/g, ' ')
    .replace(/\b[A-Z][A-Z0-9\s'()-]{1,22}:\s*/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

function cleanActionPreview(r, maxChars = 110) {
  const preferClean = r.sentence_open_start || /^[a-z,;—\-…]/.test(String(r.resolved_action || '').trim());
  const raw = preferClean
    ? (r.clean_text || r.resolved_action || r.text || '')
    : (r.resolved_action || r.clean_text || r.text || '');
  let cleaned = stripFrontMatterAndCues(stripSpeakerPrefix(raw) || raw);
  if (/^[a-z,;—\-…]/.test(cleaned)) {
    const capMatch = cleaned.match(/[.!?]\s+([A-Z][\s\S]*)$/);
    if (capMatch) cleaned = capMatch[1].trim();
  }
  return safeSummary(cleaned, maxChars) || null;
}

function buildSceneSummary(rows, locationName) {
  for (const r of rows) {
    const actionStartsClean = Boolean(r.resolved_action && /^[A-Z]/.test(r.resolved_action));
    const candidates = [
      actionStartsClean ? r.resolved_action : r.clean_text,
      r.resolved_action,
      r.clean_text,
      r.text,
    ].filter(Boolean);
    for (const raw of candidates) {
      const prose = stripFrontMatterAndCues(stripSpeakerPrefix(raw) || raw);
      if (!prose) continue;
      if (/^(?:full\s+episode\s+draft|based\s+on|a\s+novelized\s+teleplay|story\s+outline)\b/i.test(prose)) continue;
      const sentences = prose.split(/(?<=[.!?])\s+/).map(s => s.trim()).filter(Boolean);
      for (const sent of sentences) {
        if (!/^[A-Z]/.test(sent)) continue;
        if (sent === sent.toUpperCase()) continue;
        if (/\b(?:novelized\s+teleplay|episode\s+draft|based\s+on|story\s+outline)\b/i.test(sent)) continue;
        const wordCount = sent.split(/\s+/).length;
        if (wordCount >= 4 && /[.!?]$/.test(sent)) {
          return safeSummary(sent, 200);
        }
      }
      if (/^[A-Z]/.test(prose) && prose !== prose.toUpperCase() && prose.split(/\s+/).length >= 4 && !/\b(?:novelized\s+teleplay|episode\s+draft|based\s+on)\b/i.test(prose)) {
        return safeSummary(/[.!?]$/.test(prose) ? prose : `${prose}.`, 200);
      }
    }
  }
  return locationName || 'Scene';
}

export function absorbedLookQuotes(notesText) {
  if (!notesText) return [];
  const quotes = [];
  for (const line of String(notesText).split('\n')) {
    const m = line.match(/^absorbs mention\s+"[^"]*"\s+(?:at\s+time_point_\d+\s*[:—]|—)\s*"(.*)"\s*$/);
    if (m && /\b(?:hair|mane|eyes|tall|short|coat|dress|dressed|uniform|robe|cloak|jacket|scar|beard|old|young|elderly|child|boy|girl|pale|dark|golden|silver|amber|leather|silk|linen|boots|hat|glasses)\b/i.test(m[1])) {
      quotes.push(m[1].trim());
    }
  }
  return [...new Set(quotes)].slice(0, 3);
}

// A look value may already name its noun ("medium skin", "brown eyes"): the noun is added only when it is missing.
const withNoun = (v, noun) => (new RegExp('\\b' + noun.replace(/s$/, '') + 's?\\b', 'i').test(String(v)) ? String(v) : `${v} ${noun}`);   // "eye colors" names it too
export function characterLookText(n) {
  const f = n?.fields || {};
  const parts = [
    f.age ? `${f.age}` : null,
    f.species && f.species !== 'human' ? f.species : null,
    f.skin ? withNoun(f.skin, 'skin') : null,
    f.hair_color ? withNoun(f.hair_color, 'hair') : null,
    f.eyes ? withNoun(f.eyes, 'eyes') : null,
    f.appearance,
    f.build,
    f.face,
    f.hair,
    Array.isArray(f.marks) && f.marks.length ? f.marks.join(', ') : (typeof f.marks === 'string' ? f.marks : null),
    n?.description,
  ].map(clean).filter(Boolean);
  return safeSummary([...new Set(parts)].join('; '), 220) || null;
}

export function characterWardrobeText(cid, n, allNodes = [], rootCastOf = x => x) {
  const f = n?.fields || {};
  if (clean(f.wardrobe)) return clean(f.wardrobe);
  const outfits = allNodes
    .filter(w => w.kind === 'wardrobe' && !w.fields?._retired && (
      (Array.isArray(w.fields?.worn_by) && w.fields.worn_by.some(id => rootCastOf(id) === cid || id === cid)) ||
      w.fields?.worn_by === cid
    ))
    .map(w => clean(w.fields?.appearance) || clean(w.description) || clean(w.name))
    .filter(Boolean);
  return outfits.length ? safeSummary([...new Set(outfits)].join('; '), 180) : null;
}

const BARE_LOCATION_FLAGS = /^(?:int\.?|ext\.?|interior|exterior|int\s*\/\s*ext\.?|interior\s*\/\s*exterior|day|night|dawn|dusk|morning|evening|afternoon|continuous|later|same|unknown|n\/a|none)$/i;

export function locationLookText(n) {
  const f = n?.fields || {};
  const locName = (clean(n?.name) || '').toLowerCase();
  const parts = [
    f.appearance,
    f.architecture,
    f.era,
    f.lighting,
    f.weather,
    f.setting,
    f.atmosphere,
    n?.description,
  ]
    .map(clean)
    .filter(p => p && !BARE_LOCATION_FLAGS.test(p) && p.toLowerCase() !== locName);
  return safeSummary([...new Set(parts)].join('; '), 220) || null;
}

/**
 * Resolves identity_of age variants (and stored same_as, through canonOf) to their canonical root character node id.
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
  // WP1 (spec 2026-11-09): a character-to-character born_from edge is no longer an identity fold; only stored same_as (canonOf) and
  // the age-variant identity_of above join two cast nodes. `edges` stays in the signature for callers.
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
      const line = cleanDialogueLine(x);
      return line ? { line, delivery: 'on_camera' } : null;
    }
    const rawSpk = x?.speaker ? String(x.speaker).trim() : undefined;
    const spk = rawSpk ? canonicalSpeakerName(rawSpk, rawNodes, edges).replace(/\s*\([^)]*\)\s*$/g, '').trim() : undefined;
    const delivery = deliveryOfSpeaker(rawSpk, x?.delivery);
    const line = cleanDialogueLine(String(x?.line ?? x?.text ?? ''));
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
 * (`textWindow`) with zero narrative/action words and zero quote boundaries (`"` / `“` / `”`) between them.
 */
function areFragmentsContiguousInText(lineA, lineB, textWindow) {
  const cleanA = String(lineA ?? '').replace(/^["“]+|["”]+$/g, '');
  const cleanB = String(lineB ?? '').replace(/^["“]+|["”]+$/g, '');
  const kA = normLineKey(cleanA);
  const kB = normLineKey(cleanB);
  const kWin = normLineKey(String(textWindow ?? '').replace(/["“”]/g, ' qbreak '));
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
      } else if (b.source_type === 'local_cue' || scriptSpk || !hasAnyDialogueNodesInProject) {
        // Surface any uncovered block that is an explicit local cue, carries its own speaker (SPEAKER: "line"),
        // or sits in a project with no extracted dialogue nodes yet. Several speakers can share one time point;
        // each attributed line is kept (a second cue in the same slice was previously dropped).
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

    // 3B. Join split utterances across the `tA -> tB` boundary when contiguous in `tA.text + tB.text`
    const lastA = listA.at(-1), firstB = listB[0];
    if (!lastA || !firstB) continue;
    const spkA = normSpeaker(lastA.speaker), spkB = normSpeaker(firstB.speaker);
    if (spkA && spkB && spkA !== spkB) continue;
    const textWin = `${tA.text ?? ''} ${tB.text ?? ''}`;
    const hasQuotesInStream = /["“”]/.test(textWin);
    const openEnd = !hasQuotesInStream && !/[.!?…"”']$/.test(lastA.line.trim());
    const contStart = !hasQuotesInStream && /^[a-z,;—\-…]/.test(firstB.line.trim());
    const contiguousInStream = !lastA._user_edited && !firstB._user_edited && areFragmentsContiguousInText(lastA.line, firstB.line, textWin);
    if (contiguousInStream || openEnd || contStart) {
      const joined = `${lastA.line.replace(/\s+$/, '')} ${firstB.line.replace(/^\s+/, '')}`.trim();
      lastA.line = joined;
      lastA.full_line = joined;
      if (!lastA.speaker && firstB.speaker) lastA.speaker = firstB.speaker;
      lastA.end_time_point = firstB.end_time_point ?? tB.id;
      listB.shift();
    }
  }

  // Strip internal `_user_edited` flag and normalize outer quotes on all dialogue output objects
  for (const list of dialogueByTp.values()) {
    for (const item of list) {
      delete item._user_edited;
      if (item.line) item.line = cleanDialogueLine(item.line) ?? item.line;
      if (item.full_line) item.full_line = cleanDialogueLine(item.full_line) ?? item.full_line;
    }
  }

  return dialogueByTp;
}

/**
 * Pure compiler: builds the complete Story Map (resolved time points, scenes, 1-to-6-frame board candidates, spoiler line,
 * and workspace output guides) from nodes, timePoints, edges, and optional sources.
 * Designed for unstructured text first; screenplay cues are used only as local hints where clearly present.
 */
export function buildStoryMap({ project_id = null, nodes: rawNodes = [], timePoints: rawTps = [], edges = [], sources = [] } = {}) {
  const { nodes, timePoints: foldedTps, canonOf } = foldSameAs(rawNodes, rawTps, edges);
  const rootCastOf = buildCastRootMap(nodes, edges, canonOf);
  const byId = new Map(nodes.map(n => [n.id, n]));
  const orderedTps = [...foldedTps].sort((a, b) => ((a.order ?? 0) - (b.order ?? 0)) || String(a.id).localeCompare(String(b.id)));
  const todByTp = new Map(resolveTimeOfDay(orderedTps).map(r => [r.time_point, r.time_of_day]));

  // Parse universal text structure beneath the time points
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
  const nodeCastByTp = new Map();
  const nodeLaneByTp = new Map();
  const lanes = [];
  for (const sn of nodes) {
    if (sn.fields?._retired || sn.kind !== 'story_time') continue;
    const laneName = clean(sn.name) ?? clean(sn.fields?.name) ?? clean(sn.fields?.kind) ?? sn.id;
    lanes.push({ id: sn.id, name: laneName, kind: clean(sn.fields?.kind) ?? 'main', ...(clean(sn.fields?.period) ? { period: clean(sn.fields.period) } : {}), ...(Number.isFinite(Number(sn.fields?.order)) ? { order: Number(sn.fields.order) } : {}), time_points: Array.isArray(sn.time_points) ? sn.time_points : [] });
    for (const tpId of sn.time_points || []) if (!nodeLaneByTp.has(tpId)) nodeLaneByTp.set(tpId, laneName);
  }
  for (const n of nodes) {
    if (n.fields?._retired) continue;
    if (n.kind === 'locations') {
      const topId = topLocation(n.id, byId) ?? n.id;
      for (const tpId of n.time_points || []) {
        if (!nodeLocByTp.has(tpId)) nodeLocByTp.set(tpId, topId);
      }
    } else if (n.kind === 'characters') {
      const cid = rootCastOf(n.id);
      for (const tpId of n.time_points || []) {
        if (!nodeCastByTp.has(tpId)) nodeCastByTp.set(tpId, []);
        const list = nodeCastByTp.get(tpId);
        if (!list.includes(cid)) list.push(cid);
      }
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

  // A place stored on the time point (the build's own answer for that moment) is what the moment is filed under. A heading found in the
  // text only places a moment that has no stored place: a heading that starts partway through a slice must not pull the slice's earlier words into the next scene.
  const hasStoredPlace = t => Boolean(t.location);
  const rawPlaces = orderedTps.map(t => {
    const h = headingAtTp.get(t.id);
    if (h?.location_id && !hasStoredPlace(t)) return h.location_id;
    const rawLoc = t.location ? canonOf(t.location) : (nodeLocByTp.get(t.id) ?? null);
    return topLocation(rawLoc, byId) ?? rawLoc ?? null;
  });

  // Pass 1A: Filter out conversational/dialogue-mentioned location switches (`"Second Chance Records"` mentioned while at `"The Last Light Bar"`)
  const mentionFilteredPlaces = [...rawPlaces];
  let runningPlace = null;
  for (let i = 0; i < mentionFilteredPlaces.length; i++) {
    const t = orderedTps[i];
    if (headingAtTp.has(t.id)) {
      runningPlace = hasStoredPlace(t) ? mentionFilteredPlaces[i] ?? runningPlace : headingAtTp.get(t.id).location_id ?? mentionFilteredPlaces[i] ?? runningPlace;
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
    if (place && activeHeading?.location_id && place !== activeHeading.location_id) {
      activeHeading = null;
    }
    const sublocation = rawLoc && rawLoc !== place && topLocation(rawLoc, byId) === place ? rawLoc : null;

    // Filter out role-only/mention nodes ("the stylist", "DOOR-HOLDER", "DRIVER", "MALE OFFICER") from scene/time-point cast lists,
    // while tracking all canonical character IDs (`_all_cast`) so readiness and where_is retain extras with an `extra` tag.
    const rawCastIds = asIds(t.cast);
    const allCast = [...new Set(
      (rawCastIds.length ? rawCastIds : (nodeCastByTp.get(t.id) ?? []))
        .map(id => rootCastOf(id))
        .filter(id => {
          const node = byId.get(id);
          return node?.kind === 'characters' && !node.fields?._retired;
        })
    )];
    const cast = allCast.filter(id => !isRoleOrMentionLabel(byId.get(id)));
    const props = [...new Set(asIds(t.props).map(id => canonOf(id)).filter(id => byId.get(id)?.kind === 'props' && !byId.get(id)?.fields?._retired))];
    const rawAction = stripSpeakerPrefix(t.action);
    const samePlace = place && prevPlace && place === prevPlace && !headingAtTp.has(t.id);
    const activeCast = cast[0] ?? (samePlace ? prevPrimaryCast : null);
    const activeCastName = activeCast ? (clean(byId.get(activeCast)?.name) ?? activeCast) : null;
    const resolved_action = rawAction;
    let subject_continuity = null;
    if (rawAction && activeCastName) {
      const namesInAction = cast.map(id => clean(byId.get(id)?.name)).filter(Boolean);
      const mentionsAnyCast = namesInAction.some(name => {
        const firstToken = name.split(/\s+/)[0];
        return firstToken && new RegExp(`\\b${firstToken.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\b`, 'i').test(rawAction);
      });
      if (PRONOUN_START_RE.test(rawAction) || (!mentionsAnyCast && samePlace && prevPrimaryCast && !cast.length)) {
        subject_continuity = activeCast;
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

    const statedTod = todByTp.get(t.id) ?? clean(t.time_of_day) ?? null;
    const tpLane = clean(t.lane) ?? clean(t.story_time) ?? nodeLaneByTp.get(t.id) ?? null;
    if (tpLane && !lanes.some(l => l.name === tpLane || l.id === tpLane)) {
      lanes.push({ id: `lane_${tpLane.toLowerCase().replace(/[^a-z0-9]+/g, '_')}`, name: tpLane, kind: tpLane.toLowerCase().includes('flash') ? 'flashback' : (tpLane.toLowerCase().includes('parallel') ? 'parallel' : 'main'), time_points: [t.id] });
    } else if (tpLane) {
      const existingLane = lanes.find(l => l.name === tpLane || l.id === tpLane);
      if (existingLane && !existingLane.time_points.includes(t.id)) existingLane.time_points.push(t.id);
    }
    resolvedTps.push({
      id: t.id,
      order: t.order,
      text: clean(t.text) ?? '',
      clean_text: clean(sentMeta?.clean_text) ?? clean(t.text) ?? '',
      place,
      sublocation,
      scene_heading: headingAtTp.get(t.id)?.heading ?? null,
      time_of_day: statedTod ?? headingAtTp.get(t.id)?.time_of_day ?? activeHeading?.time_of_day ?? null,
      _stated_tod: statedTod,
      ...(tpLane ? { lane: tpLane } : {}),
      cast,
      _all_cast: allCast,
      props,
      action: rawAction,
      resolved_action,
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

  // 2. Group time points into Scenes by consecutive top-level place and stated time-of-day transitions
  const flowAt = flowOf([...byId.values()]);
  const scenes = [];
  for (const tp of resolvedTps) {
    const cur = scenes.at(-1);
    const locationChanged = Boolean(tp.place && cur?.location && tp.place !== cur.location);
    const todChanged = Boolean(
      tp._stated_tod &&
      cur?._stated_tod &&
      tp._stated_tod.toLowerCase() !== cur._stated_tod.toLowerCase() &&
      !tp._dialogue_in
    );
    const flowHere = flowAt.get(tp.id)?.flow, prevEnded = cur && flowAt.get(cur.time_points.at(-1))?.flow === 'end';
    const startsNewScene = !cur || locationChanged || todChanged || flowHere === 'enter' || prevEnded;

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
        _stated_tod: tp._stated_tod ?? null,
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
      if (!cur._stated_tod && tp._stated_tod) cur._stated_tod = tp._stated_tod;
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

  // Helper to evaluate a candidate board (a window of 1..MAX_BOARD_FRAMES time points)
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
    // Structural only: a clean start and end, and 1..MAX_BOARD_FRAMES frames. No fixed board length.
    const complete_beat = boundary_notes.length === 0 && boardIds.length >= 1 && boardIds.length <= MAX_BOARD_FRAMES;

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

    const candProps = [...new Set(cRows.flatMap(r => r.props))];
    const timeOfDay = firstRow?.time_of_day ?? sc.time_of_day;
    const shot_packet = {
      location: sc.location,
      location_name: sc.location_name,
      time_of_day: timeOfDay,
      continuity_key: `${sc.start_time_point || sc.scene_id}:${sc.location || 'unplaced'}:${timeOfDay || 'unspecified'}`,
      cast: cast.map(cid => {
        const cn = byId.get(cid);
        const look = characterLookText(cn);
        const wardrobe = characterWardrobeText(cid, cn, nodes, rootCastOf);
        const activeStates = nodes.filter(s => s.kind === 'state' && !s.fields?._retired && rootCastOf(s.fields?.of_node) === cid && (s.time_points || []).some(tp => inBoard.has(tp)));
        return {
          id: cid,
          name: clean(cn?.name) ?? cid,
          look,
          wardrobe,
          active_states: activeStates.map(s => ({ id: s.id, differences: s.fields?.differences ?? s.description ?? null, confirmed: s.fields?.confirmed === true })),
        };
      }),
      props: candProps.map(pid => ({ id: pid, name: clean(byId.get(pid)?.name) ?? pid })),
      dialogue_summary: [...on_screen_dialogue, ...voiceover_dialogue].map(d => `${d.speaker ? `${d.speaker}: ` : ''}"${safeSummary(d.line, 80)}"`).join(' / ') || null,
    };

    return {
      scene_id: sc.scene_id,
      location: sc.location,
      location_name: sc.location_name,
      time_of_day: timeOfDay,
      time_points: boardIds,
      cell_count: boardIds.length,
      time_point_count: boardIds.length,
      full_board: boardIds.length >= DEFAULT_BOARD_FRAMES,
      ...extra,
      complete_beat,
      score,
      boundary_notes,
      cast,
      cast_names,
      props: candProps,
      on_screen_dialogue,
      voiceover_dialogue,
      past_spoiler_line,
      summary: safeSummary(cRows.map(r => r.resolved_action || r.clean_text || r.text).filter(Boolean).join(' | '), 260),
      shot_packet,
      cells,
    };
  };

  // Map time points to scenes
  const tpToScene = new Map();
  for (const sc of scenes) {
    for (const tpId of sc.time_points) tpToScene.set(tpId, sc);
  }

  // 3. Build Board Candidates (1..MAX_BOARD_FRAMES frames) within each scene (default sequential cover + `complete_beat: true` sliding windows)
  const board_candidates = [];
  for (const sc of scenes) {
    const rows = sc._rows;
    sc.start_time_point = rows[0]?.id ?? null;
    sc.end_time_point = rows.at(-1)?.id ?? null;
    sc.scene_key = `scene_${sc.start_time_point || sc.scene_id}`;
    sc.count = rows.length;
    sc.time_point_count = rows.length;
    sc.cast = [...new Set(rows.flatMap(r => r.cast))];
    sc.cast_names = sc.cast.map(id => clean(byId.get(id)?.name) ?? id);
    sc.props = [...new Set(rows.flatMap(r => r.props))];
    sc.summary = buildSceneSummary(rows, sc.location_name);
    const sceneLanes = [...new Set(rows.map(r => r.lane).filter(Boolean))];
    if (sceneLanes.length === 1) sc.lane = sceneLanes[0];
    if (sceneLanes.length > 0) sc.lanes = sceneLanes;

    const sceneCandidates = [];
    const seenKeys = new Set();
    const addCandidate = (cRows, extra = {}) => {
      const key = cRows.map(r => r.id).join(',');
      if (seenKeys.has(key)) return;
      seenKeys.add(key);
      sceneCandidates.push(evaluateBoardWindow(cRows, sc, extra));
    };

    if (rows.length <= DEFAULT_BOARD_FRAMES) {
      addCandidate(rows, { short_scene: rows.length < DEFAULT_BOARD_FRAMES, film_cover: true });
    } else {
      // A. Default sequential cover from scene start (DEFAULT_BOARD_FRAMES per board, with an aligned trailing window note on any remainder)
      for (let i = 0; i < rows.length; i += DEFAULT_BOARD_FRAMES) {
        const slice = rows.slice(i, i + DEFAULT_BOARD_FRAMES);
        if (slice.length === DEFAULT_BOARD_FRAMES) {
          addCandidate(slice, { short_scene: false, film_cover: true });
        } else if (slice.length > 0) {
          addCandidate(slice, {
            short_scene: true,
            film_cover: true,
            aligned_window_time_points: rows.slice(rows.length - DEFAULT_BOARD_FRAMES).map(r => r.id),
          });
        }
      }
    }
    // B. Sliding windows of DEFAULT_BOARD_FRAMES..MAX_BOARD_FRAMES frames across the scene; include every `complete_beat: true`
    // window (and the trailing default-length anchor). Shorter boards come from the cover above or from any pick of 1..6.
    for (let len = DEFAULT_BOARD_FRAMES; len <= Math.min(MAX_BOARD_FRAMES, rows.length); len++) {
      for (let s = 0; s <= rows.length - len; s++) {
        const winRows = rows.slice(s, s + len);
        const key = winRows.map(r => r.id).join(',');
        if (seenKeys.has(key)) continue;
        const evaluated = evaluateBoardWindow(winRows, sc, { short_scene: false, sliding_window: true });
        if (evaluated.complete_beat || (len === DEFAULT_BOARD_FRAMES && s === rows.length - len)) {
          seenKeys.add(key);
          sceneCandidates.push(evaluated);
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
    delete sc._stated_tod;
  }

  for (let i = 1; i < scenes.length; i++) {
    const prev = scenes[i - 1], cur = scenes[i];
    const prevCast = new Set(prev.cast || []);
    const curCast = new Set(cur.cast || []);
    cur.transition_from_prev = {
      location_relation: cur.location === prev.location
        ? 'same_location'
        : (topLocation(cur.location, byId) === topLocation(prev.location, byId) && topLocation(cur.location, byId) ? 'sibling_sublocation' : 'new_location'),
      time_shift: cur.time_of_day !== prev.time_of_day
        ? `${prev.time_of_day || 'unspecified'} -> ${cur.time_of_day || 'unspecified'}`
        : 'continuous',
      cast_entered: [...curCast].filter(id => !prevCast.has(id)),
      cast_departed: [...prevCast].filter(id => !curCast.has(id)),
    };
  }

  // 4. Build deterministic Time-Point Cards + whole-unit snap windows before stripping internal span pointers
  const time_point_cards = resolvedTps.map((r, idx) => {
    const sc = tpToScene.get(r.id);
    const scene_id = sc?.scene_id ?? null;
    const location_name = sc?.location_name ?? r.place ?? 'Unplaced';
    const cast_names = r.cast.map(id => clean(byId.get(id)?.name) ?? id);
    const firstLine = r.dialogue[0] ?? null;
    const speaker = firstLine?.speaker ?? null;
    const line_preview = firstLine ? safeSummary(firstLine.line, 90) : null;
    const action_preview = cleanActionPreview(r, 110);
    let snapStart = r._dialogue_in?.startTp ?? r.id;
    let snapEnd = r._dialogue_out?.endTp ?? firstLine?.end_time_point ?? r.id;
    if (r.sentence_open_start && idx > 0 && snapStart === r.id) snapStart = resolvedTps[idx - 1].id;
    if (r.sentence_open_end && idx + 1 < resolvedTps.length && snapEnd === r.id) snapEnd = resolvedTps[idx + 1].id;
    const cardParts = [
      `[${scene_id || 'scene'} · ${location_name}${r.time_of_day ? ` · ${r.time_of_day}` : ''}]`,
      cast_names.length ? `Cast: ${cast_names.join(', ')}` : null,
      action_preview ? `Action: ${action_preview}` : null,
      line_preview ? `${speaker || 'Dialogue'}: "${line_preview}"` : null,
    ].filter(Boolean);
    const card = cardParts.join(' | ');
    r.scene_id = scene_id;
    r.card = card;
    return {
      time_point: r.id,
      order: r.order,
      scene_id,
      location: r.place,
      location_name,
      time_of_day: r.time_of_day,
      ...(r.lane ? { lane: r.lane } : {}),
      cast: r.cast,
      cast_names,
      speaker,
      line_preview,
      action: action_preview,
      card,
      snap_window: [snapStart, snapEnd],
    };
  });

  for (const r of resolvedTps) {
    delete r._dialogue_in;
    delete r._dialogue_out;
    delete r._stated_tod;
  }

  // 5. Build Deterministic Cast Roster, Location Roster & Indexes (name_table, where_is, who_with_whom, dialogue_index, state_timeline, readiness_report)
  const where_is = {};
  const recordWhere = (id, name, kind, tpId) => {
    if (!id || !tpId) return;
    if (!where_is[id]) where_is[id] = { id, name: name ?? id, kind, scenes: [], time_points: [], count: 0 };
    const entry = where_is[id];
    if (!entry.time_points.includes(tpId)) {
      entry.time_points.push(tpId);
      entry.count = entry.time_points.length;
    }
    const scId = tpToScene.get(tpId)?.scene_id;
    if (scId && !entry.scenes.includes(scId)) entry.scenes.push(scId);
  };

  for (const r of resolvedTps) {
    if (r.place) recordWhere(r.place, clean(byId.get(r.place)?.name) ?? tpToScene.get(r.id)?.location_name ?? r.place, 'locations', r.id);
    for (const cid of r._all_cast || r.cast) recordWhere(cid, clean(byId.get(cid)?.name) ?? cid, 'characters', r.id);
    for (const pid of r.props) recordWhere(pid, clean(byId.get(pid)?.name) ?? pid, 'props', r.id);
    delete r._all_cast;
  }
  for (const n of nodes) {
    if (n.fields?._retired || !['characters', 'locations', 'props'].includes(n.kind)) continue;
    const cid = n.kind === 'characters' ? rootCastOf(n.id) : (n.kind === 'locations' ? (topLocation(n.id, byId) ?? n.id) : canonOf(n.id));
    if (cid === n.id) {
      for (const tpId of n.time_points || []) {
        if (tpToScene.has(tpId)) recordWhere(cid, clean(n.name) ?? cid, n.kind, tpId);
      }
    }
  }

  // Name table with per-alias evidence
  const name_table = { entities: {}, by_name: {} };
  const registerName = (nm, canonId) => {
    const k = String(nm || '').trim().toLowerCase();
    if (k && !name_table.by_name[k]) name_table.by_name[k] = canonId;
  };
  for (const n of rawNodes) {
    if (n?.fields?._retired || !['characters', 'locations', 'props'].includes(n?.kind)) continue;
    const canonId = n.kind === 'characters' ? rootCastOf(canonOf(n.id)) : (n.kind === 'locations' ? (topLocation(canonOf(n.id), byId) ?? canonOf(n.id)) : canonOf(n.id));
    const canonNode = byId.get(canonId) ?? n;
    if (!name_table.entities[canonId]) {
      const isExtra = n.kind === 'characters' ? Boolean(isRoleOrMentionLabel(canonNode)) : false;
      name_table.entities[canonId] = {
        canonical_id: canonId,
        canonical_name: clean(canonNode.name) ?? canonId,
        kind: canonNode.kind,
        ...(n.kind === 'characters' ? { role: isExtra ? 'extra' : 'cast', is_extra: isExtra } : {}),
        scenes: where_is[canonId]?.scenes ?? [],
        time_points: where_is[canonId]?.time_points ?? [],
        aliases: [],
      };
      registerName(canonNode.name, canonId);
      registerName(canonId, canonId);
      for (const fn of canonNode.folded_names || []) registerName(fn, canonId);
    }
    if (n.id !== canonId || (clean(n.name) && clean(n.name) !== name_table.entities[canonId].canonical_name)) {
      const isNamedKinshipAlias = /^[A-Z][a-zA-Z\s'-]*[’']s\s+(?:mother|father|sister|brother|daughter|son|wife|husband)$/i.test(String(n.name ?? '').trim());
      if (n.kind === 'characters' && isRoleOrMentionLabel(n) && !isNamedKinshipAlias) continue;
      const tps = (n.time_points || []).filter(tp => tpToScene.has(tp));
      const scs = [...new Set(tps.map(tp => tpToScene.get(tp)?.scene_id).filter(Boolean))];
      const sampleTp = resolvedTps.find(t => t.id === tps[0]);
      const relation = n.id === canonId ? 'canonical' : (n.fields?.identity_of ? 'identity_of' : (canonOf(n.id) === canonId ? 'same_as' : 'born_from'));
      name_table.entities[canonId].aliases.push({
        alias_id: n.id,
        name: clean(n.name) ?? n.id,
        relation,
        scenes: scs,
        time_points: tps,
        sample_text: sampleTp ? safeSummary(sampleTp.text, 120) : null,
      });
      registerName(n.name, canonId);
      registerName(n.id, canonId);
    }
  }

  // Co-presence (`who_with_whom`)
  const pairMap = new Map();
  for (const r of resolvedTps) {
    const sortedCast = [...new Set(r.cast)].sort();
    for (let i = 0; i < sortedCast.length; i++) {
      for (let j = i + 1; j < sortedCast.length; j++) {
        const a = sortedCast[i], b = sortedCast[j];
        const key = `${a}|${b}`;
        if (!pairMap.has(key)) {
          pairMap.set(key, {
            pair: [a, b],
            names: [clean(byId.get(a)?.name) ?? a, clean(byId.get(b)?.name) ?? b],
            shared_scenes: [],
            shared_time_points: [],
            shared_count: 0,
          });
        }
        const entry = pairMap.get(key);
        if (!entry.shared_time_points.includes(r.id)) {
          entry.shared_time_points.push(r.id);
          entry.shared_count = entry.shared_time_points.length;
          entry.first_shared_time_point = entry.shared_time_points[0] ?? null;
          entry.last_shared_time_point = entry.shared_time_points.at(-1) ?? null;
        }
        if (r.scene_id && !entry.shared_scenes.includes(r.scene_id)) entry.shared_scenes.push(r.scene_id);
      }
    }
  }
  const who_with_whom = [...pairMap.values()].sort((a, b) => b.shared_count - a.shared_count);

  // Dialogue index by canonical speaker
  const dialogue_index = {};
  for (const r of resolvedTps) {
    for (const d of r.dialogue) {
      const rawSpk = d.speaker || 'Unknown';
      const normSpk = normSpeaker(rawSpk);
      const spkId = name_table.by_name[normSpk]
        ?? Object.values(name_table.entities).find(e => e.kind === 'characters' && e.canonical_name.toLowerCase().split(/\s+/)[0] === normSpk.split(/\s+/)[0])?.canonical_id
        ?? rawSpk;
      const spkName = byId.get(spkId)?.name ?? rawSpk;
      if (!dialogue_index[spkId]) {
        dialogue_index[spkId] = {
          speaker_id: spkId,
          speaker_name: spkName,
          total_lines: 0,
          on_camera_count: 0,
          voiceover_count: 0,
          scenes: [],
          lines: [],
        };
      }
      const entry = dialogue_index[spkId];
      entry.total_lines += 1;
      if (d.delivery === 'voiceover' || d.delivery === 'off_screen') entry.voiceover_count += 1;
      else entry.on_camera_count += 1;
      if (r.scene_id && !entry.scenes.includes(r.scene_id)) entry.scenes.push(r.scene_id);
      entry.lines.push({
        scene_id: r.scene_id,
        time_point: r.id,
        ...(d.end_time_point ? { end_time_point: d.end_time_point } : {}),
        delivery: d.delivery,
        line: d.line,
      });
    }
  }

  // State timeline per character
  const state_timeline = {};
  for (const s of nodes) {
    if (s.kind !== 'state' || s.fields?._retired || !s.fields?.of_node) continue;
    const rootId = rootCastOf(s.fields.of_node);
    if (!state_timeline[rootId]) state_timeline[rootId] = [];
    const tps = (s.time_points || []).filter(tp => tpToScene.has(tp));
    const scs = [...new Set(tps.map(tp => tpToScene.get(tp)?.scene_id).filter(Boolean))];
    state_timeline[rootId].push({
      state_id: s.id,
      identity_id: s.fields.of_node,
      differences: s.fields?.differences ?? s.description ?? null,
      confirmed: s.fields?.confirmed === true,
      scenes: scs,
      time_points: tps,
    });
  }

  // Cast Roster & Location Roster & Readiness Report
  // Include all root character nodes (both named cast and extras, tagged with `role: 'cast' | 'extra'` and `is_extra`)
  // so readiness lists extras for reference generation, while `readScenes` filters `cast_roster` to `!c.is_extra`.
  const rootCastNodes = nodes.filter(n => n.kind === 'characters' && !n.fields?._retired && rootCastOf(n.id) === n.id);
  rootCastNodes.sort((a, b) => {
    const aExtra = isRoleOrMentionLabel(a) ? 1 : 0;
    const bExtra = isRoleOrMentionLabel(b) ? 1 : 0;
    return (aExtra - bExtra) || ((where_is[b.id]?.count ?? (b.time_points || []).length) - (where_is[a.id]?.count ?? (a.time_points || []).length)) || a.id.localeCompare(b.id);
  });

  const cast_roster = rootCastNodes.map((n, idx) => {
    const f = n.fields || {};
    const isExtra = Boolean(isRoleOrMentionLabel(n));
    const look = characterLookText(n);
    const wardrobe = characterWardrobeText(n.id, n, nodes, rootCastOf);
    const mediaLinks = (Array.isArray(n.media) ? n.media : []).filter(l => !l.stale && l.is_current !== false);
    const has_reference = mediaLinks.some(l => l.role === 'sheet' || l.role === 'reference' || l.role === 'icon');
    const stList = state_timeline[n.id] ?? [];
    const scs = where_is[n.id]?.scenes ?? [];
    const tpCount = where_is[n.id]?.count ?? (n.time_points || []).length;
    const aliases = (name_table.entities[n.id]?.aliases || []).map(a => a.name).filter(nm => nm !== n.name);
    const missing_fields = [];
    if (!look) missing_fields.push('look/description');
    if (!wardrobe) missing_fields.push('wardrobe');
    return {
      id: n.id,
      billing_rank: idx + 1,
      name: clean(n.name) ?? n.id,
      role: isExtra ? 'extra' : 'cast',
      is_extra: isExtra,
      age: clean(f.age) ?? null,
      description: clean(n.description) ?? null,
      look,
      wardrobe,
      aliases: [...new Set(aliases)],
      scenes: scs,
      time_point_count: tpCount,
      states_count: stList.length,
      confirmed_states_count: stList.filter(s => s.confirmed).length,
      has_look: Boolean(look),
      has_reference,
      missing_fields,
      ...(absorbedLookQuotes(n.fields?.notes).length ? { look_evidence: absorbedLookQuotes(n.fields?.notes) } : {}),
    };
  });

  const topLocNodes = nodes.filter(n => n.kind === 'locations' && !n.fields?._retired && (topLocation(n.id, byId) ?? n.id) === n.id);
  topLocNodes.sort((a, b) => ((where_is[b.id]?.count ?? (b.time_points || []).length) - (where_is[a.id]?.count ?? (a.time_points || []).length)) || a.id.localeCompare(b.id));

  const location_roster = topLocNodes.map(n => {
    const look = locationLookText(n);
    const mediaLinks = (Array.isArray(n.media) ? n.media : []).filter(l => !l.stale && l.is_current !== false);
    const has_reference = mediaLinks.some(l => l.role === 'sheet' || l.role === 'reference' || l.role === 'icon');
    const scs = where_is[n.id]?.scenes ?? [];
    const tpCount = where_is[n.id]?.count ?? (n.time_points || []).length;
    const missing_fields = !look ? ['description/setting'] : [];
    return {
      id: n.id,
      name: clean(n.name) ?? n.id,
      interior_exterior: clean(n.fields?.interior_exterior) ?? null,
      description: clean(n.description) ?? null,
      look,
      scenes: scs,
      time_point_count: tpCount,
      has_look: Boolean(look),
      has_reference,
      missing_fields,
      ...(absorbedLookQuotes(n.fields?.notes).length ? { look_evidence: absorbedLookQuotes(n.fields?.notes) } : {}),
    };
  });

  const compassSummaryOf = kindList => nodes
    .filter(n => kindList.includes(n.kind) && !n.fields?._retired)
    .map(n => ({ id: n.id, kind: n.kind, name: clean(n.name) ?? n.id, description: clean(n.description) ?? null }));

  const story_compass = {
    roots_l1: compassSummaryOf(['time', 'space', 'genre', 'theme']),
    foundations_l2: compassSummaryOf(['setting', 'era', 'principles', 'tone', 'story_time']),
    world_l3: compassSummaryOf(['world', 'culture', 'existence', 'advancements', 'events']),
    development_l5: compassSummaryOf(['goals', 'conflicts', 'arcs', 'plot', 'perspective', 'narrator', 'relationships', 'motifs', 'character_interior']),
  };
  const foundationsPopulated = (
    story_compass.roots_l1.length +
    story_compass.foundations_l2.length +
    story_compass.world_l3.length +
    story_compass.development_l5.length
  ) > 0;

  const unconfirmed_states_count = Object.values(state_timeline).flat().filter(s => !s.confirmed).length;
  const leadCast = cast_roster.filter(c => !c.is_extra);
  const readinessPool = leadCast.length > 0 ? leadCast : cast_roster;
  const readiness_report = {
    summary: {
      characters_total: cast_roster.length,
      lead_cast_total: leadCast.length,
      extras_total: cast_roster.filter(c => c.is_extra).length,
      // Leads and extras are counted apart: an extra's look ("young", "long-tailed") must not read as lead coverage.
      lead_cast_with_look: leadCast.filter(c => c.has_look).length,
      lead_cast_with_reference: leadCast.filter(c => c.has_reference).length,
      lead_cast_missing_look: leadCast.filter(c => !c.has_look).map(c => c.name),
      lead_cast_missing_reference: leadCast.filter(c => !c.has_reference).map(c => c.name),
      extras_with_look: cast_roster.filter(c => c.is_extra && c.has_look).length,
      extras_with_reference: cast_roster.filter(c => c.is_extra && c.has_reference).length,
      locations_total: location_roster.length,
      locations_with_look: location_roster.filter(l => l.has_look).length,
      locations_with_reference: location_roster.filter(l => l.has_reference).length,
      unconfirmed_states_count,
      foundations_status: foundationsPopulated ? 'populated' : 'not_built_yet',
      ready_for_references: readinessPool.length > 0 && readinessPool.every(c => c.has_look),
      ready_for_storyboards: readinessPool.length > 0 && readinessPool.every(c => c.has_reference) && unconfirmed_states_count === 0,
    },
    characters: cast_roster,
    locations: location_roster,
  };

  const indexes = {
    name_table,
    where_is,
    who_with_whom,
    dialogue_index,
    state_timeline,
    story_compass,
    readiness_report,
  };

  // Any board of 1..6 frames is eligible; clean (complete_beat) boards before the spoiler line come first.
  const safeBoards = board_candidates.filter(b => !b.past_spoiler_line);
  const completeSafeBoards = safeBoards.filter(b => b.complete_beat);
  const trailerPool = completeSafeBoards.length ? completeSafeBoards : safeBoards;

  const output_guides = {
    film: {
      selection_unit: 'all_scenes_in_story_order',
      board_frames: BOARD_FRAMES,
      total_scenes: scenes.length,
      total_boards: board_candidates.filter(b => b.film_cover).length,
      audio_model: 'on_screen_dialogue_plus_scene_vo',
    },
    trailer: {
      selection_unit: 'board_picks',
      board_frames: BOARD_FRAMES,
      default_target_seconds: 60,
      default_board_budget: 4,
      spoiler_line: spoiler_line?.before_time_point ?? null,
      eligible_full_boards: trailerPool.map(b => b.board_id),
      audio_model: 'separate_narration_track_ducks_clip_audio_to_25_percent',
    },
    social: {
      selection_unit: '1_to_2_contiguous_boards',
      board_frames: BOARD_FRAMES,
      default_aspect_ratio: '9:16',
      eligible_full_boards: trailerPool.slice(0, 4).map(b => b.board_id),
      audio_model: 'hook_in_cell_1_tight_on_screen_audio',
    },
    music_video: {
      selection_unit: 'boards_on_song_grid',
      board_frames: BOARD_FRAMES,
      audio_model: 'master_song_replaces_clip_dialogue',
    },
    comic: {
      selection_unit: '1_to_N_panel_page_beats',
      board_frames: BOARD_FRAMES,
      audio_model: 'lettered_speech_balloons_and_narration_captions',
    },
    product_showcase: {
      selection_unit: '1_to_N_feature_callout_shots',
      board_frames: BOARD_FRAMES,
      audio_model: 'optional_voiceover_and_music_bed',
    },
    custom: {
      selection_unit: '1_to_N_composable_beats',
      board_frames: BOARD_FRAMES,
      audio_model: 'flexible_per_pick',
    },
  };

  const graph_notes = [];
  for (const n of nodes) {
    if (n.fields?._retired) continue;
    const notesStr = String(n.fields?.notes ?? '');
    if (!notesStr) continue;
    for (const line of notesStr.split('\n')) {
      const m = line.match(/^graph_note\s*\(([^)]*)\):\s*(.+)$/);
      if (m) {
        graph_notes.push({ node: n.id, name: n.name, meta: m[1].trim(), text: m[2].trim(), time_points: n.time_points || [] });
      }
    }
    if (n.kind === 'information' && /^form:\s*graph_note\b/m.test(notesStr) && !graph_notes.some(g => g.node === n.id)) {
      graph_notes.push({ node: n.id, name: n.name, text: notesStr.replace(/^form:\s*graph_note\s*\n?/m, '').trim(), time_points: n.time_points || [] });
    }
  }

  return {
    project_id,
    format: scriptStructure.format,
    total_time_points: totalTps,
    total_time_points: totalTps,
    board_frames: BOARD_FRAMES,
    spoiler_line,
    scenes,
    board_candidates,
    time_points: resolvedTps,
    time_point_cards,
    cast_roster,
    location_roster,
    story_compass,
    ...(lanes.length ? { lanes } : {}),
    ...(graph_notes.length ? { graph_notes } : {}),
    indexes,
    output_guides,
  };
}

/**
 * Deterministic Dialogue & Scene Snapping:
 * Given a compiled Story Map and a list of requested time points (or `{ from, to }`), expands the selection outward
 * so no multi-TP dialogue quote or open sentence is cut mid-unit, and recommends the cleanest covering board (1 to 6 frames).
 */
export function snapTimePointsToWholeUnits(map, input = []) {
  const cards = Array.isArray(map?.time_point_cards) ? map.time_point_cards : [];
  if (!cards.length) return { requested_time_points: [], snapped_time_points: [], added_time_points: [], snapped_to_board_id: null };
  const idxById = new Map(cards.map((c, i) => [c.time_point, i]));
  let requested = [];
  if (Array.isArray(input)) {
    requested = input.filter(id => idxById.has(id));
  } else if (input && typeof input === 'object') {
    const s = idxById.get(input.from) ?? 0;
    const e = idxById.get(input.to) ?? s;
    requested = cards.slice(Math.min(s, e), Math.max(s, e) + 1).map(c => c.time_point);
  }
  if (!requested.length) return { requested_time_points: [], snapped_time_points: [], added_time_points: [], snapped_to_board_id: null };

  let minIdx = Math.min(...requested.map(id => idxById.get(id)));
  let maxIdx = Math.max(...requested.map(id => idxById.get(id)));

  // Expand outward across snap_window boundaries
  let changed = true;
  while (changed) {
    changed = false;
    for (let i = minIdx; i <= maxIdx; i++) {
      const [wStart, wEnd] = cards[i].snap_window || [cards[i].time_point, cards[i].time_point];
      const sIdx = idxById.get(wStart);
      const eIdx = idxById.get(wEnd);
      if (sIdx !== undefined && sIdx < minIdx) { minIdx = sIdx; changed = true; }
      if (eIdx !== undefined && eIdx > maxIdx) { maxIdx = eIdx; changed = true; }
    }
  }

  const snapped = cards.slice(minIdx, maxIdx + 1).map(c => c.time_point);
  const reqSet = new Set(requested);
  const added = snapped.filter(id => !reqSet.has(id));
  const coveringBoard = (map.board_candidates || []).find(b => b.complete_beat && snapped.every(tp => b.time_points.includes(tp)))
    ?? (map.board_candidates || []).find(b => snapped.every(tp => b.time_points.includes(tp)))
    ?? null;

  return {
    requested_time_points: requested,
    snapped_time_points: snapped,
    added_time_points: added,
    snapped_to_board_id: coveringBoard?.board_id ?? null,
    board_time_points: coveringBoard?.time_points ?? null,
  };
}

/**
 * Deterministic Point-in-Time Character State Lookup ("Mei as of scene 4" / "Julie at time_point_0015"):
 * Returns ONLY what is true for that character in the target scene or time point.
 */
export function queryStateAt(map, { node, scene_id = null, time_point = null } = {}) {
  if (!map || !node) return null;
  const rawQuery = String(node).trim();
  const normQ = rawQuery.toLowerCase();
  const nameTable = map.indexes?.name_table ?? { entities: {}, by_name: {} };
  const canonId = (map.cast_roster || []).find(c => c.id === rawQuery)?.id
    ?? nameTable.by_name?.[normQ]
    ?? (map.cast_roster || []).find(c => c.name.toLowerCase().includes(normQ) || c.id.toLowerCase().includes(normQ))?.id
    ?? rawQuery;

  const rosterEntry = (map.cast_roster || []).find(c => c.id === canonId) ?? null;
  const targetScene = scene_id
    ? (map.scenes || []).find(s => s.scene_id === scene_id || String(s.index) === String(scene_id).replace(/^scene_0*/i, ''))
    : time_point
      ? (map.scenes || []).find(s => (s.time_points || []).includes(time_point))
      : (map.scenes || []).find(s => (s.cast || []).includes(canonId)) ?? map.scenes?.[0] ?? null;

  const targetTpIds = new Set(
    time_point && (!scene_id)
      ? [time_point]
      : (targetScene?.time_points ?? (time_point ? [time_point] : []))
  );
  const sceneTpIds = new Set(targetScene?.time_points ?? [...targetTpIds]);
  const allStates = map.indexes?.state_timeline?.[canonId] ?? [];
  const active_states = allStates.filter(s =>
    s.time_points.some(tp => targetTpIds.has(tp)) || (targetScene && s.scenes.includes(targetScene.scene_id))
  );

  const sceneRows = (map.time_points || []).filter(t => sceneTpIds.has(t.id));
  const present_in_scene = sceneRows.some(r => (r.cast || []).includes(canonId));
  const co_present_cast = [...new Set(sceneRows.flatMap(r => r.cast || []))].filter(id => id !== canonId).map(id => {
    const c = (map.cast_roster || []).find(x => x.id === id);
    return { id, name: c?.name ?? id };
  });
  const props_in_scene = [...new Set(sceneRows.flatMap(r => r.props || []))];
  const spkDialogue = (map.indexes?.dialogue_index?.[canonId]?.lines || []).filter(l =>
    sceneTpIds.has(l.time_point) || (targetScene && l.scene_id === targetScene.scene_id)
  );
  const actions_in_scene = sceneRows
    .filter(r => (r.cast || []).includes(canonId) || r.subject_continuity === canonId)
    .map(r => ({ time_point: r.id, action: r.resolved_action || r.action || r.clean_text }));

  const stateDiffs = active_states.map(s => s.differences).filter(Boolean);
  const effective_wardrobe_and_state = [
    rosterEntry?.wardrobe ? `Base wardrobe: ${rosterEntry.wardrobe}` : null,
    stateDiffs.length ? `Active state changes: ${stateDiffs.join('; ')}` : 'No special state overrides in this scene',
  ].filter(Boolean).join(' | ');

  return {
    node: canonId,
    name: rosterEntry?.name ?? canonId,
    query: { scene_id: targetScene?.scene_id ?? scene_id, time_point },
    present_in_scene,
    scene: targetScene ? {
      scene_id: targetScene.scene_id,
      location: targetScene.location,
      location_name: targetScene.location_name,
      time_of_day: targetScene.time_of_day,
      start_time_point: targetScene.start_time_point,
      end_time_point: targetScene.end_time_point,
    } : null,
    identity: rosterEntry ? {
      id: rosterEntry.id,
      name: rosterEntry.name,
      age: rosterEntry.age,
      look: rosterEntry.look,
      base_wardrobe: rosterEntry.wardrobe,
      has_reference: rosterEntry.has_reference,
    } : { id: canonId, name: canonId },
    active_states,
    effective_wardrobe_and_state,
    co_present_cast,
    props_in_scene,
    dialogue_in_scene: spkDialogue,
    actions_in_scene,
  };
}

/**
 * Loads the project graph (including `sa_sources` for deterministic screenplay structure) and compiles its Story Map.
 */
/** What the neighbour pass said about each time point, read from its notes node: time point id -> {flow, beat}. */
export function flowOf(nodes) {
  const out = new Map();
  for (const n of nodes) {
    const m = /^(time_point_\d+) notes$/.exec(String(n?.name ?? ''));
    if (!m) continue;
    const text = String(n.fields?.notes ?? n.notes ?? '');
    const flow = /^scene_flow: (.+)$/m.exec(text)?.[1]?.trim(), beat = /^beat: (.+)$/m.exec(text)?.[1]?.trim();
    if (flow || beat) out.set(m[1], { flow, beat });
  }
  return out;
}

export async function compileStoryMap(store, project_id) {
  const [nodes, timePoints, edges, sources] = await Promise.all([
    store.list('sa_nodes', { project_id }, { order: 'id.asc' }),
    store.list('sa_time_points', { project_id }, { order: 'order.asc' }),
    store.list('sa_edges', { project_id }),
    store.list('sa_sources', { project_id }).catch(() => []),
  ]);
  return buildStoryMap({ project_id, nodes, timePoints, edges, sources });
}
