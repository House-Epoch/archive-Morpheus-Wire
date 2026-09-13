import React from 'react';
import { createRoot } from 'react-dom/client';
import '../../src/index.css';
import '../../src/App.css';
import { VideoExportWizard } from '../../src/components/VideoExportWizard';
import { configureBackendBase, setApiAccessToken } from '../../src/services/api';
import { useMorpheusStore } from '../../src/store';
import type { Project, TimelineFrame } from '../../src/types';

// Deterministic component proof, not a Supabase or provider smoke test.
// The separate loopback fixture endpoint requires this synthetic bearer.
configureBackendBase('http://127.0.0.1:5284/runtime/browser-proof');
setApiAccessToken('synthetic-browser-proof');
const project = { id: 'browser-proof', name: 'Browser proof film', status: 'complete',
  progress: 50, creativityLevel: 'balanced' } as Project;
useMorpheusStore.setState({ currentProject: project, projects: [project],
  scriptText: 'The completed story remains readable while later work progresses.',
  timelineFrames: [{ id: 'frame-1', videoUrl: '/fixture-clip.mp4' } as TimelineFrame],
  selectedFrameId: 'frame-1', storyboardFrames: [], reports: {}, isExportWizardOpen: false });
export function Proof() {
  const state = useMorpheusStore();
  return <main style={{ padding: 40, maxWidth: 1000, margin: 'auto', color: 'white' }}>
    <h1>Intent alignment browser proof</h1>
    <p>Fixture data with the real Studio store, export wizard, and authenticated download helper.</p>
    <p>Progress: <output>{state.currentProject?.progress}%</output></p>
    <p>Published story: <output>{state.scriptText || '(cleared)'}</output></p>
    <p>Visible frames: <output>{state.timelineFrames.length}</output>. Selected frame: <output>{state.selectedFrameId || '(none)'}</output></p>
    <div style={{ display: 'flex', gap: 20, marginBlock: 20 }}>
      <button onClick={() => state.hydrateWorkspace({ project: { ...project, progress: 75 } })}>Receive partial progress</button>
      <button onClick={() => state.hydrateWorkspace({ project: { ...project, progress: 0 }, _incomplete: true, scriptText: '', timelineFrames: [] })}>Receive incomplete fallback</button>
      <button onClick={() => state.setIsExportWizardOpen(true)}>Open actual export wizard</button>
      <button onClick={() => state.hydrateWorkspace({ project: { ...project, progress: 75 }, scriptText: '', timelineFrames: [] })}>Explicitly clear content</button>
    </div>
    <p>Expected: partial and incomplete publications preserve story, frame, and selection. Explicit removal clears them.</p>
    <VideoExportWizard />
  </main>;
}
createRoot(document.getElementById('root')!).render(<Proof />);
