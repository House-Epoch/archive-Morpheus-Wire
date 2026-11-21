import { apiClient } from './client'
import { ExtractedEntity } from '@/types/entity'

export interface ExtractionRequest {
  project_id: string
  input_text: string
  input_type: 'synopsis' | 'script'
}

export interface ExtractionResult {
  project_id: string
  entities: ExtractedEntity[]
  world_config: Record<string, unknown>
  richness_score: number
}

export async function extractEntities(
  projectId: string,
  inputText: string,
  inputType: 'synopsis' | 'script'
): Promise<ExtractionResult> {
  return apiClient<ExtractionResult>('/extraction/extract', {
    method: 'POST',
    body: {
      project_id: projectId,
      input_text: inputText,
      input_type: inputType
    }
  })
}

export async function getPendingExtractions(projectId: string): Promise<ExtractedEntity[]> {
  return apiClient<ExtractedEntity[]>(`/extraction/pending/${projectId}`)
}

export async function acceptExtraction(extractionId: string, projectId: string): Promise<void> {
  return apiClient<void>(`/extraction/accept/${extractionId}?project_id=${projectId}`, { method: 'POST' })
}

export async function rejectExtraction(extractionId: string, projectId: string): Promise<void> {
  return apiClient<void>(`/extraction/reject/${extractionId}?project_id=${projectId}`, { method: 'POST' })
}

export async function acceptAllExtractions(projectId: string): Promise<void> {
  return apiClient<void>(`/extraction/accept-all/${projectId}?project_id=${projectId}`, { method: 'POST' })
}

