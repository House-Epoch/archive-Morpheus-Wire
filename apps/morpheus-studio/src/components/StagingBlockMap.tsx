import { useEffect, useMemo, useState } from 'react';
import { Pause, Play } from 'lucide-react';
import type { StagingBeatData } from '../types';

const BEAT_ORDER = ['start', 'mid', 'end'] as const;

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

function positionFor(value?: string): number {
  return POSITION_X[value || ''] ?? 50;
}

function relationEntries(beat: StagingBeatData, castIds: string[], propIds: string[]) {
  const relations = beat.propCastRelations || {};
  const entries: Array<{ propId: string; castId: string; label: string }> = [];
  for (const propId of propIds) {
    const relation = relations[propId];
    if (typeof relation === 'string') {
      const castId = castIds.find((id) => relation.includes(id));
      if (castId) {
        entries.push({ propId, castId, label: relation });
      }
      continue;
    }
    if (!relation || typeof relation !== 'object') {
      continue;
    }
    for (const [castId, label] of Object.entries(relation)) {
      if (castIds.includes(castId)) {
        entries.push({ propId, castId, label: String(label || 'linked') });
      }
    }
  }
  return entries;
}

interface StagingBlockMapProps {
  stagingPlan?: Record<string, StagingBeatData> | null;
  characters: string[];
  propsPresent?: string[];
  locationName?: string;
  entityNames?: Record<string, string>;
  compact?: boolean;
}

export function StagingBlockMap({
  stagingPlan,
  characters,
  propsPresent = [],
  locationName,
  entityNames,
  compact = false,
}: StagingBlockMapProps) {
  const beats = useMemo(
    () => BEAT_ORDER.filter((beat) => stagingPlan?.[beat]),
    [stagingPlan],
  );
  const [activeBeat, setActiveBeat] = useState<(typeof BEAT_ORDER)[number]>('start');
  const [autoPlay, setAutoPlay] = useState(false);

  useEffect(() => {
    if (!beats.length) {
      return;
    }
    if (!beats.includes(activeBeat)) {
      setActiveBeat(beats[0]);
    }
  }, [activeBeat, beats]);

  useEffect(() => {
    if (!autoPlay || compact || beats.length < 2) {
      return;
    }
    const timer = window.setInterval(() => {
      setActiveBeat((current) => {
        const index = Math.max(0, beats.indexOf(current));
        return beats[(index + 1) % beats.length];
      });
    }, 1800);
    return () => window.clearInterval(timer);
  }, [autoPlay, beats, compact]);

  if (!stagingPlan || !beats.length) {
    return null;
  }

  const beat = stagingPlan[activeBeat] || stagingPlan[beats[0]];
  if (!beat) {
    return null;
  }

  const visibleCast = characters.filter((castId) => beat.castPositions?.[castId] || characters.length <= 8);
  const visibleProps = propsPresent.filter((propId) => beat.propPositions?.[propId]);
  const relations = relationEntries(beat, visibleCast, visibleProps);

  return (
    <div className={`staging-block-map ${compact ? 'is-compact' : ''}`}>
      <div className="staging-map-toolbar">
        {!compact && (
          <div className="staging-beat-selector" aria-label="Scene staging beat">
            {beats.map((beatName) => (
              <button
                key={beatName}
                type="button"
                className={`staging-beat-pill ${activeBeat === beatName ? 'is-active' : ''}`}
                onClick={() => setActiveBeat(beatName)}
              >
                {beatName}
              </button>
            ))}
            {beats.length > 1 && (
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
        )}
        {locationName && <div className="staging-location-label">{locationName}</div>}
      </div>

      <div className="staging-frame-plane">
        <svg className="staging-relation-layer" viewBox="0 0 100 100" preserveAspectRatio="none">
          {!compact && relations.map(({ propId, castId, label }) => {
            const x1 = positionFor(beat.propPositions?.[propId]);
            const x2 = positionFor(beat.castPositions?.[castId]);
            const midX = (x1 + x2) / 2;
            return (
              <g key={`${propId}-${castId}`}>
                <line x1={x1} y1="74" x2={x2} y2="38" />
                <text x={midX} y="57">{label}</text>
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

        {visibleCast.map((castId, index) => {
          const position = beat.castPositions?.[castId] || 'frame_center';
          const facing = beat.castFacing?.[castId] || 'toward_camera';
          const eyes = beat.castEyeDirection?.[castId] || 'forward';
          const lookingAt = beat.castLookingAt?.[castId];
          return (
            <div
              key={castId}
              className={`staging-cast-block ${FACING_CLASS[facing] || ''}`}
              style={{
                left: `${positionFor(position)}%`,
                top: `${compact ? 32 + (index % 2) * 10 : 30 + (index % 3) * 5}%`,
              }}
              title={`${labelFromId(castId, entityNames)}: ${position}, ${facing}, eyes ${eyes}`}
            >
              <span className="staging-block-name">{labelFromId(castId, entityNames)}</span>
              <span className={`staging-eye-dot eyes-${eyes}`} />
              {!compact && lookingAt && (
                <span className="staging-gaze-label">looks {labelFromId(lookingAt, entityNames)}</span>
              )}
            </div>
          );
        })}

        {visibleProps.map((propId, index) => {
          const position = beat.propPositions?.[propId] || 'frame_center';
          return (
            <div
              key={propId}
              className="staging-prop-block"
              style={{
                left: `${positionFor(position)}%`,
                top: `${compact ? 72 : 72 + (index % 2) * 8}%`,
              }}
              title={`${labelFromId(propId, entityNames)}: ${position}`}
            >
              {labelFromId(propId, entityNames)}
            </div>
          );
        })}
      </div>
    </div>
  );
}
