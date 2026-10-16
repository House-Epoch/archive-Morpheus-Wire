import test from 'node:test';
import assert from 'node:assert/strict';
import {validateNode,validateEdge} from '../src/graph.js';
test('genre is timeless',()=>assert.equal(validateNode({id:'g',project_id:'p',type:'genre',level:1}).ok,true));
test('character needs temporal reference',()=>assert.equal(validateNode({id:'c',project_id:'p',type:'characters',level:4}).error,'TIME_REFERENCE_REQUIRED'));
test('unknown time is explicit',()=>assert.equal(validateNode({id:'c',project_id:'p',type:'characters',level:4,time_status:'unresolved'}).ok,true));
test('edge types must be canonical',()=>assert.equal(validateEdge({source_id:'a',target_id:'b',type:'guesses'}).ok,false));
