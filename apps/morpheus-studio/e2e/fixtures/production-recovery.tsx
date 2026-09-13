import React from 'react';
import { createRoot } from 'react-dom/client';
import '../../src/App.css';
import API, { type ProductionRun } from '../../src/services/api';
import { Navigation } from '../../src/components/Navigation';
import { useMorpheusStore } from '../../src/store';
import type { Project, WorkerStatus, WorkspaceSnapshot } from '../../src/types';

// Browser-only synthetic inputs. This fixture starts no gateway or worker and
// cannot purchase anything; the component and action projection are production.
const resumable = new URLSearchParams(location.search).get('case') === 'resume';
const project = { id: 'synthetic-contract-recovery', name: 'Contract recovery proof',
  status: 'generating_frames', progress: 50 } as Project;
const worker: WorkerStatus = { id: 'frame_generation', name: 'Frames', status: 'error', progress: 0,
  execution: { state: 'failed', action: 'none', retryable: false, jobKey: 'frame_generation' } };
const run: ProductionRun = { run_id: 'synthetic-run', version: 1, status: 'ready', context_reference: {},
  context: { format: 'ms.director_runtime/v1', mode: 'ms.director', project_id: project.id,
    authoring_revision: 'synthetic-revision', revision_stamp: {}, review_policy: 'automatic_clear', refs: {} } };
API.productionRuns.mode = async () => ({ enabled: true });
API.productionRuns.current = async () => ({ enabled: true, run });
API.productionRuns.get = async () => ({ run, budget: {}, reviews: [], diagnostic: {
  job_id: 'synthetic-job', reason: 'storyatom_stale_context',
  message: resumable ? 'Resume saved production work.' : 'Morpheus must repair the saved Director response.',
  resolution: resumable ? { action: 'resume_saved_work', stage: 'frames', attempt_ids: ['saved-attempt'] }
    : { action: 'operator_attention' },
} });
API.productionRuns.startFromProject = async () => {
  document.getElementById('proof-result')!.textContent = 'Resume requested once through the production action.';
  return run;
};
API.workspace.get = async () => ({ project, workers: [worker], creativeConcept: null,
  skeletonPlan: null, scriptText: '', entities: [], storyboardFrames: [], timelineFrames: [],
  dialogueBlocks: [], messages: [] } as unknown as WorkspaceSnapshot);
useMorpheusStore.setState({ currentView: 'project', currentProject: project, projects: [project],
  workers: [worker], executionState: worker.execution, pipelineBlocked: null, reports: {},
  timelineFrames: [], beatFrameSets: [], referenceUploads: [], openOverlays: [] });
createRoot(document.getElementById('root')!).render(<>
  <Navigation />
  <main style={{ padding: 40, marginTop: 80 }}><h1>Production recovery verification</h1>
    <p>Synthetic state using the real Studio navigation. No provider or cloud writes.</p>
    <p id="proof-result">{resumable ? 'A server-authorized resume must be enabled.' : 'Operator attention must be disabled and explain who can repair it.'}</p>
  </main>
</>);
