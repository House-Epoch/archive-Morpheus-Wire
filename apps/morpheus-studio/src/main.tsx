import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { ErrorBoundary } from './components/ErrorBoundary'
import { Toaster } from './components/ui/sonner'

// Outside Electron (the dev server, REP-WEB), the same operations run through
// the Vite bridge. Keep in step with electron/preload.cjs.
if (typeof window !== 'undefined' && !window.electronAPI) {
  const invoke = async (channel: string, args: object = {}) => {
    const res = await fetch('/local-dev-ipc', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ channel, args }),
    });
    const payload = await res.json();
    if (!res.ok) throw new Error(payload.error || `Local operation failed (HTTP ${res.status}).`);
    return payload;
  };

  const api: ElectronAPI = {
    isElectron: false,
    graphOpen: (projectDir) => invoke('graph:open', { projectDir }),
    videoRead: (projectDir) => invoke('video:read', { projectDir }),
    videoSave: (projectDir, timeline, expectedRevision) => invoke('video:save', { projectDir, timeline, expectedRevision }),
    videoRender: (projectDir) => invoke('video:render', { projectDir }),
    videoTasks: (projectDir) => invoke('video:tasks', { projectDir }),
    mediaCards: (projectDir) => invoke('media:cards', { projectDir }),
    mediaConfirm: (args) => invoke('media:confirm', args),
    getPathForFile: () => '',
    selectFiles: async () => [],
    selectDirectory: async () => window.prompt('Folder path on this computer:')?.trim() || null,
    openInExplorer: (path) => invoke('shell:openInExplorer', { path }),

    listLocalProjects: () => invoke('project:listLocal'),
    readProject: (projectDir) => invoke('project:read', { projectDir }),
    getWorkspaceSnapshot: (projectDir) => invoke('project:workspace', { projectDir }),
    initProject: (options) => invoke('project:init', options),

    chatModels: () => invoke('chat:models'),
    useModel: (selection) => invoke('chat:useModel', selection),
    chatHistory: (projectDir) => invoke('chat:history', { projectDir }),
    chatOpen: (request) => invoke('chat:open', request),
    chatAttach: (projectDir, files) => invoke('chat:attach', { projectDir, files }),
    chatUpload: (projectDir, items) => invoke('chat:upload', { projectDir, items }),
    chatSetCover: (projectDir, path) => invoke('chat:cover', { projectDir, path }),
    chatCoverRequest: (projectDir, request) => invoke('chat:coverRequest', { projectDir, ...request }),
    chatRecord: (projectDir, content, role = 'activity', stage = '') => invoke('chat:record', { projectDir, content, role, stage }),
    chatSend: (request) => invoke('chat:send', request),

    runStage: (request) => invoke('pipeline:runStage', request),
    getLocalRunState: (projectDir) => invoke('pipeline:getRunState', { projectDir }),
    cancelStage: (runId) => invoke('pipeline:cancel', { runId }),
    // The browser cannot receive pushed events; it polls the bridge instead.
    onPipelineProgress: (callback) => {
      let last = '';
      const timer = window.setInterval(async () => {
        try {
          const progress = await invoke('pipeline:lastProgress');
          const key = JSON.stringify(progress);
          if (progress && key !== last) { last = key; callback(progress); }
        } catch { /* the next poll retries */ }
      }, 1500);
      return () => window.clearInterval(timer);
    },
    getStoryModel: () => invoke('story-model:get'),
    setStoryModel: (selection) => invoke('story-model:set', selection),

    cliSetupRecipes: () => invoke('adapters:setupRecipes'),
    runCliSetup: (id, step) => invoke('adapters:setup', { id, step }),
    testLLM: (engine) => invoke('adapters:testLLM', { engine }),
    getCliAuth: () => invoke('adapters:cliAuth'),
    saveCliCredential: (key, value) => invoke('adapters:saveCredential', { key, value }),
    forgetCliCredential: (key) => invoke('adapters:forgetCredential', { key }),
    getHiggsfieldCLIStatus: (live = false) => invoke('adapters:higgsfieldStatus', { live }),
    getHiggsfieldAccount: () => invoke('adapters:higgsfieldAccount'),
    getHiggsfieldRoutes: () => invoke('adapters:higgsfieldRoutes'),
    authorizeHiggsfieldCLI: () => invoke('adapters:higgsfieldLogin'),
    cancelHiggsfieldCLILogin: (sessionId) => invoke('adapters:higgsfieldCancel', { sessionId }),

    getSettings: () => invoke('settings:get'),
    saveSettings: (settings) => invoke('settings:save', { settings }),
    openSettingsFile: () => invoke('settings:openFile'),
    getEngineStatus: () => invoke('engine:status'),
    setupEngine: () => invoke('engine:setup'),
    restartApp: async () => window.location.reload(),
    ensureDemoProject: () => invoke('demo:ensure'),
  };
  window.electronAPI = api;
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ErrorBoundary>
      <App />
      <Toaster position="top-right" richColors closeButton />
    </ErrorBoundary>
  </StrictMode>,
)
