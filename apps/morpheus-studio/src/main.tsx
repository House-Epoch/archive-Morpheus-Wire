import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { ErrorBoundary, reportClientError } from './components/ErrorBoundary'
import { Toaster } from './components/ui/sonner'
import { PackageSmokeStudio } from './components/PackageSmokeStudio'

// Global handlers for the two classes of error that previously
// disappeared into the browser console with no user feedback and no
// server-side trace:
//
//   1. window.onerror — uncaught synchronous throws + script load
//      failures
//   2. unhandledrejection — fire-and-forget Promise rejections
//      (`void fetch(...).catch(...)` patterns that forget the catch)
//
// Both forward to the durable `/api/client-errors` sink the React
// ErrorBoundary uses, so every uncaught client error is queryable. The handlers are
// installed before React mounts so we catch errors during the initial
// render phase too.
if (typeof window !== 'undefined') {
  window.addEventListener('error', (event) => {
    const error = event.error instanceof Error ? event.error : null;
    void reportClientError({
      kind: 'window_error',
      message: error?.message ?? event.message ?? 'Unknown window error',
      stack: error?.stack ?? null,
      source: event.filename ?? null,
      lineno: event.lineno ?? null,
      colno: event.colno ?? null,
    });
  });
  window.addEventListener('unhandledrejection', (event) => {
    const reason = event.reason;
    const message =
      reason instanceof Error
        ? reason.message
        : typeof reason === 'string'
          ? reason
          : 'Unhandled promise rejection';
    const stack = reason instanceof Error ? reason.stack : null;
    void reportClientError({
      kind: 'unhandled_rejection',
      message,
      stack: stack ?? null,
    });
  });
}

const isLocalSurface = typeof window !== 'undefined' && /^(localhost|127\.0\.0\.1|\[::1\]|.+\.localhost)$/i.test(window.location.hostname);
const packageSmoke = isLocalSurface && new URL(window.location.href).searchParams.get('package-smoke') === '1';

// When running in a web browser without Electron, route local operations
// directly to the local dev server so the entire app operates locally with zero cloud.
if (typeof window !== 'undefined' && !(window as any).electronAPI) {
  const invokeLocal = async (channel: string, args: any = {}) => {
    try {
      const res = await fetch('/local-dev-ipc', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ channel, args }),
      });
      const payload = await res.json();
      if (!res.ok) throw new Error(payload.error || `Local operation failed (HTTP ${res.status}).`);
      return payload;
    } catch (err) {
      console.error(`Local IPC call failed [${channel}]:`, err);
      throw err;
    }
  };

  (window as any).electronAPI = {
    isElectron: false,
    selectDirectory: async () => {
      const p = window.prompt(
        'Enter path to local project folder to open (e.g. projects/local_gemini_test):',
        'projects/local_gemini_test'
      );
      return p ? p.trim() : null;
    },
    openInExplorer: (path: string) => invokeLocal('shell:openInExplorer', { path }),
    readProject: (dir: string) => invokeLocal('project:read', { projectDir: dir }),
    getWorkspaceSnapshot: (dir: string) => invokeLocal('project:workspace', { projectDir: dir }),
    initProject: (options: any) => invokeLocal('project:init', options),
    runPipelineStage: (dir: string, stage: string, runId: string, testModelOverride: any, mediaAuthorized = false) =>
      invokeLocal('pipeline:runStage', { projectDir: dir, stage, runId, testModelOverride, mediaAuthorized }),
    getGlobalModelConfig: () => invokeLocal('outline:getGlobalModelConfig'),
    getOutlineRunState: (dir: string) => invokeLocal('outline:getRunState', { projectDir: dir }),
    getLocalRunState: (dir: string) => invokeLocal('pipeline:getRunState', { projectDir: dir }),
    setGlobalModelConfig: (selection: any) => invokeLocal('outline:setGlobalModelConfig', selection),
    onGlobalModelConfigChanged: () => () => {},
    cancelOutlineRun: (runId: string) => invokeLocal('outline:cancel', { runId }),
    getCredentials: () => invokeLocal('credentials:load'),
    saveCredentials: (creds: any) => invokeLocal('credentials:save', creds),
    listLocalProjects: () => invokeLocal('project:listLocal'),
    getAdaptersStatus: (live = false) => invokeLocal('adapters:getStatus', { live }),
    setPreferredLLM: (engine: string) => invokeLocal('adapters:setLLM', { engine }),
    testLLM: (engine: string) => invokeLocal('adapters:testLLM', { engine }),
    configHiggsfieldMCP: (options: any) => invokeLocal('adapters:configMCP', options),
    testHiggsfieldMCP: () => invokeLocal('adapters:testMCP'),
    getHiggsfieldCLIStatus: (live = false) => invokeLocal('adapters:higgsfieldStatus', { live }),
    getHiggsfieldAccount: () => invokeLocal('adapters:higgsfieldAccount'),
    getHiggsfieldCost: (route = 'initial_image') => invokeLocal('adapters:higgsfieldCost', { route }),
    getHiggsfieldRoutes: () => invokeLocal('adapters:higgsfieldRoutes'),
    authorizeHiggsfieldCLI: () => invokeLocal('adapters:higgsfieldLogin'),
    cancelHiggsfieldCLILogin: (sessionId: string) => invokeLocal('adapters:higgsfieldCancel', { sessionId }),
    onPipelineProgress: () => () => {},
    getSettings: () => invokeLocal('settings:get'),
    saveSettings: (settings: any) => invokeLocal('settings:save', settings),
    openSettingsFile: () => invokeLocal('settings:openFile'),
    relaunchServers: () => invokeLocal('servers:relaunch'),
    restartApp: () => invokeLocal('app:restart'),
    getServerStatus: () => invokeLocal('servers:getStatus'),
  };
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ErrorBoundary>
      {packageSmoke ? <PackageSmokeStudio /> : <App />}
      {/* Toaster is mounted at the root so toast.error/.success calls
          from any component bubble up regardless of whether the
          component is inside an auth gate, modal, or workspace. */}
      <Toaster position="top-right" richColors closeButton />
    </ErrorBoundary>
  </StrictMode>,
)
