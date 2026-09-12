import React, { useState } from 'react';
import { createRoot } from 'react-dom/client';
import '../../src/App.css';
import '../../src/components/studioJourney.css';
import { WorkerNavStrip } from '../../src/components/WorkerActivity';
import { useMorpheusStore } from '../../src/store';
import { ProgressButton } from '../../src/components/ProgressButton';
import { ProjectJourneyTabs } from '../../src/components/ProjectJourneyTabs';
import { ProjectScriptSurface } from '../../src/components/ProjectScriptSurface';
import { getWorkerDisplayState } from '../../src/components/workerActivityState';
import type { Project, WorkerStatus } from '../../src/types';

const failed: WorkerStatus = {
  id: 'atom_outline', name: 'Story authoring', status: 'error', progress: 42, targetPhase: 1,
  message: 'A previous story request needs reconciliation before work can continue.',
  execution: { state: 'failed', reasonCode: 'storyatom_outcome_unknown',
    displayMessage: 'A previous story request needs reconciliation before work can continue.',
    action: 'none', retryable: false, requiresUserInput: false, recoveryMode: 'system', jobKey: 'atom_outline' },
};

useMorpheusStore.setState({ currentProject: { id: 'synthetic-recovery-proof', name: 'Preserved story', status: 'generating_references', progress: 71 } as Project, workers: [failed],
  executionState: { state: 'generating', jobKey: 'reference_build', action: 'wait', retryable: false, displayMessage: 'Making references' },
  outlineSockets: { surface: 'outline', ready: true, labels: {}, unresolved: [], values: {
    'outline.items': [{ id: 'chr_0001', lane_seq: 1, line: 'The pavilion stands silent.', dialogueLines: [] }],
  } },
});

export function Proof() {
  const [started, setStarted] = useState(false);
  const row: WorkerStatus = started ? { ...failed, status: 'running', progress: 0,
    execution: { state: 'generating', action: 'wait', retryable: false, jobKey: 'atom_outline',
      displayMessage: 'Resuming preserved story authoring.' } } : failed;
  const project = { id: 'synthetic-recovery-proof', status: started ? 'generating_assets' : 'entity_review', progress: 71 } as Project;
  const display = getWorkerDisplayState(project, [row]);
  return <main style={{ padding: 32, color: '#eee', maxWidth: 720 }}>
    <h1>Authoring recovery verification</h1>
    <p>Local synthetic state using the production components. No paid work runs here.</p>
    <p role="status">{row.execution?.displayMessage}</p>
    <ProgressButton status={project.status} workers={[row]} canApprove={!started}
      hasFailed={!started} execution={row.execution} onClick={() => setStarted(true)} />
    <WorkerNavStrip />
    <ProjectJourneyTabs activeTab="outline" onChange={() => {}} />
    <ProjectScriptSurface />
    <p>Selected activity: {display.primaryWorker?.id ?? 'missing'}</p>
    <p>{started ? 'Recovery action selected: atom_outline. Prior story remains available.' : 'Stale casting status must not expose approval.'}</p>
  </main>;
}
createRoot(document.getElementById('root')!).render(<Proof />);
