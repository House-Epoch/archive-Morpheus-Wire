const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('electronAPI', {
  isElectron: true,
  selectDirectory: () => ipcRenderer.invoke('dialog:selectDirectory'),
  openInExplorer: (path) => ipcRenderer.invoke('shell:openInExplorer', path),
  readProject: (projectDir) => ipcRenderer.invoke('project:read', projectDir),
  getWorkspaceSnapshot: (projectDir) => ipcRenderer.invoke('project:workspace', projectDir),
  initProject: (options) => ipcRenderer.invoke('project:init', options),
  runPipelineStage: (projectDir, stage, runId, testModelOverride, mediaAuthorized = false) => ipcRenderer.invoke('pipeline:runStage', { projectDir, stage, runId, testModelOverride, mediaAuthorized }),
  getGlobalModelConfig: () => ipcRenderer.invoke('outline:getGlobalModelConfig'),
  getOutlineRunState: (projectDir) => ipcRenderer.invoke('outline:getRunState', { projectDir }),
  getLocalRunState: (projectDir) => ipcRenderer.invoke('pipeline:getRunState', projectDir),
  setGlobalModelConfig: (selection) => ipcRenderer.invoke('outline:setGlobalModelConfig', selection),
  onGlobalModelConfigChanged: (callback) => {
    const handler = (_event, data) => callback(data);
    ipcRenderer.on('outline:globalModelConfigChanged', handler);
    return () => ipcRenderer.removeListener('outline:globalModelConfigChanged', handler);
  },
  cancelOutlineRun: (runId) => ipcRenderer.invoke('outline:cancel', { runId }),
  getCredentials: () => ipcRenderer.invoke('credentials:load'),
  saveCredentials: (creds) => ipcRenderer.invoke('credentials:save', creds),
  listLocalProjects: () => ipcRenderer.invoke('project:listLocal'),
  getAdaptersStatus: (live = false) => ipcRenderer.invoke('adapters:getStatus', live),
  setPreferredLLM: (engine) => ipcRenderer.invoke('adapters:setLLM', engine),
  testLLM: (engine) => ipcRenderer.invoke('adapters:testLLM', engine),
  configHiggsfieldMCP: (options) => ipcRenderer.invoke('adapters:configMCP', options),
  testHiggsfieldMCP: () => ipcRenderer.invoke('adapters:testMCP'),
  getHiggsfieldCLIStatus: (live = false) => ipcRenderer.invoke('adapters:higgsfieldStatus', live),
  getHiggsfieldAccount: () => ipcRenderer.invoke('adapters:higgsfieldAccount'),
  getHiggsfieldCost: (route = 'initial_image') => ipcRenderer.invoke('adapters:higgsfieldCost', route),
  getHiggsfieldRoutes: () => ipcRenderer.invoke('adapters:higgsfieldRoutes'),
  authorizeHiggsfieldCLI: () => ipcRenderer.invoke('adapters:higgsfieldLogin'),
  cancelHiggsfieldCLILogin: (sessionId) => ipcRenderer.invoke('adapters:higgsfieldCancel', sessionId),
  onPipelineProgress: (callback) => {
    const handler = (_event, data) => callback(data);
    ipcRenderer.on('pipeline:progress', handler);
    return () => ipcRenderer.removeListener('pipeline:progress', handler);
  },
  getSettings: () => ipcRenderer.invoke('settings:get'),
  saveSettings: (settings) => ipcRenderer.invoke('settings:save', settings),
  openSettingsFile: () => ipcRenderer.invoke('settings:openFile'),
  relaunchServers: () => ipcRenderer.invoke('servers:relaunch'),
  restartApp: () => ipcRenderer.invoke('app:restart'),
  getServerStatus: () => ipcRenderer.invoke('servers:getStatus'),
});
