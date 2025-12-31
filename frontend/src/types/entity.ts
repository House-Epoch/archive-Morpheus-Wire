export interface Entity {
  id: string
  project_id: string
  tag: string
  category_prefix: string
  name: string
  parent_tag?: string
  foundation_complete: boolean
  foundation_data: Record<string, unknown>
  profile_data: Record<string, unknown>
  completion_percent: number
  status: 'pending' | 'foundation' | 'building' | 'complete' | 'needs_review'
  tab_completion: Record<string, { complete: boolean; percent: number }>
  extraction_confidence?: 'explicit' | 'implied' | 'manual'
  extraction_source?: string
  proposal_status?: 'generating' | 'ready' | 'failed' | null
  created_at: string
  updated_at: string
  fields?: Record<number, Record<string, FieldValue>>
}

export interface EntitySummary {
  id: string
  tag: string
  category_prefix: string
  name: string
  role?: string
  completion_percent: number
  status: string
  foundation_complete: boolean
  proposal_status?: 'generating' | 'ready' | 'failed' | null
}

export interface EntityCreate {
  tag: string
  category_prefix: string
  name: string
  extraction_confidence?: 'manual'
}

export interface FieldValue {
  field_value: string
  field_value_json?: unknown
  source: 'empty' | 'extracted' | 'ai_generated' | 'user_edited' | 'inherited'
  confidence: number
  stale: boolean
  inherited_from?: string
}

export interface ExtractedEntity {
  id: string
  suggested_tag: string
  category_prefix: string
  suggested_name: string
  confidence_tier: 'explicit' | 'implied'
  confidence_score?: number
  source_quote?: string
  status: 'pending' | 'accepted' | 'rejected' | 'merged'
  // Verbose description fields
  description?: string
  inferred_details?: Record<string, unknown>
  relationships?: string[]
  narrative_role?: string
  visual_details?: string
  emotional_tone?: string
}

