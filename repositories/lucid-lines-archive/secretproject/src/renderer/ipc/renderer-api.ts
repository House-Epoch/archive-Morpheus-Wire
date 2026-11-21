/**
 * Safe wrapper around window.api (Electron IPC).
 * When running outside Electron (browser mode), calls the HTTP bridge backend.
 */
import type { ElectronAPI } from '../types/electron';

const isElectron = typeof window !== 'undefined' && 'api' in window;

// ─── HTTP Bridge (browser mode) ─────────────────────────
const BRIDGE_URL = 'http://localhost:3200/api/ipc';

async function ipc(channel: string, ...args: unknown[]): Promise<unknown> {
  const res = await fetch(BRIDGE_URL, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ channel, args }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ error: res.statusText }));
    console.error(`[IPC-HTTP] ${channel} failed:`, err);
    throw new Error(err.error || `IPC bridge error: ${res.status}`);
  }
  const data = await res.json();
  return data.result;
}

const httpApi: ElectronAPI = {
  project: {
    list: () => ipc('project:list') as ReturnType<ElectronAPI['project']['list']>,
    create: (params) => ipc('project:create', params) as ReturnType<ElectronAPI['project']['create']>,
    open: (projectId) => ipc('project:open', projectId) as ReturnType<ElectronAPI['project']['open']>,
    close: () => ipc('project:close') as ReturnType<ElectronAPI['project']['close']>,
    getMetadata: () => ipc('project:metadata') as ReturnType<ElectronAPI['project']['getMetadata']>,
  },
  entities: {
    getCharacters: () => ipc('entity:characters') as ReturnType<ElectronAPI['entities']['getCharacters']>,
    getLocations: () => ipc('entity:locations') as ReturnType<ElectronAPI['entities']['getLocations']>,
    getFactions: () => ipc('entity:factions') as ReturnType<ElectronAPI['entities']['getFactions']>,
    getProps: () => ipc('entity:props') as ReturnType<ElectronAPI['entities']['getProps']>,
    getNarratives: () => ipc('entity:narratives') as ReturnType<ElectronAPI['entities']['getNarratives']>,
    getStructure: () => ipc('entity:structure') as ReturnType<ElectronAPI['entities']['getStructure']>,
    getWorldParams: () => ipc('entity:worldParams') as ReturnType<ElectronAPI['entities']['getWorldParams']>,
    getCharacterDetail: (id) => ipc('entity:characterDetail', id) as ReturnType<ElectronAPI['entities']['getCharacterDetail']>,
    getEntityProfiles: (name) => ipc('entity:profiles', name) as ReturnType<ElectronAPI['entities']['getEntityProfiles']>,
    getGraphSignals: () => ipc('entity:graphSignals') as ReturnType<ElectronAPI['entities']['getGraphSignals']>,
    getBibleSummary: () => ipc('entity:bibleSummary') as ReturnType<ElectronAPI['entities']['getBibleSummary']>,
    createEntity: (type, data) => ipc('entity:create', type, data) as ReturnType<ElectronAPI['entities']['createEntity']>,
    updateEntity: (type, id, fields) => ipc('entity:update', type, id, fields) as ReturnType<ElectronAPI['entities']['updateEntity']>,
    deleteEntity: (type, id) => ipc('entity:delete', type, id) as ReturnType<ElectronAPI['entities']['deleteEntity']>,
    updateWorldParams: (params) => ipc('entity:updateWorldParams', params) as ReturnType<ElectronAPI['entities']['updateWorldParams']>,
  },
  point: {
    create: (parentId, tier, title, opts) => ipc('point:create', parentId, tier, title, opts) as ReturnType<ElectronAPI['point']['create']>,
    children: (parentId) => ipc('point:children', parentId) as ReturnType<ElectronAPI['point']['children']>,
    get: (pointId) => ipc('point:get', pointId) as ReturnType<ElectronAPI['point']['get']>,
    byTier: (tier) => ipc('point:byTier', tier) as ReturnType<ElectronAPI['point']['byTier']>,
    signaled: () => ipc('point:signaled') as ReturnType<ElectronAPI['point']['signaled']>,
    update: (pointId, fields) => ipc('point:update', pointId, fields) as ReturnType<ElectronAPI['point']['update']>,
    delete: (pointId) => ipc('point:delete', pointId) as ReturnType<ElectronAPI['point']['delete']>,
    reorder: (pointId, newIdx) => ipc('point:reorder', pointId, newIdx) as ReturnType<ElectronAPI['point']['reorder']>,
    signal: (pointId, reason) => ipc('point:signal', pointId, reason) as ReturnType<ElectronAPI['point']['signal']>,
    unsignal: (pointId, reason) => ipc('point:unsignal', pointId, reason) as ReturnType<ElectronAPI['point']['unsignal']>,
    ancestors: (pointId) => ipc('point:ancestors', pointId) as ReturnType<ElectronAPI['point']['ancestors']>,
  },
  save: {
    commit: (source) => ipc('save:commit', source) as ReturnType<ElectronAPI['save']['commit']>,
    pending: () => ipc('save:pending') as ReturnType<ElectronAPI['save']['pending']>,
  },
  narrative: {
    tensionCurve: () => ipc('narrative:tensionCurve') as ReturnType<ElectronAPI['narrative']['tensionCurve']>,
    emotionalThroughline: () => ipc('narrative:emotionalThroughline') as ReturnType<ElectronAPI['narrative']['emotionalThroughline']>,
    pacingRhythm: () => ipc('narrative:pacingRhythm') as ReturnType<ElectronAPI['narrative']['pacingRhythm']>,
    anchors: () => ipc('narrative:anchors') as ReturnType<ElectronAPI['narrative']['anchors']>,
    sceneBeats: () => ipc('narrative:sceneBeats') as ReturnType<ElectronAPI['narrative']['sceneBeats']>,
    characterArcs: () => ipc('narrative:characterArcs') as ReturnType<ElectronAPI['narrative']['characterArcs']>,
    storyRoles: () => ipc('narrative:storyRoles') as ReturnType<ElectronAPI['narrative']['storyRoles']>,
    conflictPairs: () => ipc('narrative:conflictPairs') as ReturnType<ElectronAPI['narrative']['conflictPairs']>,
    thematicThreads: () => ipc('narrative:thematicThreads') as ReturnType<ElectronAPI['narrative']['thematicThreads']>,
    profile: () => ipc('narrative:profile') as ReturnType<ElectronAPI['narrative']['profile']>,
  },
  continuity: {
    check: () => ipc('continuity:check') as ReturnType<ElectronAPI['continuity']['check']>,
    suggestFixes: (conflicts) => ipc('continuity:suggestFixes', conflicts) as ReturnType<ElectronAPI['continuity']['suggestFixes']>,
  },
  context: {
    resolve: (query, options) => ipc('context:resolve', query, options) as ReturnType<ElectronAPI['context']['resolve']>,
    clearCache: () => ipc('context:clearCache') as ReturnType<ElectronAPI['context']['clearCache']>,
  },
  prompt: {
    generate: (parentId, options) => ipc('prompt:generate', parentId, options) as ReturnType<ElectronAPI['prompt']['generate']>,
    single: (pointId, promptType) => ipc('prompt:single', pointId, promptType) as ReturnType<ElectronAPI['prompt']['single']>,
  },
  export: {
    worldBible: () => ipc('export:worldBible') as ReturnType<ElectronAPI['export']['worldBible']>,
    profiles: () => ipc('export:profiles') as ReturnType<ElectronAPI['export']['profiles']>,
    outline: () => ipc('export:outline') as ReturnType<ElectronAPI['export']['outline']>,
  },
  engine: {
    runPipeline: (scriptPath, options) => ipc('engine:pipeline', scriptPath, options) as ReturnType<ElectronAPI['engine']['runPipeline']>,
    runGraph: (mode) => ipc('engine:graph', mode) as ReturnType<ElectronAPI['engine']['runGraph']>,
    runNarrative: () => ipc('engine:narrative') as ReturnType<ElectronAPI['engine']['runNarrative']>,
    detectChanges: () => ipc('engine:detectChanges') as ReturnType<ElectronAPI['engine']['detectChanges']>,
    reactToChanges: () => ipc('engine:react') as ReturnType<ElectronAPI['engine']['reactToChanges']>,
  },
  account: {
    getPreferences: () => ipc('account:preferences') as ReturnType<ElectronAPI['account']['getPreferences']>,
    setPreference: (key, value) => ipc('account:setPreference', key, value) as ReturnType<ElectronAPI['account']['setPreference']>,
  },
  files: {
    openFileDialog: (filters) => ipc('files:openDialog', filters) as ReturnType<ElectronAPI['files']['openFileDialog']>,
    openDirectoryDialog: () => ipc('files:openDirDialog') as ReturnType<ElectronAPI['files']['openDirectoryDialog']>,
  },
  on: (channel: string, callback: (...args: unknown[]) => void) => {
    // In browser mode, listen via SSE
    try {
      const evtSource = new EventSource('http://localhost:3200/api/events');
      const listener = (e: MessageEvent) => {
        try { callback(JSON.parse(e.data)); } catch { /* */ }
      };
      evtSource.addEventListener(channel, listener);
      return () => {
        evtSource.removeEventListener(channel, listener);
        evtSource.close();
      };
    } catch {
      return () => {};
    }
  },
};

// Log which mode we're in
if (typeof window !== 'undefined') {
  console.log(
    `%c[LucidLines] ${isElectron ? '⚡ Electron IPC mode' : '🌐 HTTP Bridge mode (localhost:3200)'}`,
    isElectron ? 'color: #7c3aed; font-weight: bold' : 'color: #f59e0b; font-weight: bold'
  );
}

export const api: ElectronAPI = isElectron ? window.api : httpApi;
