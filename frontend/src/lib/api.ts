/**
 * API client for Image Continuity Blender backend
 */

const API_BASE = '/api';

async function fetchAPI<T>(
  endpoint: string,
  options: RequestInit = {}
): Promise<T> {
  const response = await fetch(`${API_BASE}${endpoint}`, {
    ...options,
    headers: {
      ...options.headers,
    },
  });

  if (!response.ok) {
    const error = await response.json().catch(() => ({ detail: 'Unknown error' }));
    throw new Error(error.detail || `API error: ${response.status}`);
  }

  return response.json();
}

// Productions
export const productionsAPI = {
  list: () => fetchAPI<any[]>('/productions/'),

  get: (id: string) => fetchAPI<any>(`/productions/${id}`),

  create: async (name: string, description?: string, script?: File, _folderPath?: string, scriptContent?: string) => {
    const formData = new FormData();
    formData.append('name', name);
    if (description) formData.append('description', description);
    if (script) formData.append('script', script);
    if (scriptContent) formData.append('script_content', scriptContent);

    return fetchAPI<any>('/productions/', {
      method: 'POST',
      body: formData,
    });
  },

  parseScript: (id: string) => fetchAPI<any>(`/productions/${id}/parse-script`),

  scanFolder: (id: string) => fetchAPI<any>(`/productions/${id}/scan`, { method: 'POST' }),
};

// Frames
export const framesAPI = {
  list: (projectId?: string, sceneNumber?: number) => {
    const params = new URLSearchParams();
    if (projectId) params.append('project_id', projectId);
    if (sceneNumber) params.append('scene_number', sceneNumber.toString());
    return fetchAPI<any[]>(`/frames/?${params}`);
  },

  get: (id: string) => fetchAPI<any>(`/frames/${id}`),

  upload: async (projectId: string, file: File) => {
    const formData = new FormData();
    formData.append('project_id', projectId);
    formData.append('file', file);

    return fetchAPI<any>('/frames/', {
      method: 'POST',
      body: formData,
    });
  },

  uploadBatch: async (projectId: string, files: File[]) => {
    const formData = new FormData();
    formData.append('project_id', projectId);
    files.forEach(file => formData.append('files', file));

    return fetchAPI<any[]>('/frames/batch', {
      method: 'POST',
      body: formData,
    });
  },

  getImageUrl: (id: string) => `${API_BASE}/frames/${id}/image`,
};

// References
export const referencesAPI = {
  list: (projectId: string, entityType?: string) => {
    const params = new URLSearchParams();
    params.append('project_id', projectId);
    if (entityType) params.append('entity_type', entityType);
    return fetchAPI<any[]>(`/references/?${params}`);
  },

  get: (id: string) => fetchAPI<any>(`/references/${id}`),

  getByEntity: (entityId: string, projectId: string) =>
    fetchAPI<any>(`/references/entity/${entityId}?project_id=${projectId}`),

  upload: async (projectId: string, file: File, extractAttributes = true) => {
    const formData = new FormData();
    formData.append('project_id', projectId);
    formData.append('file', file);
    formData.append('extract_attributes', extractAttributes.toString());
    
    return fetchAPI<any>('/references/', {
      method: 'POST',
      body: formData,
    });
  },
  
  getImageUrl: (id: string) => `${API_BASE}/references/${id}/image`,
};

// Analysis
export const analysisAPI = {
  start: (productionId: string, frameIds?: string[]) =>
    fetchAPI<any>('/analysis/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ production_id: productionId, frame_ids: frameIds }),
    }),
  
  getProgress: (productionId: string) =>
    fetchAPI<any>(`/analysis/progress/${productionId}`),
  
  listResults: (productionId?: string) => {
    const params = productionId ? `?production_id=${productionId}` : '';
    return fetchAPI<any[]>(`/analysis/results${params}`);
  },
  
  getFrameAnalysis: (frameId: string) =>
    fetchAPI<any>(`/analysis/frame/${frameId}`),
};

// Execution
export const executionAPI = {
  generatePrompts: (productionId: string) =>
    fetchAPI<any>(`/execution/generate-prompts/${productionId}`, { method: 'POST' }),
  
  listPrompts: (productionId?: string) => {
    const params = productionId ? `?production_id=${productionId}` : '';
    return fetchAPI<any[]>(`/execution/prompts${params}`);
  },
  
  executePrompt: (promptId: string) =>
    fetchAPI<any>(`/execution/execute/${promptId}`, { method: 'POST' }),
  
  executeBatch: (productionId: string) =>
    fetchAPI<any>(`/execution/execute-batch/${productionId}`, { method: 'POST' }),
  
  getQueueStatus: () => fetchAPI<any>('/execution/queue'),
  
  listResults: () => fetchAPI<any[]>('/execution/results'),
};

