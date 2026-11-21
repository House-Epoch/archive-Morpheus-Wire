import type postgres from 'postgres';
import type {z} from 'zod';
import {AnalyzeSourceSchema,STORY_UNDERSTANDING_CONTRACT_VERSION} from '@morpheus-wire/contracts';
import {DomainError} from './core.js';
import {prepareKnowledgeV3,knowledgeHash,applyKnowledgeNotesReuse} from './knowledge-v3-plan.js';
import {inspectKnowledgeNotesReuse} from './knowledge-notes-reuse.js';
import {prepareStoryUnderstanding} from './story-understanding-plan.js';
import {loadExistingCanon,existingEventCount} from './story-understanding.js';
export const KNOWLEDGE_V3_RESUMABLE=['worker_execution_failed','lease_or_intent_lost','knowledge_storage_unavailable'] as const;
export async function inspectKnowledgePlan(sql:postgres.Sql|postgres.TransactionSql,accountId:string,projectId:string,input:z.infer<typeof AnalyzeSourceSchema>){
 const [project]=await sql`select id,revision_id from projects where id=${projectId} and account_id=${accountId} and status='active' and revision_id=${input.expected_project_revision_id}`;
 if(!project)throw new DomainError(409,'revision_conflict_or_unavailable');
 const ids=[...new Set(input.source_ids)],rows=await sql`select id,revision_id,title,authored_text from sources where account_id=${accountId} and project_id=${projectId} and id in ${sql(ids)}`;
 if(rows.length!==ids.length)throw new DomainError(404,'source_not_found');
 const sources=ids.map(id=>rows.find(s=>s.id===id)!);
 let base:ReturnType<typeof prepareKnowledgeV3>;
 try{base=prepareKnowledgeV3(sources as any);}catch(error){throw new DomainError(422,(error as Error).message);}
 const [budgetRow]=await sql`select authorized_usd::float8,spent_usd::float8,held_usd::float8 from mw2_private.provider_budgets where account_id=${accountId}`;
 const budget=budgetRow?{authorized_usd:Number(budgetRow.authorized_usd),spent_usd:Number(budgetRow.spent_usd),held_usd:Number(budgetRow.held_usd),available_usd:Math.max(0,Number(budgetRow.authorized_usd)-Number(budgetRow.spent_usd)-Number(budgetRow.held_usd))}:null;
 const existing=await loadExistingCanon(sql,accountId,projectId),eventCount=await existingEventCount(sql,accountId,projectId);
 // A source revision already read by a completed run would duplicate its events; incremental runs read only new material.
 const analyzed=await sql`select source_refs from knowledge_runs where account_id=${accountId} and project_id=${projectId} and status='completed'`;
 const alreadyRead=sources.filter(s=>analyzed.some(run=>(run.source_refs as {id:string;revision_id:string}[]).some(ref=>ref.id===s.id&&ref.revision_id===s.revision_id))).map(s=>s.id);
 const [active]=await sql`select id from operations where account_id=${accountId} and project_id=${projectId} and operation_type='knowledge.analyze' and status not in ('succeeded','failed','cancelled','blocked','superseded') limit 1`;
 const [unknown]=await sql`select c.id from mw2_private.provider_calls c join operations o on o.id=c.operation_id where o.account_id=${accountId} and o.project_id=${projectId} and o.operation_type='knowledge.analyze' and (c.status in ('dispatching','submission_unknown') or (c.status='completed' and c.estimated_cost_usd is null)) limit 1`;
 const [held]=await sql`select o.id from operations o left join mw2_private.provider_reservations r on r.operation_id=o.id where o.account_id=${accountId} and o.project_id=${projectId} and o.operation_type='knowledge.analyze' and (r.held_usd>0 or r.operation_id is null or r.accounted_estimate_usd<(select coalesce(sum(c.estimated_cost_usd),0) from mw2_private.provider_calls c where c.operation_id=o.id)) limit 1`;
 const [stopped]=await sql`select id from operations where account_id=${accountId} and project_id=${projectId} and operation_type='knowledge.analyze' and status in ('blocked','failed','cancelled') order by created_at desc,id desc limit 1`;
 const reuseFrom=input.reuse_notes_from_operation_id??stopped?.id;
 const reuse=reuseFrom?await inspectKnowledgeNotesReuse(sql,accountId,projectId,base,reuseFrom):null;
 if(input.reuse_notes_from_operation_id&&!reuse)throw new DomainError(409,'knowledge_notes_reuse_unavailable');
 if(reuse)base=applyKnowledgeNotesReuse(base,reuse.selection);
 const manifest=prepareStoryUnderstanding(base,existing,eventCount);
 const manifest_hash=knowledgeHash(manifest);
 const reason=alreadyRead.length?'source_already_analyzed':active?'analysis_already_active':unknown?'cost_reconciliation_required':held?'cost_reconciliation_required':!process.env.OPENAI_API_KEY?'openai_not_configured':input.model!==(process.env.OPENAI_REASONING_MODEL??'gpt-5.4')?'model_profile_not_enabled':!budget||budget.available_usd+1e-9<input.max_cost_usd?'provider_spend_authorization_required':null;
 return {manifest,sources,response:{contract_version:STORY_UNDERSTANDING_CONTRACT_VERSION,mode:manifest.mode,existing_identities:existing.length,already_analyzed_source_ids:alreadyRead,project_revision_id:project.revision_id,source_refs:sources.map(s=>({id:s.id,revision_id:s.revision_id})),manifest_hash,counts:manifest.counts,notebook:manifest.notebook,plan:manifest.plan,reuse:reuse?{from_operation_id:reuse.selection.from_operation_id,knowledge_run_id:reuse.selection.knowledge_run_id,notes_count:reuse.selection.checkpoints.length}:null,authorized_cap_usd:input.max_cost_usd,budget,eligibility:{allowed:reason===null,reason,retry_of_operation_id:stopped?.id??null}}};
}
