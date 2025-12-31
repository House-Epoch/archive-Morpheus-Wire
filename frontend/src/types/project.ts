export interface WorldConfig {
  era?: string
  tech_level?: string
  visual_style?: string
  tone?: string
  setting?: string
  themes?: string[]
  dominant_style?: string
  dominant_political?: string
  dominant_biomes?: string[]
  celestial_context?: string
}

export interface Project {
  id: string
  user_id: string
  name: string
  description?: string
  input_type?: 'synopsis' | 'script' | 'import' | 'file'
  original_input?: string
  richness_score: number
  world_config: WorldConfig
  status: 'input' | 'extracting' | 'discovery' | 'building' | 'complete'
  overall_completion: number
  entity_count: number
  created_at: string
  updated_at: string
}

export interface ProjectCreate {
  name: string
  description?: string
}

// Import EntitySummary from entity.ts to avoid duplication
import type { EntitySummary } from './entity'
import type { CascadeSummary } from './cascade'

export interface ProjectWithEntities extends Project {
  entities: EntitySummary[]
  cascade_summary?: CascadeSummary
}

