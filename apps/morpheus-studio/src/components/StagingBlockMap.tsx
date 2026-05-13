import { useEffect, useMemo, useState } from 'react';
import { ArrowDown, ArrowLeft, ArrowRight, ArrowUp, Pause, Play } from 'lucide-react';
import type { OutlineFrame } from '../types';

const POSITION_X: Record<string, number> = {
  frame_left: 6,
  frame_left_third: 27,
  frame_center: 50,
  frame_right_third: 73,
  frame_right: 94,
};

const FACING_CLASS: Record<string, string> = {
  toward_camera: 'facing-camera',
  away: 'facing-away',
  profile_left: 'facing-left',
  three_quarter_left: 'facing-left-soft',
  profile_right: 'facing-right',
  three_quarter_right: 'facing-right-soft',
};

const FACING_LABEL: Record<string, string> = {
  toward_camera: 'Facing camera',
  away: 'Facing away',
  profile_left: 'Profile left',
  three_quarter_left: 'Three-quarter left',
  profile_right: 'Profile right',
  three_quarter_right: 'Three-quarter right',
};

const EYE_LABEL: Record<string, string> = {
  forward: 'Eyes forward',
  glancing_left: 'Eyes left',
  glancing_right: 'Eyes right',
  upward: 'Eyes up',
  downward: 'Eyes down',
  closed: 'Eyes closed',
};

type FrameStagingRecord = Record<string, unknown>;

interface FrameSample {
  key: string;
  label: string;
  frame: OutlineFrame;
}

interface LayoutPoint {
  id: string;
  x: number;
  y: number;
}

interface CastFrameEntry {
  id: string;
  position: string;
  facing: string;
  eyes: string;
  lookingAt?: string;
}

interface PropFrameEntry {
  id: string;
  position: string;
  holderCastId?: string;
  relationSummary?: string;
}

interface CastLayoutPoint extends LayoutPoint, CastFrameEntry {}

interface PropLayoutPoint extends LayoutPoint {
  position: string;
  relationSummary?: string;
}

export function outlineFrameHasPlacement(frame: OutlineFrame | null | undefined): boolean {
  if (!frame) {
    return false;
  }
  return Boolean(
    (Array.isArray(frame.castVisible) && frame.castVisible.length > 0) ||
    (Array.isArray(frame.propVisible) && frame.propVisible.length > 0) ||
    (Array.isArray(frame.cast) && frame.cast.length > 0) ||
    (Array.isArray(frame.props) && frame.props.length > 0),
  );
}

function labelFromId(id: string, names?: Record<string, string>): string {
  const named = names?.[id];
  if (named) {
    return named;
  }
  return id
    .replace(/^(cast|prop|loc)_/, '')
    .split('_')
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ');
}

function textValue(record: FrameStagingRecord | undefined, ...keys: string[]): string {
  if (!record) {
    return '';
  }
  for (const key of keys) {
    const value = record[key];
    if (typeof value === 'string' && value.trim()) {
      return value.trim();
    }
    if (typeof value === 'number' && Number.isFinite(value)) {
      return String(value);
    }
  }
  return '';
}

function uniqueText(values: Array<string | null | undefined>): string[] {
  return [...new Set(values.map((value) => String(value || '').trim()).filter(Boolean))];
}

function recordsById(records: FrameStagingRecord[], idKeys: string[]): Map<string, FrameStagingRecord> {
  const out = new Map<string, FrameStagingRecord>();
  for (const record of records) {
    const id = textValue(record, ...idKeys);
    if (id && !out.has(id)) {
      out.set(id, record);
    }
  }
  return out;
}

function normalizedToken(value: string): string {
  return value.toLowerCase().replace(/[\s-]+/g, '_');
}

function positionToken(value: string | undefined): string {
  const token = normalizedToken(value || '');
  if (POSITION_X[token] !== undefined) {
    return token;
  }
  if (token.includes('left') && token.includes('third')) {
    return 'frame_left_third';
  }
  if (token.includes('right') && token.includes('third')) {
    return 'frame_right_third';
  }
  if (token.includes('left')) {
    return 'frame_left';
  }
  if (token.includes('right')) {
    return 'frame_right';
  }
  if (token.includes('center') || token.includes('middle')) {
    return 'frame_center';
  }
  return 'frame_center';
}

function normalizeFacing(value: string | undefined): string {
  const token = normalizedToken(value || '');
  if (!token) {
    return 'toward_camera';
  }
  if (token.includes('away') || token.includes('back')) {
    return 'away';
  }
  const isThreeQuarter = token.includes('three') || token.includes('3_4') || token.includes('quarter');
  if (token.includes('left')) {
    return isThreeQuarter ? 'three_quarter_left' : 'profile_left';
  }
  if (token.includes('right')) {
    return isThreeQuarter ? 'three_quarter_right' : 'profile_right';
  }
  if (token.includes('camera') || token.includes('front') || token.includes('forward') || token.includes('toward')) {
    return 'toward_camera';
  }
  return 'toward_camera';
}

function normalizeEyes(value: string | undefined): string {
  const token = normalizedToken(value || '');
  if (!token) {
    return 'forward';
  }
  if (token.includes('closed')) {
    return 'closed';
  }
  if (token.includes('up')) {
    return 'upward';
  }
  if (token.includes('down')) {
    return 'downward';
  }
  if (token.includes('left')) {
    return 'glancing_left';
  }
  if (token.includes('right')) {
    return 'glancing_right';
  }
  return 'forward';
}

function positionFor(value?: string): number {
  return POSITION_X[value || ''] ?? 50;
}

function compactLabel(label: string): string {
  return label;
}

function clusterOffset(index: number, compact: boolean): { x: number; y: number } {
  const xOffsets = compact ? [0, -4, 4, -7, 7] : [0, -5, 5, -9, 9, -13, 13];
  const yOffsets = compact ? [0, 10, -6, 15, -11] : [0, 8, -7, 15, -14, 21, -21];
  return {
    x: xOffsets[index % xOffsets.length],
    y: yOffsets[index % yOffsets.length],
  };
}

function frameSamples(frames: OutlineFrame[] | undefined): FrameSample[] {
  const usable = (frames || []).filter(outlineFrameHasPlacement);
  if (usable.length === 0) {
    return [];
  }
  const selected = usable.length <= 3
    ? usable
    : [usable[0], usable[Math.floor((usable.length - 1) / 2)], usable[usable.length - 1]];
  return selected
    .filter((frame, index, list) => list.findIndex((item) => item.frameId === frame.frameId && item.localFrame === frame.localFrame) === index)
    .map((frame, index) => {
      const localFrame = Number.isFinite(Number(frame.localFrame)) ? Number(frame.localFrame) : index + 1;
      return {
        key: frame.frameId || `frame-${localFrame}-${index}`,
        label: `F${localFrame}`,
        frame,
      };
    });
}

function buildCastEntries(frame: OutlineFrame, characters: string[]): CastFrameEntry[] {
  const records = Array.isArray(frame.castVisible) ? frame.castVisible : [];
  const byId = recordsById(records, ['cast_id', 'entity_id', 'id']);
  const frameCast = Array.isArray(frame.cast) ? frame.cast : [];
  const ids = uniqueText([
    ...Array.from(byId.keys()),
    ...frameCast,
    ...(byId.size === 0 && frameCast.length === 0 ? characters : []),
  ]);

  return ids.map((id) => {
    const record = byId.get(id);
    return {
      id,
      position: positionToken(textValue(record, 'position', 'screen_position', 'spatial_position', 'position_block_token')),
      facing: normalizeFacing(textValue(record, 'head_facing', 'body_facing', 'facing_direction', 'facing')),
      eyes: normalizeEyes(textValue(record, 'eye_direction', 'eyes', 'gaze_direction')),
      lookingAt: textValue(record, 'looking_at', 'look_target', 'target') || undefined,
    };
  });
}

function buildPropEntries(frame: OutlineFrame, propsPresent: string[]): PropFrameEntry[] {
  const records = Array.isArray(frame.propVisible) ? frame.propVisible : [];
  const byId = recordsById(records, ['prop_id', 'entity_id', 'id']);
  const frameProps = Array.isArray(frame.props) ? frame.props : [];
  const ids = uniqueText([
    ...Array.from(byId.keys()),
    ...frameProps,
    ...(byId.size === 0 && frameProps.length === 0 ? propsPresent : []),
  ]);

  return ids.map((id) => {
    const record = byId.get(id);
    const holderCastId = textValue(record, 'holder_cast_id', 'held_by', 'cast_id') || undefined;
    const relationSummary = textValue(
      record,
      'frame_role',
      'condition_or_action',
      'interaction_document',
      'relation',
      'relationship',
      'condition',
    ) || (holderCastId ? 'held' : undefined);
    return {
      id,
      position: positionToken(textValue(record, 'position', 'screen_position', 'spatial_position', 'position_block_token')),
      holderCastId,
      relationSummary,
    };
  });
}

function gazeTargetX(castPoint: CastLayoutPoint, target?: string): number {
  const normalized = (target || '').toLowerCase();
  if (normalized.includes('left')) return Math.max(2, castPoint.x - 18);
  if (normalized.includes('right')) return Math.min(98, castPoint.x + 18);
  if (normalized === 'camera' || normalized === 'forward') return castPoint.x;
  if (normalized === 'distance') {
    if (castPoint.eyes === 'glancing_left' || castPoint.facing.includes('left')) return Math.max(2, castPoint.x - 22);
    if (castPoint.eyes === 'glancing_right' || castPoint.facing.includes('right')) return Math.min(98, castPoint.x + 22);
  }
  return castPoint.x;
}

function gazeTargetY(castPoint: CastLayoutPoint, target?: string): number {
  const normalized = (target || '').toLowerCase();
  if (castPoint.eyes === 'upward') return Math.max(12, castPoint.y - 22);
  if (castPoint.eyes === 'downward') return Math.min(88, castPoint.y + 24);
  if (normalized === 'camera' || normalized === 'forward') return 8;
  if (normalized === 'distance') return Math.max(12, castPoint.y - 10);
  return castPoint.y;
}

function relationLabel(value: string, castId: string): string {
  return value.replace(castId, '').replace(/[:=,|]/g, ' ').trim() || value || 'linked';
}

function propRelationEntries(props: PropFrameEntry[], castIds: string[]) {
  const entries: Array<{ propId: string; castId: string; label: string }> = [];
  for (const prop of props) {
    if (prop.holderCastId && castIds.includes(prop.holderCastId)) {
      entries.push({
        propId: prop.id,
        castId: prop.holderCastId,
        label: prop.relationSummary || 'holds',
      });
      continue;
    }
    const relatedCast = castIds.find((castId) => prop.relationSummary?.includes(castId));
    if (relatedCast && prop.relationSummary) {
      entries.push({
        propId: prop.id,
        castId: relatedCast,
        label: relationLabel(prop.relationSummary, relatedCast),
      });
    }
  }
  return entries;
}

function castGazeEntries(castEntries: CastFrameEntry[], propIds: string[]) {
  const castIds = castEntries.map((entry) => entry.id);
  return castEntries
    .map((entry) => {
      const targetId = entry.lookingAt;
      if (!targetId) return null;
      if (castIds.includes(targetId)) {
        return { fromCastId: entry.id, toId: targetId, targetType: 'cast' as const, label: 'looks' };
      }
      if (propIds.includes(targetId)) {
        return { fromCastId: entry.id, toId: targetId, targetType: 'prop' as const, label: 'looks' };
      }
      const normalized = targetId.toLowerCase();
      if (['camera', 'distance', 'forward'].includes(normalized) || normalized.includes('left') || normalized.includes('right')) {
        return { fromCastId: entry.id, toId: targetId, targetType: 'edge' as const, label: normalized };
      }
      return null;
    })
    .filter((entry): entry is NonNullable<typeof entry> => Boolean(entry));
}

function buildCastLayout(entries: CastFrameEntry[], compact: boolean): CastLayoutPoint[] {
  const positionCounts = new Map<string, number>();
  return entries.map((entry) => {
    const clusterIndex = positionCounts.get(entry.position) || 0;
    positionCounts.set(entry.position, clusterIndex + 1);
    const offset = clusterOffset(clusterIndex, compact);
    const baseY = compact ? 36 : entry.lookingAt?.startsWith('prop_') ? 42 : entry.lookingAt === 'distance' ? 28 : 34;
    return {
      ...entry,
      x: Math.max(4, Math.min(96, positionFor(entry.position) + offset.x)),
      y: Math.max(18, Math.min(62, baseY + offset.y)),
    };
  });
}

function buildPropLayout(entries: PropFrameEntry[], relations: ReturnType<typeof propRelationEntries>, compact: boolean): PropLayoutPoint[] {
  const positionCounts = new Map<string, number>();
  return entries.map((entry) => {
    const clusterIndex = positionCounts.get(entry.position) || 0;
    positionCounts.set(entry.position, clusterIndex + 1);
    const offset = clusterOffset(clusterIndex, compact);
    const related = relations
      .filter((relation) => relation.propId === entry.id)
      .map((relation) => relation.label)
      .filter(Boolean);
    return {
      id: entry.id,
      position: entry.position,
      relationSummary: related.length ? related.join(', ') : entry.relationSummary,
      x: Math.max(4, Math.min(96, positionFor(entry.position) + offset.x)),
      y: Math.max(64, Math.min(88, (compact ? 74 : 74) + offset.y * 0.45)),
    };
  });
}

function FacingIcon({ facing }: { facing: string }) {
  const size = 12;
  if (facing.includes('left')) return <ArrowLeft size={size} />;
  if (facing.includes('right')) return <ArrowRight size={size} />;
  if (facing === 'away') return <ArrowUp size={size} />;
  return <ArrowDown size={size} />;
}

function EyeIcon({ eyes }: { eyes: string }) {
  const size = 11;
  if (eyes === 'glancing_left') return <ArrowLeft size={size} />;
  if (eyes === 'glancing_right') return <ArrowRight size={size} />;
  if (eyes === 'upward') return <ArrowUp size={size} />;
  if (eyes === 'downward') return <ArrowDown size={size} />;
  if (eyes === 'closed') return <span className="staging-eye-closed" />;
  return <span className="staging-eye-forward" />;
}

interface StagingBlockMapProps {
  frames?: OutlineFrame[];
  characters: string[];
  propsPresent?: string[];
  locationName?: string;
  entityNames?: Record<string, string>;
  positionBlockTokens?: string[];
  compact?: boolean;
}

export function StagingBlockMap({
  frames,
  characters,
  propsPresent = [],
  locationName,
  entityNames,
  positionBlockTokens = [],
  compact = false,
}: StagingBlockMapProps) {
  const samples = useMemo(() => frameSamples(frames), [frames]);
  const [activeKey, setActiveKey] = useState('');
  const [autoPlay, setAutoPlay] = useState(false);
  const activeSampleKey = samples.some((sample) => sample.key === activeKey) ? activeKey : samples[0]?.key;
  const activeSample = samples.find((sample) => sample.key === activeSampleKey) || samples[0];

  useEffect(() => {
    if (samples.length > 0 && !samples.some((sample) => sample.key === activeKey)) {
      setActiveKey(samples[0].key);
    }
  }, [activeKey, samples]);

  useEffect(() => {
    if (!autoPlay || compact || samples.length < 2) {
      return;
    }
    const timer = window.setInterval(() => {
      setActiveKey((current) => {
        const index = samples.findIndex((sample) => sample.key === current);
        return samples[(index >= 0 ? index + 1 : 0) % samples.length].key;
      });
    }, 1800);
    return () => window.clearInterval(timer);
  }, [autoPlay, samples, compact]);

  if (!activeSample) {
    return null;
  }

  const visibleCast = buildCastEntries(activeSample.frame, characters);
  const visibleProps = buildPropEntries(activeSample.frame, propsPresent);
  const propRelations = propRelationEntries(visibleProps, visibleCast.map((entry) => entry.id));
  const castLayout = buildCastLayout(visibleCast, compact);
  const propLayout = buildPropLayout(visibleProps, propRelations, compact);
  const castById = Object.fromEntries(castLayout.map((point) => [point.id, point]));
  const propById = Object.fromEntries(propLayout.map((point) => [point.id, point]));
  const gazeRelations = castGazeEntries(visibleCast, visibleProps.map((entry) => entry.id));
  const visiblePositionTokens = [...new Set(positionBlockTokens.map((token) => token.trim()).filter(Boolean))].slice(0, 8);

  return (
    <div className={`staging-block-map ${compact ? 'is-compact' : ''}`}>
      <div className="staging-map-toolbar">
        {!compact ? (
          <div className="staging-beat-selector" aria-label="Frame staging sample">
            {samples.map((sample) => (
              <button
                key={sample.key}
                type="button"
                className={`staging-beat-pill ${activeSample.key === sample.key ? 'is-active' : ''}`}
                onClick={() => setActiveKey(sample.key)}
              >
                {sample.label}
              </button>
            ))}
            {samples.length > 1 && (
              <button
                type="button"
                className={`staging-beat-icon ${autoPlay ? 'is-active' : ''}`}
                onClick={() => setAutoPlay((value) => !value)}
                aria-label={autoPlay ? 'Pause staging preview' : 'Play staging preview'}
              >
                {autoPlay ? <Pause size={12} /> : <Play size={12} />}
              </button>
            )}
          </div>
        ) : samples.length > 1 ? (
          <div className="staging-compact-beats" aria-label={`${samples.length} staged frames`}>
            {samples.map((sample) => (
              <span key={sample.key} className={activeSample.key === sample.key ? 'is-active' : ''}>
                {compactLabel(sample.label)}
              </span>
            ))}
          </div>
        ) : null}
        {locationName && <div className="staging-location-label">{locationName}</div>}
      </div>

      <div className="staging-frame-plane">
        <svg className="staging-relation-layer" viewBox="0 0 100 100" preserveAspectRatio="none">
          {!compact && propRelations.map(({ propId, castId, label }) => {
            const prop = propById[propId];
            const cast = castById[castId];
            if (!prop || !cast) return null;
            const midX = (prop.x + cast.x) / 2;
            const midY = (prop.y + cast.y) / 2;
            return (
              <g key={`${propId}-${castId}`} className="staging-prop-relation">
                <line x1={prop.x} y1={prop.y} x2={cast.x} y2={cast.y} />
                <text x={midX} y={midY}>{label}</text>
              </g>
            );
          })}
          {!compact && gazeRelations.map(({ fromCastId, toId, targetType, label }) => {
            const from = castById[fromCastId];
            if (!from) return null;
            const target = targetType === 'cast'
              ? castById[toId]
              : targetType === 'prop'
                ? propById[toId]
                : { x: gazeTargetX(from, toId), y: gazeTargetY(from, toId) };
            if (!target) return null;
            const midX = (from.x + target.x) / 2;
            const midY = (from.y + target.y) / 2;
            return (
              <g key={`${fromCastId}-looks-${toId}`} className="staging-gaze-relation">
                <line x1={from.x} y1={from.y} x2={target.x} y2={target.y} />
                <text x={midX} y={midY}>{label}</text>
              </g>
            );
          })}
        </svg>

        <div className="staging-ladder">
          {Object.entries(POSITION_X).map(([key, x]) => (
            <div key={key} className="staging-ladder-mark" style={{ left: `${x}%` }}>
              <span>{key.replace('frame_', '').replace('_third', ' 1/3')}</span>
            </div>
          ))}
        </div>

        {castLayout.map((point) => (
          <div
            key={point.id}
            className={`staging-cast-block ${FACING_CLASS[point.facing] || ''}`}
            style={{
              left: `${point.x}%`,
              top: `${point.y}%`,
            }}
            title={`${labelFromId(point.id, entityNames)}: ${point.position}, ${FACING_LABEL[point.facing] || point.facing}, ${EYE_LABEL[point.eyes] || point.eyes}`}
          >
            <span className="staging-block-name">{labelFromId(point.id, entityNames)}</span>
            <span className="staging-cast-symbols">
              <span className="staging-facing-icon" aria-label={FACING_LABEL[point.facing] || point.facing}>
                <FacingIcon facing={point.facing} />
              </span>
              <span className={`staging-eye-icon eyes-${point.eyes}`} aria-label={EYE_LABEL[point.eyes] || point.eyes}>
                <EyeIcon eyes={point.eyes} />
              </span>
            </span>
            {!compact && point.lookingAt && (
              <span className="staging-gaze-label">looks {labelFromId(point.lookingAt, entityNames)}</span>
            )}
          </div>
        ))}

        {propLayout.map((point) => (
          <div
            key={point.id}
            className="staging-prop-block"
            style={{
              left: `${point.x}%`,
              top: `${point.y}%`,
            }}
            title={`${labelFromId(point.id, entityNames)}: ${point.position}${point.relationSummary ? `, ${point.relationSummary}` : ''}`}
          >
            <span>{labelFromId(point.id, entityNames)}</span>
            {point.relationSummary && !compact ? (
              <small>{point.relationSummary}</small>
            ) : null}
          </div>
        ))}
      </div>
      {!compact && visiblePositionTokens.length > 0 && (
        <div className="staging-position-token-strip" aria-label="Position block tokens">
          {visiblePositionTokens.map((token) => (
            <code key={token}>{token}</code>
          ))}
        </div>
      )}
    </div>
  );
}
