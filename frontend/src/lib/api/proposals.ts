import { apiClient } from './client'
import { ProposalSet, ProposalSelection, SynthesisResult } from '@/types/proposal'

export async function generateProposals(
  entityId: string,
  userGuidance?: string
): Promise<ProposalSet> {
  return apiClient<ProposalSet>('/proposals/generate', {
    method: 'POST',
    body: {
      entity_id: entityId,
      user_guidance: userGuidance
    }
  })
}

export async function getProposals(entityId: string): Promise<ProposalSet | null> {
  try {
    return await apiClient<ProposalSet>(`/proposals/${entityId}`)
  } catch {
    return null
  }
}

export async function selectAndSynthesize(
  entityId: string,
  selection: ProposalSelection
): Promise<SynthesisResult> {
  return apiClient<SynthesisResult>('/synthesis/lock-in', {
    method: 'POST',
    body: {
      entity_id: entityId,
      selection: selection.selected_id ? { proposal_id: selection.selected_id } : {},
      selection_type: selection.selection_type,
      merged_from: selection.merged_from,
      custom_input: selection.custom_input
    }
  })
}

export async function getFoundationContext(entityId: string): Promise<{
  entity_name: string
  category: string
  foundation_fields: string[]
  existing_context: Record<string, unknown>
}> {
  return apiClient(`/proposals/context/${entityId}`)
}

