import type { ReactNode } from 'react';
import { useMorpheusStore } from '../store';
import type { Entity, TabType } from '../types';

function destination(entity: Entity): TabType {
  if (entity.type === 'location') return 'locations';
  if (entity.type === 'prop') return 'props';
  return 'cast';
}

/** Hover/focus biography preview with a tap/click route into World. */
export function EntityPeek({ entity, children }: { entity: Entity; children?: ReactNode }) {
  const setActiveTab = useMorpheusStore((state) => state.setActiveTab);
  const imageUrl = entity.thumbnailUrl || entity.imageUrl;
  const summary = entity.storySummary || entity.description || '';

  return (
    <span className="entity-peek">
      <button
        type="button"
        className="entity-peek-trigger"
        onClick={() => setActiveTab(destination(entity))}
        aria-label={`Open ${entity.name} in World`}
      >
        {children ?? entity.name}
      </button>
      <span className="entity-peek-card" role="tooltip">
        {imageUrl ? <img src={imageUrl} alt="" loading="lazy" /> : null}
        <span className="entity-peek-copy">
          <strong>{entity.name}</strong>
          <small>{entity.type === 'location' ? 'Location' : entity.type === 'prop' ? 'Prop' : 'Character'}</small>
          {summary ? <span>{summary}</span> : <span>More details are still being added.</span>}
          <b>View in World →</b>
        </span>
      </span>
    </span>
  );
}
