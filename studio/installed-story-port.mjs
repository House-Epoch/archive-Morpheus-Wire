// Composition for the authenticated Runtime and Studio surfaces.
export function createInstalledStoryPort({adapters, store, storage, sql, mediaSql, withCredential}) {
  if (!store || !storage || !sql) return null;
  const {storyComp, runtimeDispatcher:runtime, runtimePolicy:policy} = adapters;
  const invokeModel=policy.createStoryModelGateway({
    sql, domainSql: mediaSql, readGrant: entry => adapters.mediaV2.readStoryDispatchFence(mediaSql, entry),
    invokeWithPermit:(entry,permitId) => withCredential(entry.ownerAuthId,'anthropic_api_key',({secret}) =>
      storyComp.createAnthropicStoryInvoker({
        getApiKey:async () => secret,
        authorizeRequest:async () => ({allowed:true, receiptId:permitId}),
      })(entry)),
  });
  const application=storyComp.createStoryComprehensionApplication({
    store,invokeModel,
    readSource:async ({projectId,ownerAuthId,assetId}) => {
      if (!assetId?.startsWith(ownerAuthId+'/'+projectId+'/')) throw new Error('Source revision is outside this project');
      const obj=await storage.getObject({bucket:'morpheus-sources',objectPath:assetId});
      if (!obj?.bytes) throw new Error('Source bytes are unavailable');
      return obj.bytes.toString('utf8');
    },
  });
  return runtime.createStoryOwnerPort({
    store,application,resolvePolicyFlags:async scope => (await policy.fetchLatestPolicySnapshot(sql,scope))?.flags ?? {},
  });
}
