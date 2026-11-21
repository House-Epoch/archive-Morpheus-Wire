import {withMediaRoleTx} from './media-store.mjs';

/** Project-specific operator admission. A Story-only rehearsal must have an isolated fence. */
export async function prepareLocalStoryFence(sql, {projectId, ownerAuthId, enabled}) {
  return withMediaRoleTx(sql, {ownerAuthId}, async tx => {
    const scope = await tx`SELECT boundary_id FROM media_private.domain_write_fences
      WHERE project_id=${projectId} AND owner_auth_id=${ownerAuthId}::uuid
      AND boundary_id <> 'story.comprehension' AND active_implementation='candidate' AND lifecycle_state='active' LIMIT 1`;
    if (scope.length) throw new Error('Use an isolated Story project or the deployment operator for this cohort');
    if (enabled) {
      await tx`INSERT INTO media_private.domain_write_fences
        (project_id,owner_auth_id,boundary_id,active_implementation,epoch,lifecycle_state)
        VALUES(${projectId},${ownerAuthId}::uuid,'story.comprehension','candidate',1,'active') ON CONFLICT DO NOTHING`;
      const [fence]=await tx`SELECT active_implementation, lifecycle_state FROM media_private.domain_write_fences
        WHERE project_id=${projectId} AND owner_auth_id=${ownerAuthId}::uuid AND boundary_id='story.comprehension'`;
      if (fence?.active_implementation!=='candidate' || fence.lifecycle_state!=='active') {
        throw new Error('An existing fence holds Story dispatch for this project');
      }
    }
  });
}

export function readStoryDispatchFence(sql, {ownerAuthId,projectId}) {
  if (!sql) return null;
  return withMediaRoleTx(sql, {ownerAuthId}, async tx => {
    const [row] = await tx`SELECT epoch, store_generation, active_implementation FROM media_private.domain_write_fences
      WHERE project_id=${projectId} AND owner_auth_id=${ownerAuthId}::uuid AND boundary_id='story.comprehension'
        AND lifecycle_state='active'`;
    return row ?? null;
  });
}
