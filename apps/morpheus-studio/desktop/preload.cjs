const { contextBridge, ipcRenderer } = require('electron')

contextBridge.exposeInMainWorld('morpheusDesktop', Object.freeze({
  signIn: input => ipcRenderer.invoke('desktop:auth-sign-in', input),
  restoreSession: () => ipcRenderer.invoke('desktop:auth-restore'),
  signOut: () => ipcRenderer.invoke('desktop:auth-sign-out'),
  workPaths: () => ipcRenderer.invoke('desktop:work-paths'),
  chooseDirectory: () => ipcRenderer.invoke('desktop:choose-directory'),
  chooseFile: () => ipcRenderer.invoke('desktop:choose-file'),
  listProjects: () => ipcRenderer.invoke('desktop:list-projects'),
  createProject: input => ipcRenderer.invoke('desktop:create-project', input),
  openProject: projectId => ipcRenderer.invoke('desktop:open-project', projectId),
  registerExisting: projectPath => ipcRenderer.invoke('desktop:register-existing', projectPath),
  diagnostics: projectId => ipcRenderer.invoke('desktop:project-diagnostics', projectId),
  importAsset: input => ipcRenderer.invoke('desktop:import-asset', input),
  backupProject: projectId => ipcRenderer.invoke('desktop:backup-project', projectId),
  restoreProject: () => ipcRenderer.invoke('desktop:restore-project'),
}))
