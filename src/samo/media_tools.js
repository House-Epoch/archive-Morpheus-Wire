import { canonicalId } from './media_storage.js';

const descriptor = Object.freeze({
 name: 'read_wave',
 title: 'read_media_progress',
 description: 'Read the approved manifest and background media progress for a Story Atom workspace.',
 inputSchema: {type:'object',additionalProperties:false,required:['project_id','workspace_id','run_id'],properties:{
  project_id:{type:'string',pattern:'^project_[a-z0-9]+(?:_[a-z0-9]+)*$'},
  workspace_id:{type:'string',pattern:'^workspace_[a-z0-9]+(?:_[a-z0-9]+)*$'},
  run_id:{type:'string',pattern:'^run_[a-z0-9]+(?:_[a-z0-9]+)*$'}
 }},
 annotations:{readOnlyHint:true,destructiveHint:false,idempotentHint:true,openWorldHint:false},
 requiredScopes:['media:read']
});
export function createMediaToolService({storage}) {
 if (typeof storage?.readRun !== 'function') throw new Error('MEDIA_STORAGE_REQUIRED');
 return Object.freeze({
  tools:[descriptor],
  async call(name,args,identity) {
   if (name!=='read_wave') throw Object.assign(new Error('UNKNOWN_MEDIA_TOOL'),{status:404});
   if (!args || Object.keys(args).some(key=>!['project_id','workspace_id','run_id'].includes(key))) throw new Error('INVALID_MEDIA_TOOL_ARGUMENTS');
   const result=await storage.readRun({
    owner_user_id:canonicalId(identity?.owner_user_id,'user'),
    project_id:canonicalId(args.project_id,'project'),
    workspace_id:canonicalId(args.workspace_id,'workspace'),
    run_id:canonicalId(args.run_id,'run')
   });
   // Provider receipts and temporary output URLs stay on the server.
   const {manifest,...run}=result;
   const data={...run,jobs:run.jobs.map(job=>({job_id:job.job_id,item_key:job.item_key,node:job.node,slot:job.slot,state:job.state,request_order:job.request_order,error_code:job.error_code}))};
   return {content:[{type:'text',text:JSON.stringify(data)}],structuredContent:data};
  }
 });
}
