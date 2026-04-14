import type { Project } from '../types';
import { configureBackendBase } from './api';
import type {
  DesktopBackendState,
  DesktopCreateProjectRequest,
  DesktopProjectSummary,
} from '../types/electron';

const bridgeBaseUrl = (() => {
  const explicit = import.meta.env.VITE_DESKTOP_BRIDGE_URL as string | undefined;
  if (explicit) {
    return explicit.replace(/\/+$/, '');
  }

  if (typeof window === 'undefined') {
    return 'http://127.0.0.1:8000';
  }

  const { origin, hostname, port, protocol } = window.location;
  if (port === '5173' || port === '4173') {
    return `${protocol}//${hostname}:8000`;
  }
  return origin.replace(/\/+$/, '');
})();

async function bridgeFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(`${bridgeBaseUrl}${path}`, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...(options.headers || {}),
    },
  });

  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const payload = await response.json();
      detail = payload?.detail || payload?.message || detail;
    } catch {
      try {
        detail = (await response.text()) || detail;
      } catch {
        // Ignore secondary parsing failures.
      }
    }
    throw new Error(detail);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return response.json() as Promise<T>;
}

function toProject(summary: DesktopProjectSummary): Project {
  return {
    id: summary.id,
    name: summary.name,
    description: summary.description,
    status: (summary.status as Project['status']) || 'draft',
    createdAt: new Date(summary.createdAt),
    updatedAt: new Date(summary.updatedAt),
    creativityLevel: summary.creativityLevel,
    generationMode: summary.generationMode,
    progress: summary.progress,
    coverImageUrl: summary.coverImageUrl ?? null,
    coverSummary: summary.coverSummary ?? null,
  };
}

export const desktopService = {
  isElectronHost(): boolean {
    return typeof navigator !== 'undefined' && /Electron/i.test(navigator.userAgent || '');
  },

  isAvailable(): boolean {
    return typeof window !== 'undefined';
  },

  async listProjects(): Promise<Project[]> {
    const projects = window.screenwire
      ? await window.screenwire.listProjects()
      : await bridgeFetch<DesktopProjectSummary[]>('/bridge/projects');
    return projects.map(toProject);
  },

  async createProject(payload: DesktopCreateProjectRequest): Promise<Project | null> {
    const project = window.screenwire
      ? await window.screenwire.createProject(payload)
      : await bridgeFetch<DesktopProjectSummary>('/bridge/projects', {
          method: 'POST',
          body: JSON.stringify(payload),
        });
    return project ? toProject(project) : null;
  },

  async selectProject(projectId: string): Promise<{ projectId: string; apiBaseUrl: string } | null> {
    const result = window.screenwire
      ? await window.screenwire.selectProject(projectId)
      : await bridgeFetch<{ projectId: string; projectDir: string; apiBaseUrl: string }>(
          `/bridge/projects/${encodeURIComponent(projectId)}/select`,
          { method: 'POST' },
        );
    if (!result) {
      return null;
    }
    configureBackendBase(result.apiBaseUrl);
    return { projectId: result.projectId, apiBaseUrl: result.apiBaseUrl };
  },

  async getBackendState(): Promise<DesktopBackendState | null> {
    const state = window.screenwire
      ? await window.screenwire.getBackendState()
      : await bridgeFetch<DesktopBackendState>('/bridge/backend-state');
    if (state?.running && state.apiBaseUrl) {
      configureBackendBase(state.apiBaseUrl);
    }
    return state;
  },

  async returnToProjects(): Promise<DesktopBackendState | null> {
    const state = window.screenwire
      ? await window.screenwire.returnToProjects()
      : await bridgeFetch<DesktopBackendState>('/bridge/return-to-projects', { method: 'POST' });
    return state;
  },

  async openProjectFolder(projectId: string): Promise<void> {
    if (!window.screenwire) {
      return;
    }
    await window.screenwire.openProjectFolder(projectId);
  },
};
