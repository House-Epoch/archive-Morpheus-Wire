import { useMorpheusStore } from '../store';
import { SceneOutlineCard } from './SceneOutlineCard';

function sectionCount(
  plan: { outlineSections?: Array<{ kind?: string; items?: unknown[] }> } | null | undefined,
  kind: string,
): number {
  const section = plan?.outlineSections?.find((entry) => entry.kind === kind);
  return Array.isArray(section?.items) ? section.items.length : 0;
}

/**
 * Canonical Phase-2 Outline surface. Source/idea editing deliberately lives in
 * intake now; this tab renders only the committed scene projection that the
 * operator is being asked to approve.
 */
export function OutlineReview() {
  const { skeletonPlan, entities } = useMorpheusStore();
  const scenes = skeletonPlan?.scenes ?? [];

  if (scenes.length === 0) {
    return (
      <div className="outline-artifact-review" data-testid="outline-review">
        <div className="outline-artifact-summary">
          <div>
            <span className="outline-artifact-kicker">Outline</span>
            <h3>Preparing the scene outline</h3>
            <p>Scene cards will appear here as the committed outline is written.</p>
          </div>
        </div>
      </div>
    );
  }

  const summary = skeletonPlan?.summary ?? skeletonPlan?.bible?.summary;
  const castCount = summary?.entityCounts?.cast || skeletonPlan?.bible?.cast?.length || sectionCount(skeletonPlan, 'cast');
  const locationCount = summary?.entityCounts?.locations || skeletonPlan?.bible?.locations?.length || sectionCount(skeletonPlan, 'locations');
  const propCount = summary?.entityCounts?.props || skeletonPlan?.bible?.props?.length || sectionCount(skeletonPlan, 'props');
  const narratives = skeletonPlan?.bible?.narratives ?? [];

  return (
    <div className="outline-artifact-review" data-testid="outline-review">
      <div className="outline-artifact-summary">
        <div>
          <span className="outline-artifact-kicker">Outline</span>
          <h3>{summary?.storyPremise || 'Story outline'}</h3>
          {summary?.arcSummary ? <p>{summary.arcSummary}</p> : null}
        </div>
        <div className="outline-artifact-counts">
          <span>{scenes.length} scene{scenes.length === 1 ? '' : 's'}</span>
          <span>{castCount} cast</span>
          <span>{locationCount} locations</span>
          <span>{propCount} props</span>
        </div>
        {summary?.thematicThroughLines?.length ? (
          <div className="outline-artifact-themes">
            {summary.thematicThroughLines.slice(0, 4).map((theme) => (
              <span key={theme}>{theme}</span>
            ))}
          </div>
        ) : null}
      </div>

      {narratives.length > 0 ? (
        <div className="outline-narrative-list" data-testid="outline-narratives">
          {narratives.map((narrative) => (
            <article key={narrative.id || narrative.title} className="outline-narrative-card">
              <span className="outline-artifact-kicker">Narrative</span>
              <strong>{narrative.title || 'Untitled narrative'}</strong>
              {narrative.description ? <p>{narrative.description}</p> : null}
            </article>
          ))}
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
