import test from 'node:test';
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {randomBytes, randomUUID} from 'node:crypto';
import {mkdtemp} from 'node:fs/promises';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import {once} from 'node:events';
import {setTimeout as delay} from 'node:timers/promises';
import {createStoryV2Store} from '@storyatom/story-atom/v2-store';
import {toDeterministicUuid} from './v2-adapters.mjs';
import {createRequire} from 'node:module';
const resolve=createRequire(import.meta.url).resolve;

const offlineGuard = path.resolve('studio/test-support/loopback-only.cjs');
test('external TCP is denied before lookup or socket creation in the isolated host', async () => {
  const script = "const net = require('node:net'); try {net.connect({host:'outside.invalid',port:443});process.exitCode=1} catch(e) {process.exitCode=e.code==='offline_egress_denied'?0:2}";
  const child=spawn(process.execPath,['--require',offlineGuard,'-e',script],{windowsHide:true,stdio:'ignore'});
  assert.equal((await once(child,'exit'))[0],0);
});
const databasePort=Number(process.env.MORPHEUS_CANARY_PG_PORT);
test('installed Studio reopens an owner project on another replica, with actual timings and participants',
  {skip:!databasePort && 'Set MORPHEUS_CANARY_PG_PORT to a migrated disposable database', timeout:45000},
  async () => {
    const sqlUrl='postgresql://postgres:postgres@127.0.0.1:'+databasePort+'/postgres';
    const store=createStoryV2Store({dbConfig:{host:'127.0.0.1',port:databasePort,database:'postgres'}});
    const children=[];
    async function start() {
      const probe=net.createServer(); probe.listen(0,'127.0.0.1'); await once(probe,'listening');
      const port=probe.address().port; await new Promise(resolve=>probe.close(resolve));
      const dir=await mkdtemp(path.join(os.tmpdir(),'mw-installed-studio-'));
      const env={PATH:process.env.PATH,SystemRoot:process.env.SystemRoot,TEMP:os.tmpdir(),TMP:os.tmpdir(),
        NODE_ENV:'test', STUDIO_COLD_LOCAL:'1', STUDIO_DEV_NO_AUTH:'1',STUDIO_PORT:String(port),FILE_DIR:dir,
        MORPHEUS_LOCAL_PG_URL:sqlUrl,MORPHEUS_STUDIO_DB_URL:sqlUrl,MORPHEUS_STORY_DB_URL:sqlUrl,
        MORPHEUS_RUNTIME_DB_URL:sqlUrl,MORPHEUS_VAULT_MASTER_KEY:randomBytes(32).toString('hex')};
      const child=spawn(process.execPath,['--require',offlineGuard,'studio/server.mjs'],{env,windowsHide:true,stdio:['ignore','pipe','pipe']});
      children.push(child);
      let output=''; child.stdout.on('data',b=>{output=(output+b).slice(-3000);});
      child.stderr.on('data',b=>{output=(output+b).slice(-3000);});
      const base='http://127.0.0.1:'+port;
      for(let i=0;i<90;i++) {
        if (child.exitCode!==null) throw new Error('Studio startup failed: '+output.slice(-600));
        if (output.includes('"studio":"listening"')) return base;
        await delay(125);
      }
      throw new Error('Studio startup timed out');
    }
    async function json(base, route, options) {
      const res=await fetch(base+route,options);
      assert.equal(res.ok,true,route+' returned '+res.status);
      return res.json();
    }
    try {
      const a=await start();
      const made=await json(a,'/studio-api/projects',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({name:'Replica test '+randomUUID()})});
      const projectId=made.project_id;
      const scope={projectId,ownerAuthId:toDeterministicUuid('dev-no-auth'),sourceId:'replica_'+randomUUID()};
      await store.upsertSource({...scope,sourceSha256:'a'.repeat(64),assetId:'local-proof'});
      const proposalId='proof_'+randomUUID();
      await store.beginComprehensionProposal({...scope,proposalId});
      await store.upsertTimePoints({...scope,requestId:randomUUID(),timePoints:[1.25,2.75].map((duration,i)=>({
        tp_id:'tp_000'+(i+1),ordinal:i+1,source_text:'Pause.',action_summary:'Pause.',
        sequence_ref:'tp_0001/1',sequence_boundary:i===0?'starts':'ends', present_entity_ids:[],mentioned_entity_ids:[],
        dialogue:[],duration_seconds:duration,duration_source:'model_estimate',timeAnchorMode:'opus_context',
      }))});
      const b=await start();
      assert.ok((await json(b,'/studio-api/projects')).projects.some(p=>p.project_id===projectId));
      // Two newly launched outside-agent programs have only the public URL and project.
      const manifest=resolve('@morpheus/runtime/package.json');
      const runtime=path.dirname(manifest);
      const agentEnv={...process.env,MORPHEUS_RUNTIME_URL:b,MORPHEUS_PROJECT_ID:projectId};
      async function launch(file,args,input) {
        const p=spawn(process.execPath,['--require',offlineGuard,path.join(runtime,'src/hosts',file),...args],
          {env:agentEnv,windowsHide:true,stdio:['pipe','pipe','pipe']});
        const done=once(p,'close');
        let out='',err=''; p.stdout.on('data',v=>{out+=v;});p.stderr.on('data',v=>{err+=v;});p.stdin.end(input);
        const [code]=await done; assert.equal(code,0,err);return out.trim().split('\n').map(JSON.parse);
      }
      const [cli]=await launch('cli.mjs',['command','--operation','story.readComprehension','--payload',
        JSON.stringify({proposalId}),'--json'],'');
      assert.equal(cli.data.status,'preparing');
      const requests=[
        {jsonrpc:'2.0',id:1,method:'initialize'},
        {jsonrpc:'2.0',method:'notifications/initialized'},
        {jsonrpc:'2.0',id:2,method:'tools/list'},
        {jsonrpc:'2.0',id:3,method:'tools/call',params:{name:'story.readComprehension',arguments:{projectId,payload:{proposalId}}}},
      ];
      const [init,catalog,read]=await launch('stdio.mjs',[],requests.map(x=>JSON.stringify(x)).join('\n')+'\n');
      assert.ok(init.result.capabilities.tools);
      assert.ok(catalog.result.tools.some(t=>t.name==='story.readComprehension'));
      assert.equal(read.result.structuredContent.data.status,'preparing');
      const controller=new AbortController();
      try {
        const res=await fetch(b+'/studio-api/stream?project='+projectId,{signal:controller.signal});
        assert.equal(res.status,200);
        const reader=res.body.getReader();
        const decoder=new TextDecoder();
        let content='';
        while(!content.includes('\n\n')) {const part=await reader.read(); if(part.done)break; content+=decoder.decode(part.value,{stream:true});}
        const graph=JSON.parse(content.split('\n').find(line=>line.startsWith('data: ')).slice(6)).graph;
        assert.deepEqual(graph.timepoints.map(p=>[p.start,p.end]),[[0,1.25],[1.25,4]]);
        assert.equal(graph.nodes.filter(n=>n.type==='L5.ACTION').length,2);
        assert.equal(graph.edges.filter(e=>e.kind==='time_point').length,2);
      } finally {controller.abort();}
    } finally {
      for(const child of children) if(child.exitCode===null) child.kill();
      await store.close();
    }
  });
