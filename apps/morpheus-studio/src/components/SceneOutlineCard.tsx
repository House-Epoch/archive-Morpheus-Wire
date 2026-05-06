import { useMemo, useState, type HTMLAttributes, type MouseEvent, type ReactNode } from 'react';
import { ChevronDown, ChevronUp, Focus } from 'lucide-react';
import type { Entity, Scene } from '../types';
import { StagingBlockMap } from './StagingBlockMap';

function displayName(id: string, names: Record<string, string>): string {
  return names[id] || id
    .replace(/^(cast|prop|loc)_/, '')
    .split('_')
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ');
}

function clampTension(value: number | null | undefined): number | null {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return null;
  }
  return Math.max(0, Math.min(1, Number(value)));
}

interface SceneOutlineCardProps {
  scene: Scene;
  entities?: Entity[];
  selected?: boolean;
  compact?: boolean;
  defaultExpanded?: boolean;
  onClick?: (event: MouseEvent<HTMLButtonElement>) => void;
  rootProps?: HTMLAttributes<HTMLDivElement>;
  overlay?: ReactNode;
}

export function SceneOutlineCard({
  scene,
  entities = [],
  selected = false,
  compact = false,
  defaultExpanded = false,
  onClick,
  rootProps,
  overlay,
}: SceneOutlineCardProps) {
  const [expanded, setExpanded] = useState(defaultExpanded);
  const names = useMemo(() => {
    const out: Record<string, string> = {};
    for (const entity of entities) {
      out[entity.id] = entity.name || entity.id;
    }
    return out;
  }, [entities]);
  const tension = clampTension(scene.tensionScore);
  const hasExpandedData = Boolean(
    scene.moodKeywords?.length ||
    scene.pacing ||
    scene.frames?.length ||
    scene.propsPresent?.length ||
    scene.entryConditions ||
    scene.exitConditions ||
    scene.continuityNotes ||
    tension !== null ||
    scene.stagingPlan,
  );
  const isExpanded = expanded && hasExpandedData;
  const frameCountLabel = scene.frames?.length ? `${scene.frames.length} frames` : `~${scene.estimatedFrames} frames`;
  const rootClassName = [
    'skeleton-scene',
    'scene-outline-card',
    selected ? 'is-selected' : '',
    compact ? 'is-compact' : '',
    rootProps?.className || '',
  ].filter(Boolean).join(' ');

  return (
    <div
      {...rootProps}
      className={rootClassName}
      onClick={rootProps?.onClick}
    >
      <div className="scene-card-topline">
        <span className="skeleton-scene-number">Scene {scene.number}</span>
        {scene.intExt && <span className="scene-card-badge">{scene.intExt}</span>}
        {scene.timeOfDay && <span className="scene-card-badge">{scene.timeOfDay}</span>}
        <span className="skeleton-scene-location">{scene.location || scene.locationId || 'Location pending'}</span>
        <div className="scene-card-actions">
          {onClick && !compact && (
            <button
              type="button"
              className={`scene-card-focus ${selected ? 'is-selected' : ''}`}
              onClick={(event) => {
                event.stopPropagation();
                onClick(event);
              }}
              aria-label={`Focus Scene ${scene.number}`}
              title={`Focus Scene ${scene.number}`}
            >
              <Focus size={14} />
            </button>
          )}
          <span className="scene-card-frame-count">{frameCountLabel}</span>
          {hasExpandedData && !compact && (
            <button
              type="button"
              className="scene-card-expand"
              onClick={(event) => {
                event.stopPropagation();
                setExpanded((value) => !value);
              }}
              aria-label={isExpanded ? 'Collapse scene details' : 'Expand scene details'}
              title={isExpanded ? 'Collapse scene details' : 'Expand scene details'}
            >
              {isExpanded ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
            </button>
          )}
        </div>
      </div>

      {scene.heading && <div className="skeleton-scene-heading">{scene.heading}</div>}
      {scene.title && scene.title !== scene.heading && (
        <div className="skeleton-scene-title">{scene.title}</div>
      )}
      {scene.description && <p className="skeleton-scene-description">{scene.description}</p>}

      {scene.characters.length > 0 && (
        <div className="scene-card-chip-row">
          {scene.characters.slice(0, compact ? 4 : 12).map((castId) => (
            <span key={castId} className="scene-card-cast-chip">
              {displayName(castId, names)}
            </span>
          ))}
          {scene.characters.length > (compact ? 4 : 12) && (
            <span className="scene-card-muted-chip">+{scene.characters.length - (compact ? 4 : 12)}</span>
          )}
        </div>
      )}

      {(isExpanded || (compact && scene.stagingPlan)) && (
        <div className="skeleton-scene-expanded">
          {(scene.moodKeywords?.length || scene.pacing) && !compact && (
            <div className="scene-card-chip-row">
              {scene.moodKeywords?.map((keyword) => (
                <span key={keyword} className="scene-card-mood-chip">{keyword}</span>
              ))}
              {scene.pacing && <span className="scene-card-pacing-chip">{scene.pacing}</span>}
            </div>
          )}

          {scene.propsPresent?.length && !compact ? (
            <div className="scene-card-field">
              <span className="scene-card-label">Props</span>
              <div className="scene-card-chip-row">
                {scene.propsPresent.map((propId) => (
                  <span key={propId} className="scene-card-prop-chip">{displayName(propId, names)}</span>
                ))}
              </div>
            </div>
          ) : null}

          {scene.entryConditions && !compact && (
            <div className="scene-card-field">
              <span className="scene-card-label">Entry</span>
              <span>{scene.entryConditions}</span>
            </div>
          )}
          {scene.exitConditions && !compact && (
            <div className="scene-card-field">
              <span className="scene-card-label">Exit</span>
              <span>{scene.exitConditions}</span>
            </div>
          )}
          {scene.frames?.length && !compact ? (
            <div className="scene-card-field scene-card-frame-field">
              <span className="scene-card-label">Frames</span>
              <div className="scene-card-frame-list">
                {scene.frames.map((frame) => {
                  const castList = frame.cast?.map((castId) => {
                    const variant = frame.castVariants?.[castId];
                    return `${displayName(castId, names)}${variant ? ` / ${variant}` : ''}`;
                  }).join(', ');
                  const propList = frame.props?.map((propId) => displayName(propId, names)).join(', ');
                  return (
                    <div key={`${scene.id}-${frame.localFrame}`} className="scene-card-frame-blueprint">
                      <div className="scene-card-frame-blueprint-top">
                        <span>Frame {frame.localFrame}</span>
                        {frame.camera && <span>{frame.camera}</span>}
                        {frame.shotTypeTag && <span>{frame.shotTypeTag}</span>}
                        {frame.hasDialogue && <span>dialogue</span>}
                      </div>
                      {frame.description && <p>{frame.description}</p>}
                      {(castList || propList || frame.locationId) && (
                        <div className="scene-card-frame-blueprint-meta">
                          {castList && <span>{castList}</span>}
                          {propList && <span>{propList}</span>}
                          {frame.locationId && <span>{displayName(frame.locationId, names)}</span>}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          ) : null}
          {scene.continuityNotes && !compact && (
            <div className="scene-card-field">
              <span className="scene-card-label">Continuity</span>
              <span>{scene.continuityNotes}</span>
            </div>
          )}

          <StagingBlockMap
            stagingPlan={scene.stagingPlan}
            characters={scene.characters}
            propsPresent={scene.propsPresent}
            locationName={scene.location || scene.locationId}
            entityNames={names}
            compact={compact}
          />

          {tension !== null && !compact && (
            <div className="scene-card-tension">
              <span className="scene-card-label">Tension</span>
              <div className="scene-card-tension-bar">
                <div className="scene-card-tension-fill" style={{ width: `${Math.round(tension * 100)}%` }} />
              </div>
              <span>{Math.round(tension * 100)}%</span>
            </div>
          )}
        </div>
      )}
      {overlay}
    </div>
  );
}
