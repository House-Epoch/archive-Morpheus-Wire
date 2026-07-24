import { useMemo } from 'react';
import { useMorpheusStore } from '../store';
import type { Entity } from '../types';
import {
  OUTLINE_WAIT_MINUTES,
  isOutlineJobPending,
  outlineWaitLabel,
} from '../lib/pipelineDisplay';
import { SceneOutlineCard } from './SceneOutlineCard';

function sectionCount(
  plan: { outlineSections?: Array<{ kind?: string; items?: unknown[] }> } | null | undefined,
  kind: string,
): number {
  const section = plan?.outlineSections?.find((entry) => entry.kind === kind);
  return Array.isArray(section?.items) ? section.items.length : 0;
}

function entityName(id: string, names: Record<string, string>): string {
  return names[id] || id
    .replace(/^(cast|prop|loc)_/, '')
    .split('_')
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ');
}

function entityType(id: string, entitiesById: Record<string, Entity>): string {
  const type = entitiesById[id]?.type;
  if (type) return type;
  if (id.startsWith('prop_')) return 'prop';
  if (id.startsWith('loc_')) return 'location';
  return 'cast';
}

/** Graph-backed Outline surface matching the Northstar review composition. */
export function OutlineReview() {
  const { skeletonPlan, entities, currentProject } = useMorpheusStore();
  const status = currentProject?.status;
  // Keep the tab empty while atom outline is running (~5 min). Do not
  // stream partial scenes mid-job — the committed pack lands at skeleton_review.
  const outlinePending = isOutlineJobPending(status);
  const scenes = outlinePending ? [] : (skeletonPlan?.scenes ?? []);
  const summary = skeletonPlan?.summary ?? skeletonPlan?.bible?.summary;
  const bible = skeletonPlan?.bible;
  const names = useMemo(
    () => Object.fromEntries(entities.map((entity) => [entity.id, entity.name || entity.id])),
    [entities],
  );
  const entitiesById = useMemo(
    () => Object.fromEntries(entities.map((entity) => [entity.id, entity])),
    [entities],
  );

  if (outlinePending || scenes.length === 0) {
    const waitCopy = outlineWaitLabel(OUTLINE_WAIT_MINUTES);
    return (
      <div
        className="outline-artifact-review outline-artifact-review--empty"
        data-testid="outline-review"
        data-outline-pending={outlinePending ? 'true' : 'false'}
      >
        <div className="outline-empty-wait" data-testid="outline-empty-wait">
          <span className="outline-empty-wait-kicker">Outline</span>
          <h3 className="outline-empty-wait-title">
            {outlinePending ? 'Outline is generating' : 'Outline not ready yet'}
          </h3>
          <p className="outline-empty-wait-copy">
            {outlinePending
              ? `Scene cards stay empty until the atom outline job finishes. Typical wait is about ${OUTLINE_WAIT_MINUTES} minutes.`
              : 'Scene cards appear here once the outline job commits the graph pack.'}
          </p>
          {outlinePending ? (
            <span className="outline-empty-wait-badge" data-testid="outline-wait-badge">
              {waitCopy}
            </span>
          ) : null}
        </div>
      </div>
    );
  }

  const castCount = summary?.entityCounts?.cast || bible?.cast?.length || sectionCount(skeletonPlan, 'cast');
  const locationCount = summary?.entityCounts?.locations || bible?.locations?.length || sectionCount(skeletonPlan, 'locations');
  const propCount = summary?.entityCounts?.props || bible?.props?.length || sectionCount(skeletonPlan, 'props');
  const narratives = bible?.narratives ?? [];
  const span = skeletonPlan?.estimatedDuration ? `span: ${skeletonPlan.estimatedDuration}s` : 'span: (time span)';

  return (
    <div className="outline-artifact-review" data-testid="outline-review">
      <section className="outline-artifact-summary">
        <div className="outline-summary-line">
          <span className="outline-summary-label">Story Synopsis:</span>
          <span className="outline-summary-value">{summary?.storyPremise || 'Story synopsis pending.'}</span>
        </div>
        <span className="outline-summary-span">{span}</span>
        <div className="outline-artifact-counts">
          <span><strong>{scenes.length}</strong> scenes</span>
          <span><strong>{castCount}</strong> cast</span>
          <span><strong>{locationCount}</strong> locations</span>
          <span><strong>{propCount}</strong> props</span>
        </div>
      </section>

      {narratives.length > 0 ? (
        <div className="outline-narrative-list" data-testid="outline-narratives">
          {narratives.map((narrative) => {
            const edgeIds = narrative.entityIds?.length
              ? narrative.entityIds
              : [...(narrative.castIds ?? []), ...(narrative.locationIds ?? []), ...(narrative.propIds ?? [])];
            return (
              <article key={narrative.id || narrative.title} className="outline-narrative-card">
                <div className="outline-narrative-copy">
                  <div className="outline-narrative-heading">
                    <span className="outline-summary-label">Narrative:</span>
                    <h2>{narrative.title || entityName(narrative.id, names)}</h2>
                  </div>
                  <p>{narrative.description || 'Narrative synopsis pending from the Story Atom graph.'}</p>
                </div>
                {edgeIds.length > 0 ? (
                  <div className="outline-narrative-entity-rail" aria-label={`Entities in ${narrative.title || narrative.id}`}>
                    {edgeIds.map((id) => (
                      <span key={id} className="outline-entity-pill">
                        <span>{entityName(id, names)}</span>
                        <small>{entityType(id, entitiesById)}</small>
                      </span>
                    ))}
                  </div>
                ) : null}
              </article>
            );
          })}
        </div>
      ) : null}

      <div className="outline-scene-pack-list">
        {scenes.map((scene) => (
          <SceneOutlineCard key={scene.id} scene={scene} entities={entities} />
        ))}
      </div>
    </div>
  );
}
