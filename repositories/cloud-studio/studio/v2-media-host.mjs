import path from 'node:path';

const unavailable = (code, status = 503) => Object.assign(new Error(code), { code, status });

/** Host wiring only. Media owns SQL/bytes; Story owns project access. */
export function createMediaHost({ mediaApi, runtimeApi, runtimeSql, sql, env, dataDir, resolveProjectAccess, withCredential }) {
  if (!sql) return { mediaAssets: null, mediaContext: async () => { throw unavailable('media_database_unavailable'); } };
  if (!mediaApi?.createMediaStore || !mediaApi?.createAssetRegistrationPort || !resolveProjectAccess) {
    throw unavailable('media_owner_ports_unavailable');
  }
  const callerImpl = env.MORPHEUS_MEDIA_IMPLEMENTATION ?? 'candidate';
  if (!['candidate', 'v2_primary'].includes(callerImpl)) throw unavailable('invalid_media_implementation');
  const hosted = env.NODE_ENV === 'production' || Boolean(env.RAILWAY_ENVIRONMENT_ID || env.RAILWAY_PROJECT_ID);
  if (hosted && (env.MORPHEUS_ASSET_BACKEND !== 'local-parity-storage' || !env.MORPHEUS_MEDIA_STORAGE_KEY || !env.SUPABASE_URL)) {
    throw unavailable('hosted_media_durable_storage_required');
  }
  const store = mediaApi.createMediaStore({ sql, callerImpl });
  const assets = mediaApi.createAssetStore(env.MORPHEUS_ASSET_BACKEND === 'local-parity-storage' ? {
    backend: 'local-parity-storage', supabaseUrl: env.SUPABASE_URL, serviceKey: env.MORPHEUS_MEDIA_STORAGE_KEY,
  } : { backend: 'local-parity-fs', rootDir: env.MORPHEUS_MEDIA_ASSET_DIR ?? path.join(dataDir, 'media-owned-assets') });
  const runProviderEffect = runtimeSql && runtimeApi?.createProjectProviderGateway
    ? runtimeApi.createProjectProviderGateway({ sql: runtimeSql, domainSql: sql, readGrant: entry => store.getWriteContext({ ownerAuthId: entry.ownerAuthId, projectId: entry.projectId }) })
    : null;
  const mediaAssets = mediaApi.createAssetRegistrationPort({ mediaStore: store, assetStore: assets });
  if (!mediaApi.createMediaExecutionPort) throw unavailable('media_execution_owner_unavailable');
  const mediaExecution = mediaApi.createMediaExecutionPort({ store, assets: mediaAssets,
    providerFor: (ctx, { jobId }) => mediaApi.createHiggsfieldProviderPort({
      resolveCredential: ({ provider }, fn) => {
        if (!withCredential) throw unavailable('media_credential_port_unavailable');
        return withCredential(ctx.ownerAuthId, provider, fn);
      },
      runProviderEffect: runProviderEffect ? entry => runProviderEffect({ ...entry, projectId: ctx.projectId, jobId }) : null,
      ...(env.HIGGSFIELD_CONNECTOR_MCP_URL ? { connectorMcpUrl: env.HIGGSFIELD_CONNECTOR_MCP_URL } : {}),
    }),
  });
  return {
    mediaExecution,
    runProviderEffect,
    mediaAssets,
    async mediaContext(projectId, verifiedAuthId, { access = 'write' } = {}) {
      const granted = await resolveProjectAccess({ projectId, verifiedAuthId });
      if (granted?.accessRole !== 'owner' || granted.projectId !== projectId) throw unavailable('media_project_not_found', 404);
      const ctx = { ownerAuthId: verifiedAuthId, principalId: verifiedAuthId, projectId };
      return access === 'read' ? ctx : store.getWriteContext(ctx);
    },
  };
}
