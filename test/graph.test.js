import test from 'node:test';
import assert from 'node:assert/strict';
import {validateNode,validateEdge} from '../src/graph.js';
test('genre is timeless',()=>assert.equal(validateNode({id:'g',project_id:'p',type:'genre',level:1}).ok,true));
test('character needs temporal reference',()=>assert.equal(validateNode({id:'c',project_id:'p',type:'characters',level:4}).error,'TIME_REFERENCE_REQUIRED'));
test('unknown time is explicit',()=>assert.equal(validateNode({id:'c',project_id:'p',type:'characters',level:4,time_status:'unresolved'}).ok,true));
test('edge types must be canonical',()=>assert.equal(validateEdge({source_id:'a',target_id:'b',type:'guesses'}).ok,false));

import {traverse} from '../src/graph.js';
test('traversal includes incoming and outgoing edges without looping',()=>{
 const nodes=[{id:'a'},{id:'b'},{id:'c'}];
 const edges=[{source_id:'a',target_id:'b',type:'influences'},{source_id:'b',target_id:'c',type:'causes'},{source_id:'c',target_id:'a',type:'influences'}];
 const result=traverse({nodes,edges},'a',{depth:2});
 assert.deepEqual(new Set(result.nodes.map(n=>n.id)),new Set(['a','b','c']));
 assert.equal(result.complete,true);
});
test('traversal reports truncation',()=>{
 const result=traverse({nodes:[{id:'a'},{id:'b'}],edges:[{source_id:'a',target_id:'b',type:'causes'}]},'a',{limit:1});
 assert.equal(result.complete,false);
});
test('self requires edge rejected',()=>assert.equal(validateEdge({source_id:'a',target_id:'a',type:'requires'}).error,'SELF_DEPENDENCY'));
