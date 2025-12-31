import { apiClient } from './client'

export type ExportFormat = 'json' | 'markdown' | 'pdf' | 'csv'
export type ExportSubset = 'all' | 'category' | 'selected'

export interface ExportRequest {
  project_id: string
  format: ExportFormat
  subset: ExportSubset
  category_prefix?: string
  entity_ids?: string[]
}

export interface ExportPreview {
  entity_count: number
  incomplete_count: number
  preview_content: string
  estimated_size: string
}

export async function previewExport(request: ExportRequest): Promise<ExportPreview> {
  return apiClient<ExportPreview>('/export/preview', {
    method: 'POST',
    body: request
  })
}

export async function downloadExport(request: ExportRequest): Promise<Blob> {
  const { supabase } = await import('@/lib/supabase/client')
  const { data: { session } } = await supabase.auth.getSession()
  
  const response = await fetch(`${process.env.NEXT_PUBLIC_API_URL}/api/v1/export/download`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${session?.access_token}`
    },
    body: JSON.stringify(request)
  })
  
  if (!response.ok) {
    throw new Error('Export failed')
  }
  
  return response.blob()
}

export async function getShowcase(projectId: string): Promise<{
  top_characters: Array<{ id: string; name: string; completion: number }>
  top_locations: Array<{ id: string; name: string; completion: number }>
}> {
  return apiClient(`/export/showcase/${projectId}`)
}

