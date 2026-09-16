import React from 'react';
import { createRoot } from 'react-dom/client';
import { useMorpheusStore } from '../../src/store';
import { ProjectScriptSurface } from '../../src/components/ProjectScriptSurface';
import { ProjectJourneyTabs } from '../../src/components/ProjectJourneyTabs';
import { VideoExportWizard } from '../../src/components/VideoExportWizard';
import documents from './project-documents.json';
import '../../src/index.css';
import '../../src/components/studioJourney.css';
import type { Project, ProjectDocument, Entity } from '../../src/types';

function load(name: keyof typeof documents) {
  const document = documents[name] as ProjectDocument;
  const comic = name.includes('comic');
  useMorpheusStore.setState({ currentProject: { id: document.projectId, name: comic ? 'Fixture Comic' : 'Fixture Film',
    status: name.includes('partial') ? 'generating_script' : 'complete', projectScope: comic ? 'comic' : 'film',
    projectScopes: [comic ? 'comic' : 'film'], createdAt: new Date(), updatedAt: new Date() } as Project,
    projectDocument: document, activeTab: 'outline', executionState: null, workers: [],
    entities: [{ id: name === 'completed-film-mixed-event-ids' ? 'cast_fixture' : 'cast_visitor', type: 'cast', name: 'Visitor', description: 'A fixture character.' } as Entity],
    outlineSockets: null, outlinePackage: null, scriptsPackage: null, storyboardFrames: [], timelineFrames: [],
    comicPages: [], reports: {}, scriptText: '',
  });
}
load('completed-film-mixed-event-ids');
export function App() {
  const { activeTab, setActiveTab } = useMorpheusStore();
  return <main style={{maxWidth: 1000, margin: '24px auto', padding: 16}}>
    <p>Deterministic fixture proof - no cloud workers or paid generation.</p>
    <div style={{display: 'flex', gap: 12, marginBottom: 24}}>
      <button onClick={() => load('partial-generating-film')}>Partial film</button>
      <button onClick={() => load('completed-film-current')}>Enrich film</button>
      <button onClick={() => load('completed-comic-mixed-event-ids')}>Completed comic</button>
    </div>
    <ProjectJourneyTabs activeTab={activeTab} onChange={setActiveTab}/>
    <ProjectScriptSurface/>
    <VideoExportWizard/>
  </main>;
}
const root = createRoot(document.getElementById('root')!);
root.render(<App/>);
if (import.meta.hot) import.meta.hot.dispose(() => root.unmount());
