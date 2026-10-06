const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('electronAPI', {
  isElectron: true,
  selectDirectory: () => ipcRenderer.invoke('dialog:selectDirectory'),
  openInExplorer: (path) => ipcRenderer.invoke('shell:openInExplorer', path),
  readProject: (projectDir) => ipcRenderer.invoke('project:read', projectDir),
  getWorkspaceSnapshot: (projectDir) => ipcRenderer.invoke('project:workspace', projectDir),
  initProject: (options) => ipcRenderer.invoke('project:init', options),
  runPipelineStage: (projectDir, stage) => ipcRenderer.invoke('pipeline:runStage', { projectDir, stage }),
  getCredentials: () => ipcRenderer.invoke('credentials:load'),
  saveCredentials: (creds) => ipcRenderer.invoke('credentials:save', creds),
  listLocalProjects: () => ipcRenderer.invoke('project:listLocal'),
  onPipelineProgress: (callback) => {
    const handler = (_event, data) => callback(data);
    ipcRenderer.on('pipeline:progress', handler);
    return () => ipcRenderer.removeListener('pipeline:progress', handler);
  },
});
