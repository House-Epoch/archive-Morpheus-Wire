import test from 'node:test';
import assert from 'node:assert/strict';
import {pack,unpack,decide} from '../src/jev.js';
const fakeFetch=async(_url,request)=>{const body=JSON.parse(request.body);return {ok:true,json:async()=>({model:'jev-test',answers:Object.fromEntries(Object.keys(body.questions).map(k=>[k,{type:body.questions[k].type,noul:0.5,choice:'direct',score:1}]))})};};
test('PACK batches typed questions',async()=>{const r=await pack({state:'Time t1; retrieve Julie',key:'test',fetchImpl:fakeFetch});assert.equal(r.ok,true);assert.equal(Object.keys(r.answers).length,3);assert.equal(r.advisory,true)});
test('UNPACK cannot claim commit',async()=>{const r=await unpack({state:'Proposed change',key:'test',fetchImpl:fakeFetch});assert.equal(r.ok,true);assert.equal('committed' in r,false)});
test('missing key fails closed',async()=>{const r=await decide({state:'x',questions:{a:{type:'noul',instructions:'test'}},key:''});assert.equal(r.error,'JEV_NOT_CONFIGURED')});
test('malformed provider answer fails closed',async()=>{const r=await pack({state:'x',key:'test',fetchImpl:async()=>({ok:true,json:async()=>({answers:{}})})});assert.equal(r.error,'INVALID_JEV_RESPONSE')});
