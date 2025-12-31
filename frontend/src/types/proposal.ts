export interface Proposal {
  id: string  // A, B, or C
  fields: Record<string, string>
  reasoning: string
  style_notes?: string
}

export interface ProposalSet {
  id: string
  entity_id: string
  proposals: Proposal[]
  user_guidance?: string
  generation_context?: Record<string, unknown>
  created_at: string
}

export interface ProposalSelection {
  proposal_set_id: string
  selected_id?: string  // A, B, or C
  selection_type: 'select' | 'merge' | 'custom'
  merged_from?: MergeSelection[]
  custom_input?: string
}

export interface MergeSelection {
  proposal_id: string
  field_path: string
}

export interface SynthesisResult {
  id: string
  entity_id: string
  synthesized_data: Record<string, unknown>
  consistency_notes: string[]
  warnings: string[]
  created_at: string
}

