import {test} from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { tagGraphReference, composeProjectSheet } from '../src/core/execution/reference-assets.js';

const P='11111111-1111-4111-8111-111111111111';
const ORIGINAL='22222222-2222-4222-8222-222222222222';
const DERIVED='33333333-3333-4333-8333-333333333333';
const SHEET='44444444-4444-4444-8444-444444444444';
async function fixture(){
 const img=await sharp({create:{width:320,height:240,channels:3,background:'#aaccee'}}).png().toBuffer();
 const media=new Map([[ORIGINAL,{asset_id:ORIGINAL,project_id:P,status:'ready',mime_type:'image/png',size:img.length,object_path:'orig',metadata:{}}]]);
 const blobs=new Map([['orig',img]]);
 const associations=new Map([['character_julie',[{asset_id:ORIGINAL,role:'reference',association_meta:{plate:'base'},is_stale:false}]]]);
 const reservations=new Map(),calls=[];
 const ctx={
   ws:{gateway:async(action,p)=>{
     calls.push({action,p});
     if(action==='media_capability'){const asset=media.get(p.asset_id);if(!asset)throw Error('not_found');return asset;}
     if(action==='story_get')return {cid:p.cid,type:'character',version:1,fields:{name:'JULIE'}};
     if(action==='node_links')return {associations:associations.get(p.cid)||[]};
     if(action==='reserve_media_upload'){
       if(reservations.has(p.idempotency_key))return reservations.get(p.idempotency_key);
       const asset_id=p.metadata.derived_kind==='identity_tag'?DERIVED:SHEET;
       const entry={asset_id,project_id:P,status:'pending',object_path:'derived-'+asset_id,mime_type:p.mime_type,size:p.size,metadata:p.metadata};
       media.set(asset_id,entry);reservations.set(p.idempotency_key,entry);return entry;
     }
     if(action==='finalize_media_upload'){media.get(p.asset_id).status='ready';return {asset_id:p.asset_id,status:'ready'};}
     if(action==='node_link'){
       const rows=associations.get(p.cid)||[];
       if(!rows.some(a=>a.asset_id===p.asset_id))rows.push({asset_id:p.asset_id,role:p.role,association_meta:p.association_meta,is_stale:false});
       associations.set(p.cid,rows);
       return {associations:rows};
     }
     throw Error(action);
   }},
   repo:{download:async p=>blobs.get(p),store:async(p,b)=>{blobs.set(p,b)}}
 };
 return {ctx,media,blobs,calls,img,associations};
}
test('approved graph-linked source becomes recoverable tagged asset, reused idempotently',async()=>{
 const {ctx,blobs,calls,img}=await fixture();
 const a=await tagGraphReference(ctx,{project_id:P,cid:'character_julie',source_asset_id:ORIGINAL});
 assert.equal(a.asset_id,DERIVED);assert.equal(a.label,'JULIE');assert.equal(a.subject_cid,'character_julie');
 assert.deepEqual(blobs.get('orig'),img);
 assert.equal((await sharp(blobs.get('derived-'+DERIVED)).metadata()).format,'png');
 const b=await tagGraphReference(ctx,{project_id:P,cid:'character_julie',source_asset_id:ORIGINAL});
 assert.equal(b.asset_id,a.asset_id);
 assert.equal(calls.filter(c=>c.action==='node_link').length,2);
});
test('validated sheet includes tagged derivative only',async()=>{
 const {ctx}=await fixture();
 await tagGraphReference(ctx,{project_id:P,cid:'character_julie',source_asset_id:ORIGINAL});
 const s=await composeProjectSheet(ctx,{project_id:P,kind:'cast',rows:[{cid:'character_julie',asset_ids:[DERIVED]}]});
 assert.equal(s.asset_id,SHEET);assert.equal(s.source_asset_ids[0],DERIVED);
 await assert.rejects(()=>composeProjectSheet(ctx,{project_id:P,kind:'cast',rows:[{cid:'character_julie',asset_ids:[ORIGINAL]}]}),/untagged_ingredient/);
});
test('unlinked reference may not be tagged',async()=>{
 const {ctx,associations}=await fixture();associations.clear();
 await assert.rejects(()=>tagGraphReference(ctx,{project_id:P,cid:'character_julie',source_asset_id:ORIGINAL}),/approved_reference_link_required/);
});
