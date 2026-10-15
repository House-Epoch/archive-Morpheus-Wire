import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {cloudRunTool,cloudSchemas,stages,workflowContract} from '../src/cloud-workflows.js';
import {connectorCatalog} from '../src/cloud-catalog.js';
import {runTool,nonce,challenge,hash} from '../src/repository.js';
import {stack,makeRepo,resource} from './stack.js';
const projectInput={idempotency_key:'project-cloud-0001',name:'Cloud workflow test'};
test('cloud catalog is honest about install capability and disabled providers',()=>{
 const catalog=connectorCatalog({ENABLE_PROVIDER_OAUTH:'true'},'https://cloud.test');
 assert.equal(catalog.mcpUrl,'https://cloud.test/mcp');
 assert.deepEqual(catalog.providers.map(p=>p.configured),[false,false]);
 assert.equal(catalog.hosts.find(h=>h.id==='claude').setupUrl,'https://claude.ai/customize/connectors?modal=add-custom-connector');
 assert.ok(catalog.hosts.every(h=>h.installUrl===null&&h.mode==='manual'));
 assert.throws(()=>connectorCatalog({CHATGPT_INSTALL_URL:'https://chatgpt.com.attacker.test/install'},'https://cloud.test'));
 assert.throws(()=>cloudSchemas.create_workflow_plan.parse({...projectInput,owner_user_id:'forged'}));
});
test('each stage exposes complete hash-matching current doctrine, with bounded file pagination',async()=>{
 const repo={owner:async(token,scope,audience)=>{assert.equal(token,'test');assert.equal(scope,'projects:read');assert.equal(audience,resource);}};
 assert.equal(workflowContract().source_commit,'49b5ca9d144d03674e7d73a6c379886c85d8e656');
 for(const stage of stages){let offset=0;const seen=new Set();do{
  const {data}=await cloudRunTool(repo,'test','get_stage_doctrine',{stage:stage.id,offset,limit:10},resource);
  assert.ok(data.total_files>0,stage.id);
  for(const file of data.files){assert.ok(!seen.has(file.path));seen.add(file.path);assert.equal(createHash('sha256').update(file.text).digest('hex'),file.text_sha256,file.path);}
  offset=data.next_offset;if(offset===null)assert.equal(seen.size,data.total_files);
 }while(offset!==null);}
 assert.equal(workflowContract().provider_dispatch,false);assert.equal(workflowContract().native_engine_execution,false);
});
test('workflow plans are durable canonical documents with owner, revision and idempotency enforcement',async()=>{
 const s=await stack();try{
  const {data:project}=await runTool(s.repo,s.token,'create_project',projectInput,resource);
  const input={project_id:project.id,expected_project_revision:1,idempotency_key:'workflow-plan-0001',goal:'A thirty-second courtyard scene'};
  const {data:receipt}=await cloudRunTool(s.repo,s.token,'create_workflow_plan',input,resource);
  assert.equal(receipt.plan.execution,'not_dispatched');assert.equal(receipt.project_revision,2);
  assert.deepEqual((await cloudRunTool(s.repo,s.token,'create_workflow_plan',input,resource)).data,receipt);
  await assert.rejects(cloudRunTool(s.repo,s.token,'create_workflow_plan',{...input,goal:'Different'},resource),/idempotency_conflict/);
  await assert.rejects(cloudRunTool(s.repo,s.token,'create_workflow_plan',{...input,idempotency_key:'workflow-plan-0002'},resource),/project_revision_conflict/);
  const {data:read}=await cloudRunTool(makeRepo(s.db),s.token,'read_workflow_plan',{project_id:project.id},resource);
  assert.equal(JSON.parse(read.content).goal,input.goal);
  const other=nonce();await s.db.query("update public.mwcp_tokens set hash=$1 where hash='token1'",[hash(other)]);
  await assert.rejects(cloudRunTool(s.repo,other,'read_workflow_plan',{project_id:project.id},resource),/not_found/);
  await assert.rejects(cloudRunTool(s.repo,s.token,'read_workflow_plan',{project_id:project.id},'https://wrong.test/mcp'),/unauthorized/);
 }finally{await s.close();}
});
test('generic MCP hosts receive expiring URLs only for finalized owned media',async()=>{
 const s=await stack();try{
  const {data:project}=await runTool(s.repo,s.token,'create_project',projectInput,resource);
  const asset=await s.repo.gateway(s.token,'reserve_media_upload',{project_id:project.id,filename:'frame.png',mime_type:'image/png',size:10,idempotency_key:'asset-cloud-0001'},resource);
  const input={project_id:project.id,asset_id:asset.asset_id};
  await assert.rejects(cloudRunTool(s.repo,s.token,'get_media_delivery',input,resource));
  await s.db.query("insert into storage.objects(bucket_id,name,metadata) values('mwcp-media',$1,'{\"size\":10,\"mimetype\":\"image/png\"}')",[asset.object_path]);
  await s.repo.gateway(s.token,'finalize_media_upload',{...input,idempotency_key:'finalize-cloud-0001'},resource);
  s.repo.preview=async path=>{assert.equal(path,asset.object_path);return 'https://storage.test/private-expiring-link';};
  const {data}=await cloudRunTool(s.repo,s.token,'get_media_delivery',input,resource);
  assert.equal(data.url,'https://storage.test/private-expiring-link');assert.equal(data.expires_in,120);assert.equal(data.mime_type,'image/png');
  assert.equal(data.object_path,undefined);
 }finally{await s.close();}
});
test('public catalog, health alias and Claude DCR target the cloud consent route',async()=>{
 const s=await stack();try{
  assert.equal((await fetch(s.url+'/healthz')).status,200);
  const catalogResponse=await fetch(s.url+'/connection-catalog');assert.equal(catalogResponse.headers.get('access-control-allow-origin'),'*');
  assert.equal((await catalogResponse.json()).mcpUrl,resource);
  const registration=await fetch(s.url+'/oauth/register',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({client_name:'Claude',redirect_uris:['https://claude.ai/api/mcp/auth_callback']})});
  assert.equal(registration.status,201);const {client_id}=await registration.json();const verifier=nonce();
  const query=new URLSearchParams({client_id,redirect_uri:'https://claude.ai/api/mcp/auth_callback',resource,response_type:'code',scope:'projects:read',state:nonce(),code_challenge:challenge(verifier),code_challenge_method:'S256'});
  const authorize=await fetch(s.url+'/oauth/authorize?'+query,{redirect:'manual'});
  assert.equal(authorize.status,302);assert.ok(new URL(authorize.headers.get('location')).hash.startsWith('#/connectors?request='));
  const forbidden=await fetch(s.url+'/mcp',{method:'POST',headers:{'Content-Type':'application/json',Accept:'application/json, text/event-stream'},body:JSON.stringify({jsonrpc:'2.0',id:1,method:'tools/call',params:{name:'get_workflow_contract',arguments:{}}})});
  assert.equal(forbidden.status,401);
 }finally{await s.close();}
});
