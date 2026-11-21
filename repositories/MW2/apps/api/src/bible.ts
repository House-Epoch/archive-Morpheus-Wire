import {randomUUID} from 'node:crypto';
import type {FastifyInstance} from 'fastify';
import type postgres from 'postgres';
import {z} from 'zod';
import {
 BibleApprovalRequestSchema,BibleEditProposalRequestSchema,BibleEditDecisionSchema,EntityEditEmitSchema,
 bibleApprovalBlockers,describeDossierChanges,validateDossier,type BibleScopeSnapshot,type EntityEditEmit,type EntityDossier,
} from '@morpheus-wire/contracts';
import {DomainError,assertExecutionAuthority,type ApiContext} from './core.js';
import {ExecutionError,textCall,type ProviderContext} from './provider.js';
import {knowledgeHash} from './knowledge-v3-plan.js';
import {behaviorV4,parseStoredDossier} from './story-understanding.js';
import {STORY_UNDERSTANDING_PROFILE} from './story-understanding-plan.js';

const json=(value:unknown)=>value as postgres.JSONValue;
const idOf=(params:unknown)=>z.object({id:z.string().uuid()}).parse(params).id;
const nested=(params:unknown)=>z.object({id:z.string().uuid(),proposalId:z.string().uuid()}).parse(params);

/** Exact Bible scope: identities, chronology, dialogue and style revisions plus what is still open. */
export async function bibleScopeSnapshot(sql:postgres.Sql|postgres.TransactionSql,accountId:string,projectId:string):Promise<BibleScopeSnapshot>{
 const entities=await sql`select id,revision_id,identity_status from entities where account_id=${accountId} and project_id=${projectId} order by id`;
 const events=await sql`select id,revision_id from events where account_id=${accountId} and project_id=${projectId} order by id`;
 const dialogues=await sql`select id,revision_id,candidate from dialogues where account_id=${accountId} and project_id=${projectId} order by id`;
 const [style]=await sql`select revision_id from project_intents where account_id=${accountId} and project_id=${projectId}`;
 const [open]=await sql`select count(*)::int as n from conflicts where account_id=${accountId} and project_id=${projectId} and status='unresolved'`;
 return {project_id:projectId,style_revision_id:style?.revision_id??null,
  entities:entities.map(e=>({id:e.id,revision_id:e.revision_id})),events:events.map(e=>({id:e.id,revision_id:e.revision_id})),dialogues:dialogues.map(d=>({id:d.id,revision_id:d.revision_id})),
  open_findings:Number(open!.n),unreviewed_identities:entities.filter(e=>e.identity_status==='unreviewed').length,candidate_dialogues:dialogues.filter(d=>d.candidate).length};
}
export async function bibleApprovalStatus(sql:postgres.Sql|postgres.TransactionSql,accountId:string,projectId:string){
 const snapshot=await bibleScopeSnapshot(sql,accountId,projectId),snapshot_hash=knowledgeHash(snapshot);
 const [latest]=await sql`select id,snapshot_hash,acknowledged_open_items,note,actor_user_id,created_at from bible_approvals where account_id=${accountId} and project_id=${projectId} order by created_at desc,id desc limit 1`;
 const [active]=await sql`select id from operations where account_id=${accountId} and project_id=${projectId} and operation_type='knowledge.analyze' and status not in ('succeeded','failed','cancelled','blocked','superseded') limit 1`;
 const blockers=bibleApprovalBlockers(snapshot);if(active)blockers.push('analysis_in_progress');
 const open_items=snapshot.open_findings+snapshot.candidate_dialogues;
 return {status:!latest?'none':latest.snapshot_hash===snapshot_hash?'approved':'stale',snapshot_hash,blockers,open_items,scope:{identities:snapshot.entities.length,events:snapshot.events.length,dialogues:snapshot.dialogues.length,open_findings:snapshot.open_findings,candidate_dialogues:snapshot.candidate_dialogues,unreviewed_identities:snapshot.unreviewed_identities,style_revision_id:snapshot.style_revision_id},latest:latest??null};
}
/** Where a revised identity is already used. Enumerated with the proposal so approval sees the cost of change. */
async function entityImpact(sql:postgres.Sql|postgres.TransactionSql,accountId:string,projectId:string,entityId:string){
 const [references]=await sql`select count(*)::int as n,coalesce(jsonb_agg(distinct kind||' · '||branch_label),'[]') as branches from reference_images where account_id=${accountId} and project_id=${projectId} and entity_id=${entityId}`;
 const [plans]=await sql`select count(*)::int as n from reference_plans where account_id=${accountId} and project_id=${projectId} and entity_id=${entityId} and status='proposed'`;
 const [models]=await sql`select count(*)::int as n from representations where account_id=${accountId} and project_id=${projectId} and entity_id=${entityId}`;
 const [dialogue]=await sql`select count(*)::int as n from dialogues where account_id=${accountId} and project_id=${projectId} and speaker_entity_id=${entityId}`;
 const [events]=await sql`select count(*)::int as n from event_participants where account_id=${accountId} and project_id=${projectId} and entity_id=${entityId}`;
 const [approval]=await sql`select id from bible_approvals where account_id=${accountId} and project_id=${projectId} order by created_at desc limit 1`;
 return {reference_images:Number(references!.n),reference_branches:references!.branches,proposed_reference_plans:Number(plans!.n),models:Number(models!.n),dialogue_lines:Number(dialogue!.n),events:Number(events!.n),bible_approval_becomes_stale:!!approval,
  note:'Applying creates a new identity revision. Existing references, models and any Bible approval keep pointing at the earlier revision and show as needing renewal; nothing is regenerated automatically.'};
}

/** Astra returns compact anchors; canon keeps resolved source pins. Keep every prior pin whose quote survives, and resolve new quotes against known pins. */
export function repinEvidence(prior:EntityDossier,next:EntityDossier,entityEvidence:unknown):EntityDossier{
 type Anchor={quote:string;[key:string]:unknown};
 const pool=new Map<string,Anchor>();
 const collect=(items:unknown)=>{if(Array.isArray(items))for(const item of items)if(item&&typeof item==='object'&&'quote'in item&&'source_id'in item)pool.set(String((item as Anchor).quote),item as Anchor);};
 collect(entityEvidence);
 const priorItems=prior.kind==='cast'?[...prior.age_branches,...prior.appearance_states]:prior.states;
 for(const item of priorItems)collect(item.evidence);
 const repin=<T extends {key:string;evidence:Anchor[]}>(items:T[]):T[]=>items.map(item=>{
  const before=priorItems.find(p=>p.key===item.key);
  const quotes=item.evidence.map(e=>e.quote);
  if(before&&before.evidence.length&&quotes.every(q=>before.evidence.some(e=>e.quote===q))&&before.evidence.every(e=>quotes.includes(e.quote)))return {...item,evidence:before.evidence as Anchor[]};
  return {...item,evidence:item.evidence.map(e=>pool.get(e.quote)??e)};
 });
 if(next.kind==='cast')return {...next,age_branches:repin(next.age_branches as any),appearance_states:repin(next.appearance_states as any)};
 return {...next,states:repin(next.states as any)};
}

export class BibleEditProposalRunner{
 constructor(private db:postgres.Sql,private log:(event:object)=>void,private fail:(job:{id:string;account_id:string;operation_id:string;lease_token:string;kind:string},code:string)=>Promise<void>){}
 async run(job:{id:string;account_id:string;operation_id:string;lease_token:string;kind:string}){
  const heartbeat=setInterval(()=>{void this.db`update mw2_private.jobs set lease_until=clock_timestamp()+interval '60 seconds' where id=${job.id} and lease_token=${job.lease_token} and status='running' and lease_until>clock_timestamp()`.catch(()=>{});},15_000);
  try{
   const [op]=await this.db`select * from operations where id=${job.operation_id} and account_id=${job.account_id}`;
   if(!op)throw new ExecutionError('operation_missing');
   const s=op.input_snapshot as {project_id:string;entity_id:string;entity_revision_id:string;proposal_id:string;instruction:string;model:string;max_cost_usd:number;actor_user_id:string};
   const fence=async(tx:postgres.TransactionSql)=>{
    const [account]=await tx`select id from accounts where id=${job.account_id} and status='active' for update`;if(!account)throw new ExecutionError('account_unavailable');
    await assertExecutionAuthority(tx,job.account_id,'bible.propose_edit');
    const [lease]=await tx`select j.id from mw2_private.jobs j join operations o on o.id=j.operation_id where j.id=${job.id} and j.lease_token=${job.lease_token} and j.status='running' and j.cancelled_at is null and j.lease_until>clock_timestamp() and o.status in ('queued','running','recovering') for update of j,o`;
    if(!lease)throw new ExecutionError('lease_or_intent_lost');
    const [entity]=await tx`select id from entities where id=${s.entity_id} and account_id=${job.account_id} and revision_id=${s.entity_revision_id}`;if(!entity)throw new ExecutionError('entity_revision_changed');
   };
   await this.db.begin(async tx=>{await fence(tx);await tx`update operations set status='running',updated_at=now() where id=${job.operation_id}`;});
   const ctx:ProviderContext={db:this.db,accountId:job.account_id,operationId:job.operation_id,model:s.model,maxCost:Number(s.max_cost_usd),fence};
   const [entity]=await this.db`select * from entities where id=${s.entity_id} and account_id=${job.account_id}`;
   const claims=await this.db`select predicate,value,certainty from claims where account_id=${job.account_id} and entity_id=${s.entity_id} order by id limit 200`;
   const relationships=await this.db`select r.relationship_type,r.description,f.display_name as from_name,t.display_name as to_name from relationships r join entities f on f.id=r.from_entity_id join entities t on t.id=r.to_entity_id where r.account_id=${job.account_id} and (r.from_entity_id=${s.entity_id} or r.to_entity_id=${s.entity_id}) order by r.id limit 100`;
   const events=await this.db`select e.title,e.description,e.time_description from events e join event_participants p on p.event_id=e.id where p.entity_id=${s.entity_id} and e.account_id=${job.account_id} order by e.sequence_index nulls last,e.id limit 100`;
   const [style]=await this.db`select resolved_style_prefix from project_intents where account_id=${job.account_id} and project_id=${s.project_id}`;
   const current={display_name:entity!.display_name,aliases:entity!.aliases,summary:entity!.summary,appearance:entity!.appearance,psychology:entity!.psychology,voice:entity!.voice,dossier:parseStoredDossier(entity!.dossier,entity!.entity_kind)};
   const instructions=behaviorV4+' Astra edit proposal: the user asks for a deliberate change to one committed Bible identity. Return the complete revised record (all fields, full dossier of the same kind), changing only what the instruction asks and what it necessarily implies. Keep every unaffected fact exactly as supplied. Keep the separation between core identity, life stages and appearance states: a look that applies only during part of the story becomes or updates an appearance state rather than rewriting core identity, unless the user explicitly changes who the character is. Preserve existing state keys; new states get new snake_case keys and evidence copied from the closest existing evidence entry. Do not invent story facts beyond the instruction. Set unchanged to true and explain in rationale if the instruction cannot be applied without inventing facts. Use caution to name downstream effects such as references that will need regeneration.';
   const raw=await textCall(ctx,'edit_proposal',instructions,JSON.stringify({instruction:s.instruction,entity_kind:entity!.entity_kind,identity_status:entity!.identity_status,current,claims,relationships,events,media_style_prefix:style?.resolved_style_prefix??''}),STORY_UNDERSTANDING_PROFILE.edit_output_tokens,EntityEditEmitSchema);
   let emit:EntityEditEmit;const check=(text:string)=>{const value=EntityEditEmitSchema.parse(JSON.parse(text));const errors=validateDossier(entity!.entity_kind,value.dossier);if(errors.length)throw new ExecutionError(`edit_proposal_invalid:${errors.join(',')}`);return value;};
   try{emit=check(raw);}catch(error){
    if(error instanceof ExecutionError&&!error.code.startsWith('edit_proposal_invalid'))throw error;
    emit=check(await textCall(ctx,'edit_proposal_repair',instructions+' This is the only bounded repair: correct the supplied validation failures without changing other decisions.',JSON.stringify({instruction:s.instruction,current,invalid_output:raw,validation_errors:error instanceof Error?error.message:'schema_invalid'}),STORY_UNDERSTANDING_PROFILE.edit_output_tokens,EntityEditEmitSchema));
   }
   const proposed={display_name:emit.display_name,aliases:emit.aliases,summary:emit.summary,appearance:emit.appearance,psychology:emit.psychology,voice:emit.voice,dossier:repinEvidence(current.dossier,emit.dossier,entity!.evidence)};
   const changes=describeDossierChanges(current,proposed);
   const impact=await entityImpact(this.db,job.account_id,s.project_id,s.entity_id);
   await this.db.begin(async tx=>{
    await fence(tx);
    await tx`update bible_edit_proposals set status='proposed',proposal=${tx.json(json({...proposed,rationale:emit.rationale,caution:emit.caution,unchanged:emit.unchanged||changes.length===0}))},changes=${tx.json(json(changes))},impact=${tx.json(json(impact))} where id=${s.proposal_id} and account_id=${job.account_id}`;
    await tx`update operations set status='succeeded',result=${tx.json(json({proposal_id:s.proposal_id,changes:changes.length,unchanged:emit.unchanged||changes.length===0}))},error_code=null,updated_at=now() where id=${job.operation_id}`;
    await tx`update mw2_private.jobs set status='succeeded',lease_until=null where id=${job.id}`;
    await tx`select mw2_private.reconcile_operation_allowance(${job.operation_id})`;
   });
   this.log({event:'job_completed',operation_id:job.operation_id,job_id:job.id,kind:job.kind});
  }catch(error){
   const code=error instanceof ExecutionError||error instanceof DomainError?error.code:'worker_execution_failed';
   await this.fail(job,code);
   await this.db`update bible_edit_proposals set status='blocked',error_code=${code} where operation_id=${job.operation_id} and status='drafting'`.catch(()=>{});
   this.log({event:'job_stopped',operation_id:job.operation_id,job_id:job.id,error_code:code,detail:code==='worker_execution_failed'&&error instanceof Error?error.message.slice(0,300):undefined});
  }finally{clearInterval(heartbeat);}
 }
}

export function registerBibleRoutes(app:FastifyInstance,{db,actor,account,mutate}:ApiContext){
 app.get('/projects/:id/bible/approval',async req=>{
  const id=idOf(req.params),a=await account(actor(req));
  const [project]=await db`select id from projects where id=${id} and account_id=${a.id} and status in ('active','archived')`;if(!project)throw new DomainError(404,'project_not_found');
  return {approval:await bibleApprovalStatus(db,a.id,id),history:await db`select id,snapshot_hash,acknowledged_open_items,note,created_at from bible_approvals where account_id=${a.id} and project_id=${id} order by created_at desc limit 50`};
 });
 app.post('/projects/:id/bible/approve',async req=>{
  const id=idOf(req.params),input=BibleApprovalRequestSchema.parse(req.body),userId=actor(req);
  return mutate(userId,req.id,'bible.approve',req.headers['idempotency-key'],{id,...input},async(tx,a)=>{
   const [project]=await tx`select id from projects where id=${id} and account_id=${a} and status='active' for update`;if(!project)throw new DomainError(404,'project_not_found');
   const status=await bibleApprovalStatus(tx,a,id);
   if(status.blockers.length)throw new DomainError(409,status.blockers[0]!);
   if(status.snapshot_hash!==input.expected_snapshot_hash)throw new DomainError(409,'bible_scope_changed');
   if(status.open_items!==input.acknowledged_open_items)throw new DomainError(409,'open_items_changed');
   const snapshot=await bibleScopeSnapshot(tx,a,id);
   const [approval]=await tx`insert into bible_approvals(account_id,project_id,snapshot,snapshot_hash,acknowledged_open_items,note,actor_user_id) values(${a},${id},${tx.json(json(snapshot))},${status.snapshot_hash},${input.acknowledged_open_items},${input.note},${userId}) returning id,snapshot_hash,acknowledged_open_items,note,created_at`;
   return {targetId:approval!.id,result:{approval}};
  });
 });
 app.get('/projects/:id/bible/proposals',async req=>{
  const id=idOf(req.params),a=await account(actor(req));
  return {proposals:await db`select p.*,o.status as operation_status,o.error_code as operation_error,(select sum(c.estimated_cost_usd)::text from mw2_private.provider_calls c where c.operation_id=p.operation_id) as estimated_cost_usd from bible_edit_proposals p join operations o on o.id=p.operation_id where p.account_id=${a.id} and p.project_id=${id} order by p.created_at desc limit 100`};
 });
 app.post('/projects/:id/bible/proposals',async req=>{
  const id=idOf(req.params),input=BibleEditProposalRequestSchema.parse(req.body),userId=actor(req);
  const key=z.string().min(8).max(200).parse(req.headers['idempotency-key']);
  if(!process.env.OPENAI_API_KEY)throw new DomainError(409,'openai_not_configured');
  const model=process.env.OPENAI_REASONING_MODEL??'gpt-5.4';
  return db.begin(async tx=>{
   const [a]=await tx`select id from accounts where user_id=${userId} and status='active' for update`;if(!a)throw new DomainError(403,'account_unavailable');
   await assertExecutionAuthority(tx,a.id,'bible.propose_edit');
   const fingerprint=knowledgeHash({id,...input});
   const [prior]=await tx`select id,request_hash,status,result from operations where account_id=${a.id} and operation_type='bible.propose_edit' and idempotency_key=${key}`;
   if(prior){if(prior.request_hash!==fingerprint)throw new DomainError(409,'idempotency_conflict');return {operation:prior,proposal_id:prior.result?.proposal_id};}
   const [project]=await tx`select id from projects where id=${id} and account_id=${a.id} and status='active' for update`;if(!project)throw new DomainError(404,'project_not_found');
   const [entity]=await tx`select id,revision_id from entities where id=${input.entity_id} and account_id=${a.id} and project_id=${id} and revision_id=${input.expected_entity_revision_id}`;if(!entity)throw new DomainError(409,'entity_revision_changed');
   const [active]=await tx`select id from operations where project_id=${id} and account_id=${a.id} and operation_type='knowledge.analyze' and status in ('queued','running','recovering','publishing') limit 1`;if(active)throw new DomainError(409,'canon_analysis_in_progress');
   const [pending]=await tx`select id from bible_edit_proposals where account_id=${a.id} and project_id=${id} and entity_id=${input.entity_id} and status in ('drafting','proposed') limit 1`;if(pending)throw new DomainError(409,'proposal_already_pending');
   const [budget]=await tx`update mw2_private.provider_budgets set held_usd=held_usd+${input.max_cost_usd},updated_at=now() where account_id=${a.id} and authorized_usd-spent_usd-held_usd>=${input.max_cost_usd} returning account_id`;if(!budget)throw new DomainError(409,'provider_spend_authorization_required');
   const opId=randomUUID(),proposalId=randomUUID();
   const snapshot={project_id:id,entity_id:entity.id,entity_revision_id:entity.revision_id,proposal_id:proposalId,instruction:input.instruction,model,max_cost_usd:input.max_cost_usd,actor_user_id:userId};
   await tx`insert into operations(id,account_id,project_id,operation_type,idempotency_key,request_hash,status,request_id,input_snapshot,result) values(${opId},${a.id},${id},'bible.propose_edit',${key},${fingerprint},'queued',${req.id},${tx.json(json(snapshot))},${tx.json(json({proposal_id:proposalId}))})`;
   await tx`insert into mw2_private.provider_reservations(operation_id,account_id,held_usd) values(${opId},${a.id},${input.max_cost_usd})`;
   await tx`insert into bible_edit_proposals(id,account_id,project_id,entity_id,entity_revision_id,operation_id,instruction,actor_user_id) values(${proposalId},${a.id},${id},${entity.id},${entity.revision_id},${opId},${input.instruction},${userId})`;
   await tx`insert into mw2_private.jobs(account_id,operation_id,kind) values(${a.id},${opId},'bible.propose_edit')`;
   await tx`insert into mw2_private.audit_events(account_id,actor_user_id,request_id,operation_id,action,target_id) values(${a.id},${userId},${req.id},${opId},'bible.propose_edit',${proposalId})`;
   return {operation:{id:opId,status:'queued'},proposal_id:proposalId};
  });
 });
 for(const decision of ['apply','reject'] as const)app.post(`/projects/:id/bible/proposals/:proposalId/${decision}`,async req=>{
  const {id,proposalId}=nested(req.params),input=BibleEditDecisionSchema.parse(req.body),userId=actor(req);
  return mutate(userId,req.id,decision==='apply'?'bible.apply_edit':'bible.reject_edit',req.headers['idempotency-key'],{id,proposalId,...input},async(tx,a)=>{
   const [project]=await tx`select id from projects where id=${id} and account_id=${a} and status='active' for update`;if(!project)throw new DomainError(404,'project_not_found');
   const [proposal]=await tx`select * from bible_edit_proposals where id=${proposalId} and account_id=${a} and project_id=${id} and revision_id=${input.expected_proposal_revision_id} for update`;
   if(!proposal)throw new DomainError(409,'revision_conflict_or_unavailable');
   if(proposal.status!=='proposed')throw new DomainError(409,'proposal_not_open');
   if(decision==='reject'){
    const [row]=await tx`update bible_edit_proposals set status='rejected',decided_by=${userId},decided_at=now(),decision_reason=${input.reason},revision_id=gen_random_uuid() where id=${proposalId} returning *`;
    return {targetId:proposalId,result:{proposal:row}};
   }
   const [active]=await tx`select id from operations where project_id=${id} and account_id=${a} and operation_type='knowledge.analyze' and status in ('queued','running','recovering','publishing') limit 1`;if(active)throw new DomainError(409,'canon_analysis_in_progress');
   const [prior]=await tx`select * from entities where id=${proposal.entity_id} and account_id=${a} and project_id=${id} and revision_id=${proposal.entity_revision_id} for update`;
   if(!prior)throw new DomainError(409,'entity_revision_changed');
   const next=proposal.proposal as {display_name:string;aliases:string[];summary:string;appearance:string;psychology:string;voice:string;dossier:unknown};
   const dossierErrors=validateDossier(prior.entity_kind,next.dossier as any);if(dossierErrors.length)throw new DomainError(422,dossierErrors[0]!);
   await tx`insert into mw2_private.canon_revisions(revision_id,account_id,project_id,record_type,record_id,content) values(${prior.revision_id},${a},${id},'Entity',${prior.id},${tx.json(json(prior))}) on conflict(revision_id) do nothing`;
   const [row]=await tx`update entities set display_name=${next.display_name},aliases=${next.aliases},summary=${next.summary},appearance=${next.appearance},psychology=${next.psychology},voice=${next.voice},dossier=${tx.json(json(next.dossier))},canon_origin='edit_proposal',revision_id=gen_random_uuid() where id=${prior.id} returning *`;
   await tx`insert into mw2_private.canon_revisions(revision_id,account_id,project_id,record_type,record_id,content) values(${row!.revision_id},${a},${id},'Entity',${row!.id},${tx.json(json(row))})`;
   await tx`insert into canon_reviews(account_id,project_id,record_type,record_id,previous_revision_id,revision_id,actor_user_id,reason,changes) values(${a},${id},'Entity',${row!.id},${prior.revision_id},${row!.revision_id},${userId},${'Astra edit applied: '+input.reason},${tx.json(json({proposal_id:proposalId,instruction:proposal.instruction,changes:proposal.changes}))})`;
   let affected=0;
   if(next.display_name!==prior.display_name){
    // A renamed identity puts its bound lines back into review, exactly like a manual identity correction.
    const dependent=await tx`select * from dialogues where account_id=${a} and project_id=${id} and speaker_entity_id=${prior.id} and not candidate for update`;
    for(const line of dependent){await tx`insert into mw2_private.canon_revisions(revision_id,account_id,project_id,record_type,record_id,content) values(${line.revision_id},${a},${id},'Dialogue',${line.id},${tx.json(json(line))}) on conflict(revision_id) do nothing`;const [updated]=await tx`update dialogues set candidate=true,revision_id=gen_random_uuid() where id=${line.id} returning *`;await tx`insert into mw2_private.canon_revisions(revision_id,account_id,project_id,record_type,record_id,content) values(${updated!.revision_id},${a},${id},'Dialogue',${updated!.id},${tx.json(json(updated))})`;}
    affected=dependent.length;
   }
   const [decided]=await tx`update bible_edit_proposals set status='applied',decided_by=${userId},decided_at=now(),decision_reason=${input.reason},applied_entity_revision_id=${row!.revision_id},revision_id=gen_random_uuid() where id=${proposalId} returning *`;
   return {targetId:proposalId,result:{proposal:decided,entity:row,affected_dialogue_count:affected}};
  });
 });
}
