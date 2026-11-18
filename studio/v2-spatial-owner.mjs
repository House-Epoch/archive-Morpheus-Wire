/** Host composition only. Spatial SQL is supplied explicitly, never borrowed from Studio/Media. */
export function createSpatialOwnerHost({ spatialNode, sql, resolveProjectAccess, verifiedPrincipal, callerImpl = 'candidate' }) {
  if (!sql) return { spatialOwner: null, spatialContext: async () => { throw Object.assign(new Error('spatial_database_unavailable'), { status: 503 }); } };
  if (!spatialNode?.createSpatialOwnerPort || !resolveProjectAccess || !verifiedPrincipal) {
    throw new Error('Installed spatial owner port and verified Story access are required');
  }
  const spatialOwner = spatialNode.createSpatialOwnerPort({ sql, callerImpl });
  return {
    spatialOwner,
    async spatialContext(projectId, userId, { access = 'read' } = {}) {
      const ownerAuthId = await verifiedPrincipal(userId);
      if (!ownerAuthId) throw Object.assign(new Error('spatial_verified_owner_required'), { status: 401 });
      const granted = await resolveProjectAccess({ projectId, verifiedAuthId: ownerAuthId });
      if (granted?.projectId !== projectId || granted?.accessRole !== 'owner') {
        throw Object.assign(new Error('spatial_project_not_found'), { status: 404 });
      }
      const ctx = { projectId, ownerAuthId, principalId: ownerAuthId };
      return access === 'read' ? ctx : spatialOwner.getWriteContext(ctx);
    },
  };
}
