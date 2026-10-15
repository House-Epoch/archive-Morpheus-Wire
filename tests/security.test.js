import {test} from 'node:test';
import assert from 'node:assert/strict';
import {fixture,gateway,createPayload,oauth,users} from './helpers.js';
test('RLS WITH CHECK blocks reassignment even with fixture-only DML grant; composite FK rejects cross-owner references',async()=>{
 const db=await fixture();try{
 const pr=await gateway(db,'create_project',createPayload());
 await db.exec('grant update on public.mwcp_projects to authenticated;set role authenticated');
 await db.query("select set_config('request.jwt.claim.sub',$1,false)",[users[0]]);
 await assert.rejects(db.query('update public.mwcp_projects set owner_user_id=$1 where id=$2',[users[1],pr.id]),/row-level security/);
 await db.exec('reset role;revoke update on public.mwcp_projects from authenticated');
 await assert.rejects(db.query("insert into public.mwcp_documents values($1,$2,'story/x.md',1,'x','text/markdown',now())",[pr.id,users[1]]),/foreign key/);
 }finally{await db.close();}
});
test('history reads, edge pagination and failed domain writes leave no receipt',async()=>{
 const db=await fixture();try{
 const pr=await gateway(db,'create_project',createPayload());
 const w={project_id:pr.id,path:'story/chapter.md',mime_type:'text/markdown',content:'first',idempotency_key:'history-0001',expected_project_revision:1,expected_document_revision:0};
 await gateway(db,'write_document',w);
 await gateway(db,'write_document',{...w,content:'second',idempotency_key:'history-0002',expected_project_revision:2,expected_document_revision:1});
 assert.equal((await gateway(db,'read_document',{project_id:pr.id,path:w.path,revision:1})).content,'first');
 await assert.rejects(gateway(db,'read_document',{project_id:pr.id,path:w.path,revision:99}),/not_found/);
 const graph={nodes:[{cid:'cast_a',properties:{never:'drop'}},{cid:'loc_b'}],edges:[{from_cid:'cast_a',to_cid:'loc_b',type:'at',extension:{test:1}}]};
 await gateway(db,'save_graph',{project_id:pr.id,graph,idempotency_key:'edge-0001',expected_project_revision:3,expected_document_revision:0});
 const edges=await gateway(db,'query_graph',{project_id:pr.id,kind:'edges',from_cid:'cast_a',limit:1});
 assert.deepEqual(edges.edges[0].data,graph.edges[0]);assert.equal(edges.edges[0].source_revision,1);
 const failed={...w,idempotency_key:'rollback-001',content:'bad',mime_type:'text/html',expected_project_revision:4,expected_document_revision:2};
 await assert.rejects(gateway(db,'write_document',failed));
 assert.equal((await gateway(db,'open_project',{project_id:pr.id})).revision,4);
 assert.equal((await db.query("select * from public.mwcp_receipts where key='rollback-001'")).rows.length,0);
 }finally{await db.close();}
});
test('revoking and reconnecting preserves durable owner projects; expired request/code fail atomically',async()=>{
 const db=await fixture();try{
 const pr=await gateway(db,'create_project',createPayload());
 await oauth(db,'revoke',{hash:'token0',client_id:'client'});
 await assert.rejects(gateway(db,'open_project',{project_id:pr.id}),/unauthorized/);
 const request={hash:'again',client_id:'client',redirect_uri:'https://chatgpt.com/connector_platform_oauth_redirect',resource:'https://plugin.test/mcp',state:'state',challenge:'challenge',scopes:['projects:read']};
 await oauth(db,'authorize',request);await oauth(db,'consent',{hash:'again',owner:users[0],decision:'allow',code_hash:'again-code'});
 const exchange={hash:'again-code',client_id:'client',redirect_uri:request.redirect_uri,resource:request.resource,challenge:request.challenge,access_hash:'again-access',refresh_hash:'again-refresh'};
 await db.query("update public.mwcp_codes set expires_at=now()-interval '1 second' where hash='again-code'");
 await assert.rejects(oauth(db,'code',exchange),/invalid_grant/);
 assert.equal((await db.query("select * from public.mwcp_tokens where hash='again-access'")).rows.length,0);
 await db.query("update public.mwcp_codes set expires_at=now()+interval '1 minute' where hash='again-code'");
 await oauth(db,'code',exchange);
 assert.equal((await gateway(db,'open_project',{project_id:pr.id},'again-access')).id,pr.id);
 await oauth(db,'authorize',{...request,hash:'expired'});
 await db.query("update public.mwcp_requests set expires_at=now()-interval '1 second' where hash='expired'");
 await assert.rejects(oauth(db,'consent',{hash:'expired',owner:users[0],decision:'allow',code_hash:'never'}),/invalid_request/);
 }finally{await db.close();}
});

test('private media guard defeats inherited broad Storage policies without affecting other buckets',async()=>{
 const db=await fixture();try{
 await db.exec("create policy fixture_legacy_permissive on storage.objects for all to authenticated using(true) with check(true);grant select,insert on storage.objects to authenticated;insert into storage.objects(bucket_id,name,metadata) values('mwcp-media','private','{}'),('other','existing','{}');set role authenticated");
 assert.deepEqual((await db.query('select name from storage.objects')).rows,[{name:'existing'}]);
 await assert.rejects(db.query("insert into storage.objects(bucket_id,name,metadata) values('mwcp-media','forged','{}')"),/row-level security/);
 await db.exec('reset role');
 }finally{await db.close();}
});
