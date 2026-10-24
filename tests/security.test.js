import {test} from 'node:test';
import assert from 'node:assert/strict';
import {fixture,media,readyMedia,oauth,users,PROJECT} from './helpers.js';
test('RLS without owner policies hides every row even with a fixture-only DML grant; composite FK rejects cross-owner references',async()=>{
 const db=await fixture();try{
 const m=await readyMedia(db);
 await db.exec('grant select,update on public.mwcp_media to authenticated;set role authenticated');
 assert.equal((await db.query('select * from public.mwcp_media')).rows.length,0);
 assert.equal((await db.query('update public.mwcp_media set owner_user_id=$1 where media_id=$2',[users[1],m.media_id])).affectedRows,0);
 await db.exec('reset role;revoke select,update on public.mwcp_media from authenticated');
 assert.equal((await db.query('select owner_user_id from public.mwcp_media where media_id=$1',[m.media_id])).rows[0].owner_user_id,users[0]);
 // A link owned by someone else cannot point at this media.
 await assert.rejects(db.query("insert into public.mwcp_node_media(project_id,owner_user_id,node,media_id,role,output_key,request_seq) values($1,$2,'character_x',$3,'reference','k',1)",[PROJECT,users[1],m.media_id]),/foreign key/);
 }finally{await db.close();}
});
test('revoking and reconnecting keeps the person\'s media; expired request/code fail atomically',async()=>{
 const db=await fixture();try{
 const m=await readyMedia(db);
 await oauth(db,'revoke',{hash:'token0',client_id:'client'});
 const request={hash:'again',client_id:'client',redirect_uri:'https://chatgpt.com/connector_platform_oauth_redirect',resource:'https://plugin.test/mcp',state:'state',challenge:'challenge',scopes:['projects:read']};
 await oauth(db,'authorize',request);await oauth(db,'consent',{hash:'again',owner:users[0],decision:'allow',code_hash:'again-code'});
 const exchange={hash:'again-code',client_id:'client',redirect_uri:request.redirect_uri,resource:request.resource,challenge:request.challenge,access_hash:'again-access',refresh_hash:'again-refresh'};
 await db.query("update public.mwcp_codes set expires_at=now()-interval '1 second' where hash='again-code'");
 await assert.rejects(oauth(db,'code',exchange),/invalid_grant/);
 assert.equal((await db.query("select * from public.mwcp_tokens where hash='again-access'")).rows.length,0);
 await db.query("update public.mwcp_codes set expires_at=now()+interval '1 minute' where hash='again-code'");
 await oauth(db,'code',exchange);
 const owner=(await db.query("select public.mwcp_owner('again-access','projects:read','https://plugin.test/mcp') u")).rows[0].u;
 assert.equal((await media(db,'list_media',{project_id:PROJECT},owner)).media[0].media_id,m.media_id);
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
