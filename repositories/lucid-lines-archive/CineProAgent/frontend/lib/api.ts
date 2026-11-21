/**
 * CineProAgent API Client
 */

const API_BASE = '/api/cinepro';

export interface GenerateRequest {
  content: string | object;
  input_type: 'text' | 'json';
  generators: ('image' | 'video' | 'dialogue' | 'sound')[];
}

export interface StageRequest {
  content: string;
}

export interface EstimateRequest {
  content: string | object;
  generators: ('image' | 'video' | 'dialogue' | 'sound')[];
}

export interface CostBreakdown {
  total: { tokens: number; cost: number };
  breakdown: Record<string, { tokens: number; cost: number }>;
}

export interface GenerateResponse {
  session_id: string;
  status: string;
  staged: any;
  outputs: Record<string, any>;
  costs: CostBreakdown;
}

export interface StageResponse {
  session_id: string;
  staged: any;
  estimate: Record<string, number>;
  costs: CostBreakdown;
}

export interface SessionResponse {
  session_id: string;
  status: string;
  staged: any;
  outputs: Record<string, any>;
  costs: {
    total_input_tokens: number;
    total_output_tokens: number;
    total_cost: number;
  };
  created_at: string;
  completed_at: string | null;
  error: string | null;
}

export interface HistorySession {
  id: string;
  created_at: string;
  input_type: string;
  input_preview: string;
  generators_run: string[];
  status: string;
  total_cost: number;
}

export interface HistoryResponse {
  sessions: HistorySession[];
  pagination: {
    limit: number;
    offset: number;
  };
}

class CineProAPI {
  private async request<T>(
    path: string,
    options: RequestInit = {}
  ): Promise<T> {
    const response = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers: {
        'Content-Type': 'application/json',
        ...options.headers,
      },
    });

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: response.statusText }));
      throw new Error(error.detail || 'API request failed');
    }

    return response.json();
  }

  async generate(request: GenerateRequest): Promise<GenerateResponse> {
    return this.request('/generate', {
      method: 'POST',
      body: JSON.stringify(request),
    });
  }

  async stage(request: StageRequest): Promise<StageResponse> {
    return this.request('/stage', {
      method: 'POST',
      body: JSON.stringify(request),
    });
  }

  async estimate(request: EstimateRequest): Promise<{ estimated_costs: Record<string, number> }> {
    return this.request('/estimate', {
      method: 'POST',
      body: JSON.stringify(request),
    });
  }

  async getSession(sessionId: string): Promise<SessionResponse> {
    return this.request(`/session/${sessionId}`);
  }

  async getCosts(period: 'day' | 'week' | 'month' | 'all' = 'month'): Promise<any> {
    return this.request(`/costs?period=${period}`);
  }

  async getHistory(limit = 20, offset = 0): Promise<HistoryResponse> {
    return this.request(`/history?limit=${limit}&offset=${offset}`);
  }
}

export const api = new CineProAPI();

