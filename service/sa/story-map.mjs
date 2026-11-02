// STORY MAP - the structural Scene & 4-Cell Board Beat layer above raw 25-word time points.
// Groups time points by top-level location into scenes, groups each scene into 4-cell board candidates (the atomic unit
// of a storyboard and a video clip), folds same_as and born_from character aliases, joins split quotes across 25-word
// slice boundaries, and resolves subject continuity on pronoun-leading slices.
import { foldSameAs, swapMentionsToParent, canonicalSpeakerName } from './same-as.mjs';
import { resolveTimeOfDay } from './time_points.mjs';
import { topLocation, BOARD_SIZE } from './media.mjs';
import { deliveryOfSpeaker } from './media-inputs.mjs';

const clean = v => (typeof v === 'string' && v.trim() ? v.trim() : null);
const asIds = v => (Array.isArray(v) ? v : typeof v === 'string' && v ? [v] : []).filter(x => typeof x === 'string');
const normSpeaker = s => String(s ?? '')
  .replace(/\([^)]*\)/g, '')
  .replace(/\b(v\.?o\.?|o\.?s\.?|voice\s*over|off[- ]?screen)\b/gi, '')
  .trim()
  .toLowerCase();

const PRONOUN_START_RE = /^(?:he|she|they|him|her|his|their|it)\b/i;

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
    if (e.relation && e.relation !== 'born_from') continue;
    const child = canonOf(e.child_id), parent = canonOf(e.parent_id);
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
    const spk = rawSpk ? canonicalSpeakerName(rawSpk, rawNodes, edges) : undefined;
    const delivery = deliveryOfSpeaker(rawSpk, x?.delivery);
    const line = String(x?.line ?? x?.text ?? '').trim();
    return line ? { ...(spk ? { speaker: spk } : {}), line, delivery } : null;
  }).filter(Boolean);
}

/**
 * Pure compiler: builds the complete Story Map (resolved time points, scenes, 4-cell board candidates, spoiler line,
 * and workspace output guides) from nodes, timePoints, and edges.
 */
export function buildStoryMap({ project_id = null, nodes: rawNodes = [], timePoints: rawTps = [], edges = [] } = {}) {
  const { nodes, timePoints: foldedTps, canonOf } = foldSameAs(rawNodes, rawTps, edges);
  const rootCastOf = buildCastRootMap(nodes, edges, canonOf);
  const byId = new Map(nodes.map(n => [n.id, n]));
  const swapProse = txt => swapMentionsToParent(txt, rawNodes, edges);
  const orderedTps = [...foldedTps].sort((a, b) => ((a.order ?? 0) - (b.order ?? 0)) || String(a.id).localeCompare(String(b.id)));
  const todByTp = new Map(resolveTimeOfDay(orderedTps).map(r => [r.time_point, r.time_of_day]));

  // 1. Canonicalize cast, locations, props, and dialogue per time point
  const dialogueByTp = new Map(orderedTps.map(t => [t.id, normalizeDialogueList(t.dialogue, rawNodes, edges)]));
  for (let i = 0; i < orderedTps.length - 1; i++) {
    const tA = orderedTps[i], tB = orderedTps[i + 1];
    const placeA = topLocation(tA.location || null, byId), placeB = topLocation(tB.location || null, byId);
    if (placeA && placeB && placeA !== placeB) continue;
    const listA = dialogueByTp.get(tA.id) ?? [], listB = dialogueByTp.get(tB.id) ?? [];
    const lastA = listA.at(-1), firstB = listB[0];
    if (!lastA || !firstB) continue;
    const spkA = normSpeaker(lastA.speaker), spkB = normSpeaker(firstB.speaker);
    if (spkA && spkB && spkA !== spkB) continue;
    const openEnd = !/[.!?…"”']$/.test(lastA.line.trim());
    const contStart = /^[a-z,;—\-…]/.test(firstB.line.trim());
    if (openEnd || contStart) {
      const baseA = lastA.full_line ?? lastA.line;
      const joined = `${baseA.replace(/\s+$/, '')} ${firstB.line.replace(/^\s+/, '')}`.trim();
      lastA.full_line = joined;
      lastA.continues_into = tB.id;
      firstB.full_line = joined;
      firstB.continued_from = tA.id;
    }
  }

  // 2. Resolve self-contained actions (subject continuity across 25-word boundaries in the same scene)
  const resolvedTps = [];
  let prevPlace = null;
  let prevPrimaryCast = null;
  for (const t of orderedTps) {
    const rawLoc = t.location ? canonOf(t.location) : null;
    const place = topLocation(rawLoc, byId) ?? prevPlace ?? null;
    const sublocation = rawLoc && rawLoc !== place ? rawLoc : null;
    const cast = [...new Set(asIds(t.cast).map(id => rootCastOf(id)).filter(id => byId.get(id)?.kind === 'characters'))];
    const props = [...new Set(asIds(t.props).map(id => canonOf(id)).filter(id => byId.get(id)?.kind === 'props'))];
    const rawAction = clean(t.action);
    const samePlace = place && prevPlace && place === prevPlace;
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
    const textOpenStart = /^[a-z,;—\-…]/.test(String(t.text ?? '').trim());
    const textOpenEnd = Boolean(clean(t.text)) && !/[.!?…"”')\]—\-]$/.test(String(t.text ?? '').trim());
    resolvedTps.push({
      id: t.id,
      order: t.order,
      text: swapProse(clean(t.text) ?? ''),
      place,
      sublocation,
      time_of_day: todByTp.get(t.id) ?? clean(t.time_of_day) ?? null,
      cast,
      props,
      action: swapProse(rawAction),
      resolved_action: swapProse(resolved_action),
      ...(subject_continuity ? { subject_continuity } : {}),
      dialogue,
      sentence_open_start: textOpenStart || dialogue.some(d => Boolean(d.continued_from)),
      sentence_open_end: textOpenEnd || dialogue.some(d => Boolean(d.continues_into)),
    });
    if (place) prevPlace = place;
    if (cast.length === 1) prevPrimaryCast = cast[0];
    else if (cast.length > 1) prevPrimaryCast = cast[0];
    else if (!samePlace) prevPrimaryCast = null;
  }

  // 3. Group consecutive time points by top-level place into Scenes
  const scenes = [];
  for (const tp of resolvedTps) {
    const cur = scenes.at(-1);
    if (!cur || (tp.place && cur.location && tp.place !== cur.location)) {
      const idx = scenes.length + 1;
      const locNode = tp.place ? byId.get(tp.place) : null;
      scenes.push({
        scene_id: `scene_${String(idx).padStart(2, '0')}`,
        index: idx,
        location: tp.place ?? null,
        location_name: clean(locNode?.name) ?? tp.place ?? 'Unplaced',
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
        cur.location_name = clean(byId.get(tp.place)?.name) ?? tp.place;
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

  // 4. Build 4-Cell Board Candidates within each scene
  const board_candidates = [];
  for (const sc of scenes) {
    const rows = sc._rows;
    sc.start_time_point = rows[0]?.id ?? null;
    sc.end_time_point = rows.at(-1)?.id ?? null;
    sc.count = rows.length;
    sc.cast = [...new Set(rows.flatMap(r => r.cast))];
    sc.cast_names = sc.cast.map(id => clean(byId.get(id)?.name) ?? id);
    sc.props = [...new Set(rows.flatMap(r => r.props))];
    const actions = rows.map(r => r.resolved_action || r.text).filter(Boolean);
    sc.summary = actions.slice(0, 2).join(' — ').slice(0, 220) || sc.location_name;

    // Partition scene into 4-cell boards; if a scene has >= 4 time points and a trailing remainder < 4, also provide a
    // trailing 4-cell window anchored at the end of the scene if needed, or mark short scenes explicitly.
    const chunks = [];
    if (rows.length <= BOARD_SIZE) {
      chunks.push({ rows, short_scene: rows.length < BOARD_SIZE });
    } else {
      for (let i = 0; i < rows.length; i += BOARD_SIZE) {
        const slice = rows.slice(i, i + BOARD_SIZE);
        if (slice.length === BOARD_SIZE) {
          chunks.push({ rows: slice, short_scene: false });
        } else if (slice.length > 0) {
          // Keep the partial tail for full-film coverage, and also note the 4-cell aligned window rows.slice(-BOARD_SIZE)
          chunks.push({
            rows: slice,
            short_scene: true,
            aligned_4_cell_time_points: rows.slice(rows.length - BOARD_SIZE).map(r => r.id),
          });
        }
      }
    }

    for (const chunk of chunks) {
      const cRows = chunk.rows;
      const bIdx = board_candidates.length + 1;
      const boardIds = cRows.map(r => r.id);
      const inBoard = new Set(boardIds);
      const firstRow = cRows[0], lastRow = cRows.at(-1);
      const boundary_notes = [];
      const contFrom = firstRow?.dialogue?.find(d => d.continued_from && !inBoard.has(d.continued_from));
      if (contFrom) boundary_notes.push(`Starts mid-quote continued from ${contFrom.continued_from}`);
      const contInto = lastRow?.dialogue?.find(d => d.continues_into && !inBoard.has(d.continues_into));
      if (contInto) boundary_notes.push(`Ends mid-quote continuing into ${contInto.continues_into}`);
      if (firstRow?.subject_continuity && !firstRow.cast.includes(firstRow.subject_continuity)) {
        boundary_notes.push(`Cell 1 inherits subject ${clean(byId.get(firstRow.subject_continuity)?.name) ?? firstRow.subject_continuity} from preceding beat`);
      }

      const on_screen_dialogue = [];
      const voiceover_dialogue = [];
      for (const r of cRows) {
        for (const d of r.dialogue) {
          const item = { time_point: r.id, ...(d.speaker ? { speaker: d.speaker } : {}), line: d.full_line ?? d.line, delivery: d.delivery };
          if (d.delivery === 'voiceover' || d.delivery === 'off_screen') voiceover_dialogue.push(item);
          else on_screen_dialogue.push(item);
        }
      }

      const cast = [...new Set(cRows.flatMap(r => r.cast))];
      const cast_names = cast.map(id => clean(byId.get(id)?.name) ?? id);
      const past_spoiler_line = boardIds.some(id => restrictedSet.has(id));
      const posRatio = totalTps > 0 ? (resolvedTps.findIndex(t => t.id === firstRow.id) / totalTps) : 0;
      const suggested_role = past_spoiler_line
        ? 'button'
        : bIdx === 1 || voiceover_dialogue.length > 0 && posRatio < 0.25
          ? 'hook'
          : posRatio < 0.25
            ? 'world'
            : posRatio < 0.45
              ? 'inciting'
              : posRatio < 0.65
                ? 'escalation'
                : 'turn';

      const cells = cRows.map((r, idx) => ({
        cell: idx + 1,
        time_point: r.id,
        preview: (r.resolved_action || r.text || '').slice(0, 140),
        action: r.resolved_action,
        on_screen_dialogue: r.dialogue.filter(d => d.delivery === 'on_camera').map(d => ({ ...(d.speaker ? { speaker: d.speaker } : {}), line: d.full_line ?? d.line })),
        voiceover_dialogue: r.dialogue.filter(d => d.delivery !== 'on_camera').map(d => ({ ...(d.speaker ? { speaker: d.speaker } : {}), line: d.full_line ?? d.line, delivery: d.delivery })),
      }));

      board_candidates.push({
        board_id: `board_${String(bIdx).padStart(2, '0')}`,
        index: bIdx,
        scene_id: sc.scene_id,
        location: sc.location,
        location_name: sc.location_name,
        time_of_day: firstRow?.time_of_day ?? sc.time_of_day,
        time_points: boardIds,
        cell_count: boardIds.length,
        full_board: boardIds.length === BOARD_SIZE,
        ...(chunk.short_scene ? { short_scene: true } : {}),
        ...(chunk.aligned_4_cell_time_points ? { aligned_4_cell_time_points: chunk.aligned_4_cell_time_points } : {}),
        complete_beat: boundary_notes.length === 0 && boardIds.length === BOARD_SIZE,
        boundary_notes,
        cast,
        cast_names,
        on_screen_dialogue,
        voiceover_dialogue,
        suggested_role,
        past_spoiler_line,
        summary: cRows.map(r => r.resolved_action || r.text).filter(Boolean).join(' | ').slice(0, 220),
        cells,
      });
    }
    delete sc._rows;
  }

  const fullSafeBoards = board_candidates.filter(b => b.full_board && !b.past_spoiler_line);
  const output_guides = {
    film: {
      selection_unit: 'all_scenes_in_story_order',
      board_size: BOARD_SIZE,
      total_scenes: scenes.length,
      total_boards: board_candidates.length,
      audio_model: 'on_screen_dialogue_plus_scene_vo',
    },
    trailer: {
      selection_unit: '4_cell_board_picks',
      board_size: BOARD_SIZE,
      default_target_seconds: 60,
      default_board_budget: 4,
      spoiler_line: spoiler_line?.before_time_point ?? null,
      eligible_full_boards: fullSafeBoards.map(b => b.board_id),
      audio_model: 'separate_narration_track_ducks_clip_audio_to_25_percent',
    },
    social: {
      selection_unit: '1_to_2_contiguous_4_cell_boards',
      board_size: BOARD_SIZE,
      default_aspect_ratio: '9:16',
      eligible_full_boards: fullSafeBoards.slice(0, 4).map(b => b.board_id),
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
 * Loads the project graph and compiles its Story Map.
 */
export async function compileStoryMap(store, project_id) {
  const [nodes, timePoints, edges] = await Promise.all([
    store.list('sa_nodes', { project_id }, { order: 'id.asc' }),
    store.list('sa_time_points', { project_id }, { order: 'order.asc' }),
    store.list('sa_edges', { project_id }),
  ]);
  return buildStoryMap({ project_id, nodes, timePoints, edges });
}
