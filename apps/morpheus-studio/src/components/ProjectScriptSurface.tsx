import { useEffect, useMemo, useState } from 'react';
import { journeyAuthoringProgress, journeyProgressLabel } from '../lib/projectJourney';
import { legacyProjectEvents } from '../lib/legacyProjectEvents';
import { humanizeStoryText } from '../lib/humanizeStoryText';
import { useMorpheusStore } from '../store';
import { ProjectEvent } from './ProjectEvent';
import { projectExecutionForDisplay } from './workerActivityState';
import { ProgressivePipelineBuild } from './ProgressivePipelineBuild';

export function ProjectScriptSurface() {
  const { currentProject, entities, outlineSockets, outlinePackage, scriptsPackage, scriptText, projectDocument, executionState, workers = [], setActiveTab } = useMorpheusStore();
  const [localOutlineActive, setLocalOutlineActive] = useState(false);
  useEffect(() => {
    const onRunState = (event: Event) => {
      setLocalOutlineActive(Boolean((event as CustomEvent<{ active?: boolean }>).detail?.active));
    };
    window.addEventListener('morpheus:local-outline-run-state', onRunState);
    return () => window.removeEventListener('morpheus:local-outline-run-state', onRunState);
  }, []);
  const authoring = journeyAuthoringProgress(projectExecutionForDisplay(workers, executionState));
  const hasFailedOutline = workers.some((worker) => worker.id === 'atom_outline'
    && (worker.status === 'error' || worker.execution?.state === 'failed'));
  const isWorking = localOutlineActive || (authoring
    ? authoring.working
    : !hasFailedOutline && (currentProject?.status === 'generating_assets' || currentProject?.status === 'generating_script'));

  const handleSelectEntity = (entityId: string) => {
    const entity = (entities || []).find((e) => e.id === entityId);
    if (entity?.type === 'location') setActiveTab('locations');
    else if (entity?.type === 'prop') setActiveTab('props');
    else setActiveTab('cast');
  };

  const events = useMemo(() => {
    if (projectDocument?.version === 1 && projectDocument.projectId === currentProject?.id) {
      const names = Object.fromEntries((entities || []).map(entity => [entity.id, entity.name]));
      return projectDocument.events.map(event => ({ ...event,
        refining: isWorking && event.refining,
        title: humanizeStoryText(event.title, names),
        action: event.action.map(line => humanizeStoryText(line, names)),
        dialogue: event.dialogue.map(line => ({ ...line, text: humanizeStoryText(line.text, names) })),
      }));
    }
    return legacyProjectEvents({ currentProject, entities, outlineSockets, outlinePackage, scriptsPackage, isWorking });
  }, [currentProject, entities, outlineSockets, outlinePackage, scriptsPackage, projectDocument, isWorking]);

  const progress = authoring?.label ?? journeyProgressLabel(currentProject?.status);

  return (
    <div className="project-script-surface" data-testid="project-script-surface">
      <header className="project-script-head">
        <div>
          <span className="project-script-kicker">Project</span>
          <h2>{currentProject?.name || 'Your project'}</h2>
        </div>
        {progress ? <span className={`project-script-progress${isWorking ? ' is-working' : ''}`}>{progress}</span> : null}
        {projectDocument?.commitReceipt ? (
          <span data-testid="story-atom-commit-receipt" title={projectDocument.commitReceipt.acceptedArtifact}>
            Saved call {projectDocument.commitReceipt.sequence} · {projectDocument.commitReceipt.agent} · wave {projectDocument.commitReceipt.wave}
          </span>
        ) : null}
      </header>

      {projectDocument?.dialogueExtraction?.needsAttention ? (
        <div className="project-script-integrity-notice" role="status" data-testid="dialogue-extraction-warning">
          Dialogue extraction needs attention. The latest extraction did not save dialogue records, so these moments should not be treated as silent.
        </div>
      ) : null}

      {events.length ? (
        <div className="project-event-list">
          {events.map((event) => <ProjectEvent key={event.id} event={event} entities={entities || []} />)}
        </div>
      ) : isWorking ? (
        <ProgressivePipelineBuild
          currentProject={currentProject}
          entities={entities}
          workers={workers}
          onSelectEntity={handleSelectEntity}
          onNavigateTab={(tab) => setActiveTab(tab as any)}
        />
      ) : (
        <div className="project-script-empty" data-testid="project-script-empty">
          <strong>Project details are not here yet</strong>
          <p>Your story and dialogue will build here.</p>
          {scriptText ? <p className="project-script-legacy-note">A legacy script exists and will appear when it can be matched to story moments.</p> : null}
        </div>
      )}
    </div>
  );
}
