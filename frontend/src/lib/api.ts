import { createClient } from "./supabase";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api";

// ═══════════════════════════════════════════════════════════════════
// DEBUG LOGGING - Set to true for debugging
// ═══════════════════════════════════════════════════════════════════
const DEBUG_API = false;

function debugLog(context: string, message: string, data?: unknown) {
  if (DEBUG_API) {
    const timestamp = new Date().toISOString().split('T')[1].slice(0, 12);
    console.log(`[${timestamp}][API:${context}] ${message}`, data !== undefined ? data : "");
  }
}

function debugError(context: string, message: string, error?: unknown) {
  const timestamp = new Date().toISOString().split('T')[1].slice(0, 12);
  console.error(`[${timestamp}][API:${context}] ✗ ${message}`, error !== undefined ? error : "");
}

// Log API configuration on load
debugLog("INIT", `API Base URL: ${API_BASE}`);
debugLog("INIT", `Supabase URL: ${process.env.NEXT_PUBLIC_SUPABASE_URL || "NOT SET"}`);

async function getAuthToken(): Promise<string> {
  debugLog("AUTH", "Getting auth token...");

  // Try to get token from Supabase session first
  try {
    const supabase = createClient();
    const { data: { session }, error } = await supabase.auth.getSession();

    if (error) {
      debugError("AUTH", "Supabase session error", error);
    }

    if (session?.access_token) {
      debugLog("AUTH", "Using Supabase access token", { userId: session.user?.id });
      return session.access_token;
    }
    // If we have a user but no access token, use the user ID
    if (session?.user?.id) {
      debugLog("AUTH", "Using Supabase user ID as token", { userId: session.user.id });
      return session.user.id;
    }

    debugLog("AUTH", "No Supabase session found");
  } catch (error) {
    debugError("AUTH", "Failed to get Supabase session", error);
  }

  // Fallback to localStorage for development
  const localToken = localStorage.getItem("auth_token") || "";
  debugLog("AUTH", `Using localStorage token: ${localToken ? "found" : "empty"}`);
  return localToken;
}

async function fetchAPI<T>(
  endpoint: string,
  options: RequestInit = {}
): Promise<T> {
  const fullUrl = `${API_BASE}${endpoint}`;
  const method = options.method || "GET";

  debugLog("REQUEST", `─────────────────────────────────────`);
  debugLog("REQUEST", `→ ${method} ${fullUrl}`);

  const token = await getAuthToken();
  debugLog("REQUEST", `  Token: ${token ? token.substring(0, 20) + "..." : "NONE"}`);

  try {
    const response = await fetch(fullUrl, {
      ...options,
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
        ...options.headers,
      },
    });

    debugLog("RESPONSE", `← ${method} ${endpoint} → Status: ${response.status}`);
    debugLog("RESPONSE", `  OK: ${response.ok}, Type: ${response.type}`);

    if (!response.ok) {
      const errorText = await response.text();
      debugError("RESPONSE", `Request failed`, {
        status: response.status,
        statusText: response.statusText,
        error: errorText
      });
      throw new Error(`API Error: ${response.status} - ${errorText}`);
    }

    const data = await response.json();
    debugLog("DATA", `${endpoint} returned ${Array.isArray(data) ? data.length + " items" : "object"}`);
    return data;
  } catch (error) {
    if (error instanceof TypeError && error.message === "Failed to fetch") {
      debugError("NETWORK", `Network error - Backend may not be running at ${API_BASE}`);
      debugError("NETWORK", `Check: 1) Backend running on port 8000? 2) CORS configured?`);
    }
    throw error;
  }
}

// Stories API
export const storiesAPI = {
  list: () => fetchAPI<unknown[]>("/stories"),
  get: (id: string) => fetchAPI<unknown>(`/stories/${id}`),
  create: (data: unknown) =>
    fetchAPI<unknown>("/stories", {
      method: "POST",
      body: JSON.stringify(data),
    }),
  update: (id: string, data: unknown) =>
    fetchAPI<unknown>(`/stories/${id}`, {
      method: "PUT",
      body: JSON.stringify(data),
    }),
  delete: (id: string) =>
    fetchAPI<unknown>(`/stories/${id}`, { method: "DELETE" }),
  generateOutline: (id: string) =>
    fetchAPI<unknown>(`/stories/${id}/generate-outline`, { method: "POST" }),
};

// Acts API
export const actsAPI = {
  listByStory: (storyId: string) => fetchAPI<unknown[]>(`/acts/by-story/${storyId}`),
  get: (id: string) => fetchAPI<unknown>(`/acts/${id}`),
  create: (data: unknown) =>
    fetchAPI<unknown>("/acts", {
      method: "POST",
      body: JSON.stringify(data),
    }),
  update: (id: string, data: unknown) =>
    fetchAPI<unknown>(`/acts/${id}`, {
      method: "PUT",
      body: JSON.stringify(data),
    }),
  approve: (id: string) =>
    fetchAPI<unknown>(`/acts/${id}/approve`, { method: "POST" }),
  reject: (id: string) =>
    fetchAPI<unknown>(`/acts/${id}/reject`, { method: "POST" }),
  spin: (id: string) =>
    fetchAPI<unknown>(`/acts/${id}/spin`, { method: "POST" }),
  getVersions: (id: string) => fetchAPI<unknown>(`/acts/${id}/versions`),
  delete: (id: string) =>
    fetchAPI<unknown>(`/acts/${id}`, { method: "DELETE" }),
};

// Pitches API
export const pitchesAPI = {
  list: () => fetchAPI<unknown[]>("/pitches"),
  get: (id: string) => fetchAPI<unknown>(`/pitches/${id}`),
  create: (data: unknown) =>
    fetchAPI<unknown>("/pitches", {
      method: "POST",
      body: JSON.stringify(data),
    }),
  delete: (id: string) =>
    fetchAPI<unknown>(`/pitches/${id}`, { method: "DELETE" }),
};

// Scenes API
export const scenesAPI = {
  listByAct: (actId: string) => fetchAPI<unknown[]>(`/scenes/by-act/${actId}`),
  get: (id: string) => fetchAPI<unknown>(`/scenes/${id}`),
  create: (data: unknown) =>
    fetchAPI<unknown>("/scenes", {
      method: "POST",
      body: JSON.stringify(data),
    }),
  update: (id: string, data: unknown) =>
    fetchAPI<unknown>(`/scenes/${id}`, {
      method: "PUT",
      body: JSON.stringify(data),
    }),
  write: (id: string) =>
    fetchAPI<unknown>(`/scenes/${id}/write`, { method: "POST" }),
  accept: (id: string) =>
    fetchAPI<unknown>(`/scenes/${id}/accept`, { method: "POST" }),
};

// Entity Profiles API
export const entityProfilesAPI = {
  listByStory: (storyId: string) =>
    fetchAPI<unknown[]>(`/entity-profiles/by-story/${storyId}`),
  get: (id: string) => fetchAPI<unknown>(`/entity-profiles/${id}`),
  create: (data: unknown) =>
    fetchAPI<unknown>("/entity-profiles", {
      method: "POST",
      body: JSON.stringify(data),
    }),
  update: (id: string, data: unknown) =>
    fetchAPI<unknown>(`/entity-profiles/${id}`, {
      method: "PUT",
      body: JSON.stringify(data),
    }),
  delete: (id: string) =>
    fetchAPI<unknown>(`/entity-profiles/${id}`, { method: "DELETE" }),
  getNarrativeLine: (id: string) =>
    fetchAPI<unknown>(`/entity-profiles/${id}/narrative-line`),
  getProjectedArc: (id: string) =>
    fetchAPI<unknown>(`/entity-profiles/${id}/projected-arc`),
};

// Relationship Lines API
export const relationshipLinesAPI = {
  listByStory: (storyId: string) =>
    fetchAPI<unknown[]>(`/relationship-lines/by-story/${storyId}`),
  get: (id: string) => fetchAPI<unknown>(`/relationship-lines/${id}`),
  create: (data: unknown) =>
    fetchAPI<unknown>("/relationship-lines", {
      method: "POST",
      body: JSON.stringify(data),
    }),
  update: (id: string, data: unknown) =>
    fetchAPI<unknown>(`/relationship-lines/${id}`, {
      method: "PUT",
      body: JSON.stringify(data),
    }),
  delete: (id: string) =>
    fetchAPI<unknown>(`/relationship-lines/${id}`, { method: "DELETE" }),
  getPoints: (id: string) =>
    fetchAPI<unknown>(`/relationship-lines/${id}/points`),
};

// Outline Cards API
export const outlineCardsAPI = {
  listByStory: (storyId: string) =>
    fetchAPI<unknown[]>(`/outline-cards/by-story/${storyId}`),
  get: (id: string) => fetchAPI<unknown>(`/outline-cards/${id}`),
  create: (data: unknown) =>
    fetchAPI<unknown>("/outline-cards", {
      method: "POST",
      body: JSON.stringify(data),
    }),
  update: (id: string, data: unknown) =>
    fetchAPI<unknown>(`/outline-cards/${id}`, {
      method: "PUT",
      body: JSON.stringify(data),
    }),
  inferChanges: (id: string, modification: unknown) =>
    fetchAPI<unknown>(`/outline-cards/${id}/infer-changes`, {
      method: "POST",
      body: JSON.stringify(modification),
    }),
};

// Verbose Events API
export const verboseEventsAPI = {
  listByStory: (storyId: string) =>
    fetchAPI<unknown[]>(`/verbose-events/by-story/${storyId}`),
  listByScene: (sceneId: string) =>
    fetchAPI<unknown[]>(`/verbose-events/by-scene/${sceneId}`),
  get: (id: string) => fetchAPI<unknown>(`/verbose-events/${id}`),
  create: (data: unknown) =>
    fetchAPI<unknown>("/verbose-events", {
      method: "POST",
      body: JSON.stringify(data),
    }),
  update: (id: string, data: unknown) =>
    fetchAPI<unknown>(`/verbose-events/${id}`, {
      method: "PUT",
      body: JSON.stringify(data),
    }),
  delete: (id: string) =>
    fetchAPI<unknown>(`/verbose-events/${id}`, { method: "DELETE" }),
  generate: (storyId: string, sceneId?: string) =>
    fetchAPI<unknown>(`/verbose-events/generate`, {
      method: "POST",
      body: JSON.stringify({ story_id: storyId, scene_id: sceneId }),
    }),
  lock: (id: string) =>
    fetchAPI<unknown>(`/verbose-events/${id}/lock`, { method: "POST" }),
  unlock: (id: string) =>
    fetchAPI<unknown>(`/verbose-events/${id}/unlock`, { method: "POST" }),
};

// Conflicts API
export const conflictsAPI = {
  getByStory: (storyId: string) =>
    fetchAPI<unknown>(`/conflicts/story/${storyId}`),
  resolve: (storyId: string, conflictId: string) =>
    fetchAPI<unknown>(`/conflicts/story/${storyId}/conflict/${conflictId}/resolve`, {
      method: "POST",
    }),
  dismiss: (storyId: string, conflictId: string) =>
    fetchAPI<unknown>(`/conflicts/story/${storyId}/conflict/${conflictId}/dismiss`, {
      method: "POST",
    }),
};

// Tasks API
export const tasksAPI = {
  getByStory: (storyId: string, status?: string) =>
    fetchAPI<unknown>(`/tasks/story/${storyId}${status ? `?status=${status}` : ""}`),
  create: (storyId: string, data: unknown) =>
    fetchAPI<unknown>(`/tasks/story/${storyId}`, {
      method: "POST",
      body: JSON.stringify(data),
    }),
  run: (storyId: string, taskId: string) =>
    fetchAPI<unknown>(`/tasks/story/${storyId}/task/${taskId}/run`, {
      method: "POST",
    }),
  runAll: (storyId: string) =>
    fetchAPI<unknown>(`/tasks/story/${storyId}/run-all`, { method: "POST" }),
  dismiss: (storyId: string, taskId: string) =>
    fetchAPI<unknown>(`/tasks/story/${storyId}/task/${taskId}/dismiss`, {
      method: "POST",
    }),
};

// Chronograph API
export const chronographAPI = {
  getData: (storyId: string) =>
    fetchAPI<unknown>(`/chronograph/story/${storyId}/data`),
  getEntityFocus: (storyId: string, entityId: string) =>
    fetchAPI<unknown>(`/chronograph/story/${storyId}/entity/${entityId}`),
  previewModification: (storyId: string, data: unknown) =>
    fetchAPI<unknown>(`/chronograph/story/${storyId}/preview-modification`, {
      method: "POST",
      body: JSON.stringify(data),
    }),
  export: (storyId: string, format = "json") =>
    fetchAPI<unknown>(`/chronograph/story/${storyId}/export?format=${format}`, {
      method: "POST",
    }),
};

// Emotional Library API
export const emotionalLibraryAPI = {
  getAll: () => fetchAPI<unknown[]>("/emotional-library"),
  get: (pointId: string) => fetchAPI<unknown>(`/emotional-library/${pointId}`),
  search: (query: string) =>
    fetchAPI<unknown[]>(`/emotional-library/search/?q=${query}`),
  suggestTransition: (fromId: string) =>
    fetchAPI<unknown[]>(`/emotional-library/suggest-transition/?from_id=${fromId}`),
};

// Project Bible API - Load world_config from gaia_bible_projects
export interface ProjectBibleSummary {
  id: string;
  name: string;
  description: string | null;
  status: string | null;
  entity_count: number | null;
  has_world_config: boolean;
  created_at: string | null;
}

export interface ProjectBibleWorldConfig {
  id: string;
  name: string;
  description: string | null;
  world_config: Record<string, unknown>;
  entity_count: number | null;
}

export const projectBibleAPI = {
  list: () => fetchAPI<ProjectBibleSummary[]>("/project-bible"),
  getWorldConfig: (projectId: string) =>
    fetchAPI<ProjectBibleWorldConfig>(`/project-bible/${projectId}/world-config`),
};

// ═══════════════════════════════════════════════════════════════════
// MORPHEUS SCRIPTS PROJECTS API (Standalone Table)
// ═══════════════════════════════════════════════════════════════════

export interface MorpheusProject {
  id: string;
  user_id: string;
  name: string;
  description: string | null;
  status: "draft" | "active" | "completed" | "archived";
  world_config: Record<string, unknown>;
  settings: Record<string, unknown>;
  metadata: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface MorpheusProjectCreate {
  name: string;
  description?: string;
  world_config?: Record<string, unknown>;
  settings?: Record<string, unknown>;
}

export interface MorpheusProjectUpdate {
  name?: string;
  description?: string;
  status?: string;
  world_config?: Record<string, unknown>;
  settings?: Record<string, unknown>;
  metadata?: Record<string, unknown>;
}

export const morpheusProjectsAPI = {
  list: () => {
    debugLog("PROJECTS", "Listing all projects");
    return fetchAPI<MorpheusProject[]>("/projects");
  },
  get: (id: string) => {
    debugLog("PROJECTS", `Getting project ${id}`);
    return fetchAPI<MorpheusProject>(`/projects/${id}`);
  },
  create: (data: MorpheusProjectCreate) => {
    debugLog("PROJECTS", "Creating project", data);
    return fetchAPI<MorpheusProject>("/projects", {
      method: "POST",
      body: JSON.stringify(data),
    });
  },
  update: (id: string, data: MorpheusProjectUpdate) => {
    debugLog("PROJECTS", `Updating project ${id}`, data);
    return fetchAPI<MorpheusProject>(`/projects/${id}`, {
      method: "PUT",
      body: JSON.stringify(data),
    });
  },
  delete: (id: string) => {
    debugLog("PROJECTS", `Deleting project ${id}`);
    return fetchAPI<{ message: string; id: string }>(`/projects/${id}`, {
      method: "DELETE",
    });
  },
  healthCheck: () => {
    debugLog("PROJECTS", "Running health check");
    return fetchAPI<{
      supabase_connected: boolean;
      table_accessible: boolean;
      table_name: string;
      sample_count?: number;
      error?: string;
    }>("/projects/health/check");
  },
};

// ═══════════════════════════════════════════════════════════════════
// BATCH OPERATIONS API
// ═══════════════════════════════════════════════════════════════════

export interface BatchOperationResult {
  total: number;
  successful: number;
  failed: number;
  results: Array<Record<string, unknown>>;
  elapsed_ms: number;
}

export interface BatchSceneWriteRequest {
  scene_ids: string[];
  parallel?: boolean;
  max_concurrent?: number;
}

export interface BatchEventGenerateRequest {
  scene_ids?: string[];
  regenerate_existing?: boolean;
}

export const batchAPI = {
  writeScenes: (storyId: string, data: BatchSceneWriteRequest) =>
    fetchAPI<BatchOperationResult>(`/batch/story/${storyId}/write-scenes`, {
      method: "POST",
      body: JSON.stringify(data),
    }),
  generateEvents: (storyId: string, data: BatchEventGenerateRequest = {}) =>
    fetchAPI<BatchOperationResult>(`/batch/story/${storyId}/generate-events`, {
      method: "POST",
      body: JSON.stringify(data),
    }),
  updateEntities: (storyId: string, entityIds: string[], updates: Record<string, unknown>) =>
    fetchAPI<BatchOperationResult>(`/batch/story/${storyId}/update-entities`, {
      method: "POST",
      body: JSON.stringify({ entity_ids: entityIds, updates }),
    }),
  getStatus: (storyId: string) =>
    fetchAPI<{
      story_id: string;
      story_status: string;
      acts_count: number;
      scenes_by_status: Record<string, number>;
      total_scenes: number;
      completion_percent: number;
      total_word_count: number;
      pending_tasks: number;
      entities_count: number;
      events_count: number;
    }>(`/batch/story/${storyId}/status`),
};

// ═══════════════════════════════════════════════════════════════════
// WEBHOOKS API
// ═══════════════════════════════════════════════════════════════════

export interface Webhook {
  id: string;
  url: string;
  events: string[];
  description: string | null;
  active: boolean;
  created_at: string;
  last_triggered: string | null;
  success_count: number;
  failure_count: number;
}

export interface WebhookCreate {
  url: string;
  events: string[];
  secret?: string;
  description?: string;
  active?: boolean;
}

export interface WebhookUpdate {
  url?: string;
  events?: string[];
  secret?: string;
  description?: string;
  active?: boolean;
}

export const webhooksAPI = {
  list: () => fetchAPI<Webhook[]>("/webhooks"),
  create: (data: WebhookCreate) =>
    fetchAPI<Webhook>("/webhooks", {
      method: "POST",
      body: JSON.stringify(data),
    }),
  update: (id: string, data: WebhookUpdate) =>
    fetchAPI<Webhook>(`/webhooks/${id}`, {
      method: "PUT",
      body: JSON.stringify(data),
    }),
  delete: (id: string) =>
    fetchAPI<{ message: string; id: string }>(`/webhooks/${id}`, {
      method: "DELETE",
    }),
  getEventTypes: () =>
    fetchAPI<{
      event_types: string[];
      categories: Record<string, string[]>;
    }>("/webhooks/events"),
  test: (id: string) =>
    fetchAPI<{ message: string; webhook_id: string; event_id: string }>(`/webhooks/${id}/test`, {
      method: "POST",
    }),
};

