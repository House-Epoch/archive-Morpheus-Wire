/**
 * What the Studio host does when a project joins (PLAN-022, runtime migrations 0011-0015): enroll the project's Media route
 * with the owner's provider grants, which also creates the Media writer fence, and create the Spatial writer fence (SpatialLang
 * observes a fence and never enrolls one itself). Every row is keyed by (owner, project). Policy snapshots, and so whether
 * live provider effects may run at all, stay with the rollout owner: joining never opens live dispatch by itself.
 *
 * join is idempotent: enrollment and the fence insert are upserts, and a project already joined in this process is skipped.
 */
export function createProjectJoin({
  policy, runtimeSql, mediaSql, spatialSql,
  mediaBoundaryId = 'media.primary', mediaImplementation = 'candidate', spatialImplementation = 'candidate',
  providerGrantsFor = async () => [],
}) {
  const joined = new Map();
  const enabled = { media: Boolean(policy?.enrollOwnerRoute && runtimeSql && mediaSql), spatial: Boolean(spatialSql) };

  async function joinOnce({ projectId, ownerAuthId, providerGrants }) {
    const result = { projectId, media: null, spatial: null };
    if (enabled.media) {
      const enrolled = await policy.enrollOwnerRoute(runtimeSql, {
        projectId, ownerAuthId, domain: 'media', boundaryId: mediaBoundaryId, implementation: mediaImplementation,
        epoch: 1, providerGrants, domainSql: mediaSql,
      });
      result.media = { boundaryId: mediaBoundaryId, providerGrants, epoch: enrolled.fence.epoch, routeRevision: enrolled.routeRevision };
    }
    if (enabled.spatial) {
      await spatialSql.begin(async (tx) => {
        await tx.unsafe('SET LOCAL ROLE role_spatial_app'); // the Spatial owner role, under the owner's own RLS session
        await tx`SELECT set_config('request.jwt.claims', ${JSON.stringify({ sub: ownerAuthId, role: 'authenticated' })}, true)`;
        await tx`INSERT INTO spatial_private.domain_write_fences
            (project_id, owner_auth_id, boundary_id, active_implementation, store_generation, epoch, lifecycle_state)
          VALUES (${projectId}, ${ownerAuthId}::uuid, 'spatial', ${spatialImplementation}, 1, 1, 'active')
          ON CONFLICT DO NOTHING`;
      });
      result.spatial = { boundaryId: 'spatial' };
    }
    return result;
  }

  return {
    enabled,
    async join({ projectId, ownerAuthId, userId = null }) {
      if (!projectId || !ownerAuthId) throw Object.assign(new Error('project_join_requires_owner_and_project'), { status: 400 });
      // The owner's grants are part of the key: connecting or removing Higgsfield re-enrolls the route with the new grants.
      const providerGrants = enabled.media ? [...await providerGrantsFor({ ownerAuthId, userId })].sort() : [];
      const key = [ownerAuthId, projectId, ...providerGrants].join('\u0000');
      if (!joined.has(key)) {
        const pending = joinOnce({ projectId, ownerAuthId, providerGrants });
        joined.set(key, pending);
        pending.catch(() => joined.delete(key)); // a failed join is retried on the next write
      }
      return joined.get(key);
    },
  };
}
