/**
 * Safe wrapper around window.api (Electron IPC).
 * Returns no-op stubs when running outside Electron (e.g., in a browser for dev/preview).
 */
import type { ElectronAPI } from '../types/electron';

const isElectron = typeof window !== 'undefined' && 'api' in window;

const noop = () => Promise.resolve(null);
const noopList = () => Promise.resolve([]);

const stub: ElectronAPI = {
  project: {
    list: noopList as ElectronAPI['project']['list'],
    create: noop as unknown as ElectronAPI['project']['create'],
    open: noop as unknown as ElectronAPI['project']['open'],
    close: noop as unknown as ElectronAPI['project']['close'],
    getMetadata: noop as unknown as ElectronAPI['project']['getMetadata'],
  },
  entities: {
    getCharacters: noopList as ElectronAPI['entities']['getCharacters'],
    getLocations: noopList as ElectronAPI['entities']['getLocations'],
    getFactions: noopList as ElectronAPI['entities']['getFactions'],
    getProps: noopList as ElectronAPI['entities']['getProps'],
    getNarratives: noopList as ElectronAPI['entities']['getNarratives'],
    getStructure: noopList as ElectronAPI['entities']['getStructure'],
    getWorldParams: noop as unknown as ElectronAPI['entities']['getWorldParams'],
    getCharacterDetail: noop as unknown as ElectronAPI['entities']['getCharacterDetail'],
    getEntityProfiles: noopList as ElectronAPI['entities']['getEntityProfiles'],
    getGraphSignals: noopList as ElectronAPI['entities']['getGraphSignals'],
    getBibleSummary: noop as unknown as ElectronAPI['entities']['getBibleSummary'],
    createEntity: noop as unknown as ElectronAPI['entities']['createEntity'],
    updateEntity: noop as unknown as ElectronAPI['entities']['updateEntity'],
    deleteEntity: noop as unknown as ElectronAPI['entities']['deleteEntity'],
    updateWorldParams: noop as unknown as ElectronAPI['entities']['updateWorldParams'],
  },
  point: {
    create: noop as unknown as ElectronAPI['point']['create'],
    children: noopList as ElectronAPI['point']['children'],
    get: noop as unknown as ElectronAPI['point']['get'],
    byTier: noopList as ElectronAPI['point']['byTier'],
    signaled: noopList as ElectronAPI['point']['signaled'],
    update: noop as unknown as ElectronAPI['point']['update'],
    delete: noop as unknown as ElectronAPI['point']['delete'],
    reorder: noop as unknown as ElectronAPI['point']['reorder'],
    signal: noop as unknown as ElectronAPI['point']['signal'],
    unsignal: noop as unknown as ElectronAPI['point']['unsignal'],
    ancestors: noopList as ElectronAPI['point']['ancestors'],
  },
  save: {
    commit: noop as unknown as ElectronAPI['save']['commit'],
    pending: noop as unknown as ElectronAPI['save']['pending'],
  },
  narrative: {
    tensionCurve: noopList as ElectronAPI['narrative']['tensionCurve'],
    emotionalThroughline: noopList as ElectronAPI['narrative']['emotionalThroughline'],
    pacingRhythm: noopList as ElectronAPI['narrative']['pacingRhythm'],
    anchors: noopList as ElectronAPI['narrative']['anchors'],
    sceneBeats: noopList as ElectronAPI['narrative']['sceneBeats'],
    characterArcs: noopList as ElectronAPI['narrative']['characterArcs'],
    storyRoles: noopList as ElectronAPI['narrative']['storyRoles'],
    conflictPairs: noopList as ElectronAPI['narrative']['conflictPairs'],
    thematicThreads: noopList as ElectronAPI['narrative']['thematicThreads'],
    profile: noopList as ElectronAPI['narrative']['profile'],
  },
  continuity: {
    check: noop as unknown as ElectronAPI['continuity']['check'],
    suggestFixes: noop as unknown as ElectronAPI['continuity']['suggestFixes'],
  },
  context: {
    resolve: noop as unknown as ElectronAPI['context']['resolve'],
    clearCache: noop as unknown as ElectronAPI['context']['clearCache'],
  },
  prompt: {
    generate: noop as unknown as ElectronAPI['prompt']['generate'],
    single: noop as unknown as ElectronAPI['prompt']['single'],
  },
  export: {
    worldBible: noop as unknown as ElectronAPI['export']['worldBible'],
    profiles: noop as unknown as ElectronAPI['export']['profiles'],
    outline: noop as unknown as ElectronAPI['export']['outline'],
  },
  engine: {
    runPipeline: noop as unknown as ElectronAPI['engine']['runPipeline'],
    runGraph: noop as unknown as ElectronAPI['engine']['runGraph'],
    runNarrative: noop as unknown as ElectronAPI['engine']['runNarrative'],
    detectChanges: noop as unknown as ElectronAPI['engine']['detectChanges'],
    reactToChanges: noop as unknown as ElectronAPI['engine']['reactToChanges'],
  },
  account: {
    getPreferences: noop as unknown as ElectronAPI['account']['getPreferences'],
    setPreference: noop as unknown as ElectronAPI['account']['setPreference'],
  },
  files: {
    openFileDialog: noop as unknown as ElectronAPI['files']['openFileDialog'],
    openDirectoryDialog: noop as unknown as ElectronAPI['files']['openDirectoryDialog'],
  },
  on: () => () => {},
};

export const api: ElectronAPI = isElectron ? window.api : stub;
