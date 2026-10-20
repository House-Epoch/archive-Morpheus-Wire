import {test} from 'node:test';
import assert from 'node:assert/strict';
import {hash,repository} from '../src/core/db.js';

test('list_projects reads through the canonical owner-scoped RPC and readiness checks Story Atom',async()=>{
 const calls=[];
 const db={
  rpc:async(name,args)=>{calls.push({type:'rpc',name,args});return {data:{projects:[],limit:5,offset:2},error:null};},
  from:table=>({select:column=>({limit:async count=>{calls.push({type:'select',table,column,count});return {error:null};}})}),
 };
 const repo=repository(db);
 const listed=await repo.gateway('opaque-token','list_projects',{limit:5,offset:2},'https://plugin.test/mcp');
 assert.deepEqual(listed,{projects:[],limit:5,offset:2});
 assert.deepEqual(calls[0],{type:'rpc',name:'mwcp_list_projects',args:{
  p_hash:hash('opaque-token'),p_limit:5,p_offset:2,p_resource:'https://plugin.test/mcp'
 }});
 assert.equal(await repo.ready(),true);
 assert.deepEqual(calls[1],{type:'select',table:'sa_projects',column:'id',count:0});
});
