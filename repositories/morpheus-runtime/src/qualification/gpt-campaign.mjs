import crypto from 'node:crypto';
import {mkdir,writeFile,rename,appendFile} from 'node:fs/promises';
import path from 'node:path';
import {createCampaignBudget} from './campaign-budget.mjs';
import {createGptQualificationSeatFactory,qualificationBudgetProof} from './gpt-seat.mjs';
import {runPublicFreshAgentTrial,PARTICIPATION_MODES} from './fresh-agent.mjs';

async function writeJson(file,value){
  const temporary=file+'.'+crypto.randomUUID()+'.tmp';
  await writeFile(temporary,JSON.stringify(value,null,2)+'\n');await rename(temporary,file);
}

/** Supported operator runner. One explicit launch, nine new contexts, one durable server-owned ledger.
 * The dispatcher is the installed public HTTP client; no owner implementation is copied here.
 */
export async function runGptQualificationCampaign({dispatcher,projectId,directory,
  campaignId='campaign_'+crypto.randomUUID(),manualLive=false,getApiKey,fetchImpl=globalThis.fetch,
  onReport=async()=>{},fixtures=null}={}) {
  if(manualLive!==true)throw new Error('Nine-session paid campaign requires explicit operator manualLive opt-in');
  if(dispatcher?.transport!=='http'||(!projectId&&!fixtures)||!directory||typeof getApiKey!=='function')
    throw new Error('Campaign requires an installed public HTTP dispatcher, fixture project, directory and operator credential resolver');
  if(fixtures&&(!Array.isArray(fixtures)||fixtures.length!==9||new Set(fixtures.map(f=>f.projectId)).size!==9||fixtures.some(f=>!f.projectId)))
    throw new Error('Independent campaign fixtures require exactly nine distinct project IDs');
  const proof=qualificationBudgetProof();if(!proof.belowApprovedCap)throw new Error('Campaign reservation proof exceeds approval');
  await mkdir(directory,{recursive:true});
  let fixtureIndex=0;
  const sessions=PARTICIPATION_MODES.flatMap(profile=>Array.from({length:3},(_,i)=>({sessionId:'session_'+crypto.randomUUID(),profile,
    runIndex:i+1,status:'pending',projectId:fixtures?.[fixtureIndex++]?.projectId ?? projectId})));
  const report={campaignId,startedAt:new Date().toISOString(),status:'running',model:'gpt-6-luna',effort:'high',
    evidenceScope:'nine_cold_model_sessions_public_http',projectId:projectId ?? null,fixtureIsolation:fixtures?'independent_projects':'shared_project_serial',budgetProof:proof,sessions,t25FullyQualified:false,
    limitations:['Single small manually authored fixture; nine sessions do not certify arbitrary agents or all playbooks.',
      'One intentional quarter-second test-user edit is supplied per session. No hidden repair, synthetic follow-up or paid retry.',
      'The byte-to-input-token bound is conservative and checked against observed usage; this is not a provider invoice.']};
  // Existing campaign records prevent a second automatic launch/retry.
  await writeFile(path.join(directory,'campaign.json'),JSON.stringify(report,null,2)+'\n',{flag:'wx'});
  let budget;
  const save=async()=>{if(budget)report.budget=await budget.snapshot();await writeJson(path.join(directory,'campaign.json'),report);await onReport(report);};
  try {
    budget=await createCampaignBudget({directory:path.join(directory,'budget'),campaignId,sessionIds:sessions.map(s=>s.sessionId),
      ceilingMicros:3000000,maxCallsPerSession:12,maxTotalCalls:108});
    const createSeat=createGptQualificationSeatFactory({budget,getApiKey,fetchImpl,onEvent:async event=>{
      const session=sessions.find(item=>item.sessionId===event.sessionId);
      if(session&&event.type==='model_send_started')session.providerRequestsStarted=(session.providerRequestsStarted ?? 0)+1;
      if(session&&event.type==='model_observed')session.providerResponsesObserved=(session.providerResponsesObserved ?? 0)+1;
      await appendFile(path.join(directory,'model-events.jsonl'),JSON.stringify({...event,at:new Date().toISOString()})+'\n');
      await save();
    }});
    let stopCampaign=false;
    for(const session of sessions){
      if(stopCampaign){session.status='not_run_campaign_stopped';await writeJson(path.join(directory,session.sessionId+'-receipt.json'),session);await save();continue;}
      session.status='running';session.startedAt=new Date().toISOString();await save();
      try {
        const seat=await createSeat(session);
        const receipt=await runPublicFreshAgentTrial({dispatcher,projectId:session.projectId,profile:session.profile,sessionId:session.sessionId,
          allowFixtureEdit:true,seat,allowManualLive:true,maxTurns:12,maxToolCalls:24,
          onProgress:async progress=>{await writeJson(path.join(directory,session.sessionId+'-progress.json'),progress);}});
        session.status=receipt.passed?'passed':'failed';session.receipt=receipt;
      }catch(error){
        session.status='failed';session.failure=error.partialReceipt ?? {passed:false,error:{code:error.code ?? error.name,message:error.message}};
        if(String(error.code).startsWith('gpt_http_')||['gpt_request_uncertain','gpt_usage_uncertain','gpt_budget_bound_exceeded','campaign_budget_exhausted','campaign_call_limit'].includes(error.code))stopCampaign=true;
      }
      session.finishedAt=new Date().toISOString();
      await writeJson(path.join(directory,session.sessionId+'-receipt.json'),session);await save();
    }
    report.finishedAt=new Date().toISOString();report.status=sessions.every(s=>s.status==='passed')?'passed':'completed_with_failures';
    report.nineSessionsAttempted=sessions.filter(s=>['passed','failed'].includes(s.status)).length===9;
    report.profileOutcomes=Object.fromEntries(PARTICIPATION_MODES.map(profile=>[profile,{
      attempted:sessions.filter(s=>s.profile===profile&&['passed','failed'].includes(s.status)).length,
      passed:sessions.filter(s=>s.profile===profile&&s.status==='passed').length,
      failed:sessions.filter(s=>s.profile===profile&&s.status==='failed').length,
    }]));
    await save();return report;
  }catch(error){report.status='failed';report.failure={code:error.code ?? error.name,message:error.message};await save();throw error;
  }finally{if(budget)await budget.close();}
}
