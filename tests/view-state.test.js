import {test} from 'node:test';
import assert from 'node:assert/strict';
import {initialView,navigateView,viewTicket,applyToolResult,grantedDisplayMode} from '../src/view-state.js';
const project=id=>({id,revision:1,manifest:{name:id}});
const result=(tool,id,data={},meta={})=>({structuredContent:data,_meta:{view:{tool,project:project(id)},...meta}});
test('host media list opens project/media and restores selection plus existing previews without writes',()=>{
 const asset={asset_id:'asset',mime_type:'image/png',metadata:{}};
 const next=applyToolResult(initialView(),result('list_media','A',{media:[asset],selection:'asset',selection_revision:3,session_id:'chat'},{previews:{asset:'signed-fixture-url'}}),{source:'host'});
 assert.equal(next.project.id,'A');assert.equal(next.tab,'Media');assert.equal(next.selectionRevision,3);assert.equal(next.preview.url,'signed-fixture-url');assert.equal(next.sessionId,'chat');
});
test('initial host selection/preview/document/graph results choose appropriate context and tab',()=>{
 for(const tool of ['select_media','refresh_media_preview']){
  const next=applyToolResult(initialView(),result(tool,'B',{asset_id:'asset',mime_type:'video/mp4',selection_revision:1},{previewUrl:'existing-signed-url'}),{source:'host'});
  assert.equal(next.project.id,'B');assert.equal(next.tab,'Media');assert.equal(next.preview.asset.asset_id,'asset');
 }
 const doc=applyToolResult(initialView(),result('read_document','A',{content:'<script>text only</script>'}),{source:'host'});
 assert.equal(doc.tab,'Documents');assert.equal(doc.text,'<script>text only</script>');
 const graph=applyToolResult(doc,result('query_graph','B',{nodes:[]}),{source:'host'});
 assert.equal(graph.project.id,'B');assert.equal(graph.tab,'Graph');assert.match(graph.text,/nodes/);
});
test('project switches invalidate async tickets including a switch away and back',()=>{
 const a=navigateView(initialView(),project('A'),'Media'),ticket=viewTicket(a);
 const b=navigateView(a,project('B'),'Media');
 const old=result('list_media','A',{media:[],selection:'old',selection_revision:9});
 assert.equal(applyToolResult(b,old,{ticket}),b);
 const returned=navigateView(b,project('A'),'Media');
 assert.equal(applyToolResult(returned,old,{ticket}),returned);
});
test('stale selection/list responses cannot overwrite newer selection revision',()=>{
 let state=navigateView(initialView(),project('A'),'Media');
 state=applyToolResult(state,result('select_media','A',{asset_id:'new',selection_revision:4}),{source:'host'});
 const old=result('select_media','A',{asset_id:'old',selection_revision:3});
 assert.equal(applyToolResult(state,old,{source:'host'}).selection,'new');
 state=applyToolResult(state,result('list_media','A',{media:[],selection:'old',selection_revision:2}),{source:'host'});
 assert.equal(state.selectionRevision,4);assert.equal(state.selection,'new');
 const ticket=viewTicket(state);state=applyToolResult(state,result('select_media','A',{asset_id:'chat-asset',selection_revision:1,session_id:'chat'}),{source:'host'});
 assert.equal(state.selection,'chat-asset');assert.equal(state.sessionId,'chat');
 assert.equal(applyToolResult(state,result('list_media','A',{media:[],selection:null,selection_revision:0}),{ticket}),state);
});
test('host preview stays visible when read-only media hydration returns another persisted selection',()=>{
 let state=applyToolResult(initialView(),result('refresh_media_preview','A',{asset_id:'requested',mime_type:'audio/wav'},{previewUrl:'requested-url'}),{source:'host'});
 state=applyToolResult(state,result('list_media','A',{media:[{asset_id:'stored',mime_type:'image/png'}],selection:'stored',selection_revision:1},{previews:{stored:'stored-url'}}),{ticket:viewTicket(state)});
 assert.equal(state.preview.asset.asset_id,'requested');assert.equal(state.selection,'stored');
});
test('fullscreen state changes only upon a host-granted display mode',()=>{
 assert.equal(grantedDisplayMode(false,undefined),false);
 assert.equal(grantedDisplayMode(false,{error:'denied'}),false);
 assert.equal(grantedDisplayMode(false,{mode:'fullscreen'}),true);
 assert.equal(grantedDisplayMode(true,{mode:'inline'}),false);
});
