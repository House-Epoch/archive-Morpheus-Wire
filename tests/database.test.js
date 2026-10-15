import {test} from 'node:test';
import assert from 'node:assert/strict';
import {fixture,gateway,createPayload,users,oauth} from './helpers.js';
test('exact migration: direct RLS, invisible secrets, denied ownership reassignment and gateway isolation',async()=>{
 const db=await fixture();try{
 const project=await gateway(db,'create_project',createPayload());
 await db.exec("set role anon");await assert.rejects(db.query('select * from public.mwcp_projects'),/permission denied/);await db.exec('reset role');
 await db.exec("set role authenticated");await db.query("select set_config('request.jwt.claim.sub',$1,false)",[users[1]]);
 assert.equal((await db.query('select * from public.mwcp_projects')).rows.length,0);
 await assert.rejects(db.query('select * from public.mwcp_tokens'),/permission denied/);
 await assert.rejects(db.query('select * from public.mwcp_clients'),/permission denied/);
 await assert.rejects(db.query('update public.mwcp_projects set owner_user_id=$1 where id=$2',[users[1],project.id]),/permission denied/);
 await assert.rejects(db.query("select public.mwcp_gateway('token0','list_projects','{}','https://plugin.test/mcp')"),/permission denied/);
 await db.query("select set_config('request.jwt.claim.sub',$1,false)",[users[0]]);
 assert.equal((await db.query('select * from public.mwcp_projects')).rows.length,1);
 await db.exec('reset role;set role service_role');
 await assert.rejects(gateway(db,'open_project',{project_id:project.id},'token1'),/not_found/);
 await assert.rejects(gateway(db,'list_projects',{},'missing'),/unauthorized/);
 }finally{await db.close();}
});
test('atomic revisions, receipt payload binding, immutable history and rollback',async()=>{
 const db=await fixture();try{
 await db.exec('set role service_role');
 const p=createPayload(),pr=await gateway(db,'create_project',p);assert.deepEqual(await gateway(db,'create_project',p),pr);
 await assert.rejects(gateway(db,'create_project',{...p,manifest:{...p.manifest,name:'changed'}}),/idempotency_conflict/);
 const w={project_id:pr.id,path:'source_files/pitch.md',content:'hello',mime_type:'text/markdown',expected_project_revision:1,expected_document_revision:0,idempotency_key:'write-0001'};
 const receipt=await gateway(db,'write_document',w);assert.equal(receipt.document_revision,1);
 assert.deepEqual(await gateway(db,'write_document',w),receipt);
 await assert.rejects(gateway(db,'write_document',{...w,idempotency_key:'write-0002'}),/project_revision_conflict/);
 await assert.rejects(gateway(db,'write_document',{...w,expected_project_revision:2,idempotency_key:'write-0003'}),/document_revision_conflict/);
 for(const path of ['../evil','/etc/passwd','story/../../secret','story\\\\escape','story/.env','story/.git/config','source_files/'+ 'x'.repeat(241)]){
 await assert.rejects(gateway(db,'write_document',{...w,path,expected_project_revision:2,idempotency_key:'invalid-path-'+path.slice(0,20)}));}
 assert.equal((await gateway(db,'open_project',{project_id:pr.id})).revision,2);
 assert.equal((await gateway(db,'read_document',{project_id:pr.id,path:'project.json'})).revision,2);
 await assert.rejects(db.query('delete from public.mwcp_document_versions'),/immutable_history/);
 assert.equal((await db.query("select * from public.mwcp_receipts")).rows.length,2);
 }finally{await db.close();}
});
test('cid arrays and maps retain unknown data; graph failures rollback canonical and derived state',async()=>{
 const db=await fixture();try{
 const pr=await gateway(db,'create_project',createPayload());
 const graph={nodes:{cast_a:{node_type:'cast',fields:{nested:{keep:['yes']}}},loc_a:{cid:'loc_a',extra:42}},edges:{edge_a:{from_cid:'cast_a',to_cid:'loc_a',type:'located_at',unknown:[1,2]}},custom:{retain:true}};
 const p={project_id:pr.id,graph,expected_project_revision:1,expected_document_revision:0,idempotency_key:'graph-0001'};
 await gateway(db,'save_graph',p);assert.deepEqual(await gateway(db,'save_graph',p),{project_id:pr.id,project_revision:2,path:'graph/project_graph.json',document_revision:1});
 const result=await gateway(db,'read_graph',{project_id:pr.id,limit:64});
 assert.deepEqual(JSON.parse(result.content),graph);
 assert.equal((await gateway(db,'query_graph',{project_id:pr.id,prefix:'cast_'})).nodes.length,1);
 for(const bad of [{nodes:[{cid:'a'},{cid:'a'}],edges:[]},{nodes:[],edges:[{from_cid:'a',to_cid:'b'}]},{nodes:{a:{cid:'b'}},edges:[]},{nodes:null,edges:[]},{}]){
 await assert.rejects(gateway(db,'save_graph',{...p,graph:bad,expected_project_revision:2,expected_document_revision:1,idempotency_key:'badgraph-'+JSON.stringify(bad).slice(0,90)}));
 }
 assert.deepEqual(JSON.parse((await gateway(db,'read_graph',{project_id:pr.id})).content),graph);
 assert.equal((await gateway(db,'query_graph',{project_id:pr.id})).nodes.length,2);
 }finally{await db.close();}
});
test('media checks actual Storage existence, size/type; no cross-project selection',async()=>{
 const db=await fixture();try{
 const pr=await gateway(db,'create_project',createPayload()),other=await gateway(db,'create_project',createPayload('create-0002'));
 const asset=await gateway(db,'reserve_media_upload',{project_id:pr.id,filename:'image.png',mime_type:'image/png',size:10,idempotency_key:'reserve-0001'});
 const f={project_id:pr.id,asset_id:asset.asset_id,idempotency_key:'finalize-0001'};
 await assert.rejects(gateway(db,'finalize_media_upload',f),/storage_object_mismatch/);
 await db.query("insert into storage.objects(bucket_id,name,metadata) values('mwcp-media',$1,'{\"size\":9,\"mimetype\":\"image/png\"}')",[asset.object_path]);
 await assert.rejects(gateway(db,'finalize_media_upload',f),/storage_object_mismatch/);
 await db.query("update storage.objects set metadata='{\"size\":10,\"mimetype\":\"video/mp4\"}'");
 await assert.rejects(gateway(db,'finalize_media_upload',f),/storage_object_mismatch/);
 await db.query("update storage.objects set metadata='{\"size\":10,\"mimetype\":\"image/png\"}'");
 assert.equal((await gateway(db,'finalize_media_upload',f)).status,'ready');
 await assert.rejects(gateway(db,'select_media',{...f,project_id:other.id,idempotency_key:'select-0001'}),/not_found/);
 await gateway(db,'select_media',{...f,idempotency_key:'select-0002',session_id:'test',expected_selection_revision:0});
 assert.equal((await gateway(db,'list_media',{project_id:pr.id,session_id:'test'})).selection,asset.asset_id);
 }finally{await db.close();}
});
test('OAuth atomic code consumption, PKCE/client/resource/redirect binding, refresh reuse and revocation persist',async()=>{
 const db=await fixture();try{
 const redirect='https://chatgpt.com/connector_platform_oauth_redirect';
 await oauth(db,'authorize',{hash:'request',client_id:'client',redirect_uri:redirect,resource:'https://plugin.test/mcp',state:'state',challenge:'challenge',scopes:['projects:read']});
 await oauth(db,'consent',{hash:'request',decision:'allow',owner:users[0],code_hash:'code'});
 await assert.rejects(oauth(db,'consent',{hash:'request',decision:'allow',owner:users[0],code_hash:'code2'}),/invalid_request/);
 const p={hash:'code',client_id:'client',redirect_uri:redirect,resource:'https://plugin.test/mcp',challenge:'challenge',access_hash:'access',refresh_hash:'refresh'};
 for(const field of ['client_id','redirect_uri','resource','challenge'])await assert.rejects(oauth(db,'code',{...p,[field]:'bad'}),/invalid_grant/);
 await oauth(db,'code',p);await assert.rejects(oauth(db,'code',p),/invalid_grant/);
 // New repository calls have no process-local token state: all authority lives in Postgres.
 assert.equal((await db.query("select public.mwcp_owner('access','projects:read','https://plugin.test/mcp') u")).rows[0].u,users[0]);
 const r={hash:'refresh',client_id:'client',resource:'https://plugin.test/mcp',access_hash:'access2',refresh_hash:'refresh2'};
 await oauth(db,'refresh',r);assert.equal((await oauth(db,'refresh',r)).error,'invalid_grant');
 await assert.rejects(db.query("select public.mwcp_owner('access2','projects:read','https://plugin.test/mcp')"),/unauthorized/);
 await oauth(db,'revoke',{hash:'token0',client_id:'client'});
 await assert.rejects(gateway(db,'list_projects'),/unauthorized/);
 assert.equal((await db.query('select * from public.mwcp_projects')).rows.length,0);
 }finally{await db.close();}
});
test('expired access and code are denied; missing scopes cannot mutate',async()=>{
 const db=await fixture();try{
 await db.query("update public.mwcp_tokens set expires_at=now()-interval '1 second' where hash='token0'");
 await assert.rejects(gateway(db,'list_projects'),/unauthorized/);
 await db.query("update public.mwcp_connections set scopes=array['projects:read']");
 await assert.rejects(gateway(db,'create_project',createPayload(),'token1'),/unauthorized/);
 }finally{await db.close();}
});
