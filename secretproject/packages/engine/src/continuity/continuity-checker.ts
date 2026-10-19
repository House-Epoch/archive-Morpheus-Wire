/**
 * Continuity Checker — CLR-001 step 8, CLR-008
 * Detects conflicts between pending changes and signaled (committed) points.
 * A conflict occurs when a dirty field contradicts a signaled point's content.
 */
import type Database from 'better-sqlite3';
import { getSignaledPoints, getPoint } from '../points/point-crud.js';
import type { PointRow } from '../points/point-crud.js';
import { getUnprocessedChanges } from '../context/db.js';

export interface ContinuityConflict {
  id: string;
  severity: 'high' | 'medium' | 'low';
  changeType: string;
  entityName: string | null;
  fieldName: string | null;
  oldValue: string | null;
  newValue: string | null;
  conflictingPointId: string;
  conflictingPointTitle: string;
  conflictingContent: string | null;
  reason: string;
}

export interface ContinuityResult {
  conflicts: ContinuityConflict[];
  signaledPointsChecked: number;
  changesChecked: number;
}

/**
 * Check unprocessed changes against all signaled points for conflicts.
 */
export function checkContinuity(db: Database.Database, projectId: string): ContinuityResult {
  const changes = getUnprocessedChanges(db) as Array<{
    id: number;
    change_type: string;
    entity_name: string | null;
    field_name: string | null;
    old_value: string | null;
    new_value: string | null;
    impact_category: number;
  }>;

  const signaledPoints = getSignaledPoints(db, projectId);
  const conflicts: ContinuityConflict[] = [];

  for (const change of changes) {
    if (!change.entity_name) continue;
    const entityLower = change.entity_name.toLowerCase();

    for (const point of signaledPoints) {
      // Check all content fields of signaled points for entity mentions
      const contentFields = [
        { name: 'dialogue', value: point.content_dialogue },
        { name: 'visual', value: point.content_visual },
        { name: 'action', value: point.content_action },
        { name: 'state', value: point.content_state },
      ];

      for (const field of contentFields) {
        if (!field.value) continue;
        const fieldLower = field.value.toLowerCase();

        // Entity is mentioned in this signaled point's content
        if (fieldLower.includes(entityLower)) {
          // Deletion is always a high-severity conflict
          if (change.change_type === 'delete') {
            conflicts.push({
              id: `${change.id}-${point.id}-${field.name}`,
              severity: 'high',
              changeType: change.change_type,
              entityName: change.entity_name,
              fieldName: change.field_name,
              oldValue: change.old_value,
              newValue: change.new_value,
              conflictingPointId: point.id,
              conflictingPointTitle: point.title,
              conflictingContent: field.value.slice(0, 200),
              reason: `Deleting "${change.entity_name}" conflicts with signaled point "${point.title}" which references this entity in ${field.name}.`,
            });
            continue;
          }

          // Name change is high severity
          if (change.field_name === 'name' && change.old_value && change.new_value) {
            conflicts.push({
              id: `${change.id}-${point.id}-${field.name}`,
              severity: 'high',
              changeType: change.change_type,
              entityName: change.entity_name,
              fieldName: change.field_name,
              oldValue: change.old_value,
              newValue: change.new_value,
              conflictingPointId: point.id,
              conflictingPointTitle: point.title,
              conflictingContent: field.value.slice(0, 200),
              reason: `Renaming "${change.old_value}" to "${change.new_value}" conflicts with signaled point "${point.title}" which uses the old name.`,
            });
            continue;
          }

          // Other field changes on referenced entity
          if (change.impact_category >= 2) {
            conflicts.push({
              id: `${change.id}-${point.id}-${field.name}`,
              severity: 'medium',
              changeType: change.change_type,
              entityName: change.entity_name,
              fieldName: change.field_name,
              oldValue: change.old_value,
              newValue: change.new_value,
              conflictingPointId: point.id,
              conflictingPointTitle: point.title,
              conflictingContent: field.value.slice(0, 200),
              reason: `Modifying "${change.entity_name}.${change.field_name}" may affect signaled point "${point.title}" which references this entity.`,
            });
          }
        }
      }
    }
  }

  return {
    conflicts,
    signaledPointsChecked: signaledPoints.length,
    changesChecked: changes.length,
  };
}
