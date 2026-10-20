import {test} from 'node:test';
import assert from 'node:assert/strict';
import {hash,repository} from '../src/core/db.js';

test('create_project and workspace snapshot use canonical owner-scoped RPCs',async()=>{
 const calls=[];
 const db={
  rpc:async(name,args)=>{calls.push({name,args});return {data:name==='mwcp_create_project'?{id:'project_julie_abc123def456'}:{project:{id:'project_julie_abc123def456'},media:[]},error:null};},
  storage:{from:()=>({createSignedUrls:async()=>({data:[]})})},
 };
 const repo=repository(db), token='opaque-token',resource='https://plugin.test/mcp';
 const payload={idempotency_key:'create-julie-0001',manifest:{name:'Julie'},onboarding:{projectScope:'film'}};
 assert.equal((await repo.gateway(token,'create_project',payload,resource)).id,'project_julie_abc123def456');
 assert.deepEqual(calls[0],{name:'mwcp_create_project',args:{p_hash:hash(token),p_payload:payload,p_resource:resource}});
 const result=await repo.gateway(token,'workspace_snapshot',{project_id:'project_julie_abc123def456'},resource);
 assert.equal(result.project.id,'project_julie_abc123def456');
 assert.deepEqual(calls[1],{name:'mwcp_workspace_snapshot',args:{p_hash:hash(token),p_project:'project_julie_abc123def456',p_resource:resource}});
});

import {schemas} from '../src/core/tools/schemas.js';

test('open_workspace accepts canonical Story Atom project ids',()=>{
 assert.equal(schemas.open_workspace.parse({project_id:'project_there_s_something_about_julie_b379a4eea7a4'}).project_id,'project_there_s_something_about_julie_b379a4eea7a4');
 assert.throws(()=>schemas.open_workspace.parse({project_id:'not-a-project'}));
});
