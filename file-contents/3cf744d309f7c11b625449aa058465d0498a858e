import test from 'node:test';
import assert from 'node:assert/strict';
import {createStudioOperations} from './studio-operations.mjs';
const schema={type:'object',properties:{node:{type:'string'}},required:['node'],additionalProperties:false};
const catalog={contract:'studio.external-agent/v1',source_commit:'same',tools:[{type:'function',function:{name:'fill_fields',description:'Fields',parameters:schema}}],api_operations:[{operation:'GET /studio-api/projects',read_only:true},{operation:'PATCH /studio-api/projects/:id',read_only:false}]};
const who={scopes:['projects:read','projects:write','media:read','media:write']};
test('preserves original Studio schemas and bearer, gates read/write and fails closed',async()=>{
  let call;
  const adapter=createStudioOperations({instructionsUrl:'https://studio.test/studio-api/agent-instructions',serviceToken:'s'.repeat(40),fetchImpl:async(u,o)=>{call={url:String(u),...o};return {ok:true,json:async()=>String(u).endsWith('/catalog')?catalog:{executed:true}};}});
  const tools=await adapter.toolCatalog();assert.deepEqual(tools.find(t=>t.name==='studio_fill_fields').inputSchema.properties.arguments,schema);
  assert.equal((await adapter.invoke(who,'studio_fill_fields',{project_id:'p',arguments:{node:'n'}},'real-token')).executed,true);
  assert.equal(call.headers.authorization,'Bearer real-token');assert.equal(call.url,'https://studio.test/studio-api/external/tool');assert.equal(JSON.parse(call.body).name,'fill_fields');
  await assert.rejects(()=>adapter.invoke(who,'studio_read_api',{operation:'PATCH /studio-api/projects/:id'},'real-token'),/INVALID_STUDIO_OPERATION/);
  await assert.rejects(()=>adapter.invoke({scopes:['projects:read','media:read']},'studio_fill_fields',{arguments:{}},'real-token'),/FORBIDDEN_SCOPE/);
  await assert.rejects(()=>adapter.invoke(who,'studio_fill_fields',{arguments:{}},null),/STUDIO_BEARER_REQUIRED/);
  const invalid=createStudioOperations({instructionsUrl:'https://studio.test',serviceToken:'s'.repeat(40),fetchImpl:async()=>({ok:true,json:async()=>({contract:'old'})})});await assert.rejects(()=>invalid.catalog(),/INVALID_STUDIO_CATALOG/);
});
