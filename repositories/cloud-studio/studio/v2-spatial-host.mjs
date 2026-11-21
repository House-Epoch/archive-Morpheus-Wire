import { createSpatialRuntimePort } from './spatial-evidence.mjs';

/** Studio composition only. Runtime authenticates; Media resolves project access/fence. */
export function createSpatialHostPort({ store, mediaContext }) {
  const port = createSpatialRuntimePort(store);
  return Object.fromEntries(Object.entries(port).map(([operation, handler]) => [operation, async (invocation) => {
    const verifiedAuthId = invocation.context?.ownerAuthId;
    if (!verifiedAuthId || typeof mediaContext !== 'function') {
      throw Object.assign(new Error('spatial_verified_owner_required'), { status: 401, code: 'spatial_verified_owner_required' });
    }
    const ownerContext = await mediaContext(invocation.projectId, verifiedAuthId,
      { access: operation === 'renderCapture' ? 'write' : 'read' });
    if (ownerContext?.projectId !== invocation.projectId || ownerContext?.ownerAuthId !== verifiedAuthId) {
      throw Object.assign(new Error('spatial_owner_scope_mismatch'), { status: 403, code: 'spatial_owner_scope_mismatch' });
    }
    return handler({ ...invocation, ownerContext });
  }]));
}
