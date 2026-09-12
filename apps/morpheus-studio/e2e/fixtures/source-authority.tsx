import { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { OnboardingWizard } from '../../src/components/OnboardingWizard';
import API from '../../src/services/api';
import { bridgeService } from '../../src/services';
import { useMorpheusStore } from '../../src/store';
import type { Project } from '../../src/types';

// This fixture exercises the production wizard with isolated, unpaid boundaries.
// No real project or network mutation is available from this page.
const manuscript = 'The canonical manuscript is uploaded once.';
const instructions = 'Adapt the uploaded story faithfully.';
let uploaded = 0;
let report: (value: string) => void = () => undefined;
bridgeService.isAvailable = () => true;
API.concept.get = async () => ({ title: '', logline: '', synopsis: '', tone: '', genre: '', sourceText: instructions });
API.concept.uploadFile = async () => {
  uploaded += 1;
  return { text: manuscript, path: 'source_files/story.md' };
};
API.concept.set = async (_id, payload) => {
  report(JSON.stringify({ uploads: uploaded, sourceText: payload.sourceText,
    manuscriptCopiedIntoPitch: payload.sourceText.includes(manuscript) }, null, 2));
  return { title: '', logline: '', synopsis: '', tone: '', genre: '', sourceText: payload.sourceText };
};
API.skeleton.generate = async () => ({ jobId: 'synthetic-outline', status: 'queued', message: 'Synthetic fixture only' });
const project = { id: 'source-authority-fixture', name: 'Source authority fixture', status: 'onboarding',
  createdAt: new Date(), updatedAt: new Date(), projectScope: 'film', projectScopes: ['film'],
  creativityLevel: 'strict', progress: 0 } as Project;
useMorpheusStore.setState({ currentProject: project, projects: [project], currentView: 'onboarding' });

export function Proof() {
  const [result, setResult] = useState('No submission yet.');
  useEffect(() => {
    report = setResult;
    return () => { report = () => undefined; };
  }, []);
  return <main>
    <p>Synthetic browser verification. No paid work or cloud writes.</p>
    <button onClick={() => {
      const input = document.querySelector<HTMLInputElement>('[data-testid="onboarding-file-input"]');
      if (!input) throw new Error('Open the first wizard step');
      const files = new DataTransfer();
      files.items.add(new File([manuscript], 'story.md', { type: 'text/markdown' }));
      input.files = files.files;
      input.dispatchEvent(new Event('change', { bubbles: true }));
    }}>Choose fixture manuscript</button>
    <pre role="status">{result}</pre>
    <OnboardingWizard />
  </main>;
}
createRoot(document.getElementById('root')!).render(<Proof />);
