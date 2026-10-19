import { contextBridge, ipcRenderer } from 'electron';

const api = {
  project: {
    list: () => ipcRenderer.invoke('project:list'),
    create: (params: { name: string; scope: string; seasons?: number; episodes?: number; pitchIdea?: string }) =>
      ipcRenderer.invoke('project:create', params),
    open: (projectId: string) => ipcRenderer.invoke('project:open', projectId),
    close: () => ipcRenderer.invoke('project:close'),
    getMetadata: () => ipcRenderer.invoke('project:metadata'),
  },

  entities: {
    getCharacters: () => ipcRenderer.invoke('entity:characters'),
    getLocations: () => ipcRenderer.invoke('entity:locations'),
    getFactions: () => ipcRenderer.invoke('entity:factions'),
    getProps: () => ipcRenderer.invoke('entity:props'),
    getNarratives: () => ipcRenderer.invoke('entity:narratives'),
    getStructure: () => ipcRenderer.invoke('entity:structure'),
    getWorldParams: () => ipcRenderer.invoke('entity:worldParams'),
    getCharacterDetail: (id: string) => ipcRenderer.invoke('entity:characterDetail', id),
    getEntityProfiles: (name: string) => ipcRenderer.invoke('entity:profiles', name),
    getGraphSignals: () => ipcRenderer.invoke('entity:graphSignals'),
    getBibleSummary: () => ipcRenderer.invoke('entity:bibleSummary'),
    // Mutations
    createEntity: (type: string, data: Record<string, string | null>) =>
      ipcRenderer.invoke('entity:create', type, data),
    updateEntity: (type: string, id: string, fields: Record<string, string | null>) =>
      ipcRenderer.invoke('entity:update', type, id, fields),
    deleteEntity: (type: string, id: string) =>
      ipcRenderer.invoke('entity:delete', type, id),
    updateWorldParams: (params: Record<string, string | null>) =>
      ipcRenderer.invoke('entity:updateWorldParams', params),
  },

  point: {
    create: (parentId: string | null, tier: string, title: string, opts?: Record<string, unknown>) =>
      ipcRenderer.invoke('point:create', parentId, tier, title, opts),
    children: (parentId: string | null) => ipcRenderer.invoke('point:children', parentId),
    get: (pointId: string) => ipcRenderer.invoke('point:get', pointId),
    byTier: (tier?: string) => ipcRenderer.invoke('point:byTier', tier),
    signaled: () => ipcRenderer.invoke('point:signaled'),
    update: (pointId: string, fields: Record<string, unknown>) =>
      ipcRenderer.invoke('point:update', pointId, fields),
    delete: (pointId: string) => ipcRenderer.invoke('point:delete', pointId),
    reorder: (pointId: string, newIdx: number) => ipcRenderer.invoke('point:reorder', pointId, newIdx),
    signal: (pointId: string, reason?: string) => ipcRenderer.invoke('point:signal', pointId, reason),
    unsignal: (pointId: string, reason?: string) => ipcRenderer.invoke('point:unsignal', pointId, reason),
    ancestors: (pointId: string) => ipcRenderer.invoke('point:ancestors', pointId),
  },

  save: {
    commit: (source: string) => ipcRenderer.invoke('save:commit', source),
    pending: () => ipcRenderer.invoke('save:pending'),
  },

  narrative: {
    tensionCurve: () => ipcRenderer.invoke('narrative:tensionCurve'),
    emotionalThroughline: () => ipcRenderer.invoke('narrative:emotionalThroughline'),
    pacingRhythm: () => ipcRenderer.invoke('narrative:pacingRhythm'),
    anchors: () => ipcRenderer.invoke('narrative:anchors'),
    sceneBeats: () => ipcRenderer.invoke('narrative:sceneBeats'),
    characterArcs: () => ipcRenderer.invoke('narrative:characterArcs'),
    storyRoles: () => ipcRenderer.invoke('narrative:storyRoles'),
    conflictPairs: () => ipcRenderer.invoke('narrative:conflictPairs'),
    thematicThreads: () => ipcRenderer.invoke('narrative:thematicThreads'),
    profile: () => ipcRenderer.invoke('narrative:profile'),
  },

  continuity: {
    check: () => ipcRenderer.invoke('continuity:check'),
    suggestFixes: (conflicts: unknown[]) => ipcRenderer.invoke('continuity:suggestFixes', conflicts),
  },

  context: {
    resolve: (query: string, options?: { pointId?: string; maxResponseTokens?: number; forceEntityIds?: string[]; forceStrategy?: string }) =>
      ipcRenderer.invoke('context:resolve', query, options),
    clearCache: () => ipcRenderer.invoke('context:clearCache'),
  },

  prompt: {
    generate: (parentId: string | null, options?: { promptType?: string; maxBeats?: number }) =>
      ipcRenderer.invoke('prompt:generate', parentId, options),
    single: (pointId: string, promptType?: string) =>
      ipcRenderer.invoke('prompt:single', pointId, promptType),
  },

  engine: {
    runPipeline: (scriptPath: string, options?: Record<string, unknown>) =>
      ipcRenderer.invoke('engine:pipeline', scriptPath, options),
    runGraph: (mode: 'source' | 'canon') =>
      ipcRenderer.invoke('engine:graph', mode),
    runNarrative: () => ipcRenderer.invoke('engine:narrative'),
    detectChanges: () => ipcRenderer.invoke('engine:detectChanges'),
    reactToChanges: () => ipcRenderer.invoke('engine:react'),
  },

  export: {
    worldBible: () => ipcRenderer.invoke('export:worldBible'),
    profiles: () => ipcRenderer.invoke('export:profiles'),
    outline: () => ipcRenderer.invoke('export:outline'),
  },

  account: {
    getPreferences: () => ipcRenderer.invoke('account:preferences'),
    setPreference: (key: string, value: unknown) =>
      ipcRenderer.invoke('account:setPreference', key, value),
  },

  files: {
    openFileDialog: (filters?: Array<{ name: string; extensions: string[] }>) =>
      ipcRenderer.invoke('files:openDialog', filters),
    openDirectoryDialog: () => ipcRenderer.invoke('files:openDirDialog'),
  },

  on: (channel: string, callback: (...args: unknown[]) => void) => {
    const validChannels = ['engine:progress', 'engine:complete', 'engine:error'];
    if (validChannels.includes(channel)) {
      const sub = (_event: Electron.IpcRendererEvent, ...args: unknown[]) => callback(...args);
      ipcRenderer.on(channel, sub);
      return () => ipcRenderer.removeListener(channel, sub);
    }
    return () => {};
  },
} as const;

contextBridge.exposeInMainWorld('api', api);

export type ElectronAPI = typeof api;
