import type { GEdge, GNode, Graph, TimePoint } from './types';

export type LensId = 'focused' | 'detailed' | 'narrative' | 'list' | 'timeline';

export const NARRATIVE_LENS: LensId = 'narrative';

export const ALL_LENSES: readonly LensId[] = Object.freeze([
  'focused',
  'detailed',
  'narrative',
  'list',
  'timeline',
]);

export const LENS_LABELS: Readonly<Record<LensId, string>> = Object.freeze({
  focused: 'Focused graph',
  detailed: 'Detailed graph',
  narrative: 'Narrative',
  list: 'List / library',
  timeline: 'Timeline / page',
});

export const LENS_HINTS: Readonly<Record<LensId, string>> = Object.freeze({
  focused: 'Characters, locations, wardrobe, dialogue, actions and time points',
  detailed: 'Everything in the story graph, including themes, arcs and time of day',
  narrative: 'Story progression, cast, dialogue and chronology or presentation order',
  list: 'Browse, search and filter references or media',
  timeline: 'Output order, timing and panel editing',
});

export type TimeAnchorMode = 'opus_context' | 'audio_first_tts' | 'supplied_audio';
export type DurationSource =
  | 'model_estimate'
  | 'user_edit'
  | 'workspace_override'
  | 'measured_audio'
  | 'media_observed';

export interface NarrativeDialogueItem {
  id: string;
  speakerEntityId: string | null;
  speakerLabel: string;
  deliveryMode: string;
  text: string;
}

export interface NarrativeEntityRef {
  id: string;
  type: string;
  label: string;
}

export interface NarrativeBeatEntry {
  tpId: string;
  ordinal: number;
  label: string;
  startSeconds: number;
  endSeconds: number;
  durationSeconds: number;
  durationSource: DurationSource;
  timeAnchorMode: TimeAnchorMode;
  audioAnchorAssetId: string | null;
  sequenceRef: string | null;
  sequenceBoundary: string | null;
  location: NarrativeEntityRef | null;
  cast: readonly NarrativeEntityRef[];
  actions: readonly string[];
  dialogue: readonly NarrativeDialogueItem[];
  inRange: boolean;
  isSelected: boolean;
}

export interface NarrativeLensProjection {
  lens: 'narrative';
  order: 'chronology' | 'presentation';
  totalDurationSeconds: number;
  entries: readonly NarrativeBeatEntry[];
  selectedId: string | null;
  selectedVisible: boolean;
  filterRecoveryPath: { action: 'clear_range'; targetId: string } | null;
}

export interface NarrativeProjectionOptions {
  order?: 'chronology' | 'presentation';
  presentationOrderTpIds?: readonly string[];
  range?: readonly [number, number] | null;
  selectedId?: string | null;
}

export interface PatchTimePointCommand {
  operation: 'story.patchTimePoint';
  tpId: string;
  expectedRevision?: number;
  patch: {
    duration_seconds: number;
    duration_source: DurationSource;
    timeAnchorMode?: TimeAnchorMode;
    audio_anchor_asset_id?: string | null;
  };
}

export interface TimePointDurationBindingResult {
  command: PatchTimePointCommand;
  previewTimePoint: TimePoint;
}

const CAST_RE = /(^|\.)(cast|characters?)$/i;
const PLACE_RE = /(^|\.)(locations?|places?|settings?)$/i;
const DIALOGUE_RE = /(^|\.)dialogue$/i;
const ACTION_RE = /(^|\.)action$/i;

function readPropString(props: Record<string, unknown> | undefined, key: string): string | null {
  const val = props?.[key];
  return typeof val === 'string' && val.trim().length > 0 ? val.trim() : null;
}

function readDurationSeconds(tp: TimePoint): number {
  const propDur = tp.props?.duration_seconds;
  if (typeof propDur === 'number' && Number.isFinite(propDur) && propDur > 0) {
    return propDur;
  }
  if (
    typeof tp.start === 'number' &&
    typeof tp.end === 'number' &&
    Number.isFinite(tp.start) &&
    Number.isFinite(tp.end) &&
    tp.end > tp.start
  ) {
    return Number((tp.end - tp.start).toFixed(3));
  }
  return 4;
}

function readDurationSource(tp: TimePoint): DurationSource {
  const src = tp.props?.duration_source;
  if (
    src === 'model_estimate' ||
    src === 'user_edit' ||
    src === 'workspace_override' ||
    src === 'measured_audio' ||
    src === 'media_observed'
  ) {
    return src;
  }
  return 'model_estimate';
}

function readTimeAnchorMode(tp: TimePoint): TimeAnchorMode {
  const mode = tp.props?.timeAnchorMode ?? tp.props?.time_anchor_mode;
  if (mode === 'audio_first_tts' || mode === 'supplied_audio' || mode === 'opus_context') {
    return mode;
  }
  return 'opus_context';
}

function indexEdgesByTarget(edges: readonly GEdge[]): Map<string, GNode['id'][]> {
  const byTp = new Map<string, string[]>();
  for (const edge of edges) {
    if (!edge?.source || !edge?.target) continue;
    const listA = byTp.get(edge.target) ?? [];
    listA.push(edge.source);
    byTp.set(edge.target, listA);

    const listB = byTp.get(edge.source) ?? [];
    listB.push(edge.target);
    byTp.set(edge.source, listB);
  }
  return byTp;
}

/**
 * Pure, non-mutating Narrative lens transform over a Story Atom graph.
 * Preserves canonical graph state and selection across chronology/presentation ordering.
 */
export function toNarrativeLensProjection(
  graph: Graph,
  options: NarrativeProjectionOptions = {},
): NarrativeLensProjection {
  const order = options.order === 'presentation' ? 'presentation' : 'chronology';
  const selectedId = options.selectedId ?? null;
  const range = options.range ?? null;

  const nodeById = new Map<string, GNode>();
  for (const node of graph.nodes ?? []) {
    nodeById.set(node.id, node);
  }
  const neighborsByTp = indexEdgesByTarget(graph.edges ?? []);

  const rawTimepoints = [...(graph.timepoints ?? [])].sort((a, b) => a.index - b.index);
  let orderedTimepoints = rawTimepoints;
  if (order === 'presentation' && options.presentationOrderTpIds?.length) {
    const tpMap = new Map(rawTimepoints.map((tp) => [tp.id, tp]));
    const seen = new Set<string>();
    const custom: TimePoint[] = [];
    for (const id of options.presentationOrderTpIds) {
      const found = tpMap.get(id);
      if (found && !seen.has(id)) {
        seen.add(id);
        custom.push(found);
      }
    }
    for (const tp of rawTimepoints) {
      if (!seen.has(tp.id)) custom.push(tp);
    }
    orderedTimepoints = custom;
  }

  let cursor = 0;
  let selectedVisible = selectedId === null;
  const entries: NarrativeBeatEntry[] = orderedTimepoints.map((tp) => {
    const durationSeconds = readDurationSeconds(tp);
    const startSeconds = Number(cursor.toFixed(3));
    const endSeconds = Number((cursor + durationSeconds).toFixed(3));
    cursor = endSeconds;

    const inRange =
      !range || (tp.index >= Math.min(range[0], range[1]) && tp.index <= Math.max(range[0], range[1]));

    const linkedIds = new Set<string>(neighborsByTp.get(tp.id) ?? []);
    const presentIds = Array.isArray(tp.props?.present_entity_ids)
      ? (tp.props!.present_entity_ids as unknown[]).filter((x): x is string => typeof x === 'string')
      : [];
    for (const id of presentIds) linkedIds.add(id);

    let location: NarrativeEntityRef | null = null;
    const locProp = readPropString(tp.props, 'location_entity_id');
    if (locProp) {
      const locNode = nodeById.get(locProp);
      location = { id: locProp, type: locNode?.type ?? 'LOCATION', label: locNode?.label ?? locProp };
    }

    const cast: NarrativeEntityRef[] = [];
    const actions: string[] = [];
    const dialogue: NarrativeDialogueItem[] = [];

    const propAction = readPropString(tp.props, 'action_summary');
    if (propAction) actions.push(propAction);

    if (Array.isArray(tp.props?.dialogue)) {
      tp.props!.dialogue.forEach((raw, idx) => {
        if (!raw || typeof raw !== 'object') return;
        const d = raw as Record<string, unknown>;
        const text = typeof d.text === 'string' ? d.text : '';
        if (!text) return;
        const speakerId = typeof d.speaker_entity_id === 'string' ? d.speaker_entity_id : null;
        const speakerNode = speakerId ? nodeById.get(speakerId) : undefined;
        dialogue.push({
          id: typeof d.utterance_ref === 'string' ? d.utterance_ref : `${tp.id}_dlg_${idx}`,
          speakerEntityId: speakerId,
          speakerLabel: speakerNode?.label ?? speakerId ?? 'Narrator',
          deliveryMode: typeof d.delivery_mode === 'string' ? d.delivery_mode : 'physically_spoken',
          text,
        });
      });
    }

    for (const id of linkedIds) {
      const node = nodeById.get(id);
      if (!node) continue;
      if (CAST_RE.test(node.type)) {
        if (!cast.some((c) => c.id === node.id)) {
          cast.push({ id: node.id, type: node.type, label: node.label });
        }
      } else if (PLACE_RE.test(node.type) && !location) {
        location = { id: node.id, type: node.type, label: node.label };
      } else if (ACTION_RE.test(node.type) && node.label) {
        if (!actions.includes(node.label)) actions.push(node.label);
      } else if (DIALOGUE_RE.test(node.type) && node.label && dialogue.length === 0) {
        const speakerId = readPropString(node.props, 'speaker_entity_id');
        const speakerNode = speakerId ? nodeById.get(speakerId) : undefined;
        dialogue.push({
          id: node.id,
          speakerEntityId: speakerId,
          speakerLabel: speakerNode?.label ?? readPropString(node.props, 'speaker') ?? 'Speaker',
          deliveryMode: readPropString(node.props, 'delivery_mode') ?? 'physically_spoken',
          text: node.label,
        });
      }
    }

    const isSelected =
      selectedId !== null &&
      (tp.id === selectedId ||
        location?.id === selectedId ||
        cast.some((c) => c.id === selectedId) ||
        dialogue.some((d) => d.id === selectedId || d.speakerEntityId === selectedId));

    if (isSelected && inRange) {
      selectedVisible = true;
    }

    return Object.freeze({
      tpId: tp.id,
      ordinal: tp.index,
      label: tp.label,
      startSeconds,
      endSeconds,
      durationSeconds,
      durationSource: readDurationSource(tp),
      timeAnchorMode: readTimeAnchorMode(tp),
      audioAnchorAssetId: readPropString(tp.props, 'audio_anchor_asset_id'),
      sequenceRef: readPropString(tp.props, 'sequence_ref'),
      sequenceBoundary: readPropString(tp.props, 'sequence_boundary'),
      location,
      cast: Object.freeze(cast),
      actions: Object.freeze(actions),
      dialogue: Object.freeze(dialogue),
      inRange,
      isSelected,
    });
  });

  return Object.freeze({
    lens: 'narrative',
    order,
    totalDurationSeconds: Number(cursor.toFixed(3)),
    entries: Object.freeze(entries),
    selectedId,
    selectedVisible,
    filterRecoveryPath:
      selectedId !== null && !selectedVisible
        ? Object.freeze({ action: 'clear_range' as const, targetId: selectedId })
        : null,
  });
}

/**
 * Pure mutability binder for editing `tp.duration_seconds` directly via `story.patchTimePoint`.
 * Validates finite positive durations and returns both the command payload and a non-mutated preview TimePoint.
 */
export function bindTimePointDurationPatch(
  tp: TimePoint,
  nextDurationSeconds: number,
  options: {
    expectedRevision?: number;
    durationSource?: DurationSource;
    timeAnchorMode?: TimeAnchorMode;
    audioAnchorAssetId?: string | null;
  } = {},
): TimePointDurationBindingResult {
  if (typeof nextDurationSeconds !== 'number' || !Number.isFinite(nextDurationSeconds) || nextDurationSeconds <= 0) {
    throw new RangeError('tp.duration_seconds must be a finite number > 0');
  }
  const roundedDuration = Number(nextDurationSeconds.toFixed(3));
  const durationSource: DurationSource = options.durationSource ?? 'user_edit';
  const timeAnchorMode = options.timeAnchorMode ?? readTimeAnchorMode(tp);
  const audioAnchorAssetId =
    options.audioAnchorAssetId !== undefined
      ? options.audioAnchorAssetId
      : readPropString(tp.props, 'audio_anchor_asset_id');

  const command: PatchTimePointCommand = {
    operation: 'story.patchTimePoint',
    tpId: tp.id,
    ...(options.expectedRevision !== undefined ? { expectedRevision: options.expectedRevision } : {}),
    patch: {
      duration_seconds: roundedDuration,
      duration_source: durationSource,
      timeAnchorMode,
      ...(audioAnchorAssetId !== undefined ? { audio_anchor_asset_id: audioAnchorAssetId } : {}),
    },
  };

  const start = typeof tp.start === 'number' && Number.isFinite(tp.start) ? tp.start : 0;
  const previewTimePoint: TimePoint = {
    ...tp,
    start,
    end: Number((start + roundedDuration).toFixed(3)),
    props: {
      ...(tp.props ?? {}),
      duration_seconds: roundedDuration,
      duration_source: durationSource,
      timeAnchorMode,
      ...(audioAnchorAssetId !== undefined ? { audio_anchor_asset_id: audioAnchorAssetId } : {}),
    },
  };

  return { command, previewTimePoint };
}
