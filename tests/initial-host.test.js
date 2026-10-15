import {test} from 'node:test';
import assert from 'node:assert/strict';
import {initialView,applyToolResult,navigateView,viewTicket} from '../src/view-state.js';

test('initial empty host library renders without a project revision',()=>{
 const result=applyToolResult(initialView(),{structuredContent:{projects:[]}},{tool:'list_projects',source:'host'});
 assert.deepEqual(result.projects,[]);assert.equal(result.project,null);
});
test('initial nonempty library and generic status do not dereference a missing project',()=>{
 const projects=[{id:'p1',name:'First',revision:1}];
 const result=applyToolResult(initialView(),{structuredContent:{projects}},{tool:'list_projects',source:'host'});
 assert.deepEqual(result.projects,projects);assert.equal(result.project,null);
 assert.doesNotThrow(()=>applyToolResult(initialView(),{structuredContent:{status:'online'}},{tool:'service_status',source:'host'}));
});
test('a delayed initial-library response cannot replace a conversation-opened project',()=>{
 const empty=initialView(),ticket=viewTicket(empty);
 const opened=navigateView(empty,{id:'p1',revision:1,manifest:{name:'First'}});
 const result=applyToolResult(opened,{structuredContent:{projects:[]}},{tool:'list_projects',ticket});
 assert.equal(result,opened);
});
