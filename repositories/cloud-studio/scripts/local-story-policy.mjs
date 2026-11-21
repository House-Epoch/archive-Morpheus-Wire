import {pathToFileURL} from 'node:url';
import {createStoryV2Store} from '@storyatom/story-atom/v2-store';
import {prepareLocalStoryFence} from '@morpheus/media/v2';
import {setLocalStoryPolicy as changePolicy} from '@morpheus/runtime/local-story-policy';

export function setLocalStoryPolicy(databaseUrl, scope) {
  return changePolicy(databaseUrl, scope, {
    async verifyOwner(sql, {projectId, ownerAuthId}) {
      const port=createStoryV2Store({sql}).createStoryReadPort();
      const access=await port.resolveProjectAccess({projectId, verifiedAuthId:ownerAuthId});
      return access?.accessRole==='owner' && access.projectId===projectId && access.ownerAuthId===ownerAuthId;
    },
    prepareFence: prepareLocalStoryFence,
  });
}

if (process.argv[1] && import.meta.url===pathToFileURL(process.argv[1]).href) {
  const [action, projectId, ownerAuthId]=process.argv.slice(2);
  if (!['enable','stop'].includes(action) || !projectId || !ownerAuthId) {
    throw new Error('Usage: node scripts/local-story-policy.mjs enable|stop PROJECT OWNER');
  }
  console.log(JSON.stringify(await setLocalStoryPolicy(process.env.MORPHEUS_LOCAL_PG_URL,
    {projectId, ownerAuthId, enabled:action==='enable'})));
}
