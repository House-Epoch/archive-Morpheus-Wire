import { apiClient } from './client'
import { FieldValue } from '@/types/entity'

export async function updateField(
  entityId: string,
  tabNumber: number,
  fieldPath: string,
  value: string
): Promise<FieldValue> {
  return apiClient<FieldValue>(`/fields/${entityId}/${tabNumber}/${fieldPath}`, {
    method: 'PUT',
    body: { field_value: value }
  })
}

export async function getTabFields(
  entityId: string,
  tabNumber: number
): Promise<Record<string, FieldValue>> {
  return apiClient<Record<string, FieldValue>>(`/fields/${entityId}/${tabNumber}`)
}

