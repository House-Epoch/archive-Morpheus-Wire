import test from 'node:test';
import assert from 'node:assert/strict';
import express from 'express';
import {internalRoutes} from '../src/core/internal.js';
test('media handoff authenticates service and owner and passes canonical ids unchanged',async()=>{
 const app=express();app.use(express.json());
 const calls=[];
 internalRoutes(app,{config:{serviceToken:'private-test'},storyAtom:{status:()=>({state:'connected'})},
  repo:{ready:async()=>false,portal:async(owner,project)=>{calls.push({owner,project});return {project_id:project,media:[],links:[],previews:{}};}},
  providers:{list:async owner=>({owner,connections:[]})}});
 const server=app.listen(0,'127.0.0.1');await new Promise(r=>server.on('listening',r));
 const base='http://127.0.0.1:'+server.address().port;
 try{
  assert.equal((await fetch(base+'/internal/project_media',{method:'POST'})).status,401);
  const headers={authorization:'Bearer private-test','x-user-id':'user_owner','content-type':'application/json'};
  const r=await fetch(base+'/internal/project_media',{method:'POST',headers,body:'{"project_id":"project_any"}'});
  assert.equal(r.status,200);assert.deepEqual(calls,[{owner:'user_owner',project:'project_any'}]);
  assert.equal((await fetch(base+'/internal/health',{headers})).status,503);
 }finally{await new Promise(r=>{server.close(r);server.closeAllConnections();});}
});
