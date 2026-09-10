import { useMorpheusStore } from '../store';
import { CollapsibleDetails } from './ui/CollapsibleDetails';
import { OnboardingSummary } from './OnboardingSummary';
import { ProjectScriptSurface } from './ProjectScriptSurface';

/**
 * The first authoring surface is now the living Project document.
 *
 * Story Atom's early chr_ moments render immediately and the same rows gain
 * dialogue and production detail as later packets land. The old Outline view
 * deliberately blanked committed material while a mechanical gate was still
 * running; that made authored work invisible and then stale as soon as Script
 * replaced it. Gates now control progression only, never visibility.
 */
export function OutlineReview() {
  const currentProject = useMorpheusStore((state) => state.currentProject);

  return (
    <div className="project-review-surface" data-testid="outline-review">
      <ProjectScriptSurface />
      {currentProject?.id ? (
        <div className="project-setup-disclosure">
          <CollapsibleDetails label="Project setup">
            <OnboardingSummary projectId={currentProject.id} />
          </CollapsibleDetails>
        </div>
      ) : null}
    </div>
  );
}
