import { useMorpheusStore } from '../store';
import {
  OUTLINE_JOB_KEYS,
  OUTLINE_WAIT_MINUTES,
  outlineWaitLabel,
  phasePanelState,
} from '../lib/pipelineDisplay';
import { isOutlinePackageAvailable } from '../lib/storyAtomPackets';
import { OnboardingSummary } from './OnboardingSummary';
import { OutlinePackageView } from './OutlinePackageView';
import { OutlineStoryBrief } from './OutlineStoryBrief';
import { SceneOutlineCard } from './SceneOutlineCard';

function sectionCount(
  plan: { outlineSections?: Array<{ kind?: string; items?: unknown[] }> } | null | undefined,
  kind: string,
): number {
  const section = plan?.outlineSections?.find((entry) => entry.kind === kind);
  return Array.isArray(section?.items) ? section.items.length : 0;
}

/** Graph-backed Outline surface matching the Northstar review composition. */
export function OutlineReview() {
  const { skeletonPlan, entities, currentProject, workers, outlineSockets, outlinePackage } = useMorpheusStore();
  const status = currentProject?.status;
  const committedScenes = skeletonPlan?.scenes ?? [];

  // Story Atom is the author, so Story Atom decides whether there IS an
  // outline. The old test counted scenes on narrative_graph.v5.json, which
  // meant a project whose story was fully written rendered "Outline failed —
  // 0 scenes" while the synopsis, themes and every moment sat right beneath
  // the error. A translate that produced nothing is a translate problem, not
  // an absence of story, and the surface must not confuse the two.
  const socketValues = outlineSockets?.values ?? {};
  const socketMoments = Array.isArray(socketValues['outline.items'])
    ? (socketValues['outline.items'] as unknown[])
    : [];
  const socketPremise = String(socketValues['outline.synopsis.premise'] ?? '').trim();
  const storyLanded = Boolean(outlineSockets?.ready) && (socketMoments.length > 0 || socketPremise.length > 0);
  // The outline authors the world and stops -- the cut builds containers in
  // stage 3, after the reference images -- so scenes are the wrong emptiness
  // test for it. Treating "no scenes" as "no outline" left a finished outline
  // rendering a stale "Outline failed" card next to an open approval gate, with
  // the world it had just authored nowhere on screen. That reached users as a
  // trailer-only bug first, back when only the trailer's plan stopped early.
  const worldLanded =
    entities.some((entity) => entity.type === 'cast' || entity.type === 'cast_variant') &&
    entities.some((entity) => entity.type === 'location');
  // Story Atom first. The legacy counts stay as a fallback for projects that
  // predate the sockets, but they can no longer report "no outline" for a
  // project whose story the author has plainly written.
  const packageReady = isOutlinePackageAvailable(outlinePackage);
  const hasOutlineContent = storyLanded || worldLanded || packageReady;
  // The atom-outline job row -- not project.status -- decides what this panel
  // says. A failed outline leaves the project at `generating_assets`, so
  // deriving from status alone rendered "generating, ~5min" forever while the
  // header showed a red retry for the very same job.
  const panel = phasePanelState({
    status,
    workers,
    jobKeys: OUTLINE_JOB_KEYS,
    hasContent: hasOutlineContent,
  });
  const outlinePending = panel.kind === 'pending';
  // Keep the tab empty while atom outline is running (~5 min). Do not
  // stream partial scenes mid-job — the committed pack lands at skeleton_review.
  const scenes = outlinePending ? [] : committedScenes;
  const summary = skeletonPlan?.summary ?? skeletonPlan?.bible?.summary;
  const bible = skeletonPlan?.bible;

  if (panel.kind !== 'ready' || !hasOutlineContent) {
    const waitCopy = outlineWaitLabel(OUTLINE_WAIT_MINUTES);
    const failed = panel.kind === 'failed';
    // The first rung approves a world, so name what is missing. Scene cards are
    // deliberately not it: they are cut after the references are approved.
    const title = failed
      ? 'Outline failed'
      : outlinePending
        ? 'Outline is generating'
        : 'Outline not ready yet';
    const copy = failed
      ? `${panel.reason} Use retry in the header to run the outline again.`
      : outlinePending
        ? `The world stays empty while your outline is being written. This usually takes about ${OUTLINE_WAIT_MINUTES} minutes.`
        : 'The world appears here as soon as the outline is saved.';
    return (
      <div
        className={`outline-artifact-review outline-artifact-review--empty${
          failed ? ' outline-artifact-review--failed' : ''
        }`}
        data-testid="outline-review"
        data-outline-pending={outlinePending ? 'true' : 'false'}
        data-outline-failed={failed ? 'true' : 'false'}
      >
        {currentProject?.id ? <OnboardingSummary projectId={currentProject.id} /> : null}
        <div className="outline-empty-wait" data-testid="outline-empty-wait">
          <span className="outline-empty-wait-kicker">Outline</span>
          <h3 className="outline-empty-wait-title">{title}</h3>
          <p className="outline-empty-wait-copy">{copy}</p>
          {outlinePending ? (
            <span className="outline-empty-wait-badge" data-testid="outline-wait-badge">
              {waitCopy}
            </span>
          ) : null}
        </div>
        {/* The sockets read Story Atom directly, so whatever the writer has
            already finished shows here even while the scene cards are empty or
            the graph step failed. A project whose story exists must never look
            like a project with no story. */}
        <OutlineStoryBrief />
      </div>
    );
  }

  const castCount = summary?.entityCounts?.cast || bible?.cast?.length || sectionCount(skeletonPlan, 'cast');
  const locationCount = summary?.entityCounts?.locations || bible?.locations?.length || sectionCount(skeletonPlan, 'locations');
  const propCount = summary?.entityCounts?.props || bible?.props?.length || sectionCount(skeletonPlan, 'props');
  const duration = skeletonPlan?.estimatedDuration;
  const span = duration ? duration < 60 ? `about ${Math.max(1, Math.round(duration))} sec`
    : `about ${Math.round(duration / 60)} min` : '';

  return (
    <div className="outline-artifact-review" data-testid="outline-review">
      {/* What the wizard was told, shown back — and the media style, which is
          the one setting that stays changeable after submit. This leads the tab:
          it is the operator's own input and the only part still editable, so it
          is what they came here to check against everything generated below. */}
      {currentProject?.id ? (
        <OnboardingSummary
          projectId={currentProject.id}
          projectDetails={{
            scenes: scenes.length,
            moments: socketMoments.length || (outlinePackage?.events?.length ?? 0),
            cast: castCount,
            locations: locationCount,
            props: propCount,
            duration: span || undefined,
          }}
        />
      ) : null}

      {packageReady && outlinePackage ? (
        <OutlinePackageView packet={outlinePackage} />
      ) : (
        <>
          <OutlineStoryBrief />

          {!socketPremise ? (
            <section className="outline-artifact-summary">
              <div className="outline-summary-line">
                <span className="outline-summary-label">Story Synopsis:</span>
                <span className="outline-summary-value">{summary?.storyPremise || 'Story synopsis pending.'}</span>
              </div>
            </section>
          ) : null}

          <div className="outline-scene-pack-list">
            {scenes.map((scene) => (
              <SceneOutlineCard key={scene.id} scene={scene} entities={entities} />
            ))}
          </div>
        </>
      )}
    </div>
  );
}
