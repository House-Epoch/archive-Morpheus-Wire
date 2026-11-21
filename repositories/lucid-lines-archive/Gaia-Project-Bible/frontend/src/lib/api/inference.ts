import { apiClient, streamingClient } from './client'

export interface InferenceResult {
  entity_id: string
  inference_type: 'field' | 'section' | 'all'
  inferred_fields: Record<string, unknown>
  rolling_context_updated: boolean
  created_at: string
}

export async function inferField(
  entityId: string,
  tabNumber: number,
  fieldPath: string
): Promise<InferenceResult> {
  return apiClient<InferenceResult>(`/inference/infer-field/${entityId}?tab_number=${tabNumber}&field_path=${fieldPath}`, {
    method: 'POST'
  })
}

export async function inferSection(
  entityId: string,
  tabNumber: number
): Promise<InferenceResult> {
  return apiClient<InferenceResult>(`/inference/infer-section/${entityId}?tab_number=${tabNumber}`, {
    method: 'POST'
  })
}

export async function inferAll(entityId: string): Promise<InferenceResult> {
  return apiClient<InferenceResult>(`/inference/infer-all/${entityId}`, {
    method: 'POST'
  })
}

export async function* inferSectionStreaming(
  entityId: string,
  tabNumber: number
): AsyncGenerator<unknown> {
  yield* streamingClient(`/inference/infer-section/${entityId}/stream?tab_number=${tabNumber}`, {
    method: 'POST'
  })
}

export async function* inferAllStreaming(entityId: string): AsyncGenerator<unknown> {
  yield* streamingClient(`/inference/infer-all/${entityId}/stream`, {
    method: 'POST'
  })
}

