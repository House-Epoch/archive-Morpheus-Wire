import { useMemo, useState, type HTMLAttributes, type MouseEvent, type ReactNode } from 'react';
import { ChevronDown, ChevronUp, Focus } from 'lucide-react';
import type { Entity, Scene } from '../types';
import { StagingBlockMap } from './StagingBlockMap';
import { outlineFrameHasPlacement } from './StagingBlockMap.utils';

function displayName(id: string, names: Record<string, string>): string {
  return names[id] || id
    .replace(/^(cast|prop|loc)_/, '')
    .split('_')
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ');
}

function textValue(value: unknown): string {
  return typeof value === 'string' ? value.trim() : '';
}

function dialogueExcerpt(scene: Scene): { speaker: string; text: string } | null {
  if (scene.dialogueExcerpt?.text?.trim()) {
    return {
      speaker: scene.dialogueExcerpt.speaker?.trim() || 'Dialogue',
      text: scene.dialogueExcerpt.text.trim(),
    };
  }
  for (const frame of scene.frames ?? []) {
    for (const rawLine of frame.dialogueLines ?? []) {
      const text = textValue(rawLine.text) || textValue(rawLine.dialogue) || textValue(rawLine.line);
      if (!text) continue;
      return {
        speaker: textValue(rawLine.speaker) || textValue(rawLine.speaker_id) || textValue(rawLine.character) || 'Dialogue',
        text,
      };
    }
    if (frame.dialogue?.trim()) {
      return { speaker: 'Dialogue', text: frame.dialogue.trim() };
    }
  }
  return null;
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
  const sceneCharacters = scene.characters ?? [];
  const hasFramePlacement = Boolean(scene.frames?.some(outlineFrameHasPlacement));
  const presentEntityIds = Array.from(new Set([
    ...(scene.presentEntityIds ?? []),
    ...sceneCharacters,
    ...(scene.propsPresent ?? []),
    ...(scene.locationId ? [scene.locationId] : []),
  ].filter(Boolean)));
  const eventSummaries = (scene.events ?? []).map((event) => event.trim()).filter(Boolean);
  if (eventSummaries.length === 0) {
    const frameEvents = (scene.frames ?? [])
      .map((frame) => frame.actionSummary?.trim() || frame.narrativeBeat?.trim() || frame.description?.trim() || '')
      .filter(Boolean);
    eventSummaries.push(...(frameEvents.length ? frameEvents.slice(0, 5) : [scene.description?.trim() || 'Not specified in source.']));
  }
  const excerpt = dialogueExcerpt(scene);
  const sceneSynopsis =
    textValue(scene.synopsis) ||
    textValue(scene.summary) ||
    textValue(scene.description) ||
    textValue(scene.start) ||
    textValue(scene.events?.[0]);
  const hasExpandedData = Boolean(
    scene.frames?.length ||
    scene.propsPresent?.length ||
    scene.entryConditions ||
    scene.exitConditions ||
    scene.continuityNotes ||
    hasFramePlacement,
  );
  const isExpanded = expanded && hasExpandedData;
  const directBeatCount = scene.frames?.filter((frame) => frame.isBeat).length || 0;
  const frameCountLabel = scene.frames?.length
    ? (directBeatCount ? `${directBeatCount} beats` : `${scene.frames.length} frames`)
    : `~${scene.estimatedFrames} frames`;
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
      {sceneSynopsis && (
        <p className="skeleton-scene-description">
          <span className="scene-card-label">Synopsis</span>
          {sceneSynopsis}
        </p>
      )}

      {presentEntityIds.length > 0 && (
        <div className="scene-card-chip-row" aria-label="Present entities">
          {presentEntityIds.slice(0, compact ? 4 : 12).map((entityId) => (
            <span key={entityId} className="scene-card-cast-chip">
              {displayName(entityId, names)}
            </span>
          ))}
          {presentEntityIds.length > (compact ? 4 : 12) && (
            <span className="scene-card-muted-chip">+{presentEntityIds.length - (compact ? 4 : 12)}</span>
          )}
        </div>
      )}

      <ul className="scene-outline-flow" data-testid={`scene-outline-flow-${scene.id}`}>
        {eventSummaries.map((event, index) => (
          <li key={`${scene.id}-event-${index}`}><span>{event}</span></li>
        ))}
      </ul>

      {excerpt ? (
        <blockquote className="scene-dialogue-excerpt" data-testid={`scene-dialogue-${scene.id}`}>
          <span>{displayName(excerpt.speaker, names)}</span>
          <p>{excerpt.text}</p>
        </blockquote>
      ) : null}

      {(isExpanded || (compact && hasFramePlacement)) && (
        <div className="skeleton-scene-expanded">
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
                <span className="scene-card-label">{directBeatCount ? 'Beats · 6 camera angles each' : 'Frames'}</span>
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
                        <span>{frame.isBeat ? `Beat ${frame.localFrame}` : `Frame ${frame.localFrame}`}</span>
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
            frames={scene.frames}
            characters={sceneCharacters}
            propsPresent={scene.propsPresent}
            locationName={scene.location || scene.locationId}
            entityNames={names}
            compact={compact}
          />
        </div>
      )}
      {overlay}
    </div>
  );
}
