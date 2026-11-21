export interface CascadeNotification {
  id: string
  project_id: string
  trigger_entity_id: string
  trigger_entity_tag: string
  trigger_field_path: string
  trigger_old_value?: string
  trigger_new_value?: string
  affected_entity_id: string
  affected_entity_tag: string
  affected_field_path: string
  affected_current_value?: string
  suggested_action: string
  status: 'pending' | 'applied' | 'dismissed'
  weight: number
  created_at: string
}

export interface CascadeSummary {
  total_pending: number
  by_entity: Record<string, number>
  high_priority: number
}

export interface CascadeAction {
  notification_id: string
  action: 'apply' | 'dismiss'
}

export interface CascadeBulkAction {
  notification_ids: string[]
  action: 'apply' | 'dismiss'
}

