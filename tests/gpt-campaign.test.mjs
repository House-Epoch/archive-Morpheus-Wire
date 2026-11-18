import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,readFile,readdir,rm} from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {runGptQualificationCampaign} from '../src/qualification/gpt-campaign.mjs';
import {startHttpServer,createConnectedDispatcher} from '../src/hosts/index.mjs';

const dispatcher={dispatch:async command=>{
  assert.equal(command.operation,'story.inspect');
  return{contract:'runtime.result/1',outcome:'applied',data:{sourceId:'fixture_source',entities:[],timePoints:[{
    tpId:'tp_1',revision:1,durationSeconds:2.25,dialogue:[{text:'Fixture only.'}],presentEntityIds:['stable'],mentionedEntityIds:[],locationEntityId:null}]}};
}};
async function temporary(run){
  const directory=await mkdtemp(path.join(os.tmpdir(),'morpheus-gpt-campaign-test-'));
  try{return await run(directory);}finally{
    assert.ok(path.resolve(directory).startsWith(path.resolve(os.tmpdir())+path.sep));
    assert.ok(path.basename(directory).startsWith('morpheus-gpt-campaign-test-'));
    await rm(directory,{recursive:true,force:true});
  }
}
test('campaign rejects missing manual opt-in before resolving credentials or starting paid adapters',async()=>{
  let keyReads=0,sends=0;
  await assert.rejects(runGptQualificationCampaign({manualLive:false,dispatcher,projectId:'p',directory:'unused',
    getApiKey:async()=>{keyReads++;return'fixture';},fetchImpl:async()=>{sends++;}}),/manual/);
  assert.equal(keyReads,0);assert.equal(sends,0);
});
test('simulated infrastructure failure stops paid attempts but persists all nine roster receipts',async()=>temporary(async directory=>{
  let calls=0;
  const server=await startHttpServer({dispatcher,authenticateRequest:()=>({ownerAuthId:'11111111-1111-4111-8111-111111111111',projectId:'fixture_project'})});
  try {
  const report=await runGptQualificationCampaign({manualLive:true,dispatcher:createConnectedDispatcher({baseUrl:server.baseUrl}),projectId:'fixture_project',directory,
    getApiKey:async()=>'test-only',fetchImpl:async()=>{
      calls++;
      if(calls===2)throw new Error('Simulated uncertain transport');
      return new Response(JSON.stringify({id:'sim_'+calls,model:'gpt-6-luna',status:'completed',usage:{input_tokens:40,output_tokens:10},
        output:[{type:'message',content:[{type:'output_text',text:'Simulation yielded without tools.'}]}]}),{status:200});
    }});
  assert.equal(calls,2);assert.equal(report.sessions.length,9);assert.equal(new Set(report.sessions.map(s=>s.sessionId)).size,9);
  assert.equal(report.sessions.filter(s=>s.status==='failed').length,2);assert.equal(report.sessions.filter(s=>s.status==='not_run_campaign_stopped').length,7);assert.equal(report.status,'completed_with_failures');
  for(const profile of ['hands_on','collaborate','delegate'])assert.equal(report.sessions.filter(s=>s.profile===profile).length,3);
  assert.equal(report.budget.calls,2);assert.equal(report.budget.reservations.filter(r=>r.state==='uncertain').length,1);
  assert.ok(report.budget.committedMicros<=3000000);
  const files=await readdir(directory);assert.equal(files.filter(f=>f.endsWith('-receipt.json')).length,9);
  const failed=report.sessions[1];assert.equal(failed.providerRequestsStarted,1);
  const persisted=JSON.parse(await readFile(path.join(directory,failed.sessionId+'-receipt.json'),'utf8'));
  assert.equal(persisted.failure.passed,false);assert.ok(persisted.failure.error.message.includes('Simulated uncertain'));
  }finally{await server.close();}
}));
