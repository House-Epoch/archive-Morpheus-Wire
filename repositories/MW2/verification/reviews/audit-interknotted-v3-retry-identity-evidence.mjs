import {readFile,writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import postgres from 'postgres';
const operationId='7be388b1-989c-4246-9a80-09f9e31c69fc',projectId='ccf774b0-b0f1-4fc2-9a8a-2d07de9943da';
const snapshot=JSON.parse(await readFile('verification/reviews/interknotted-v3-retry-live-snapshot.json','utf8'));
const sql=postgres(process.env.DATABASE_URL,{max:1,prepare:false,ssl:'require'});let calls;
try{calls=await sql.begin(async tx=>{await tx`set transaction read only`;return tx`select c.id,c.stage,c.status,c.provider_request_id,c.provider_response_id,c.response,c.usage,c.estimated_cost_usd,c.created_at from mw2_private.provider_calls c join operations o on o.id=c.operation_id and o.account_id=c.account_id where o.id=${operationId} and o.project_id=${projectId} and o.status in ('running','blocked','succeeded') and c.status='completed' and c.stage in('v3_identities','v3_identities_repair') order by c.created_at`;});}catch{console.error('Read-only provider evidence query failed. No connection details logged.');process.exitCode=1;}finally{await sql.end();}
if(calls){
 const normalize=s=>s.replace(/[‘’]/g,"'").replace(/[“”]/g,'"').replace(/[‐‑–—]/g,'-').replace(/\s+/g,' ').trim();
 const stages=calls.map(call=>{
  let payload;try{payload=JSON.parse(call.response.text);}catch{return {stage:call.stage,parse_error:true};}
  const invalid=[],valid=[];
  for(const entity of payload.entities??[])for(const evidence of entity.evidence??[]){
   const anchor=snapshot.manifest.chunks.find(c=>c.id===evidence.anchor_id);
   const item={entity_key:entity.key,display_name:entity.display_name,...evidence};
   if(anchor?.text.includes(evidence.quote)){valid.push(item);continue;}
   const exactElsewhere=snapshot.manifest.chunks.find(c=>c.text.includes(evidence.quote));
   invalid.push({...item,reason:!anchor?'unknown_anchor':exactElsewhere?'wrong_anchor':anchor&&normalize(anchor.text).includes(normalize(evidence.quote))?'punctuation_or_whitespace_changed':'not_an_exact_source_span',exact_other_anchor:exactElsewhere?.id??null});
  }
  return {stage:call.stage,provider_call_id:call.id,provider_request_id:call.provider_request_id,provider_response_id:call.provider_response_id,status:call.status,response_status:call.response.status,estimated_cost_usd:call.estimated_cost_usd,usage:call.usage,entities:payload.entities?.length??0,evidence_valid:valid.length,evidence_invalid:invalid.length,invalid_evidence:invalid,payload};
 });
 const auditedAt=new Date().toISOString(),report={audit:'Actual InterKnotted exact-source retry identity evidence',audited_at:auditedAt,operation_id:operationId,project_id:projectId,read_only:true,providers_called:false,status:snapshot.operation.status,error_code:snapshot.operation.error_code,stages};
 const path='verification/reviews/interknotted-v3-retry-identity-evidence.json',central='C:/Users/Nikoles/Dropbox/01-Central-Docs/MW2/logs',stamp=auditedAt.replace(/[-:]/g,'').replace('T','-').slice(0,15);
 await writeFile(path,JSON.stringify(report,null,2)+'\n');await writeFile(join(central,`${stamp}_interknotted-v3-retry-identity-evidence.json`),JSON.stringify(report,null,2)+'\n');
 console.log(JSON.stringify({audited_at:auditedAt,stages:stages.map(({payload,...summary})=>summary),report_file:path}));
}
