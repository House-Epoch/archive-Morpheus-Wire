import {test} from 'node:test';
import assert from 'node:assert/strict';
import {fixture,media,readyMedia,users,oauth,PROJECT} from './helpers.js';

const exists=async(db,table)=>(await db.query("select to_regclass($1) t",['public.'+table])).rows[0].t!==null;

test('v0.14: the own story store, documents, vault and agent tasks are gone; media is keyed to Story Atom ids',async()=>{
 const db=await fixture();try{
 for(const t of ['mwcp_projects','mwcp_documents','mwcp_document_versions','mwcp_story_nodes','mwcp_story_edges','mwcp_story_node_versions','mwcp_stage_state','mwcp_level_pass','mwcp_vault_queries','mwcp_agent_tasks'])
  assert.equal(await exists(db,t),false,t+' should be dropped');
 for(const t of ['mwcp_media','mwcp_node_media','mwcp_execution_jobs','mwcp_waves','mwcp_outbox','mwcp_receipts','mwcp_tokens','mwcp_provider_connections'])assert.equal(await exists(db,t),true,t);
 const fns=(await db.query("select proname from pg_proc p join pg_namespace n on n.oid=p.pronamespace where nspname='public' and proname like 'mwcp%'")).rows.map(r=>r.proname);
 for(const gone of ['mwcp_gateway','mwcp_story','mwcp_vault_read','mwcp_agent_task_gateway','mwcp_graph_sync'])assert.ok(!fns.includes(gone),gone);
 // Story Atom ids are taken as they are: full-word lowercase snake_case only.
 for(const bad of ['Project_Julie','project-julie','3d6c0a4e-0000-4000-8000-000000000000','project__julie','']){
  await assert.rejects(media(db,'list_media',{project_id:bad}),/invalid_request/);
 }
 const m=await readyMedia(db);
 assert.match(m.media_id,/^media_[0-9a-f]{32}$/);
 assert.equal(m.object_path,PROJECT+'/'+m.media_id+'/image.png');
 }finally{await db.close();}
});

test('RLS, invisible secrets and owner isolation',async()=>{
 const db=await fixture();try{
 const m=await readyMedia(db);
 await db.exec("set role anon");await assert.rejects(db.query('select * from public.mwcp_media'),/permission denied/);await db.exec('reset role');
 await db.exec("set role authenticated");await db.query("select set_config('request.jwt.claim.sub',$1,false)",[users[1]]);
 assert.equal((await db.query('select * from public.mwcp_media')).rows.length,0);
 await assert.rejects(db.query('select * from public.mwcp_tokens'),/permission denied/);
 await assert.rejects(db.query('update public.mwcp_media set owner_user_id=$1 where media_id=$2',[users[1],m.media_id]),/permission denied/);
 await assert.rejects(db.query("select public.mwcp_media_gateway($1,'list_media','{\"project_id\":\"project_julie\"}')",[users[0]]),/permission denied/);
 await db.query("select set_config('request.jwt.claim.sub',$1,false)",[users[0]]);
 assert.equal((await db.query('select * from public.mwcp_media')).rows.length,1);
 await db.exec('reset role');
 // Another person using the same Story Atom project id sees none of it.
 assert.equal((await media(db,'list_media',{project_id:PROJECT},users[1])).media.length,0);
 await assert.rejects(media(db,'media_capability',{project_id:PROJECT,media_id:m.media_id},users[1]),/not_found/);
 await assert.rejects(media(db,'list_media',{project_id:PROJECT},null),/unauthorized/);
 }finally{await db.close();}
});

test('media checks actual Storage existence, size/type; receipts bind payloads; no cross-project selection',async()=>{
 const db=await fixture();try{
 const r={project_id:PROJECT,filename:'image.png',mime_type:'image/png',size:10,idempotency_key:'reserve-0001'};
 const item=await media(db,'reserve_media_upload',r);
 assert.deepEqual(await media(db,'reserve_media_upload',r),item);
 await assert.rejects(media(db,'reserve_media_upload',{...r,size:11}),/idempotency_conflict/);
 const f={project_id:PROJECT,media_id:item.media_id,idempotency_key:'finalize-0001'};
 await assert.rejects(media(db,'finalize_media_upload',f),/storage_object_mismatch/);
 await db.query("insert into storage.objects(bucket_id,name,metadata) values('mwcp-media',$1,'{\"size\":9,\"mimetype\":\"image/png\"}')",[item.object_path]);
 await assert.rejects(media(db,'finalize_media_upload',f),/storage_object_mismatch/);
 await db.query("update storage.objects set metadata='{\"size\":10,\"mimetype\":\"image/png\"}'");
 assert.equal((await media(db,'finalize_media_upload',f)).status,'ready');
 assert.equal((await db.query("select count(*)::int n from public.mwcp_receipts where key like 'finalize-0001'")).rows[0].n,1);
 await assert.rejects(media(db,'select_media',{...f,project_id:'project_other',idempotency_key:'select-0001',expected_selection_revision:0}),/not_found/);
 await media(db,'select_media',{...f,idempotency_key:'select-0002',session_id:'test',expected_selection_revision:0});
 assert.equal((await media(db,'list_media',{project_id:PROJECT,session_id:'test'})).selection,item.media_id);
 // A failed write leaves no receipt.
 await assert.rejects(media(db,'reserve_media_upload',{...r,filename:'../x',idempotency_key:'reserve-bad1'}),/invalid_filename/);
 assert.equal((await db.query("select count(*)::int n from public.mwcp_receipts where key='reserve-bad1'")).rows[0].n,0);
 }finally{await db.close();}
});

test('links: newest request is current, a late older result drops into version history, unlink never deletes',async()=>{
 const db=await fixture();try{
 const a=await readyMedia(db),b=await readyMedia(db),c=await readyMedia(db);
 const base={project_id:PROJECT,node:'character_evan_mercer',role:'reference',slot:'cast_turnaround',workspace_id:'workspace_trailer'};
 await media(db,'node_link',{...base,media_id:a.media_id,idempotency_key:'link-a-0001'});
 await media(db,'node_link',{...base,media_id:b.media_id,idempotency_key:'link-b-0001'});
 let links=(await media(db,'node_links',{project_id:PROJECT,node:'character_evan_mercer',history:true})).links;
 assert.deepEqual(links.filter(l=>l.is_current).map(l=>l.media_id),[b.media_id]);
 assert.equal(links.length,2);
 // A job requested before b (lower request order) finishing after b is kept, not current.
 await db.query("select public.mwcp_node_link($1,$2,$3::jsonb,$4,null)",[PROJECT,users[0],JSON.stringify({...base,media_id:c.media_id}),0]);
 links=(await media(db,'node_links',{project_id:PROJECT,node:'character_evan_mercer',history:true})).links;
 assert.deepEqual(links.filter(l=>l.is_current).map(l=>l.media_id),[b.media_id]);
 assert.equal(links.length,3);
 // Bad ids and roles are refused.
 await assert.rejects(media(db,'node_link',{...base,node:'Evan',media_id:a.media_id,idempotency_key:'link-bad-01'}),/invalid_request/);
 await assert.rejects(media(db,'node_link',{...base,role:'thumbnail',media_id:a.media_id,idempotency_key:'link-bad-02'}),/invalid_request/);
 await assert.rejects(media(db,'node_link',{...base,time_point:'tp1',media_id:a.media_id,idempotency_key:'link-bad-03'}),/invalid_request/);
 // Unlink: the link stops being current, the previous version comes back, nothing is deleted.
 const current=links.find(l=>l.is_current);
 await media(db,'node_unlink',{project_id:PROJECT,link_id:current.link_id,idempotency_key:'unlink-0001'});
 links=(await media(db,'node_links',{project_id:PROJECT,node:'character_evan_mercer',history:true})).links;
 assert.equal(links.length,3);
 assert.deepEqual(links.filter(l=>l.is_current).map(l=>l.media_id),[a.media_id]);
 // Snap-back: a clip links to every time point it covers.
 const clip=await readyMedia(db,{filename:'clip.mp4',mime_type:'video/mp4'});
 const out=await media(db,'node_link',{project_id:PROJECT,media_id:clip.media_id,role:'clip',workspace_id:'workspace_trailer',idempotency_key:'link-clip-01',
  targets:[{node:'time_point_0001',time_point:'time_point_0001'},{node:'time_point_0002',time_point:'time_point_0002'}]});
 assert.deepEqual(out.links.map(l=>l.time_point),['time_point_0001','time_point_0002']);
 }finally{await db.close();}
});

test('stale_set marks links stale; keep old restores the version before a rebase; tagged and working files stay out of the list',async()=>{
 const db=await fixture();try{
 const old=await readyMedia(db),edit=await readyMedia(db);
 const base={project_id:PROJECT,node:'character_julie',role:'reference',slot:'cast_turnaround'};
 await media(db,'node_link',{...base,media_id:old.media_id,idempotency_key:'link-old-01'});
 await media(db,'node_link',{...base,media_id:edit.media_id,rebase:true,idempotency_key:'link-new-01'});
 const marked=await media(db,'mark_stale',{project_id:PROJECT,idempotency_key:'stale-00001',items:[{node:'character_julie',media_id:old.media_id,reason:'hair changed'}]});
 assert.equal(marked.marked,1);
 let links=(await media(db,'node_links',{project_id:PROJECT,node:'character_julie',history:true})).links;
 assert.equal(links.find(l=>l.media_id===old.media_id).stale_reason,'hair changed');
 assert.equal((await media(db,'restore_previous',{project_id:PROJECT,node:'character_julie',idempotency_key:'keep-old-01'})).restored,1);
 links=(await media(db,'node_links',{project_id:PROJECT,node:'character_julie'})).links;
 assert.deepEqual(links.map(l=>l.media_id),[old.media_id]);
 await media(db,'rebase_choices',{project_id:PROJECT,workspace_id:'workspace_trailer',idempotency_key:'choice-0001',rebase:[{node:'character_julie',choice:'keep_old'}]});
 await assert.rejects(media(db,'rebase_choices',{project_id:PROJECT,workspace_id:'workspace_trailer',idempotency_key:'choice-0002',rebase:[{node:'character_julie',choice:'maybe'}]}),/invalid_request/);
 // A tagged copy: one per clean copy, never listed to the person.
 const t=await media(db,'derive_reserve',{project_id:PROJECT,clean_media_id:old.media_id,size:12,metadata:{label:'Julie'}});
 assert.equal(t.variant,'tagged');assert.equal(t.clean_media_id,old.media_id);
 assert.equal((await media(db,'derive_reserve',{project_id:PROJECT,clean_media_id:old.media_id,size:12})).media_id,t.media_id);
 await assert.rejects(media(db,'derive_reserve',{project_id:PROJECT,clean_media_id:t.media_id,size:12}),/media_not_ready/);
 const w=await media(db,'derive_clean_reserve',{project_id:PROJECT,of_media_id:old.media_id,filename:'tail.mp4',mime_type:'video/mp4',size:5});
 const listed=(await media(db,'list_media',{project_id:PROJECT})).media.map(x=>x.media_id);
 assert.ok(!listed.includes(t.media_id));assert.ok(!listed.includes(w.media_id));
 assert.equal((await media(db,'media_capability',{project_id:PROJECT,media_id:old.media_id})).tagged,null);
 await db.query("insert into storage.objects(bucket_id,name,metadata) values('mwcp-media',$1,'{\"size\":12,\"mimetype\":\"image/png\"}')",[t.object_path]);
 await media(db,'derive_finalize',{project_id:PROJECT,media_id:t.media_id,sha256:'a'.repeat(64)});
 assert.equal((await media(db,'media_capability',{project_id:PROJECT,media_id:old.media_id})).tagged.media_id,t.media_id);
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
 assert.equal((await db.query("select public.mwcp_owner('access','projects:read','https://plugin.test/mcp') u")).rows[0].u,users[0]);
 const r={hash:'refresh',client_id:'client',resource:'https://plugin.test/mcp',access_hash:'access2',refresh_hash:'refresh2'};
 await oauth(db,'refresh',r);assert.equal((await oauth(db,'refresh',r)).error,'invalid_grant');
 await assert.rejects(db.query("select public.mwcp_owner('access2','projects:read','https://plugin.test/mcp')"),/unauthorized/);
 await oauth(db,'revoke',{hash:'token0',client_id:'client'});
 await assert.rejects(db.query("select public.mwcp_token_context('token0','https://plugin.test/mcp')"),/unauthorized/);
 }finally{await db.close();}
});

test('expired access is denied; missing scopes are not granted',async()=>{
 const db=await fixture();try{
 await db.query("update public.mwcp_tokens set expires_at=now()-interval '1 second' where hash='token0'");
 await assert.rejects(db.query("select public.mwcp_token_context('token0','https://plugin.test/mcp')"),/unauthorized/);
 await db.query("update public.mwcp_connections set scopes=array['projects:read']");
 await assert.rejects(db.query("select public.mwcp_owner('token1','media:write','https://plugin.test/mcp')"),/unauthorized/);
 }finally{await db.close();}
});
