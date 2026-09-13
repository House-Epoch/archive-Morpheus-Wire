import React, { useState } from 'react';
import { createRoot } from 'react-dom/client';
import '../../src/index.css';
import '../../src/App.css';
import { OutlineStoryBrief } from '../../src/components/OutlineStoryBrief';
import { ProjectScriptSurface } from '../../src/components/ProjectScriptSurface';
import { useMorpheusStore } from '../../src/store';
import snapshots from './audience-workspace.json';
import type { Project } from '../../src/types';

// Provider-free fixture: snapshots were built by Morpheus after Storage-double
// hydration. Real Studio components render them; this is not a live cloud smoke.
function Proof() {
  const [mode, setMode] = useState<'current' | 'historical' | null>(null);
  function open(next: 'current' | 'historical') {
    useMorpheusStore.setState({ currentProject: snapshots[next].project as Project });
    useMorpheusStore.getState().hydrateWorkspace(snapshots[next] as Parameters<ReturnType<typeof useMorpheusStore.getState>['hydrateWorkspace']>[0]);
    setMode(next);
  }
  return <main style={{ maxWidth: 1100, padding: 32, margin: 'auto' }}>
    <h1>Audience context migration proof</h1>
    <p>Real Studio outline and script components, using provider-free Morpheus workspace snapshots.</p>
    <div style={{ display: 'flex', gap: 20, marginBlock: 20 }}>
      <button onClick={() => open('current')}>Open graph v2 without Viewer</button>
      <button onClick={() => open('historical')}>Open historical Viewer project</button>
    </div>
    <p role="status">{mode === 'current' ? 'Graph v2 loaded. No audience artifact is required.' : mode === 'historical' ? 'Historical project loaded. Retired Viewer failure does not block it.' : 'Choose a project fixture.'}</p>
    {mode && <><OutlineStoryBrief /><ProjectScriptSurface /></>}
  </main>;
}
createRoot(document.getElementById('root')!).render(<Proof />);
