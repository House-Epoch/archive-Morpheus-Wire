const { contextBridge, ipcRenderer, webUtils } = require('electron');

const listen = (channel) => (callback) => {
  const handler = (_event, data) => callback(data);
  ipcRenderer.on(channel, handler);
  return () => ipcRenderer.removeListener(channel, handler);
};

// Keep in step with ElectronAPI in src/app-globals.d.ts and the browser bridge in src/main.tsx.
contextBridge.exposeInMainWorld('electronAPI', {
  isElectron: true,
    graphOpen: (projectDir) => ipcRenderer.invoke('graph:open', { projectDir }),
    videoRead: (projectDir) => ipcRenderer.invoke('video:read', { projectDir }),
    videoSave: (projectDir, timeline, expectedRevision) => ipcRenderer.invoke('video:save', { projectDir, timeline, expectedRevision }),
    videoRender: (projectDir) => ipcRenderer.invoke('video:render', { projectDir }),
    videoTasks: (projectDir) => ipcRenderer.invoke('video:tasks', { projectDir }),
  mediaCards: (projectDir) => ipcRenderer.invoke('media:cards', { projectDir }),
  mediaConfirm: (args) => ipcRenderer.invoke('media:confirm', args),
  // Dropped File objects no longer carry .path; Electron resolves it here.
  getPathForFile: (file) => { try { return webUtils.getPathForFile(file) || ''; } catch { return ''; } },
  selectFiles: () => ipcRenderer.invoke('dialog:selectFiles'),
  selectDirectory: () => ipcRenderer.invoke('dialog:selectDirectory'),
  openInExplorer: (path) => ipcRenderer.invoke('shell:openInExplorer', { path }),

  listLocalProjects: () => ipcRenderer.invoke('project:listLocal'),
  readProject: (projectDir) => ipcRenderer.invoke('project:read', { projectDir }),
  getWorkspaceSnapshot: (projectDir) => ipcRenderer.invoke('project:workspace', { projectDir }),
  initProject: (options) => ipcRenderer.invoke('project:init', options),

  chatModels: () => ipcRenderer.invoke('chat:models'),
  useModel: (selection) => ipcRenderer.invoke('chat:useModel', selection),
  chatHistory: (projectDir) => ipcRenderer.invoke('chat:history', { projectDir }),
  chatOpen: request => ipcRenderer.invoke('chat:open', request),
  chatAttach: (projectDir, files) => ipcRenderer.invoke('chat:attach', { projectDir, files }),
  chatUpload: (projectDir, items) => ipcRenderer.invoke('chat:upload', { projectDir, items }),
  chatSetCover: (projectDir, path) => ipcRenderer.invoke('chat:cover', { projectDir, path }),
  chatCoverRequest: (projectDir, request) => ipcRenderer.invoke('chat:coverRequest', { projectDir, ...request }),
  chatRecord: (projectDir, content, role = 'activity', stage = '') => ipcRenderer.invoke('chat:record', { projectDir, content, role, stage }),
  chatSend: (request) => ipcRenderer.invoke('chat:send', request),

  runStage: (request) => ipcRenderer.invoke('pipeline:runStage', request),
  getLocalRunState: (projectDir) => ipcRenderer.invoke('pipeline:getRunState', { projectDir }),
  cancelStage: (runId) => ipcRenderer.invoke('pipeline:cancel', { runId }),
  onPipelineProgress: listen('pipeline:progress'),
  getStoryModel: () => ipcRenderer.invoke('story-model:get'),
  setStoryModel: (selection) => ipcRenderer.invoke('story-model:set', selection),

  cliSetupRecipes: () => ipcRenderer.invoke('adapters:setupRecipes'),
  runCliSetup: (id, step) => ipcRenderer.invoke('adapters:setup', { id, step }),
  testLLM: (engine) => ipcRenderer.invoke('adapters:testLLM', { engine }),
  getCliAuth: () => ipcRenderer.invoke('adapters:cliAuth'),
  saveCliCredential: (key, value) => ipcRenderer.invoke('adapters:saveCredential', { key, value }),
  forgetCliCredential: (key) => ipcRenderer.invoke('adapters:forgetCredential', { key }),
  getHiggsfieldCLIStatus: (live = false) => ipcRenderer.invoke('adapters:higgsfieldStatus', { live }),
  getHiggsfieldAccount: () => ipcRenderer.invoke('adapters:higgsfieldAccount'),
  getHiggsfieldRoutes: () => ipcRenderer.invoke('adapters:higgsfieldRoutes'),
  authorizeHiggsfieldCLI: () => ipcRenderer.invoke('adapters:higgsfieldLogin'),
  cancelHiggsfieldCLILogin: (sessionId) => ipcRenderer.invoke('adapters:higgsfieldCancel', { sessionId }),

  getSettings: () => ipcRenderer.invoke('settings:get'),
  saveSettings: (settings) => ipcRenderer.invoke('settings:save', { settings }),
  openSettingsFile: () => ipcRenderer.invoke('settings:openFile'),
  getEngineStatus: () => ipcRenderer.invoke('engine:status'),
  setupEngine: () => ipcRenderer.invoke('engine:setup'),
  restartApp: () => ipcRenderer.invoke('app:restart'),
  ensureDemoProject: () => ipcRenderer.invoke('demo:ensure'),
});
