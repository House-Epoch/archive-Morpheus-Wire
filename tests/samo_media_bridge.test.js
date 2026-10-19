import test from 'node:test';
import assert from 'node:assert/strict';
import {createStoryAtomMediaBridge} from '../src/samo/media_bridge.js';
const scope={owner_user_id:'user_media_owner',project_id:'project_media_owner',workspace_id:'workspace_media_fixture'};
const source='  Exact source.\nFinal spaces.  ';
const fixture=()=>({project_id:scope.project_id,workspace_id:scope.workspace_id,time_points:[{id:'time_point_0001',source_text:source}],genre:{name:'drama',description:'Source genre.'}});
test('trusted workspace bridge preserves verbatim source and binds server identity',async()=>{
 const calls=[];
 const bridge=createStoryAtomMediaBridge({
  verifyProject:async value=>{calls.push(value);return value;},
  workspaceContext:async()=>fixture(),deliverMedia:async value=>({accepted:true,delivery_id:value.delivery_id}),deliverFlag:async value=>({accepted:true,delivery_id:value.delivery_id})
 });
 const bound=bridge.bindWorkspaceReader(Object.freeze({owner_user_id:scope.owner_user_id,project_id:scope.project_id}));
 const result=await bound.readWorkspaceMediaContext({project_id:scope.project_id,workspace_id:scope.workspace_id});
 assert.equal(result.time_points[0].source_text,source);assert.ok(Object.isFrozen(result.time_points[0]));
 assert.equal(calls[0].owner_user_id,scope.owner_user_id);
 assert.throws(()=>bound.readWorkspaceMediaContext({...scope,owner_user_id:'user_model_supplied'}),/PROJECT_CONTEXT_MISMATCH/);
 assert.throws(()=>bound.readWorkspaceMediaContext({project_id:'project_other',workspace_id:scope.workspace_id}),/PROJECT_CONTEXT_MISMATCH/);
});
test('bridge rejects another project context and preserves exact delivery fields',async()=>{
 let response=fixture(),sent;
 const bridge=createStoryAtomMediaBridge({
  verifyProject:async value=>value,workspaceContext:async()=>response,
  deliverMedia:async value=>{sent=value;return {accepted:true,delivery_id:value.delivery_id};},
  deliverFlag:async value=>({accepted:true,delivery_id:value.delivery_id})
 });
 response={...response,project_id:'project_other'};
 await assert.rejects(bridge.readWorkspaceMediaContext(scope),/INVALID_STORY_ATOM_MEDIA_CONTEXT/);
 const envelope={...scope,delivery_id:'delivery_media_0001',run_id:'run_media_0001',job_id:'job_media_0001',request_order:1,origin_request_version:1,
  base_versions:[{node:'character_evan_mercer',version:1}],stale:true,
  payload:{node:'character_evan_mercer',media_id:'media_job_media_0001',role:'identity',workspace_id:scope.workspace_id,time_point:'time_point_0001',rebase:false}};
 const receipt=await bridge.linkMedia(envelope);assert.equal(receipt.delivery_id,envelope.delivery_id);
 assert.deepEqual(sent.payload,envelope.payload);assert.equal(sent.stale,true);assert.ok(Object.isFrozen(sent.payload));
 await assert.rejects(bridge.linkMedia({...envelope,payload:{...envelope.payload,owner_user_id:'user_model_supplied'}}),/INVALID_MEDIA_DELIVERY/);
});
