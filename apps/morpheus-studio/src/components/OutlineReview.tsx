// Outline review panel for the skeleton (outline) gate.
//
// Phase 1 review parks the pipeline at the `skeleton_review` checkpoint,
// but until now the workspace only surfaced the raw idea text there — the
// drafted outline (scene packs / beats) never rendered anywhere the user
// could see before accepting into script writing. This panel makes the
// outline itself the reviewable artifact at that gate: story premise,
// entity counts, and one card per beat with its staging facts (time of
// day, location, cast, frame budget).
//
// Data comes from `skeletonPlan.scenes`, which the workspace builds from
// scene packs before graphing and from graph beats afterwards, so the
// panel stays truthful across the whole pipeline lifetime.

import { useMorpheusStore } from '../store';
import type { Scene } from '../types';

function chipList(values: string[] | undefined, max: number): string[] {
  return (values ?? []).map((value) => String(value).trim()).filter(Boolean).slice(0, max);
}

function beatMetaLine(scene: Scene): string {
  return [
    scene.timeOfDay ? String(scene.timeOfDay) : '',
    scene.location || scene.locationId || '',
    scene.estimatedFrames ? `${scene.estimatedFrames} frame${scene.estimatedFrames === 1 ? '' : 's'}` : '',
  ].filter(Boolean).join(' · ');
}

function sectionCount(plan: { outlineSections?: Array<{ kind?: string; items?: unknown[] }> } | null | undefined, kind: string): number {
  const section = plan?.outlineSections?.find((entry) => entry.kind === kind);
  return Array.isArray(section?.items) ? section.items.length : 0;
}

// Graph-era beats have no authored summary; the workspace synthesizes a
// "dusk Location: loc_x" description that just echoes the meta line. Hide
// that echo so the card reads once.
function isRedundantDescription(scene: Scene): boolean {
  const description = (scene.description || '').trim().toLowerCase();
  if (!description) return true;
  const time = String(scene.timeOfDay || '').trim().toLowerCase();
  const location = String(scene.location || scene.locationId || '').trim().toLowerCase();
  const echo = [time, location ? `location: ${location}` : ''].filter(Boolean).join(' ');
  return description === echo || description === time || description === location;
}

function beatHeading(scene: Scene): string {
  const heading = (scene.title || scene.heading || '').trim();
  if (!heading || heading === scene.id || /^(scene_)?beat_?\d+$/i.test(heading)) return '';
  return heading;
}

export function OutlineReview() {
  const { skeletonPlan } = useMorpheusStore();

  const scenes = skeletonPlan?.scenes ?? [];
  if (scenes.length === 0) {
    return null;
  }
  const summary = skeletonPlan?.summary ?? skeletonPlan?.bible?.summary;
  const castCount = summary?.entityCounts?.cast || skeletonPlan?.bible?.cast?.length || sectionCount(skeletonPlan, 'cast');
  const locationCount = summary?.entityCounts?.locations || skeletonPlan?.bible?.locations?.length || sectionCount(skeletonPlan, 'locations');
  const propCount = summary?.entityCounts?.props || skeletonPlan?.bible?.props?.length || sectionCount(skeletonPlan, 'props');

  return (
    <div className="outline-artifact-review" data-testid="outline-review">
      <div className="outline-artifact-summary">
        <div>
          <span className="outline-artifact-kicker">Outline</span>
          <h3>{summary?.storyPremise || 'Story outline'}</h3>
          {summary?.arcSummary ? <p>{summary.arcSummary}</p> : null}
        </div>
        <div className="outline-artifact-counts">
          <span>{scenes.length} beat{scenes.length === 1 ? '' : 's'}</span>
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

      <div className="outline-scene-pack-list">
        {scenes.map((scene) => (
          <div key={scene.id} className="outline-scene-pack">
            <span className="outline-artifact-kicker">Beat {scene.number}</span>
            {beatHeading(scene) ? <strong>{beatHeading(scene)}</strong> : null}
            {!isRedundantDescription(scene) ? <p>{scene.description}</p> : null}
            <div className="outline-artifact-counts">
              {beatMetaLine(scene) ? <span>{beatMetaLine(scene)}</span> : null}
            </div>
            {chipList(scene.characters, 6).length > 0 ? (
              <div className="outline-artifact-themes">
                {chipList(scene.characters, 6).map((name) => (
                  <span key={`${scene.id}-cast-${name}`}>{name}</span>
                ))}
              </div>
            ) : null}
          </div>
        ))}
      </div>
    </div>
  );
}
