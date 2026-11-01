// agent: Roxy. Protocol regression for the real host initialization failure.
import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import {UI_BOOTSTRAP} from '../../service/sdk/ui-bootstrap.mjs';
test('MCP Apps initializes before receiving results and ignores messages from other windows',()=>{
 const sent=[],events=[],handlers={};
 const parent={postMessage:m=>sent.push(m)};
 const window={parent,addEventListener:(type,fn)=>handlers[type]=fn,dispatchEvent:e=>events.push(e)};
 vm.runInNewContext(UI_BOOTSTRAP.replace(/^<script>|<\/script>$/g,''),{window,CustomEvent:class{constructor(type,opts){this.type=type;this.detail=opts.detail;}}});
 assert.equal(sent[0].method,'ui/initialize');
 handlers.message({source:{},data:{jsonrpc:'2.0',method:'ui/notifications/tool-result',params:{bad:true}}});
 assert.equal(events.length,0);
 handlers.message({source:parent,data:{jsonrpc:'2.0',id:sent[0].id,result:{}}});
 assert.equal(sent[1].method,'ui/notifications/initialized');
 const result={_meta:{graph:{project:{id:'owned_project'}}}};
 handlers.message({source:parent,data:{jsonrpc:'2.0',method:'ui/notifications/tool-result',params:result}});
 assert.equal(window.__morpheusToolResult,result);
 assert.equal(events[0].detail,result);
});
